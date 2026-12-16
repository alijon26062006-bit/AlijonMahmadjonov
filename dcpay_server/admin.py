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

from dcpay.amounts import format_amount

from . import db, roles
from .broadcast import Broadcaster, ButtonsError, parse_buttons
from .keyboards import ADMIN_BUTTON
from .login import mask_phone
from .texts import both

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
    )


# ── тексты экранов ──────────────────────────────────────────────────────────

def home_text(conn: sqlite3.Connection, listener: Any) -> str:
    users = db.count_users(conn)
    day = db.stats(conn, db.utcnow() - timedelta(days=1))
    reg = "открыта" if db.registration_open(conn) else "⛔ закрыта"
    return (
        "🛠 Админ-панель\n\n"
        f"👥 Пользователей: {users['users']} (остановили бота: {users['blocked_bot']})\n"
        f"🏪 Продавцов: {day['merchants']} · 🏦 банк подключён: {day['connected']}"
        f" (на связи: {getattr(listener, 'connected', 0)})\n"
        f"💰 За сутки оплачено: {day['paid']} на {format_amount(day['paid_sum'])} TJS\n"
        f"📝 Регистрация продавцов: {reg}"
    )


def stats_text(conn: sqlite3.Connection, listener: Any) -> str:
    now = db.utcnow()
    users = db.count_users(conn)
    lines = ["📊 Статистика", ""]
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
        hook = f"\n   🔔 {m['webhook_url']} (дошло {h['ok']}, не дошло {h['failed']})"
    return f"ключ {key['hint']}{used}{hook}"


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
        f"🏪 {m['shop_name']}" + (" — ⛔ ЗАБЛОКИРОВАН" if m["blocked"] else "") + "\n\n"
        f"👤 {who(m)}\n"
        f"🆔 {m['id']}\n"
        f"💳 {card[:4]} •••• •••• {card[-4:]}\n"
        f"🏦 Банк: {bank}\n"
        f"⏱ Ждёт оплату: {m['lifetime_min']} мин · ровная сумма: {'да' if m['allow_round'] else 'нет'}\n"
        f"🧾 Счетов: {s['invoices']} · оплачено: {s['paid']} на {format_amount(s['paid_sum'])} TJS\n"
        f"🔑 API: {api_line(conn, merchant_id)}\n"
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
        [block],
        [_b("🔌 Отключить банк", f"adm:md:{merchant_id}")] if acc else [],
        [_b("◀️ К списку", "adm:ml:0"), BACK],
    )


def invoices_text(rows: list[dict], title: str) -> str:
    if not rows:
        return f"{title}\n\nПока пусто."
    lines = [title, ""]
    for r in rows:
        when = r["created_at"][5:16].replace("T", " ")
        lines.append(f"{STATUS_ICON.get(r['status'], '•')} №{r['id']} · {format_amount(r['amount'])} TJS"
                     f" · {r.get('shop_name') or '—'} · {when}")
    lines += ["", "⏳ ждёт · ✅ оплачен · ⌛ время вышло · ❌ отменён"]
    return "\n".join(lines)


def payments_text(rows: list[dict]) -> str:
    if not rows:
        return "💵 Последние зачисления\n\nПока пусто."
    lines = ["💵 Последние зачисления", ""]
    for r in rows:
        when = r["happened_at"][5:16].replace("T", " ")
        amount = format_amount(r["amount"]) if r["amount"] is not None else "?"
        tail = f" → счёт №{r['invoice_id']}" if r.get("invoice_id") else (
            f" ({r['reason']})" if r.get("reason") else "")
        lines.append(f"{PAY_ICON.get(r['status'], '•')} {amount} {r.get('currency') or ''}"
                     f" · {r.get('shop_name') or '—'} · {when}{tail}")
    lines += ["", "✅ засчитан сам · ❓ счёта не было · ✋ вручную (комиссия/валюта)"]
    return "\n".join(lines)


def service_text(conn: sqlite3.Connection, listener: Any, config: Any = None) -> str:
    support = db.get_setting(conn, "support") or "не указан"
    public = getattr(config, "public_url", "") if config else ""
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    keys = one("SELECT COUNT(DISTINCT merchant_id) FROM api_keys WHERE revoked_at IS NULL")
    hooks = one("SELECT COUNT(*) FROM merchants WHERE COALESCE(webhook_url,'')<>''")
    stuck = one("SELECT COUNT(*) FROM events WHERE delivery='failed' AND type<>'ping'")
    reg = "✅ открыта" if db.registration_open(conn) else "⛔ закрыта"
    return (
        "⚙️ Сервис\n\n"
        f"📝 Регистрация новых продавцов: {reg}\n"
        "   (покупатели платят всегда, даже когда закрыта)\n\n"
        f"💬 Контакт поддержки: {support}\n"
        "   (виден в «Помощи» и при закрытой регистрации)\n\n"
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
        [_b("🔄 Переподключить всех", "adm:svre")],
        [BACK],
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
        head = f"👥 Продавцы: {total}" + (f" · поиск «{query}»" if query else "")
        head += "\n\n🟢 банк подключён · 🟡 нет чата банка · 🔴 связь потеряна · ⚪ не подключён · ⛔ заблокирован"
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
        await edit(cb, "📣 Рассылка\n\nКому отправить?", InlineKeyboardMarkup(inline_keyboard=rows + [[BACK]]))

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
                "Наш сайт - https://example.com\n"
                "Канал - t.me/my_channel\n\n"
                "Несколько кнопок в один ряд — через |\n"
                "Да - https://a.com | Нет - https://b.com",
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
    lines = ["👮 Админы", ""]
    rows = []
    for aid in sorted(roles.root_admins(config)):
        u = db.get_user(conn, aid) or {}
        role = "владелец" if aid == getattr(config, "owner_id", None) else "из настроек сервера"
        lines.append(f"🔑 {who(u)} · {aid} · {role}")
    for aid in db.list_admins(conn):
        if aid in roles.root_admins(config):
            continue
        u = db.get_user(conn, aid) or {}
        lines.append(f"👮 {who(u)} · {aid}")
        rows.append([_b(f"➖ Убрать {u.get('first_name') or aid}", f"adm:adrm:{aid}")])
    lines += ["", "Админ видит панель и может делать рассылки.",
              "Добавлять админов и скачивать копию базы может только владелец."]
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
        await message.answer(f"⚠️ {exc}\n\nИсправьте и пришлите ещё раз.")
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
        await message.answer(f"⚠️ Не доставлено {target}: {exc.message if hasattr(exc, 'message') else exc}\n"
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


async def search(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    query = " ".join((message.text or "").split())[:40]
    await state.set_state(None)
    await state.update_data(mquery=query or None)
    rows, total = db.list_merchants(conn, limit=PAGE, query=query)
    buttons = [[_b(BANK_ICON.get(r.get("bank_status"), "⚪") + f" {r['shop_name']} · {who(r)}"[:60],
                   f"adm:m:{r['id']}")] for r in rows]
    await message.answer(f"🔍 «{query}»: найдено {total}" + ("" if rows else "\n\nНикого не нашёл."),
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons + [
                             [_b("✖️ Сбросить поиск", "adm:mclr")], [BACK]]))


ADMIN_COMMANDS = [
    BotCommand(command="admin", description="🛠 Админ-панель"),
    BotCommand(command="start", description="Начать / Оғоз"),
    BotCommand(command="help", description="Помощь / Кумак"),
]


def make_router() -> Router:
    r = Router(name="dcpay-admin")
    r.message.filter(AdminOnly())
    r.callback_query.filter(AdminOnly())

    r.message.register(cancel, StateFilter(Adm), F.text.in_(both("btn_cancel") | {"/cancel"}))
    r.message.register(open_panel, Command("admin"))
    r.message.register(open_panel, F.text == ADMIN_BUTTON)
    r.message.register(start_for_admin, CommandStart())
    r.message.register(bc_content, Adm.bc_content)
    r.message.register(bc_buttons, Adm.bc_buttons, F.text)
    r.message.register(dm_target, Adm.dm_target)
    r.message.register(dm_content, Adm.dm_content)
    r.message.register(add_admin, Adm.add_admin)
    r.message.register(support_contact, Adm.support, F.text)
    r.message.register(search, Adm.search, F.text)
    r.callback_query.register(on_callback, F.data.startswith("adm:"))
    return r
