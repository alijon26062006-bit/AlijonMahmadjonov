"""Админ-панель: статистика, продавцы, рассылка, сообщения, счета, платежи,
админы, настройки сервиса, копия базы.

Открывается командой /admin или кнопкой «🛠 Админ-панель» в меню.
Работает только для админов: для остальных этих команд и кнопок нет —
сообщения уходят дальше, в обычного бота.
"""

from __future__ import annotations

import contextlib
import sqlite3
from datetime import timedelta
from typing import Any

from aiogram import Bot, F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart, Filter, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from dcpay.amounts import format_amount, parse_price

from . import billing, db, doctor, roles
from .broadcast import Broadcaster, ButtonsError, parse_buttons
from .keyboards import ADMIN_BUTTON
from .login import mask_phone
from .texts import both, esc

PAGE = 8

AUDIENCE_NAMES = {
    "all": "👥 Все пользователи",
    "merchants": "🏪 Продавцы",
    "connected": "🏦 Продавцы с подключённым банком",
    "buyers": "🛍 Покупатели (не продавцы)",
}
STATUS_ICON = {"open": "⏳", "expired": "⌛", "closed": "⌛", "paid": "✅", "cancelled": "❌"}
BANK_ICON = {"active": "🟢", "no_chat": "🟡", "lost": "🔴", None: "⚪"}
PAY_ICON = {"matched": "✅", "unmatched": "❓", "manual": "✋"}


class Adm(StatesGroup):
    bc_content = State()
    bc_buttons = State()
    dm_target = State()
    dm_content = State()
    add_admin = State()
    support = State()
    search = State()
    gift = State()
    fee = State()
    days = State()


class AdminOnly(Filter):
    async def __call__(self, event: Any, conn: sqlite3.Connection, config: Any) -> bool:
        user = getattr(event, "from_user", None)
        return user is not None and roles.is_admin(conn, config, user.id)


# ── кнопки ──────────────────────────────────────────────────────────────────

def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[r for r in rows if r])


BACK = _b("◀️ В панель", "adm:home")
CANCEL_INLINE = _b("❌ Отмена", "adm:x")


def home_markup() -> InlineKeyboardMarkup:
    return _kb(
        [_b("📊 Статистика", "adm:st"), _b("👥 Продавцы", "adm:ml:0")],
        [_b("📣 Рассылка", "adm:bc"), _b("✉️ Написать", "adm:dm")],
        [_b("🧾 Счета", "adm:inv"), _b("💵 Платежи", "adm:pay")],
        [_b("👮 Админы", "adm:ad"), _b("⚙️ Сервис", "adm:sv")],
        [_b("💾 Копия базы", "adm:bk"), _b("🏪 Мой магазин", "adm:shop")],
        [_b("🩺 Проверка оплат", "adm:dx")],
    )


# ── тексты экранов ──────────────────────────────────────────────────────────

def home_text(conn: sqlite3.Connection, listener: Any) -> str:
    users = db.count_users(conn)
    day = db.stats(conn, db.utcnow() - timedelta(days=1))
    reg = "открыта" if db.registration_open(conn) else "⛔ закрыта"
    return (
        "<b>🛠 Админ-панель</b>\n\n"
        f"👥 Пользователей: {users['users']} (остановили бота: {users['blocked_bot']})\n"
        f"🏪 Продавцов: {day['merchants']} · 🏦 банк подключён: {day['connected']}"
        f" (на связи: {getattr(listener, 'connected', 0)})\n"
        f"💰 За сутки оплачено: {day['paid']} на {format_amount(day['paid_sum'])} TJS\n"
        f"📝 Регистрация продавцов: {reg}"
    )


def stats_text(conn: sqlite3.Connection, listener: Any) -> str:
    now = db.utcnow()
    users = db.count_users(conn)
    lines = ["<b>📊 Статистика</b>", ""]
    for title, days in (("Сутки", 1), ("7 дней", 7), ("30 дней", 30)):
        s = db.stats(conn, now - timedelta(days=days))
        auto = f"{round(100 * s['auto'] / s['paid'])}%" if s["paid"] else "—"
        lines.append(f"{title}: счетов {s['invoices']}, оплачено {s['paid']} "
                     f"на {format_amount(s['paid_sum'])} TJS, сами нашли {auto}")
    s = db.stats(conn, now - timedelta(days=1))
    lines += [
        "",
        f"🏪 Продавцов: {s['merchants']}",
        f"🟢 Банк подключён: {s['connected']} (на связи сейчас: {getattr(listener, 'connected', 0)})",
        f"🔴 Связь потеряна: {s['lost']}",
        "",
        f"👥 Всех пользователей: {users['users']}",
        f"🛍 Покупателей: {users['buyers']}",
        f"🚫 Остановили бота: {users['blocked_bot']}",
    ]
    if db.billing_on(conn):
        b = db.billing_stats(conn, now - timedelta(days=30))
        lines += ["", f"💰 Оплата сервиса за 30 дней: комиссий {b['fee_count']} на "
                      f"{format_amount(b['fees'])} TJS · пополнений на {format_amount(b['topups'])} TJS"]
    return "\n".join(lines)


def who(row: dict) -> str:
    name = row.get("first_name") or "без имени"
    nick = f" (@{row['username']})" if row.get("username") else ""
    return f"{name}{nick}"


def api_line(conn: sqlite3.Connection, merchant_id: int) -> str:
    key = db.active_api_key(conn, merchant_id)
    if key is None:
        return "нет ключа"
    m = db.get_merchant(conn, merchant_id)
    used = f", последний запрос {key['last_used_at'][:16].replace('T', ' ')}" if key["last_used_at"] else ""
    hook = ""
    if m.get("webhook_url"):
        h = db.webhook_health(conn, merchant_id)
        hook = f"\n   🔔 {esc(m['webhook_url'])} (дошло {h['ok']}, не дошло {h['failed']})"
    return f"ключ <code>{esc(key['hint'])}</code>{used}{hook}"


def billing_line(conn: sqlite3.Connection, merchant_id: int) -> str:
    st = billing.state(conn, merchant_id)
    head = f"Баланс: <b>{billing.money(st.balance)} TJS</b>"
    if st.exempt:
        return head + " · без комиссии"
    if st.in_trial:
        return head + f" · бесплатно до {st.trial_until[:16].replace('T', ' ')} UTC"
    if st.blocked:
        return head + " · ⛔ не хватает на комиссию — счета не создаются"
    return head + f" · осталось оплат: {st.payments_left}"


def merchant_text(conn: sqlite3.Connection, merchant_id: int) -> str | None:
    rows, _ = db.list_merchants(conn, query=str(merchant_id), limit=1)
    if not rows:
        return None
    m = rows[0]
    s = db.merchant_summary(conn, merchant_id)
    card = m.get("card_number") or ""
    bank = {
        "active": f"✅ подключён ({mask_phone(m.get('bank_phone') or '')})",
        "no_chat": "🟡 вошёл, но нет чата с ботом банка",
        "lost": "🔴 связь потеряна",
    }.get(m.get("bank_status"), "⚪ не подключён")
    return (
        f"<b>🏪 {esc(m['shop_name'])}</b>" + (" — ⛔ <b>ЗАБЛОКИРОВАН</b>" if m["blocked"] else "") + "\n\n"
        f"👤 {esc(who(m))}\n"
        f"🆔 <code>{m['id']}</code>\n"
        f"💳 <code>{card[:4]} •••• •••• {card[-4:]}</code>\n"
        f"🏦 Банк: {bank}\n"
        f"⏱ Ждёт оплату: {m['lifetime_min']} мин · ровная сумма: {'да' if m['allow_round'] else 'нет'}\n"
        f"🧾 Счетов: {s['invoices']} · оплачено: {s['paid']} на {format_amount(s['paid_sum'])} TJS\n"
        f"🔑 API: {api_line(conn, merchant_id)}\n"
        f"💰 {billing_line(conn, merchant_id)}\n"
        f"📅 С нами с {m['created_at'][:10]}"
        + ("\n🚫 Остановил бота" if m.get("blocked_bot") else "")
    )


def merchant_markup(conn: sqlite3.Connection, merchant_id: int) -> InlineKeyboardMarkup:
    m = db.get_merchant(conn, merchant_id)
    acc = db.get_account(conn, merchant_id)
    block = (_b("✅ Разблокировать", f"adm:mb:{merchant_id}") if m["blocked"]
             else _b("⛔ Заблокировать", f"adm:mb:{merchant_id}"))
    return _kb(
        [_b("✉️ Написать", f"adm:dm:{merchant_id}"), _b("🧾 Его счета", f"adm:mi:{merchant_id}")],
        [_b("💰 Начислить", f"adm:mg:{merchant_id}"), _b("🎁 +3 дня бесплатно", f"adm:mt:{merchant_id}")],
        [block, _b("🩺 Проверить оплаты", f"adm:dx:{merchant_id}")],
        [_b("🔌 Отключить банк", f"adm:md:{merchant_id}")] if acc else [],
        [_b("◀️ К списку", "adm:ml:0"), BACK],
    )


def invoices_text(rows: list[dict], title: str) -> str:
    if not rows:
        return f"<b>{title}</b>\n\nПока пусто."
    lines = [f"<b>{title}</b>", ""]
    for r in rows:
        when = r["created_at"][5:16].replace("T", " ")
        lines.append(f"{STATUS_ICON.get(r['status'], '•')} №{r['id']} · {format_amount(r['amount'])} TJS"
                     f" · {esc(r.get('shop_name') or '—')} · {when}")
    lines += ["", "<i>⏳ ждёт · ✅ оплачен · ⌛ время вышло · ❌ отменён</i>"]
    return "\n".join(lines)


def payments_text(rows: list[dict]) -> str:
    if not rows:
        return "<b>💵 Последние зачисления</b>\n\nПока пусто."
    lines = ["<b>💵 Последние зачисления</b>", ""]
    for r in rows:
        when = r["happened_at"][5:16].replace("T", " ")
        amount = format_amount(r["amount"]) if r["amount"] is not None else "?"
        tail = f" → счёт №{r['invoice_id']}" if r.get("invoice_id") else (
            f" ({esc(r['reason'])})" if r.get("reason") else "")
        lines.append(f"{PAY_ICON.get(r['status'], '•')} {amount} {esc(r.get('currency') or '')}"
                     f" · {esc(r.get('shop_name') or '—')} · {when}{tail}")
    lines += ["", "<i>✅ засчитан сам · ❓ счёта не было · ✋ вручную (комиссия/валюта)</i>"]
    return "\n".join(lines)


def service_text(conn: sqlite3.Connection, listener: Any, config: Any = None) -> str:
    support = esc(db.get_setting(conn, "support") or "не указан")
    public = esc(getattr(config, "public_url", "") if config else "")
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    keys = one("SELECT COUNT(DISTINCT merchant_id) FROM api_keys WHERE revoked_at IS NULL")
    hooks = one("SELECT COUNT(*) FROM merchants WHERE COALESCE(webhook_url,'')<>''")
    stuck = one("SELECT COUNT(*) FROM events WHERE delivery='failed' AND type<>'ping'")
    reg = "✅ открыта" if db.registration_open(conn) else "⛔ закрыта"
    return (
        "<b>⚙️ Сервис</b>\n\n"
        f"📝 Регистрация новых продавцов: {reg}\n"
        "   <i>(покупатели платят всегда, даже когда закрыта)</i>\n\n"
        f"💬 Контакт поддержки: {support}\n"
        "   <i>(виден в «Помощи» и при закрытой регистрации)</i>\n\n"
        f"🔌 Аккаунтов на связи: {getattr(listener, 'connected', 0)}\n\n"
        f"🔑 API: {public + '/api/v1' if public else '⚠️ адрес не задан (DCPAY_PUBLIC_URL)'}\n"
        f"   документация: {public + '/docs' if public else '—'}\n"
        f"   магазинов с ключом: {keys} · с вебхуком: {hooks} · не дошло уведомлений: {stuck}"
    )


def service_markup(conn: sqlite3.Connection) -> InlineKeyboardMarkup:
    reg = "⛔ Закрыть регистрацию" if db.registration_open(conn) else "✅ Открыть регистрацию"
    return _kb(
        [_b(reg, "adm:svreg")],
        [_b("💬 Контакт поддержки", "adm:svsup")],
        [_b("💰 Оплата сервиса", "adm:bl")],
        [_b("🔄 Переподключить всех", "adm:svre")],
        [BACK],
    )


def billing_text(conn: sqlite3.Connection) -> str:
    on = db.billing_on(conn)
    fee = db.fee(conn)
    shop_id = db.billing_shop(conn)
    shop = db.get_merchant(conn, shop_id) if shop_id else None
    if shop is None:
        where = "⚠️ не выбран — продавцы не смогут пополнить баланс"
    elif not db.is_ready(shop):
        where = f"{shop_id} · ⚠️ магазин не настроен — нажмите «🏪 Мой магазин» в панели"
    else:
        acc = db.get_account(conn, shop_id)
        bank = ("банк подключён — пополнения засчитываются сами" if acc and acc["status"] == "active"
                else "⚠️ банк не подключён — пополнения придётся подтверждать по чеку")
        where = f"«{esc(shop['shop_name'])}» · {bank}"
    now = db.iso(db.utcnow())
    unpaid = conn.execute(
        """SELECT COUNT(*) FROM merchants m WHERE shop_name IS NOT NULL AND card_number IS NOT NULL
             AND blocked=0 AND trial_until<=? AND m.id<>?
             AND (SELECT COALESCE(SUM(amount),0) FROM ledger l WHERE l.merchant_id=m.id) < ?""",
        (now, shop_id or 0, fee)).fetchone()[0]
    trial = conn.execute("SELECT COUNT(*) FROM merchants WHERE trial_until>?", (now,)).fetchone()[0]
    b = db.billing_stats(conn, db.utcnow() - timedelta(days=30))
    return (
        "<b>💰 Оплата сервиса</b>\n\n"
        f"Статус: {'✅ включена' if on else '⏸ выключена — все работают бесплатно'}\n"
        f"Комиссия: <b>{format_amount(fee)} TJS</b> за каждый оплаченный счёт\n"
        f"Бесплатно: <b>{db.trial_days(conn)} дн.</b> после регистрации (для новых продавцов)\n\n"
        f"🏪 Пополнения баланса идут в магазин: {where}\n\n"
        f"🎁 Сейчас в бесплатном периоде: {trial}\n"
        f"⛔ Без денег на балансе (счета не создают): {unpaid if on and fee else 0}\n"
        f"📈 За 30 дней: комиссий {b['fee_count']} на {format_amount(b['fees'])} TJS, "
        f"пополнений на {format_amount(b['topups'])} TJS"
    )


def billing_markup(conn: sqlite3.Connection) -> InlineKeyboardMarkup:
    toggle = "⏸ Выключить оплату" if db.billing_on(conn) else "✅ Включить оплату"
    return _kb(
        [_b(toggle, "adm:blon")],
        [_b("✏️ Комиссия", "adm:blfee"), _b("📅 Дней бесплатно", "adm:bldays")],
        [_b("🏪 Пополнения — в мой магазин", "adm:blshop")],
        [_b("◀️ Сервис", "adm:sv"), BACK],
    )


# ── обработчики ─────────────────────────────────────────────────────────────

async def edit(cb: CallbackQuery, text: str, markup: Any = None) -> None:
    with contextlib.suppress(TelegramBadRequest):
        await cb.message.edit_text(text, reply_markup=markup)


async def open_panel(message: Message, state: FSMContext, conn: sqlite3.Connection,
                     listener: Any) -> None:
    await state.clear()
    await message.answer(home_text(conn, listener), reply_markup=home_markup())


async def start_for_admin(message: Message, command: CommandObject, state: FSMContext,
                          conn: sqlite3.Connection, listener: Any) -> None:
    """/start у админа, который сам ещё не продавец, — сразу панель."""
    if (command.args or "").strip() or db.get_merchant(conn, message.from_user.id):
        raise SkipHandler
    await open_panel(message, state, conn, listener)


async def cancel(message: Message, state: FSMContext, conn: sqlite3.Connection, listener: Any) -> None:
    await message.answer("Отменено.")
    await open_panel(message, state, conn, listener)


async def on_callback(cb: CallbackQuery, state: FSMContext, conn: sqlite3.Connection, config: Any,
                      bot: Bot, listener: Any, broadcaster: Broadcaster, box: Any) -> None:
    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else "home"
    arg = parts[2] if len(parts) > 2 else ""
    uid = cb.from_user.id

    if action == "home":
        await state.clear()
        await cb.answer()
        await edit(cb, home_text(conn, listener), home_markup())

    elif action == "x":
        await state.clear()
        await cb.answer("Отменено")
        await edit(cb, home_text(conn, listener), home_markup())

    elif action == "dx":
        await cb.answer("Проверяю…")
        await send_doctor(cb.message, conn, config, listener, int(arg) if arg.isdigit() else None)

    elif action == "st":
        await cb.answer()
        await edit(cb, stats_text(conn, listener), _kb([_b("🔄 Обновить", "adm:st")], [BACK]))

    # ── продавцы ──
    elif action == "ml":
        await cb.answer()
        data = await state.get_data()
        query = data.get("mquery")
        page = int(arg) if arg.isdigit() else 0
        rows, total = db.list_merchants(conn, offset=page * PAGE, limit=PAGE, query=query)
        head = f"<b>👥 Продавцы: {total}</b>" + (f" · поиск «{esc(query)}»" if query else "")
        head += ("\n\n<i>🟢 банк подключён · 🟡 нет чата банка · 🔴 связь потеряна · "
                 "⚪ не подключён · ⛔ заблокирован</i>")
        buttons = [[_b(("⛔ " if r["blocked"] else BANK_ICON.get(r.get("bank_status"), "⚪") + " ")
                       + f"{r['shop_name']} · {who(r)}"[:60], f"adm:m:{r['id']}")] for r in rows]
        nav = []
        if page > 0:
            nav.append(_b("◀️", f"adm:ml:{page - 1}"))
        if (page + 1) * PAGE < total:
            nav.append(_b("▶️", f"adm:ml:{page + 1}"))
        search = [_b("🔍 Поиск", "adm:ms")] + ([_b("✖️ Сбросить поиск", "adm:mclr")] if query else [])
        await edit(cb, head if rows else head + "\n\nНикого не нашёл.",
                   InlineKeyboardMarkup(inline_keyboard=buttons + [nav, search, [BACK]]))

    elif action == "ms":
        await cb.answer()
        await state.set_state(Adm.search)
        await cb.message.answer("🔍 Напишите id, название магазина, имя или @ник продавца.",
                                reply_markup=_kb([CANCEL_INLINE]))

    elif action == "mclr":
        await state.update_data(mquery=None)
        cb.data = "adm:ml:0"
        await on_callback(cb, state, conn, config, bot, listener, broadcaster, box)

    elif action == "m" and arg.isdigit():
        await cb.answer()
        text = merchant_text(conn, int(arg))
        if text:
            await edit(cb, text, merchant_markup(conn, int(arg)))

    elif action == "mb" and arg.isdigit():
        m = db.get_merchant(conn, int(arg))
        if m:
            blocking = not m["blocked"]
            db.update_merchant(conn, m["id"], blocked=1 if blocking else 0)
            if blocking:
                await listener.detach(m["id"])
            else:
                await listener.attach(m["id"])
            await cb.answer("⛔ Заблокирован" if blocking else "✅ Разблокирован")
            await edit(cb, merchant_text(conn, m["id"]), merchant_markup(conn, m["id"]))

    elif action == "md" and arg.isdigit():
        await cb.answer()
        await edit(cb, "🔌 Отключить банк этому продавцу?\n\nБот выйдет из его Telegram и перестанет "
                       "видеть оплаты. Продавец сможет подключить заново сам.",
                   _kb([_b("Да, отключить", f"adm:md!:{arg}"), _b("Нет", f"adm:m:{arg}")]))

    elif action == "md!" and arg.isdigit():
        mid = int(arg)
        acc = db.get_account(conn, mid)
        if acc:
            if not await listener.detach(mid, logout=True):
                session = box.open(acc["session_enc"])
                if session:
                    await listener.logout_session(session)
            db.delete_account(conn, mid)
        await cb.answer("🔌 Отключено")
        await edit(cb, merchant_text(conn, mid), merchant_markup(conn, mid))

    elif action == "mg" and arg.isdigit():
        if not roles.is_owner(config, uid):
            await cb.answer("Только владелец", show_alert=True)
            return
        await cb.answer()
        await state.set_state(Adm.gift)
        await state.update_data(gift_target=int(arg))
        await cb.message.answer(
            f"💰 Сколько начислить продавцу {arg}? Сумма в сомони и, если нужно, причина:\n\n"
            "<code>20 — подарок</code>\n<code>-5 ошибочное пополнение</code>\n\n"
            "Минус — списать. Продавцу придёт сообщение.", reply_markup=_kb([CANCEL_INLINE]))

    elif action == "mt" and arg.isdigit():
        if not roles.is_owner(config, uid):
            await cb.answer("Только владелец", show_alert=True)
            return
        if db.get_merchant(conn, int(arg)):
            until = db.extend_trial(conn, int(arg), 3)
            await cb.answer("🎁 Бесплатно до " + until[:16].replace("T", " ") + " UTC", show_alert=True)
            await edit(cb, merchant_text(conn, int(arg)), merchant_markup(conn, int(arg)))

    elif action == "mi" and arg.isdigit():
        await cb.answer()
        rows = db.recent_invoices(conn, 15, merchant_id=int(arg))
        await edit(cb, invoices_text(rows, f"🧾 Счета продавца {arg}"),
                   _kb([_b("◀️ К продавцу", f"adm:m:{arg}"), BACK]))

    # ── счета и платежи ──
    elif action == "inv":
        await cb.answer()
        await edit(cb, invoices_text(db.recent_invoices(conn, 20), "🧾 Последние счета"),
                   _kb([_b("🔄 Обновить", "adm:inv")], [BACK]))

    elif action == "pay":
        await cb.answer()
        await edit(cb, payments_text(db.recent_payments(conn, 20)),
                   _kb([_b("🔄 Обновить", "adm:pay")], [BACK]))

    # ── рассылка ──
    elif action == "bc":
        await cb.answer()
        if broadcaster.running:
            await edit(cb, broadcaster.progress.text(), _kb([_b("⏹ Остановить", "adm:bcstop")], [BACK]))
            return
        counts = db.count_users(conn)
        rows = [[_b(f"{name} — {counts[key]}", f"adm:bca:{key}")] for key, name in AUDIENCE_NAMES.items()]
        await edit(cb, "<b>📣 Рассылка</b>\n\nКому отправить?", InlineKeyboardMarkup(inline_keyboard=rows + [[BACK]]))

    elif action == "bca" and arg in AUDIENCE_NAMES:
        await cb.answer()
        await state.set_state(Adm.bc_content)
        await state.update_data(audience=arg, buttons=None)
        await edit(cb, f"📣 Получатели: {AUDIENCE_NAMES[arg]}\n\n"
                       "Пришлите сообщение для рассылки — любое:\n"
                       "текст, фото, видео, кружок, голосовое, музыку, файл, GIF, стикер.\n"
                       "Подпись и оформление (жирный, ссылки) сохранятся.\n\n"
                       "Альбом из нескольких фото отправьте по одному.",
                   _kb([CANCEL_INLINE]))

    elif action == "bcb":
        await cb.answer()
        if arg == "add":
            await state.set_state(Adm.bc_buttons)
            await cb.message.answer(
                "🔘 Пришлите кнопки. Каждая с новой строки:\n\n"
                "<pre>Наш сайт - https://example.com\n"
                "Канал - t.me/my_channel</pre>\n"
                "Несколько кнопок в один ряд — через |\n"
                "<pre>Да - https://a.com | Нет - https://b.com</pre>",
                reply_markup=_kb([_b("Без кнопок", "adm:bcb:none"), CANCEL_INLINE]))
        else:
            await state.update_data(buttons=None)
            await show_preview(cb.message, state, conn, bot)

    elif action == "bcgo":
        data = await state.get_data()
        if broadcaster.running:
            await cb.answer("Уже идёт рассылка", show_alert=True)
            return
        if not data.get("src_msg"):
            await cb.answer("Сообщение потерялось, начните заново", show_alert=True)
            return
        markup = parse_buttons(data["buttons"]) if data.get("buttons") else None
        ids = db.audience_ids(conn, data["audience"])
        await state.clear()
        await cb.answer("Начинаю")
        stop = _kb([_b("⏹ Остановить", "adm:bcstop")])
        status = await cb.message.answer(f"📣 Начинаю рассылку: {len(ids)} получателей…", reply_markup=stop)
        broadcaster.start(admin_id=uid, audience=data["audience"], user_ids=ids,
                          from_chat_id=data["src_chat"], message_id=data["src_msg"], markup=markup,
                          status_chat_id=status.chat.id, status_message_id=status.message_id,
                          stop_markup=stop)

    elif action == "bcstop":
        await cb.answer("Останавливаю…" if broadcaster.stop() else "Рассылка уже закончилась")

    # ── личное сообщение ──
    elif action == "dm":
        await cb.answer()
        if arg.isdigit():
            await state.set_state(Adm.dm_content)
            await state.update_data(dm_target=int(arg))
            await cb.message.answer(f"✉️ Пришлите сообщение для {arg} — любое: текст, фото, видео, кружок…",
                                    reply_markup=_kb([CANCEL_INLINE]))
        else:
            await state.set_state(Adm.dm_target)
            await cb.message.answer("✉️ Кому написать? Пришлите его id (число) "
                                    "или перешлите сюда любое его сообщение.",
                                    reply_markup=_kb([CANCEL_INLINE]))

    # ── админы ──
    elif action == "ad":
        await cb.answer()
        await show_admins(cb, conn, config)

    elif action == "adadd":
        await cb.answer()
        if not roles.is_owner(config, uid):
            await cb.message.answer("Добавлять админов может только владелец.")
            return
        await state.set_state(Adm.add_admin)
        await cb.message.answer("👮 Пришлите id нового админа или перешлите его сообщение.\n"
                                "Он должен хотя бы раз нажать «Старт» в этом боте.",
                                reply_markup=_kb([CANCEL_INLINE]))

    elif action == "adrm" and arg.isdigit():
        if not roles.is_owner(config, uid):
            await cb.answer("Только владелец", show_alert=True)
            return
        db.remove_admin(conn, int(arg))
        await cb.answer("Убран")
        await show_admins(cb, conn, config)

    # ── сервис ──
    elif action == "sv":
        await cb.answer()
        await edit(cb, service_text(conn, listener, config), service_markup(conn))

    elif action == "svreg":
        db.set_setting(conn, "registration", "closed" if db.registration_open(conn) else "open")
        await cb.answer("Сохранено")
        await edit(cb, service_text(conn, listener, config), service_markup(conn))

    elif action == "svsup":
        await cb.answer()
        await state.set_state(Adm.support)
        await cb.message.answer("💬 Напишите контакт поддержки, например @alijon_support или +992 …\n"
                                "Чтобы убрать — отправьте «-».", reply_markup=_kb([CANCEL_INLINE]))

    elif action == "bl":
        await cb.answer()
        await edit(cb, billing_text(conn), billing_markup(conn))

    elif action in ("blon", "blfee", "bldays", "blshop"):
        if not roles.is_owner(config, uid):
            await cb.answer("Только владелец", show_alert=True)
            return
        if action == "blon":
            db.set_setting(conn, "billing", "off" if db.billing_on(conn) else "on")
            await cb.answer("Сохранено")
            await edit(cb, billing_text(conn), billing_markup(conn))
        elif action == "blshop":
            db.set_setting(conn, "billing_shop", str(uid))
            await cb.answer("Пополнения идут в ваш магазин")
            await edit(cb, billing_text(conn), billing_markup(conn))
        elif action == "blfee":
            await cb.answer()
            await state.set_state(Adm.fee)
            await cb.message.answer("✏️ Комиссия за один оплаченный счёт, в сомони. Например: 0.10\n"
                                    "0 — бесплатно для всех.", reply_markup=_kb([CANCEL_INLINE]))
        else:
            await cb.answer()
            await state.set_state(Adm.days)
            await cb.message.answer("📅 Сколько дней бесплатно новым продавцам? Число от 0 до 365.\n"
                                    "Тем, кто уже зарегистрировался, срок не меняется — "
                                    "продлить можно в карточке продавца.",
                                    reply_markup=_kb([CANCEL_INLINE]))

    elif action == "svre":
        await cb.answer("Переподключаю…")
        ok = 0
        for acc in db.active_accounts(conn):
            ok += bool(await listener.attach(acc["merchant_id"]))
        await cb.message.answer(f"🔄 Переподключено: {ok}")

    # ── копия базы ──
    elif action == "bk":
        if not roles.is_owner(config, uid):
            await cb.answer("Только владелец", show_alert=True)
            return
        await cb.answer("Готовлю файл…")
        stamp = db.utcnow().strftime("%Y-%m-%d_%H-%M")
        path = db.backup(conn, config.data_dir / f"dcpay-backup-{stamp}.db")
        try:
            await bot.send_document(uid, FSInputFile(path), caption=(
                "💾 Копия базы на " + stamp.replace("_", " ") + "\n\n"
                "Храните в надёжном месте. Подключения банка в ней зашифрованы: "
                "без файла .env.dcpay с сервера их не прочитать."))
        finally:
            path.unlink(missing_ok=True)

    elif action == "shop":
        await cb.answer()
        from .bot import continue_setup, lang_of   # здесь, чтобы не было круговой загрузки

        await continue_setup(cb.message, state, conn, cb.from_user, lang_of(conn, cb.from_user))

    else:
        await cb.answer()


async def show_admins(cb: CallbackQuery, conn: sqlite3.Connection, config: Any) -> None:
    lines = ["<b>👮 Админы</b>", ""]
    rows = []
    for aid in sorted(roles.root_admins(config)):
        u = db.get_user(conn, aid) or {}
        role = "владелец" if aid == getattr(config, "owner_id", None) else "из настроек сервера"
        lines.append(f"🔑 {esc(who(u))} · <code>{aid}</code> · {role}")
    for aid in db.list_admins(conn):
        if aid in roles.root_admins(config):
            continue
        u = db.get_user(conn, aid) or {}
        lines.append(f"👮 {esc(who(u))} · <code>{aid}</code>")
        rows.append([_b(f"➖ Убрать {u.get('first_name') or aid}", f"adm:adrm:{aid}")])
    lines += ["", "<i>Админ видит панель и может делать рассылки.",
              "Добавлять админов и скачивать копию базы может только владелец.</i>"]
    rows.append([_b("➕ Добавить админа", "adm:adadd")])
    rows.append([BACK])
    await edit(cb, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


async def show_preview(message: Message, state: FSMContext, conn: sqlite3.Connection, bot: Bot) -> None:
    data = await state.get_data()
    markup = parse_buttons(data["buttons"]) if data.get("buttons") else None
    await message.answer("👀 Так увидят получатели:")
    await bot.copy_message(chat_id=message.chat.id, from_chat_id=data["src_chat"],
                           message_id=data["src_msg"], reply_markup=markup)
    total = len(db.audience_ids(conn, data["audience"]))
    await message.answer(
        f"Получатели: {AUDIENCE_NAMES[data['audience']]} — {total}\n\nОтправляем?",
        reply_markup=_kb(
            [_b(f"✅ Отправить ({total})", "adm:bcgo")],
            [_b("🔘 Изменить кнопки" if markup else "🔘 Добавить кнопки", "adm:bcb:add")],
            [CANCEL_INLINE],
        ))


async def bc_content(message: Message, state: FSMContext) -> None:
    await state.update_data(src_chat=message.chat.id, src_msg=message.message_id)
    await message.answer("Добавить к сообщению кнопки со ссылками?",
                         reply_markup=_kb([_b("🔘 Добавить кнопки", "adm:bcb:add")],
                                          [_b("Без кнопок", "adm:bcb:none")], [CANCEL_INLINE]))


async def bc_buttons(message: Message, state: FSMContext, conn: sqlite3.Connection, bot: Bot) -> None:
    try:
        parse_buttons(message.text or "")
    except ButtonsError as exc:
        await message.answer(f"⚠️ {esc(exc)}\n\nИсправьте и пришлите ещё раз.")
        return
    await state.update_data(buttons=message.text)
    await state.set_state(None)
    await show_preview(message, state, conn, bot)


def _target_from(message: Message) -> int | None:
    origin = getattr(message, "forward_origin", None)
    sender = getattr(origin, "sender_user", None)
    if sender is not None:
        return sender.id
    text = (message.text or "").strip()
    return int(text) if text.isdigit() else None


async def dm_target(message: Message, state: FSMContext) -> None:
    target = _target_from(message)
    if target is None:
        await message.answer("Не вижу id. Пришлите число, например 123456789.\n"
                             "Если пересылаете — у человека может быть скрыт профиль, тогда нужен id.")
        return
    await state.set_state(Adm.dm_content)
    await state.update_data(dm_target=target)
    await message.answer(f"✉️ Пришлите сообщение для {target} — любое: текст, фото, видео, кружок…",
                         reply_markup=_kb([CANCEL_INLINE]))


async def dm_content(message: Message, state: FSMContext, conn: sqlite3.Connection, bot: Bot,
                     listener: Any) -> None:
    target = (await state.get_data()).get("dm_target")
    await state.clear()
    try:
        await bot.copy_message(chat_id=target, from_chat_id=message.chat.id, message_id=message.message_id)
        await message.answer(f"✅ Доставлено {target}")
    except TelegramAPIError as exc:
        await message.answer(f"⚠️ Не доставлено {target}: {esc(exc.message if hasattr(exc, 'message') else exc)}\n"
                             "Обычно это значит, что человек не нажимал «Старт» или остановил бота.")
    await message.answer(home_text(conn, listener), reply_markup=home_markup())


async def add_admin(message: Message, state: FSMContext, conn: sqlite3.Connection, config: Any,
                    bot: Bot) -> None:
    target = _target_from(message)
    if target is None:
        await message.answer("Не вижу id. Пришлите число, например 123456789.")
        return
    db.add_admin(conn, target, message.from_user.id)
    await state.clear()
    with contextlib.suppress(TelegramAPIError):
        await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=target))
    with contextlib.suppress(TelegramAPIError):
        await bot.send_message(target, "👮 Вас сделали админом этого бота.\nПанель: /admin")
    await message.answer(f"✅ {target} теперь админ.", reply_markup=_kb([_b("👮 К админам", "adm:ad")], [BACK]))


async def support_contact(message: Message, state: FSMContext, conn: sqlite3.Connection,
                          listener: Any, config: Any) -> None:
    value = " ".join((message.text or "").split())[:64]
    db.set_setting(conn, "support", "" if value in ("", "-") else value)
    await state.clear()
    await message.answer(service_text(conn, listener, config), reply_markup=service_markup(conn),
                         disable_web_page_preview=True)


def parse_signed(text: str) -> tuple[int, str] | None:
    """«-5 ошибка» → (-500, "ошибка"); «+20» → (2000, "")."""
    raw = (text or "").strip()
    sign = -1 if raw[:1] in ("-", "−") else 1
    parsed = parse_price(raw.lstrip("+-− "))
    if parsed is None:
        return None
    return sign * parsed[0], parsed[1]


async def gift(message: Message, state: FSMContext, conn: sqlite3.Connection, config: Any) -> None:
    data = await state.get_data()
    target = data.get("gift_target")
    parsed = parse_signed(message.text)
    if parsed is None or not target or abs(parsed[0]) > 1_000_000:
        await message.answer("Не понял сумму. Пример: 20 или -5 ошибка", reply_markup=_kb([CANCEL_INLINE]))
        return
    if not roles.is_owner(config, message.from_user.id):
        await state.clear()
        return
    amount, note = parsed
    db.add_ledger(conn, target, "gift", amount, note=note or None, admin_id=message.from_user.id)
    await state.clear()
    await message.answer(f"✅ Начислено {'+' if amount > 0 else ''}{billing.money(amount)} TJS.")
    text = merchant_text(conn, target)
    if text:
        await message.answer(text, reply_markup=merchant_markup(conn, target))


async def set_fee(message: Message, state: FSMContext, conn: sqlite3.Connection, config: Any) -> None:
    raw = (message.text or "").strip()
    parsed = parse_price(raw)
    value = 0 if raw in ("0", "0.0", "0.00", "0,00") else (parsed[0] if parsed else None)
    if value is None or value > 10_000 or not roles.is_owner(config, message.from_user.id):
        await message.answer("Напишите сумму от 0 до 100, например 0.10", reply_markup=_kb([CANCEL_INLINE]))
        return
    db.set_setting(conn, "fee", str(value))
    await state.clear()
    await message.answer(billing_text(conn), reply_markup=billing_markup(conn))


async def set_days(message: Message, state: FSMContext, conn: sqlite3.Connection, config: Any) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit() or int(raw) > 365 or not roles.is_owner(config, message.from_user.id):
        await message.answer("Напишите число от 0 до 365.", reply_markup=_kb([CANCEL_INLINE]))
        return
    db.set_setting(conn, "trial_days", str(int(raw)))
    await state.clear()
    await message.answer(billing_text(conn), reply_markup=billing_markup(conn))


async def search(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    query = " ".join((message.text or "").split())[:40]
    await state.set_state(None)
    await state.update_data(mquery=query or None)
    rows, total = db.list_merchants(conn, limit=PAGE, query=query)
    buttons = [[_b(BANK_ICON.get(r.get("bank_status"), "⚪") + f" {r['shop_name']} · {who(r)}"[:60],
                   f"adm:m:{r['id']}")] for r in rows]
    await message.answer(f"🔍 «{esc(query)}»: найдено {total}" + ("" if rows else "\n\nНикого не нашёл."),
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons + [
                             [_b("✖️ Сбросить поиск", "adm:mclr")], [BACK]]))


async def send_doctor(target: Message, conn: sqlite3.Connection, config: Any, listener: Any,
                      merchant_id: int | None = None) -> None:
    """Отчёт «почему не принимаются оплаты». Для одного магазина — ещё и живой чат банка."""
    now = db.utcnow()
    ids = [merchant_id] if merchant_id else doctor.shops_to_check(conn, now)
    bank_bot = getattr(config, "bank_bot", "dc_next_bot")
    live = {}
    if listener is not None and (merchant_id or len(ids) <= 3):
        for mid in ids:
            live[mid] = await doctor.live_check(listener, conn, mid, bank_bot)
    text = doctor.full_report(conn, now, ids, listener, bank_bot, live)
    for part in doctor.chunks(text):
        await target.answer(part, parse_mode=None)


async def doctor_cmd(message: Message, command: CommandObject, conn: sqlite3.Connection,
                     config: Any, listener: Any) -> None:
    arg = (command.args or "").strip()
    await message.answer("🩺 Проверяю…")
    await send_doctor(message, conn, config, listener, int(arg) if arg.isdigit() else None)


ADMIN_COMMANDS = [
    BotCommand(command="admin", description="🛠 Админ-панель"),
    BotCommand(command="doctor", description="🩺 Почему не прошла оплата"),
    BotCommand(command="start", description="Начать / Оғоз"),
    BotCommand(command="balance", description="Баланс / Баланс"),
    BotCommand(command="help", description="Помощь / Кумак"),
]


def make_router() -> Router:
    r = Router(name="dcpay-admin")
    r.message.filter(AdminOnly())
    r.callback_query.filter(AdminOnly())

    r.message.register(cancel, StateFilter(Adm), F.text.in_(both("btn_cancel") | {"/cancel"}))
    r.message.register(open_panel, Command("admin"))
    r.message.register(doctor_cmd, Command("doctor"))
    r.message.register(open_panel, F.text == ADMIN_BUTTON)
    r.message.register(start_for_admin, CommandStart())
    r.message.register(bc_content, Adm.bc_content)
    r.message.register(bc_buttons, Adm.bc_buttons, F.text)
    r.message.register(dm_target, Adm.dm_target)
    r.message.register(dm_content, Adm.dm_content)
    r.message.register(add_admin, Adm.add_admin)
    r.message.register(support_contact, Adm.support, F.text)
    r.message.register(search, Adm.search, F.text)
    r.message.register(gift, Adm.gift, F.text)
    r.message.register(set_fee, Adm.fee, F.text)
    r.message.register(set_days, Adm.days, F.text)
    r.callback_query.register(on_callback, F.data.startswith("adm:"))
    return r
