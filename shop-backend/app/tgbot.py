"""The owner's Telegram bot: receipts (approve / reject), analytics and clients.

It answers only the owner: TG_OWNER_ID, or TG_ADMIN_CHAT_ID when that is a private chat (a person's ID).
Everybody else gets no answer at all. It runs inside the app as one long-polling thread, so no public
webhook address is needed. Every action is written to the admin action log as the owner's site account.
"""
import json
import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import db as dbmod
from . import notify as notify_mod
from .audit import audit
from .config import get_settings
from .ledger import InsufficientFunds
from .models import Order, Payment, Ticket, TicketMessage, User
from .notify import esc
from .refs import kind_of, same_number, squash

log = logging.getLogger("tgbot")
API = "https://api.telegram.org"

TYPES = {"topup": "Пополнение игр", "gift_card": "Подарочные карты", "game_key": "Ключи игр",
         "steam_topup": "Пополнение Steam", "steam_gift": "Гифты Steam", "manual": "Ручные услуги",
         "telegram_stars": "Telegram Stars", "telegram_premium": "Telegram Premium"}
STATUS = {"new": "новый", "processing": "выполняется", "completed": "выполнен", "failed": "ошибка",
          "refunded": "возврат", "canceled": "отменён"}
REASONS = ["Деньги не поступили", "Чек не читается", "Сумма в чеке не совпадает"]
B_CHECKS, B_STATS, B_USERS = "🧾 Чеки", "📊 Аналитика", "👥 Пользователи"
MENU = {"keyboard": [[{"text": B_CHECKS}, {"text": B_STATS}], [{"text": B_USERS}]], "resize_keyboard": True,
        "is_persistent": True}

# chat id → what the next text message means: ("reason", payment_id) / ("amount", payment_id) / ("bal", user_id, ±1)
STATE: dict[int, tuple] = {}

# tests replace this with a function that records calls: (method, params, files) -> dict | None
transport = None


# ---------------------------------------------------------------- Telegram API

def call(method: str, files: dict | None = None, **params) -> dict | None:
    """One Bot API call. Never raises: returns the `result` or None."""
    if transport is not None:
        return transport(method, params, files)
    token = get_settings().tg_bot_token
    if not token:
        return None
    try:
        if files:
            data = {k: (json.dumps(v) if isinstance(v, (dict, list)) else str(v)) for k, v in params.items()}
            r = httpx.post(f"{API}/bot{token}/{method}", data=data, files=files, timeout=40)
        else:
            r = httpx.post(f"{API}/bot{token}/{method}", json=params, timeout=40)
        body = r.json()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("telegram %s failed: %s", method, type(e).__name__)
        return None
    if not body.get("ok"):
        log.warning("telegram %s: %s", method, str(body.get("description", ""))[:120])
        return None
    return body.get("result")


def owner_id() -> int | None:
    s = get_settings()
    for v in (s.tg_owner_id, s.tg_admin_chat_id):
        v = str(v or "").strip()
        if re.fullmatch(r"\d{3,20}", v):  # a person's ID is positive; groups are negative
            return int(v)
    return None


def enabled() -> bool:
    return bool(get_settings().tg_bot_token) and owner_id() is not None


def kb(*rows) -> dict:
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows if row]}


def say(chat: int, text: str, markup: dict | None = None) -> dict | None:
    return call("sendMessage", chat_id=chat, text=text, parse_mode="HTML", disable_web_page_preview=True,
                **({"reply_markup": markup} if markup else {}))


def money(v) -> str:
    return f"${Decimal(str(v or 0)):.2f}"


def when(dt: datetime | str | None) -> str:
    if not dt:
        return "—"
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone(timedelta(hours=5))).strftime("%d.%m.%Y %H:%M")  # Dushanbe


def actor(db: Session) -> User | None:
    """The owner's admin account on the site: whose name the bot's actions are logged under."""
    emails = get_settings().admin_email_set
    admins = db.scalars(select(User).where(User.role == "admin").order_by(User.id)).all()
    return next((u for u in admins if u.email.lower() in emails), admins[0] if admins else None)


# ---------------------------------------------------------------- receipts

def _receipt_caption(db: Session, p: Payment) -> str:
    u = db.get(User, p.user_id)
    dup = db.scalar(select(func.count()).select_from(Payment).where(
        Payment.receipt_hash == p.receipt_hash, Payment.id != p.id)) if p.receipt_hash else 0
    bank = p.pay_to or "банк"
    lines = [f"🧾 <b>Чек на проверку</b> · {esc(p.public_id)}",
             f"Сумма: <b>{money(p.amount)}</b>"
             + (f" = <b>{p.amount_tjs:.2f} сомони</b> (курс {p.rate_tjs:.4f})" if p.amount_tjs is not None else ""),
             f"Клиент: <b>{esc(u.username if u else p.user_id)}</b> (ID {p.user_id})",
             f"Куда: {esc(bank)}",
             f"Прислан: {when(p.receipt_at)}"]
    if dup:
        lines.append("⚠️ <b>Такой же чек уже присылали к другому счёту!</b>")
    return "\n".join(lines)


def _receipt_kb(p: Payment) -> dict:
    return kb([(f"✅ Принять {money(p.amount)}", f"ok:{p.public_id}"), ("❌ Отклонить", f"no:{p.public_id}")],
              [("💵 Пришла другая сумма", f"am:{p.public_id}")])


def send_receipt(db: Session, chat: int, p: Payment) -> None:
    from . import uploads
    caption, markup = _receipt_caption(db, p), _receipt_kb(p)
    path = uploads.path_of("receipts", p.receipt) if p.receipt else None
    if path is not None:
        with open(path, "rb") as f:
            if call("sendPhoto", files={"photo": (path.name, f.read(), uploads.media_type(p.receipt))},
                    chat_id=chat, caption=caption, parse_mode="HTML", reply_markup=markup) is not None:
                return
    say(chat, caption + "\n(картинку чека смотрите в админке)", markup)


def receipt_alert(payment_id: int, fallback_text: str) -> None:
    """Called when a client attaches a receipt: a photo with buttons to the owner (or plain text)."""
    if notify_mod.sent_log is not None or not enabled():
        notify_mod.notify(fallback_text)
        return

    def job():
        gen = dbmod.get_db()
        db = next(gen)
        try:
            p = db.get(Payment, payment_id)
            if p is not None and p.status == "review":
                send_receipt(db, owner_id(), p)
        except Exception:
            log.exception("receipt alert failed")
        finally:
            gen.close()
    notify_mod._pool.submit(job)


def _done_caption(msg: dict, line: str) -> None:
    """Replace the buttons under a receipt with the result."""
    chat, mid = msg["chat"]["id"], msg["message_id"]
    text = (msg.get("caption") or msg.get("text") or "") + "\n\n" + line
    if "photo" in msg:
        call("editMessageCaption", chat_id=chat, message_id=mid, caption=text[:1024], parse_mode="HTML")
    else:
        call("editMessageText", chat_id=chat, message_id=mid, text=text[:4096], parse_mode="HTML")


def _payment(db: Session, pid: str) -> Payment | None:
    return db.scalar(select(Payment).where(Payment.public_id == pid))


def approve(db: Session, me: User, p: Payment, amount: Decimal | None) -> str:
    from .payments_service import PaymentError, approve_bank_payment
    audit(db, None, me, "payment_approve", target_user_id=p.user_id, target=p.public_id,
          amount=amount or p.amount, invoice=p.amount, via="telegram")
    try:
        p = approve_bank_payment(db, p.id, me.id, amount, "подтверждено в Telegram")
    except PaymentError as e:
        return f"⚠️ {esc(e)}"
    u = db.get(User, p.user_id)
    return f"✅ <b>Принято.</b> Зачислено {money(p.credited)} · баланс клиента {money(u.balance if u else 0)}"


def reject(db: Session, me: User, p: Payment, reason: str) -> str:
    from .payments_service import PaymentError, reject_bank_payment
    audit(db, None, me, "payment_reject", target_user_id=p.user_id, target=p.public_id, amount=p.amount,
          reason=reason, via="telegram")
    try:
        reject_bank_payment(db, p.id, me.id, reason)
    except PaymentError as e:
        return f"⚠️ {esc(e)}"
    return f"❌ <b>Отклонено.</b> Причина для клиента: {esc(reason)}"


def checks(db: Session, chat: int) -> None:
    rows = db.scalars(select(Payment).where(Payment.status == "review").order_by(Payment.receipt_at, Payment.id)
                      .limit(10)).all()
    if not rows:
        say(chat, "✅ Чеков на проверке нет.", MENU)
        return
    total = db.scalar(select(func.count()).select_from(Payment).where(Payment.status == "review"))
    say(chat, f"На проверке: <b>{total}</b>" + (" (показаны первые 10)" if total > 10 else ""), MENU)
    for p in rows:
        send_receipt(db, chat, p)


# ---------------------------------------------------------------- analytics

def stats_text(db: Session, days: int | None) -> str:
    from .routers.admin import stats
    from .supplier import SupplierError, get_supplier
    s = stats(days=days, db=db)
    title = {1: "за 24 часа", 7: "за 7 дней", 30: "за 30 дней"}.get(days, "за всё время")
    lines = [f"📊 <b>Аналитика {title}</b>", "",
             f"Заказов выполнено: <b>{s['completed_orders']}</b>",
             f"Выручка: <b>{money(s['revenue'])}</b>",
             f"Себестоимость: {money(s['cost'])}",
             f"Прибыль: <b>{money(s['profit'])}</b>",
             f"Пополнений: {s['topups_count']} на {money(s['topups_total'])}",
             f"Новых клиентов: {s['new_users']}"]
    if s["by_type"]:
        lines += ["", "<b>По видам товаров</b>"]
        for t in sorted(s["by_type"], key=lambda x: -Decimal(x["revenue"])):
            lines.append(f"• {esc(TYPES.get(t['type'], t['type']))}: {t['orders']} шт · {money(t['revenue'])}"
                         f" · прибыль {money(t['profit'])}")
    lines += ["", "<b>Сейчас</b>",
              f"Деньги клиентов на балансах: {money(s['customer_balances'])}"]
    if get_settings().supplier_api_key:
        try:
            lines.append(f"Баланс у поставщика: {money(get_supplier().balance().get('balance'))}")
        except (SupplierError, ArithmeticError, ValueError, TypeError):
            lines.append("Баланс у поставщика: не удалось узнать")
    lines += [f"Чеков на проверке: {s['payments_review']}",
              f"Заказов в работе: {s['orders_processing']} (на проверке: {s['orders_need_review']})",
              f"Открытых обращений: {s['tickets_open']}",
              f"Переводов без счёта: {s['unmatched_transfers']}"]
    return "\n".join(lines)


def stats_kb(days: int | None) -> dict:
    opts = [("24 часа", 1), ("7 дней", 7), ("30 дней", 30), ("Всё время", 0)]
    return kb([(("• " if (days or 0) == d else "") + t, f"st:{d}") for t, d in opts])


# ---------------------------------------------------------------- clients

def users_text(db: Session, q: str | None) -> tuple[str, dict | None]:
    from .routers.admin import users
    r = users(page=1, limit=8, q=q, status=None, sort="new", db=db)
    if not r["items"]:
        return (f"Никого не нашёл по «{esc(q)}». Напишите почту, логин или ID." if q else "Клиентов пока нет."), None
    if q:
        head = f"🔎 Найдено: <b>{r['total']}</b>" + (" (первые 8)" if r["total"] > 8 else "")
    else:
        day = datetime.now(timezone.utc) - timedelta(days=1)
        new = db.scalar(select(func.count()).select_from(User).where(User.created_at >= day))
        head = (f"👥 Клиентов: <b>{r['total']}</b> · новых за сутки: {new}\n"
                "Последние зарегистрированные ниже. Чтобы найти клиента — просто напишите его почту, логин или ID.")
    rows = [[(("🚫 " if u["is_blocked"] else "") + f"{u['username']} · {money(u['balance'])}", f"u:{u['id']}")]
            for u in r["items"]]
    return head, {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]}


def user_card(db: Session, uid: int) -> tuple[str, dict]:
    from .routers.admin import user_detail
    u = user_detail(user_id=uid, db=db)
    st = u["stats"]
    role = {"admin": "администратор", "operator": "оператор"}.get(u["role"], "клиент")
    lines = [f"👤 <b>{esc(u['username'])}</b> · ID {u['id']} · {role}",
             f"Почта: {esc(u['email'])}",
             f"Баланс: <b>{money(u['balance'])}</b>",
             f"Потратил: {money(st['spent'])} · прибыль с него {money(st['profit'])}",
             f"Заказов: {st['orders']} · пополнений: {st['topups_count']} на {money(st['topups_total'])}",
             f"Регистрация: {when(u['created_at'])}",
             f"Последний вход: {when(u['last_login']['at']) if u['last_login'] else '—'}",
             "Статус: " + ("🚫 <b>заблокирован</b>" if u["is_blocked"] else "активен")]
    rows = [[("➕ Начислить", f"uc:{uid}"), ("➖ Списать", f"ud:{uid}")],
            [("📦 Заказы", f"uo:{uid}"), ("💳 Операции", f"ul:{uid}")]]
    if u["role"] != "admin":
        rows.append([("✅ Разблокировать", f"ub:{uid}:0")] if u["is_blocked"] else [("🚫 Заблокировать", f"ub:{uid}:1")])
    return "\n".join(lines), kb(*rows)


def user_orders(db: Session, uid: int) -> str:
    from .routers.admin import user_detail
    u = user_detail(user_id=uid, db=db)
    if not u["orders"]:
        return f"У {esc(u['username'])} заказов нет."
    lines = [f"📦 <b>Последние заказы {esc(u['username'])}</b>"]
    for o in u["orders"]:
        lines.append(f"• {esc(o['id'])} · {money(o['price'])} · {STATUS.get(o['status'], esc(o['status']))}"
                     f"{' · тест' if o['is_test'] else ''}\n  {esc(o['title'][:80])} · {when(o['created_at'])}")
    return "\n".join(lines)


def user_ledger(db: Session, uid: int) -> str:
    from .routers.admin import user_detail
    u = user_detail(user_id=uid, db=db)
    if not u["ledger"]:
        return f"У {esc(u['username'])} операций по балансу нет."
    why = {"topup": "пополнение", "order": "покупка", "refund": "возврат", "admin": "вручную"}
    lines = [f"💳 <b>Операции {esc(u['username'])}</b>"]
    for e in u["ledger"]:
        sign = "+" if e["kind"] == "credit" else "−"
        lines.append(f"• {sign}{money(e['amount'])} · {why.get(e['reason'], esc(e['reason']))}"
                     f"{' · ' + esc(e['note'][:60]) if e['note'] else ''} · {when(e['created_at'])}")
    return "\n".join(lines)


def adjust(db: Session, me: User, uid: int, amount: Decimal, note: str) -> str:
    from .orders_service import admin_adjust_balance
    if db.get(User, uid) is None:
        return "Клиент не найден."
    audit(db, None, me, "balance_credit" if amount > 0 else "balance_debit", target_user_id=uid,
          amount=amount, note=note, via="telegram")
    try:
        e = admin_adjust_balance(db, uid, amount, f"{note} ({me.username}, Telegram)")
    except InsufficientFunds:
        db.rollback()
        return "⚠️ На балансе меньше, чем вы списываете. Ничего не изменено."
    act = "Начислено" if amount > 0 else "Списано"
    return f"✅ {act} {money(abs(amount))}. Новый баланс: <b>{money(e.balance_after)}</b>"


def set_blocked(db: Session, me: User, uid: int, blocked: bool) -> str:
    u = db.get(User, uid)
    if u is None:
        return "Клиент не найден."
    if u.role == "admin" or u.id == me.id:
        return "Администратора нельзя заблокировать."
    u.is_blocked = blocked
    if blocked:
        u.session_version = (u.session_version or 0) + 1  # logged out everywhere right now
    audit(db, None, me, "user_block" if blocked else "user_unblock", target_user_id=u.id, via="telegram")
    db.commit()
    return f"🚫 {esc(u.username)} заблокирован и вышел со всех устройств." if blocked else f"✅ {esc(u.username)} разблокирован."


# ---------------------------------------------------------------- find by number

PAY_ST = {"pending": "ждём перевод", "review": "чек на проверке", "completed": "зачислено", "rejected": "отклонено",
          "expired": "время вышло"}
TK_ST = {"open": "ждёт ответа", "answered": "отвечено", "closed": "закрыто"}
METHODS = {"bank": "банковский перевод", "trc20": "USDT TRC20", "bybit_uid": "Bybit UID"}


def _by_number(db: Session, model, q: str):
    """Exactly this number first; for an old long number, also one typed only in part."""
    rows = db.scalars(select(model).where(same_number(model.public_id, q)).limit(5)).all()
    s = squash(q)
    if not rows and len(s) >= 6:
        col = func.upper(func.replace(model.public_id, "-", ""))
        rows = db.scalars(select(model).where(col.like(f"%{s}%")).order_by(model.id.desc()).limit(5)).all()
    return rows


def _client_btn(db: Session, uid: int) -> tuple[str, str]:
    u = db.get(User, uid)
    return (f"👤 {u.username if u else uid}", f"u:{uid}")


def order_text(db: Session, o: Order) -> tuple[str, dict]:
    lines = [f"📦 <b>Заказ {esc(o.public_id)}</b>" + (" · тестовый" if o.is_test else ""),
             f"Товар: {esc(o.title[:200])}",
             f"Статус: <b>{STATUS.get(o.status, esc(o.status))}</b>" + (" · ⚠️ нужна проверка" if o.needs_review else ""),
             f"Цена: {money(o.price)} · себестоимость {money(o.cost)} · прибыль {money(o.price - o.cost)}",
             f"Создан: {when(o.created_at)}"]
    if o.supplier_order_id:
        lines.append(f"Номер у поставщика: <code>{esc(o.supplier_order_id)}</code>")
    if o.error:
        lines.append(f"Ошибка: {esc(str(o.error)[:300])}")
    return "\n".join(lines), kb([_client_btn(db, o.user_id)])


def payment_text(db: Session, p: Payment) -> tuple[str, dict]:
    lines = [f"💰 <b>Пополнение {esc(p.public_id)}</b>",
             f"Способ: {esc(METHODS.get(p.method, p.method))}",
             f"Сумма: {money(p.amount)}" + (f" · зачислено {money(p.credited)}" if p.credited is not None else ""),
             f"Статус: <b>{PAY_ST.get(p.status, esc(p.status))}</b>",
             f"Создано: {when(p.created_at)}"]
    if p.review_note:
        lines.append(f"Причина отказа: {esc(p.review_note)}")
    if p.tx_id:
        lines.append(f"Транзакция: <code>{esc(p.tx_id)}</code>")
    return "\n".join(lines), kb([_client_btn(db, p.user_id)])


def ticket_text(db: Session, t: Ticket) -> tuple[str, dict]:
    msgs = db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == t.id)
                      .order_by(TicketMessage.id.desc()).limit(3)).all()
    lines = [f"🆘 <b>Обращение {esc(t.public_id)}</b>", f"Тема: {esc(t.topic)}",
             f"Статус: <b>{TK_ST.get(t.status, esc(t.status))}</b>", f"Создано: {when(t.created_at)}"]
    if t.order_ref:
        lines.append(f"По номеру: {esc(t.order_ref)}")
    for m in reversed(msgs):
        lines.append(f"\n<b>{'Поддержка' if m.author == 'support' else 'Клиент'}</b> · {when(m.created_at)}\n{esc(m.body[:400])}")
    lines.append("\nОтветить — в админке → Поддержка.")
    return "\n".join(lines), kb([_client_btn(db, t.user_id)])


def find_number(db: Session, chat: int, q: str) -> bool:
    """The owner typed one of our numbers (D-01 / P-01 / S-01, also old GM-/PAY-). False if there is no such."""
    kind = kind_of(q)
    if kind is None:
        return False
    model, show = {"order": (Order, order_text), "topup": (Payment, payment_text), "ticket": (Ticket, ticket_text)}[kind]
    rows = _by_number(db, model, q)
    if not rows:
        from .routers.admin import users
        if users(page=1, limit=1, q=q, status=None, sort="new", db=db)["items"]:
            return False  # it is a login like «d1»: the client search answers
        say(chat, f"Номер {esc(q)} не найден. Проверьте букву и цифры (например D-01, P-01, S-01).")
    for r in rows[:5]:
        if kind == "topup" and r.status == "review":
            send_receipt(db, chat, r)  # with Approve / Reject buttons
        else:
            t, m = show(db, r)
            say(chat, t, m)
    return True


# ---------------------------------------------------------------- dispatcher

AMOUNT_RE = re.compile(r"^\s*(\d{1,7}(?:[.,]\d{1,4})?)\s*\$?\s*(.*)$", re.S)


def _amount(s: str) -> tuple[Decimal | None, str]:
    m = AMOUNT_RE.match(s or "")
    if not m:
        return None, ""
    try:
        v = Decimal(m.group(1).replace(",", "."))
    except InvalidOperation:
        return None, ""
    return (v if v > 0 else None), m.group(2).strip()


def handle(db: Session, upd: dict) -> None:
    """One update from Telegram. Only the owner, only in a private chat."""
    owner = owner_id()
    cq, msg = upd.get("callback_query"), upd.get("message")
    frm = (cq or msg or {}).get("from") or {}
    chat = ((cq or {}).get("message") or msg or {}).get("chat") or {}
    if owner is None:
        # not set up yet: tell the person their ID so it can be written to TG_ADMIN_CHAT_ID
        if msg and chat.get("type") == "private" and frm.get("id"):
            say(chat["id"], f"Ваш Telegram ID: <code>{int(frm['id'])}</code>\n"
                            "Впишите его на сервере в /etc/shop/shop.env → TG_ADMIN_CHAT_ID и перезапустите сайт.")
        return
    if frm.get("id") != owner or chat.get("type") != "private":
        if cq:
            call("answerCallbackQuery", callback_query_id=cq["id"])
        return  # not the owner: no answer at all
    me = actor(db)
    if me is None:
        say(owner, "Сначала зарегистрируйтесь на сайте с почтой из ADMIN_EMAILS — от этого аккаунта бот будет действовать.")
        return
    if cq:
        _on_button(db, me, owner, cq)
    elif msg and isinstance(msg.get("text"), str):
        _on_text(db, me, owner, msg["text"].strip())


def _on_text(db: Session, me: User, chat: int, text: str) -> None:
    if text in ("/start", "/menu", "Меню"):
        STATE.pop(chat, None)
        say(chat, "Привет! Это панель магазина.\n🧾 Чеки — принять или отклонить оплату\n📊 Аналитика — продажи и прибыль\n"
                  "👥 Пользователи — найти клиента, баланс, блокировка\n\nПросто напишите:\n• номер заказа (D-01), пополнения (P-01) или обращения (S-01) — покажу его;\n• почту, логин или ID клиента — найду клиента.",
            MENU)
        return
    if text in ("/cancel", "Отмена", "отмена"):
        STATE.pop(chat, None)
        say(chat, "Отменено.", MENU)
        return
    if text in (B_CHECKS, "/checks"):
        STATE.pop(chat, None)
        return checks(db, chat)
    if text in (B_STATS, "/stats"):
        STATE.pop(chat, None)
        say(chat, stats_text(db, 1), stats_kb(1))
        return
    if text in (B_USERS, "/users"):
        STATE.pop(chat, None)
        t, m = users_text(db, None)
        say(chat, t, m or MENU)
        return
    st = STATE.pop(chat, None)
    if st and st[0] == "reason":
        p = db.get(Payment, st[1])
        if len(text) < 3:
            STATE[chat] = st
            say(chat, "Причина слишком короткая. Напишите подробнее или /cancel.")
            return
        say(chat, reject(db, me, p, text[:200]) if p else "Счёт не найден.", MENU)
        return
    if st and st[0] == "amount":
        p = db.get(Payment, st[1])
        v, _ = _amount(text)
        if v is None or v > 1_000_000:
            STATE[chat] = st
            say(chat, "Напишите сумму числом, например <b>48.50</b>, или /cancel.")
            return
        say(chat, approve(db, me, p, v.quantize(Decimal("0.01"))) if p else "Счёт не найден.", MENU)
        return
    if st and st[0] == "bal":
        v, note = _amount(text)
        if v is None or v > 100_000 or len(note) < 3:
            STATE[chat] = st
            say(chat, "Напишите сумму и комментарий, например: <b>10 бонус за отзыв</b> (или /cancel).")
            return
        say(chat, adjust(db, me, st[1], v.quantize(Decimal("0.0001")) * st[2], note[:200]), MENU)
        t, m = user_card(db, st[1])
        say(chat, t, m)
        return
    # one of our numbers → that order / top-up / ticket; anything else → search a client
    if find_number(db, chat, text[:64]):
        return
    t, m = users_text(db, text[:64])
    say(chat, t, m)


def _on_button(db: Session, me: User, chat: int, cq: dict) -> None:
    data, msg = cq.get("data") or "", cq.get("message") or {}
    call("answerCallbackQuery", callback_query_id=cq["id"])
    act, _, arg = data.partition(":")
    if act in ("ok", "ok2", "no", "nr", "nt", "am", "back"):
        idx = None
        if act == "nr":
            i, _, arg = arg.partition(":")
            idx = int(i) if i.isdigit() and int(i) < len(REASONS) else None
        p = _payment(db, arg)
        if p is None:
            return
        mid = msg.get("message_id")
        if p.status != "review" and p.status not in ("pending", "expired"):
            _done_caption(msg, f"ℹ️ Уже обработан: {esc(p.status)}")
            return
        if act == "ok":
            call("editMessageReplyMarkup", chat_id=chat, message_id=mid, reply_markup=kb(
                [(f"Да, зачислить {money(p.amount)}", f"ok2:{p.public_id}")], [("⬅️ Назад", f"back:{p.public_id}")]))
        elif act == "ok2":
            _done_caption(msg, approve(db, me, p, None))
        elif act == "no":
            call("editMessageReplyMarkup", chat_id=chat, message_id=mid, reply_markup=kb(
                *[[(r, f"nr:{i}:{p.public_id}")] for i, r in enumerate(REASONS)],
                [("✏️ Своя причина", f"nt:{p.public_id}")], [("⬅️ Назад", f"back:{p.public_id}")]))
        elif act == "nr" and idx is not None:
            _done_caption(msg, reject(db, me, p, REASONS[idx]))
        elif act == "nt":
            STATE[chat] = ("reason", p.id)
            say(chat, f"Напишите причину отказа по счёту {esc(p.public_id)} — клиент её увидит. /cancel — отмена.")
        elif act == "am":
            STATE[chat] = ("amount", p.id)
            say(chat, f"Сколько пришло на самом деле по счёту {esc(p.public_id)}? Напишите сумму, например <b>48.50</b>. /cancel — отмена.")
        elif act == "back":
            call("editMessageReplyMarkup", chat_id=chat, message_id=mid, reply_markup=_receipt_kb(p))
        return
    if act == "st":
        days = int(arg) if arg in ("1", "7", "30") else None
        call("editMessageText", chat_id=chat, message_id=msg.get("message_id"), text=stats_text(db, days),
             parse_mode="HTML", reply_markup=stats_kb(days))
        return
    uid_s, _, extra = arg.partition(":")
    if not uid_s.isdigit() or db.get(User, int(uid_s)) is None:
        return
    uid = int(uid_s)
    if act == "u":
        t, m = user_card(db, uid)
        say(chat, t, m)
    elif act in ("uc", "ud"):
        STATE[chat] = ("bal", uid, 1 if act == "uc" else -1)
        u = db.get(User, uid)
        say(chat, f"{'Начислить' if act == 'uc' else 'Списать'} — клиент <b>{esc(u.username)}</b>, баланс {money(u.balance)}.\n"
                  "Напишите сумму и комментарий, например: <b>10 бонус за отзыв</b>\n/cancel — отмена.")
    elif act == "uo":
        say(chat, user_orders(db, uid))
    elif act == "ul":
        say(chat, user_ledger(db, uid))
    elif act == "ub" and extra in ("0", "1"):
        u = db.get(User, uid)
        call("editMessageReplyMarkup", chat_id=chat, message_id=msg.get("message_id"), reply_markup=kb(
            [(("Да, заблокировать " if extra == "1" else "Да, разблокировать ") + u.username, f"uy:{uid}:{extra}")],
            [("⬅️ Назад", f"u:{uid}")]))
    elif act == "uy" and extra in ("0", "1"):
        say(chat, set_blocked(db, me, uid, extra == "1"))
        t, m = user_card(db, uid)
        say(chat, t, m)


# ---------------------------------------------------------------- polling thread

class Poller:
    def __init__(self):
        self.stop = threading.Event()
        self.offset = 0
        self.thread = threading.Thread(target=self.run, name="tgbot", daemon=True)

    def start(self):
        call("deleteWebhook")  # long polling and a webhook can't be used at the same time
        call("setMyCommands", commands=[{"command": "checks", "description": "Чеки на проверке"},
                                        {"command": "stats", "description": "Аналитика"},
                                        {"command": "users", "description": "Пользователи"},
                                        {"command": "cancel", "description": "Отменить ввод"}])
        self.thread.start()
        log.info("telegram bot started")

    def run(self):
        while not self.stop.is_set():
            res = call("getUpdates", offset=self.offset, timeout=20, allowed_updates=["message", "callback_query"])
            if res is None:
                self.stop.wait(5)
                continue
            for upd in res:
                self.offset = max(self.offset, int(upd.get("update_id", 0)) + 1)
                gen = dbmod.get_db()
                db = next(gen)
                try:
                    handle(db, upd)
                except Exception:
                    db.rollback()
                    log.exception("telegram update failed")
                finally:
                    gen.close()


_poller: Poller | None = None


def start() -> None:
    global _poller
    if get_settings().tg_bot_token and _poller is None:
        _poller = Poller()
        _poller.start()


def stop() -> None:
    global _poller
    if _poller is not None:
        _poller.stop.set()
        _poller = None

