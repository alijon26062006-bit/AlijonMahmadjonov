"""Диагностика: почему оплата не засчиталась.

Проверяет по цепочке всё, через что проходит оплата:
магазин → Telegram продавца → сообщения бота банка → разбор → счёт → баланс → вебхук.
В конце — вывод простыми словами.

  * в боте: /doctor (все магазины) или /doctor <id продавца>; кнопка «🩺 Проверка оплат»
    в админ-панели. Там же читаются последние сообщения из чата банка;
  * на сервере: python -m dcpay_server.doctor [id продавца] — база и журнал службы.

Номера карт, телефонов и коды операций показываются только последними цифрами.
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from dcpay import parser
from dcpay.amounts import format_amount
from dcpay.matcher import EARLY_SLACK, LATE_SLACK

from . import billing, db
from .login import mask_phone

OUTCOME = {
    "matched": "✅ засчитано",
    "unmatched": "❓ счёт не найден",
    "manual": "✋ ручная проверка",
    "duplicate": "♻️ повтор, пропущено",
    "ignored": "➖ не зачисление",
    "not_from_bank": "🚫 не от бота банка",
    "error": "💥 ошибка",
}
PAY_STATUS = {"matched": "✅ засчитан", "unmatched": "❓ без счёта", "manual": "✋ ручная проверка"}
INV_STATUS = {"open": "ждёт", "expired": "время вышло", "closed": "время вышло",
              "paid": "оплачен", "cancelled": "отменён"}
BANK_STATUS = {"active": "подключён", "lost": "связь потеряна", "no_chat": "нет чата банка"}
DAYS = 7


def _t(value: str | datetime | None) -> str:
    if not value:
        return "—"
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return dt.astimezone(parser.DUSHANBE_TZ).strftime("%d.%m %H:%M:%S")


def _m(dirams: int | None) -> str:
    return "—" if dirams is None else format_amount(dirams)


def shops_to_check(conn: sqlite3.Connection, now: datetime) -> list[int]:
    """Магазины, где есть что проверять: подключён банк или были счета за неделю."""
    since = db.iso(now - timedelta(days=DAYS))
    rows = conn.execute(
        """SELECT id FROM merchants WHERE id IN (SELECT merchant_id FROM accounts)
             OR id IN (SELECT merchant_id FROM invoices WHERE created_at>=?)
             OR id IN (SELECT merchant_id FROM payments WHERE created_at>=?)
           ORDER BY id""", (since, since)).fetchall()
    return [r[0] for r in rows]


def explain_unmatched(conn: sqlite3.Connection, merchant_id: int, payment: dict) -> str:
    """Почему зачисление не подошло ни к одному счёту."""
    amount = payment.get("amount")
    if amount is None:
        return "в уведомлении нет суммы"
    when = datetime.fromisoformat(payment["happened_at"])
    since = db.iso(when - timedelta(days=2))
    invoices = [dict(r) for r in conn.execute(
        "SELECT * FROM invoices WHERE merchant_id=? AND created_at>=? ORDER BY id DESC",
        (merchant_id, since)).fetchall()]

    same = [i for i in invoices if i["amount"] == amount]
    for inv in same:
        created = datetime.fromisoformat(inv["created_at"])
        expires = datetime.fromisoformat(inv["expires_at"])
        if inv["status"] == "paid" and inv.get("payment_id") != payment["id"]:
            return (f"счёт №{inv['id']} на {_m(amount)} уже был оплачен раньше ({_t(inv['paid_at'])}) — "
                    "второй перевод той же суммы без нового счёта")
        if inv["status"] == "cancelled":
            return f"счёт №{inv['id']} на {_m(amount)} был отменён"
        if when < created - EARLY_SLACK:
            return (f"перевод пришёл ({_t(when)}) раньше, чем создан счёт №{inv['id']} ({_t(created)}) — "
                    "это была другая оплата")
        if when > expires + LATE_SLACK:
            return (f"счёт №{inv['id']} на {_m(amount)} истёк в {_t(expires)}, а перевод пришёл в {_t(when)} — "
                    "слишком поздно (увеличьте время счёта в настройках или через lifetime_minutes)")
    if same:
        return (f"счёт №{same[0]['id']} на эту сумму подходил, но не засчитан "
                f"({INV_STATUS.get(same[0]['status'], same[0]['status'])}) — смотрите журнал службы")
    near = [i for i in invoices if i["amount"] != amount and abs(i["amount"] - amount) <= 100
            and datetime.fromisoformat(i["created_at"]) - EARLY_SLACK <= when]
    if near:
        inv = near[0]
        return (f"перевели {_m(amount)}, а счёт №{inv['id']} был на {_m(inv['amount'])} "
                f"({INV_STATUS.get(inv['status'], inv['status'])}) — покупатель перевёл не ровно ту сумму, "
                "дирамы должны совпадать")
    return f"за двое суток не было счёта на {_m(amount)} или близкую сумму"


def merchant_report(conn: sqlite3.Connection, merchant_id: int, now: datetime,
                    listener: Any = None, bank_bot: str = "dc_next_bot") -> tuple[list[str], list[str]]:
    """Строки отчёта о магазине и список найденных проблем."""
    m = db.get_merchant(conn, merchant_id)
    if m is None:
        return [f"Продавца {merchant_id} нет в базе."], [f"продавца {merchant_id} нет в базе"]
    out: list[str] = []
    bad: list[str] = []
    name = m.get("shop_name") or "без названия"
    out.append(f"🏪 «{name}» · id {merchant_id}")

    # 1. Магазин
    card = (m.get("card_number") or "")[-4:]
    out.append(f"  Карта: {'…' + card if card else 'не указана'}"
               f" · счёт живёт {m['lifetime_min']} мин"
               f" · ровная сумма первой: {'да' if m['allow_round'] else 'нет'}")
    if not db.is_ready(m):
        bad.append(f"«{name}»: магазин не настроен (нет названия или карты) — счета не создаются")
    if m["blocked"]:
        bad.append(f"«{name}»: продавец заблокирован в админ-панели")

    # 2. Telegram продавца и чат банка
    acc = db.get_account(conn, merchant_id)
    if acc is None:
        out.append("  Банк: Telegram с уведомлениями НЕ подключён")
        bad.append(f"«{name}»: не подключён Telegram, куда приходят уведомления @{bank_bot} — "
                   "оплаты не видны. В боте: «⚙️ Настройки» → «🏦 Банк»")
    else:
        on_air = None if listener is None else listener.is_attached(merchant_id)
        air = "" if on_air is None else (" · на связи ✅" if on_air else " · НЕ на связи ❌")
        out.append(f"  Банк: {BANK_STATUS.get(acc['status'], acc['status'])} · телефон {mask_phone(acc['phone'])} · "
                   f"прочитано до сообщения №{acc['last_message_id']}{air}")
        if acc["status"] == "lost":
            bad.append(f"«{name}»: связь с Telegram продавца потеряна (сеанс завершён или сменён пароль) — "
                       "подключить заново: «⚙️ Настройки» → «🏦 Банк»")
        elif acc["status"] == "no_chat":
            bad.append(f"«{name}»: в Telegram продавца нет чата с @{bank_bot} — открыть бота банка, "
                       "нажать Start, потом «🔄 Проверить снова»")
        elif on_air is False:
            bad.append(f"«{name}»: банк подключён, но сервис сейчас не держит связь с аккаунтом — "
                       "«🔄 Переподключить всех» в ⚙️ Сервис, причина — в журнале службы")

    # 3. Сообщения банка: что сервис сделал с каждым
    log_rows = db.recent_bank_log(conn, merchant_id, 10)
    if log_rows:
        out.append("  Последние сообщения банка (что сделал сервис):")
        for r in log_rows:
            money = f" · {_m(r['credited'])} {r['currency'] or ''}" if r["credited"] is not None else ""
            fee = f" · комиссия {_m(r['fee'])}" if r["fee"] else ""
            inv = f" → счёт №{r['invoice_id']}" if r["invoice_id"] else ""
            why = f" · {r['reason']}" if r["reason"] else ""
            out.append(f"    №{r['tg_message_id']} {_t(r['sent_at'])} «{r['title'] or ''}»{money}{fee}"
                       f" — {OUTCOME.get(r['outcome'], r['outcome'])}{inv}{why}")
        outcomes = Counter(r["outcome"] for r in log_rows)
        if any("формат не распознан" in (r["reason"] or "") for r in log_rows):
            bad.append(f"«{name}»: банк прислал сообщение с суммой, которое сервис не понял — "
                       "пришлите разработчику текст такого уведомления (номер карты можно скрыть)")
        if any((r["reason"] or "").startswith("Kod совпал") for r in log_rows):
            bad.append(f"«{name}»: новое зачисление пропущено как повтор, потому что у него тот же Kod, "
                       "что у прошлого — значит Kod не уникален для каждой оплаты, нужно исправить сервис")
        if outcomes["error"]:
            bad.append(f"«{name}»: ошибка при разборе сообщения банка — смотрите журнал службы")
        if outcomes["not_from_bank"]:
            bad.append(f"«{name}»: в чате банка есть сообщения не от бота банка (пересланные или свои) — "
                       "такие сервис не засчитывает")
    elif acc is not None and acc["status"] == "active":
        out.append("  Сообщений от банка с момента обновления не было")

    # 4. Зачисления и почему они не подошли
    payments = db.merchant_payments(conn, merchant_id, 8)
    why_list: list[str] = []     # в итог — только свежие, за двое суток

    def fresh(p: dict) -> bool:
        return p["created_at"] >= db.iso(now - timedelta(days=2))
    if payments:
        out.append("  Зачисления:")
        for p in payments:
            line = (f"    #{p['id']} {_t(p['happened_at'])} · {_m(p['amount'])} {p['currency'] or ''} · "
                    f"{PAY_STATUS.get(p['status'], p['status'])}")
            if p["invoice_id"]:
                line += f" → счёт №{p['invoice_id']}"
            if p["status"] == "manual" and p.get("reason"):
                line += f" · {p['reason']}"
            if p["status"] == "unmatched":
                why = explain_unmatched(conn, merchant_id, p)
                line += f" · {why}"
                if fresh(p) and len(why_list) < 3:
                    why_list.append(f"«{name}»: зачисление {_m(p['amount'])} ({_t(p['happened_at'])}) "
                                    f"не засчитано — {why}")
            if p["status"] == "manual" and fresh(p) and len(why_list) < 3:
                why_list.append(f"«{name}»: зачисление {_m(p['amount'])} ({_t(p['happened_at'])}) сервис "
                                f"сам не засчитывает — {p.get('reason') or 'не перевод ДС→ДС'}; "
                                "подтвердите по чеку или отметьте счёт оплаченным в «📋 Мои счета»")
            out.append(line)
        bad += why_list

    # 5. Счета за неделю
    invoices = db.merchant_invoices_since(conn, merchant_id, now - timedelta(days=DAYS))
    if invoices:
        st = Counter(INV_STATUS.get(i["status"], i["status"]) for i in invoices)
        src = Counter(i.get("source") or "bot" for i in invoices)
        out.append(f"  Счета за {DAYS} дн.: {len(invoices)} — "
                   + ", ".join(f"{k}: {v}" for k, v in st.items())
                   + " · откуда: " + ", ".join(f"{k}: {v}" for k, v in src.items()))
        for i in [i for i in invoices if i["status"] == "open"][:5]:
            out.append(f"    ⏳ №{i['id']} · ждёт РОВНО {_m(i['amount'])} TJS до {_t(i['expires_at'])}"
                       + (f" · заказ {i['order_id']}" if i.get("order_id") else ""))
        since_first = db.iso(datetime.fromisoformat(invoices[-1]["created_at"]))
        credits = conn.execute("SELECT COUNT(*) FROM payments WHERE merchant_id=? AND created_at>=?",
                               (merchant_id, since_first)).fetchone()[0]
        paid_manually = sum(1 for i in invoices if i["status"] == "paid" and i["paid_by"] != "auto")
        if acc is not None and acc["status"] == "active" and credits == 0 and not log_rows:
            bad.append(f"«{name}»: счета есть, а ни одного уведомления о зачислении сервис не получил — "
                       "проверьте, что деньги переводят именно на карту …"
                       f"{card or '????'} и что уведомления приходят в ЭТОТ Telegram (@{bank_bot})")
        if paid_manually and credits == 0:
            out.append(f"  Оплачено вручную/по чеку: {paid_manually}")
    else:
        out.append(f"  Счетов за {DAYS} дн. не было")

    # 6. Баланс сервиса
    bs = billing.state(conn, merchant_id, now)
    if bs.exempt:
        out.append("  Баланс сервиса: не нужен (магазин владельца или оплата сервиса выключена)")
    else:
        trial = f" · бесплатно до {_t(bs.trial_until)}" if bs.in_trial else ""
        out.append(f"  Баланс сервиса: {billing.money(bs.balance)} TJS · комиссия {format_amount(bs.fee)}{trial}")
        if bs.blocked:
            bad.append(f"«{name}»: на балансе сервиса меньше комиссии — новые счета через API не создаются "
                       "(ошибка 402 balance_low). «💰 Баланс» → пополнить")

    # 7. API и вебхук
    key = db.active_api_key(conn, merchant_id)
    out.append(f"  API-ключ: {key['hint'] if key else 'нет'}"
               + (f" · последний запрос {_t(key['last_used_at'])}" if key and key.get("last_used_at") else ""))
    hook = m.get("webhook_url")
    if hook:
        h = db.webhook_health(conn, merchant_id)
        out.append(f"  Вебхук: {hook} · дошло {h['ok']}, ждут {h['waiting']}, не дошло {h['failed']}")
        if h["failed"] or h["waiting"]:
            bad.append(f"«{name}»: сайт не принимает уведомления об оплате ({h['last_error'] or 'нет ответа'}) — "
                       "счёт оплачен у нас, но сайт об этом не знает")
    elif key:
        out.append("  Вебхук: не задан — сайт узнаёт об оплате, только если сам спрашивает статус")
        if any(i.get("source") == "api" for i in invoices):
            bad.append(f"«{name}»: счета идут через API, но вебхук не задан — если сайт не опрашивает "
                       "GET /api/v1/invoices/{id}, он не узнает об оплате")
    return out, bad


def describe_message(msg: Any, acc: dict | None) -> str:
    """Одна строка о сообщении из чата банка: как его поймёт сервис."""
    text = getattr(msg, "message", None) or ""
    first = (text.strip().splitlines() or ["(без текста)"])[0][:40]
    ev = parser.parse(text)
    sender_ok = acc is not None and getattr(msg, "sender_id", None) == acc["bank_chat_id"]
    flags = []
    if getattr(msg, "out", False):
        flags.append("своё")
    if getattr(msg, "fwd_from", None) is not None:
        flags.append("пересланное")
    if not sender_ok and not flags:
        flags.append(f"отправитель {getattr(msg, 'sender_id', None)}")
    if ev.is_credit:
        reason = parser.auto_accept_check(ev)
        what = f"зачисление {_m(ev.credited)} {ev.currency or ''}" + (f" — сам не засчитает: {reason}" if reason
                                                                       else " — можно засчитать")
    else:
        from .service import ignored_reason
        what = ignored_reason(ev, text)
    done = acc is not None and msg.id <= acc["last_message_id"]
    return (f"    №{msg.id} {_t(getattr(msg, 'date', None))} «{db.mask_digits(first)}» — {what}"
            + (f" [{', '.join(flags)}]" if flags else "")
            + (" · обработано" if done else " · ещё НЕ обработано"))


async def live_check(listener: Any, conn: sqlite3.Connection, merchant_id: int,
                     bank_bot: str, limit: int = 5) -> list[str]:
    """Прочитать последние сообщения чата банка прямо сейчас."""
    try:
        msgs = await asyncio.wait_for(listener.recent_messages(merchant_id, limit), 20)
    except Exception as exc:
        return [f"  Чат @{bank_bot} прочитать не удалось: {type(exc).__name__}: {db.mask_digits(str(exc))}"]
    if msgs is None:
        return [f"  Чат @{bank_bot} сейчас не прочитать: аккаунт не на связи"]
    if not msgs:
        return [f"  В чате @{bank_bot} нет сообщений"]
    acc = db.get_account(conn, merchant_id)
    return [f"  Сейчас в чате @{bank_bot} (последние {len(msgs)}):"] + [describe_message(x, acc) for x in msgs]


def header(conn: sqlite3.Connection, now: datetime, listener: Any = None,
           bank_bot: str = "dc_next_bot") -> list[str]:
    active = len(db.active_accounts(conn))
    on_air = "" if listener is None else f" · на связи {listener.connected}"
    fee = db.fee(conn)
    return [
        "🩺 Проверка приёма оплат",
        f"Время сервера: {_t(now)} (Душанбе) · бот банка @{bank_bot}",
        f"Аккаунтов с банком: {active}{on_air}",
        f"Оплата сервиса: {'вкл., ' + format_amount(fee) + ' TJS за оплату' if db.billing_on(conn) else 'выкл.'}",
    ]


def summary(problems: list[str]) -> list[str]:
    if not problems:
        return ["", "🔎 Итог: явных проблем не нашёл.",
                "Если оплата всё равно не прошла — пришлите время перевода, сумму до дирама и номер счёта."]
    return ["", "🔎 Итог — что мешает:"] + [f"• {p}" for p in problems]


def full_report(conn: sqlite3.Connection, now: datetime, merchant_ids: list[int],
                listener: Any = None, bank_bot: str = "dc_next_bot",
                live: dict[int, list[str]] | None = None) -> str:
    lines = header(conn, now, listener, bank_bot)
    problems: list[str] = []
    if listener is not None and listener.connected < len(db.active_accounts(conn)):
        problems.append("часть аккаунтов с подключённым банком сейчас не на связи")
    if not merchant_ids:
        lines += ["", "Нет ни одного магазина с подключённым банком или счетами за неделю."]
        problems.append("нет магазинов с подключённым банком — некому принимать оплату")
    for mid in merchant_ids:
        out, bad = merchant_report(conn, mid, now, listener, bank_bot)
        lines += [""] + out + (live or {}).get(mid, [])
        problems += bad
    return "\n".join(lines + summary(problems))


def chunks(text: str, size: int = 3900) -> list[str]:
    """Разрезать по строкам для Telegram (лимит 4096 символов)."""
    parts: list[str] = []
    cur = ""
    for line in text.split("\n"):
        pieces = [line[i:i + size] for i in range(0, len(line), size)] or [""]
        for piece in pieces:
            if cur and len(cur) + len(piece) + 1 > size:
                parts.append(cur)
                cur = piece
            else:
                cur = f"{cur}\n{piece}" if cur else piece
    if cur:
        parts.append(cur)
    return parts


# ── запуск на сервере ───────────────────────────────────────────────────────

def journal(lines: int = 40) -> list[str]:
    """Важные строки из журнала службы dcpay за последние сутки."""
    try:
        res = subprocess.run(["journalctl", "-u", "dcpay", "--since", "-24h", "--no-pager", "-o", "cat"],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ["  journalctl недоступен"]
    keys = ("Продавец", "ERROR", "Error", "Traceback", "WARNING", "не подключ", "потеряна", "Подключаю")
    keep = [db.mask_digits(x) for x in res.stdout.splitlines() if any(k in x for k in keys)]
    if not keep:
        return ["  (в журнале за сутки нет строк про продавцов и ошибки"
                + (": " + res.stderr.strip()[:200] if res.stderr.strip() else "") + ")"]
    return ["  " + x[:300] for x in keep[-lines:]]


def service_state() -> str:
    try:
        res = subprocess.run(["systemctl", "is-active", "dcpay"], capture_output=True, text=True, timeout=10)
        return res.stdout.strip() or res.stderr.strip()
    except (OSError, subprocess.SubprocessError):
        return "неизвестно"


def main(argv: list[str]) -> int:
    from dotenv import load_dotenv

    from .config import ENV_FILE, ROOT

    load_dotenv(ENV_FILE)
    path = os.path.join(os.getenv("DCPAY_DATA_DIR", str(ROOT / "data")), "dcpay.db")
    if not os.path.exists(path):
        print(f"Базы нет: {path}. Сервис установлен в эту папку?")
        return 1
    bank_bot = os.getenv("DCPAY_BANK_BOT", "dc_next_bot").lstrip("@").strip()
    conn = db.connect(path)
    now = db.utcnow()
    ids = [int(a) for a in argv if a.isdigit()] or shops_to_check(conn, now)
    state = service_state()
    print(f"Служба dcpay: {state}")
    text = full_report(conn, now, ids, None, bank_bot)
    if state != "active":
        text += "\n• служба dcpay не работает — sudo systemctl restart dcpay, потом journalctl -u dcpay -n 50"
    print(text)
    print("\n📜 Журнал службы (сутки, только важное):")
    print("\n".join(journal()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
