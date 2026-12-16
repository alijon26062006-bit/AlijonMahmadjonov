"""Telegram-бот для продавцов, на русском и таджикском.

Оплату внутри бота покупатели НЕ делают. Счета создаёт сайт или бот продавца
через API, покупатель платит там (или на нашей веб-странице оплаты). Этот бот —
пульт продавца: язык → название → карта → уведомления банка → ключ API.
Дальше: счета и ручное подтверждение, чеки от покупателей, баланс, настройки.

Единственная оплата в боте — пополнение баланса самого сервиса.
"""

from __future__ import annotations

import contextlib
import logging
import math
import re
import sqlite3
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
    TelegramObject,
    User,
)

from dcpay.amounts import NoFreeAmount, format_amount, parse_price
from dcpay.parser import DUSHANBE_TZ

from . import billing, db
from . import keyboards as kb
from . import login as login_mod
from . import roles
from .config import Config
from .crypto import SessionBox
from .listener import Listener, is_dead_session_error
from .webhooks import Webhooks, url_problem
from .texts import Safe, both, esc, label, plain, t, tag

log = logging.getLogger("dcpay.bot")
router = Router(name="dcpay")

# Проверка «админ ли это» — задаётся в build_dispatcher (нужны база и настройки).
_admin_check: Callable[[int], bool] = lambda user_id: False


class Setup(StatesGroup):
    name = State()
    card = State()


class Bank(StatesGroup):
    phone = State()
    code = State()
    password = State()


class Edit(StatesGroup):
    name = State()
    card = State()


class Buyer(StatesGroup):
    receipt = State()


class Topup(StatesGroup):
    amount = State()


class ApiHook(StatesGroup):
    url = State()


# ── мелкие помощники ────────────────────────────────────────────────────────

def lang_of(conn: sqlite3.Connection, user: User | None) -> str:
    if user is None:
        return "ru"
    saved = db.get_lang(conn, user.id)
    if saved:
        return saved
    return "tg" if (user.language_code or "").startswith("tg") else "ru"


def clean_card(raw: str) -> str | None:
    digits = re.sub(r"\D", "", raw or "")
    return digits if 16 <= len(digits) <= 19 else None


def card_full(card: str) -> str:
    return " ".join(card[i:i + 4] for i in range(0, len(card), 4))


def card_masked(card: str | None) -> str:
    if not card:
        return "—"
    return f"{card[:4]} •••• •••• {card[-4:]}"


def clean_shop_name(raw: str) -> str | None:
    name = " ".join((raw or "").split())
    if not 2 <= len(name) <= 40:
        return None
    if re.search(r"https?://|t\.me/|www\.|[<>]", name, re.I):
        return None
    return name


def local_time(value: str | datetime | None) -> str:
    if not value:
        return "—"
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return dt.astimezone(DUSHANBE_TZ).strftime("%H:%M, %d.%m")


def note_part(invoice: dict) -> str:
    return f" · {invoice['note']}" if invoice.get("note") else ""


def minutes_left(invoice: dict, now: datetime) -> int:
    left = datetime.fromisoformat(invoice["expires_at"]) - now
    return max(0, math.ceil(left / timedelta(minutes=1)))


async def safe_edit(message: Message | None, text: str, markup: Any = None) -> None:
    if message is None:
        return
    with contextlib.suppress(TelegramBadRequest):
        await message.edit_text(text, reply_markup=markup)


def pay_view(lang: str, invoice: dict, merchant: dict, now: datetime) -> tuple[str, Any]:
    """Текст и кнопки экрана покупателя для текущего состояния счёта."""
    shop = merchant.get("shop_name") or "—"
    status = invoice["status"]
    if status == "paid":
        return t(lang, "invoice_paid_already"), None
    if status == "cancelled":
        return t(lang, "invoice_cancelled_buyer"), None
    card = merchant.get("card_number") or ""
    markup = kb.pay_screen(lang, invoice, card)
    if status in ("expired", "closed") or minutes_left(invoice, now) == 0:
        view = dict(invoice, status="expired" if status == "open" else status)
        return t(lang, "buyer_expired", shop=shop), kb.pay_screen(lang, view, card)
    note = f"\n📝 {invoice['note']}" if invoice.get("note") else ""
    text = t(lang, "pay_screen", shop=shop, note=note, amount=format_amount(invoice["amount"]),
             card=card_full(card), left=minutes_left(invoice, now))
    return text, markup


def settings_view(conn: sqlite3.Connection, lang: str, merchant: dict) -> str:
    acc = db.get_account(conn, merchant["id"])
    if acc is None:
        bank = t(lang, "bank_off")
    elif acc["status"] == "active":
        bank = t(lang, "bank_on")
    else:
        bank = t(lang, "bank_lost")
    return t(lang, "settings", shop=merchant.get("shop_name") or "—",
             card=card_masked(merchant.get("card_number")), bank=bank,
             minutes=merchant["lifetime_min"],
             round=t(lang, "round_on" if merchant["allow_round"] else "round_off"))


def price_line(conn: sqlite3.Connection, lang: str) -> str:
    fee = db.fee(conn)
    if not db.billing_on(conn) or fee <= 0:
        return ""
    return t(lang, "help_price", days=db.trial_days(conn), fee=format_amount(fee))


def support_line(conn: sqlite3.Connection, lang: str) -> str:
    contact = db.get_setting(conn, "support")
    return "\n\n" + t(lang, "support_line", contact=contact) if contact else ""


async def show_menu(message: Message, lang: str, text: str | None = None) -> None:
    await message.answer(text or t(lang, "menu_hint"),
                         reply_markup=kb.main_menu(lang, admin=_admin_check(message.chat.id)))


async def continue_setup(message: Message, state: FSMContext, conn: sqlite3.Connection,
                         user: User, lang: str) -> None:
    """Довести продавца до готовности: название → карта → банк → меню."""
    existing = db.get_merchant(conn, user.id)
    if (not db.is_ready(existing) and not db.registration_open(conn)
            and not _admin_check(user.id)):
        await state.clear()
        await message.answer(t(lang, "registration_closed") + support_line(conn, lang),
                             reply_markup=ReplyKeyboardRemove())
        return
    merchant = db.ensure_merchant(conn, user.id)
    if merchant["blocked"]:
        await message.answer(t(lang, "blocked") + support_line(conn, lang),
                             reply_markup=ReplyKeyboardRemove())
        return
    if not merchant["shop_name"]:
        await message.answer(t(lang, "welcome"), reply_markup=ReplyKeyboardRemove())
        await state.set_state(Setup.name)
        await message.answer(t(lang, "ask_shop_name"))
    elif not merchant["card_number"]:
        await state.set_state(Setup.card)
        await message.answer(t(lang, "ask_card"), reply_markup=ReplyKeyboardRemove())
    else:
        await state.clear()
        await show_menu(message, lang)


async def ask_phone(message: Message, state: FSMContext, lang: str) -> None:
    await state.set_state(Bank.phone)
    await message.answer(t(lang, "bank_intro"), reply_markup=kb.share_phone(lang))


def merchant_ok(conn: sqlite3.Connection, user_id: int) -> dict | None:
    m = db.get_merchant(conn, user_id)
    if m is None or m["blocked"] or not db.is_ready(m):
        return None
    return m


# ── отмена — работает из любого шага ────────────────────────────────────────

@router.message(F.text.in_(both("btn_cancel")))
async def on_cancel(message: Message, state: FSMContext, conn: sqlite3.Connection,
                    logins: login_mod.LoginManager) -> None:
    lang = lang_of(conn, message.from_user)
    await logins.cancel(message.from_user.id)
    await state.clear()
    if merchant_ok(conn, message.from_user.id):
        await show_menu(message, lang, t(lang, "cancelled"))
    else:
        await message.answer(t(lang, "cancelled"), reply_markup=ReplyKeyboardRemove())


# ── /start, язык, помощь ────────────────────────────────────────────────────

@router.message(CommandStart())
async def on_start(message: Message, command: CommandObject, state: FSMContext,
                   conn: sqlite3.Connection, config: Config, logins: login_mod.LoginManager) -> None:
    user = message.from_user
    args = (command.args or "").strip()
    if args.startswith("pay_"):
        await state.clear()
        await open_invoice(message, conn, config, user, args[4:])
        return

    await logins.cancel(user.id)
    await state.clear()
    if db.get_lang(conn, user.id) is None:
        await message.answer(t("ru", "choose_lang"), reply_markup=kb.lang_choice())
        return
    await continue_setup(message, state, conn, user, lang_of(conn, user))


@router.callback_query(F.data.startswith("lang:"))
async def on_lang(cb: CallbackQuery, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = cb.data.split(":", 1)[1]
    if lang not in ("ru", "tg"):
        await cb.answer()
        return
    db.set_lang(conn, cb.from_user.id, lang)
    await cb.answer(label(lang, "lang_saved"))
    await safe_edit(cb.message, t(lang, "lang_saved"))
    await continue_setup(cb.message, state, conn, cb.from_user, lang)


@router.message(Command("help"))
@router.message(F.text.in_(both("btn_help")))
async def on_help(message: Message, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, message.from_user)
    markup = (kb.main_menu(lang, admin=_admin_check(message.from_user.id))
              if merchant_ok(conn, message.from_user.id) else None)
    await message.answer(t(lang, "help") + price_line(conn, lang) + support_line(conn, lang),
                         reply_markup=markup)


# ── настройка: название и карта ─────────────────────────────────────────────

@router.message(Setup.name, F.text)
async def setup_name(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, message.from_user)
    name = clean_shop_name(message.text)
    if name is None:
        await message.answer(t(lang, "bad_shop_name"))
        return
    db.update_merchant(conn, message.from_user.id, shop_name=name)
    await state.set_state(Setup.card)
    await message.answer(t(lang, "ask_card"))


@router.message(Setup.card, F.text)
async def setup_card(message: Message, state: FSMContext, conn: sqlite3.Connection,
                     bot: Bot, config: Config) -> None:
    lang = lang_of(conn, message.from_user)
    card = clean_card(message.text)
    if card is None:
        await message.answer(t(lang, "bad_card"))
        return
    db.update_merchant(conn, message.from_user.id, card_number=card)
    await message.answer(t(lang, "saved"))
    await ask_phone(message, state, lang)
    merchant = db.get_merchant(conn, message.from_user.id)
    user = message.from_user
    await roles.notify_admins(
        bot, conn, config,
        f"🆕 <b>Новый продавец:</b> «{esc(merchant['shop_name'])}»\n"
        f"👤 {esc(user.full_name)}" + (f" (@{user.username})" if user.username else "")
        + f" · <code>{user.id}</code>",
        InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
            text="Открыть в админке", callback_data=f"adm:m:{user.id}")]]))


# ── подключение банка: номер → код кнопками → пароль ───────────────────────

@router.message(Bank.phone, F.contact)
@router.message(Bank.phone, F.text)
async def bank_phone(message: Message, state: FSMContext, conn: sqlite3.Connection,
                     logins: login_mod.LoginManager) -> None:
    lang = lang_of(conn, message.from_user)
    raw = message.contact.phone_number if message.contact else message.text
    phone = login_mod.normalize_phone(raw)
    if phone is None:
        await message.answer(t(lang, "bad_phone"), reply_markup=kb.share_phone(lang))
        return
    await message.answer(t(lang, "sending_code"), reply_markup=kb.cancel_only(lang))
    result = await logins.start(message.from_user.id, phone)
    if result.status == login_mod.OK:
        await state.set_state(Bank.code)
        p = logins.get(message.from_user.id)
        await message.answer(t(lang, "enter_code", mask=p.mask()), reply_markup=kb.code_pad(lang))
    elif result.status == login_mod.FLOOD:
        await state.clear()
        await show_menu(message, lang, t(lang, "flood", minutes=max(1, result.wait_seconds // 60)))
    elif result.status == login_mod.WRONG:
        await message.answer(t(lang, "bad_phone"), reply_markup=kb.share_phone(lang))
    else:
        await state.clear()
        await show_menu(message, lang, t(lang, "login_failed"))


@router.message(Bank.code)
async def bank_code_typed(message: Message, conn: sqlite3.Connection) -> None:
    """Код написали текстом — удаляем и объясняем, что нужны кнопки."""
    lang = lang_of(conn, message.from_user)
    with contextlib.suppress(TelegramAPIError):
        await message.delete()
    await message.answer(t(lang, "code_typed"))


@router.callback_query(F.data.startswith("kp:"))
async def bank_keypad(cb: CallbackQuery, state: FSMContext, conn: sqlite3.Connection,
                      logins: login_mod.LoginManager, config: Config, box: SessionBox,
                      listener: Listener) -> None:
    lang = lang_of(conn, cb.from_user)
    uid = cb.from_user.id
    key = cb.data.split(":", 1)[1]

    if key == "cancel":
        await logins.cancel(uid)
        await state.clear()
        await cb.answer()
        await safe_edit(cb.message, t(lang, "cancelled"))
        if merchant_ok(conn, uid):
            await show_menu(cb.message, lang)
        return

    pending = logins.get(uid)
    if pending is None:
        await cb.answer()
        await state.clear()
        await safe_edit(cb.message, t(lang, "login_timeout"))
        return
    if pending.stage != "code":
        await cb.answer()   # старая клавиатура, а сейчас уже шаг пароля
        return

    if key == "resend":
        await cb.answer()
        result = await logins.resend(uid)
        if result.status == login_mod.OK:
            await state.set_state(Bank.code)
            await safe_edit(cb.message, t(lang, "enter_code", mask=logins.get(uid).mask()),
                            kb.code_pad(lang))
        elif result.status == login_mod.FLOOD:
            await state.clear()
            await safe_edit(cb.message, t(lang, "flood", minutes=max(1, result.wait_seconds // 60)))
        else:
            await state.clear()
            await safe_edit(cb.message, t(lang, "login_failed"))
        return

    if key != "ok":
        p = logins.press(uid, key)
        await cb.answer()
        if not logins.code_complete(uid):
            await safe_edit(cb.message, t(lang, "enter_code", mask=p.mask()), kb.code_pad(lang))
            return
    else:
        await cb.answer()

    # Код набран — проверяем.
    p = logins.get(uid)
    await safe_edit(cb.message, t(lang, "checking"))
    result = await logins.submit_code(uid)
    if result.status == login_mod.WRONG:
        await safe_edit(cb.message, t(lang, "code_wrong", mask=p.mask()), kb.code_pad(lang))
    elif result.status == login_mod.EXPIRED:
        await safe_edit(cb.message, t(lang, "code_expired"), kb.resend_only(lang))
    elif result.status == login_mod.NEED_PASSWORD:
        await state.set_state(Bank.password)
        await safe_edit(cb.message, t(lang, "ask_password"))
    elif result.status == login_mod.OK:
        await safe_edit(cb.message, t(lang, "logged_in"))
        await finish_login(cb.message, state, conn, uid, lang, result, config, box, listener)
    elif result.status == login_mod.FLOOD:
        await state.clear()
        await safe_edit(cb.message, t(lang, "flood", minutes=max(1, result.wait_seconds // 60)))
    else:
        await state.clear()
        await safe_edit(cb.message, t(lang, "login_failed"))


@router.message(Bank.password, F.text)
async def bank_password(message: Message, state: FSMContext, conn: sqlite3.Connection,
                        logins: login_mod.LoginManager, config: Config, box: SessionBox,
                        listener: Listener) -> None:
    lang = lang_of(conn, message.from_user)
    password = message.text
    # Пароль не должен оставаться в переписке.
    with contextlib.suppress(TelegramAPIError):
        await message.delete()
    status_msg = await message.answer(t(lang, "password_deleted"))
    result = await logins.submit_password(message.from_user.id, password)
    if result.status == login_mod.WRONG:
        await safe_edit(status_msg, t(lang, "password_wrong"))
    elif result.status == login_mod.OK:
        await safe_edit(status_msg, t(lang, "logged_in"))
        await finish_login(message, state, conn, message.from_user.id, lang, result, config, box, listener)
    elif result.status == login_mod.FLOOD:
        await state.clear()
        await show_menu(message, lang, t(lang, "flood", minutes=max(1, result.wait_seconds // 60)))
    elif result.status == login_mod.NO_LOGIN:
        await state.clear()
        await show_menu(message, lang, t(lang, "login_timeout"))
    else:
        await state.clear()
        await show_menu(message, lang, t(lang, "login_failed"))


async def drop_old_account(conn: sqlite3.Connection, uid: int, box: SessionBox,
                           listener: Listener) -> None:
    """Перед новым подключением завершить старый сеанс, чтобы он не висел."""
    acc = db.get_account(conn, uid)
    if acc is None:
        return
    if await listener.detach(uid, logout=True):
        return
    session = box.open(acc["session_enc"])
    if session:
        await listener.logout_session(session)


async def finish_login(message: Message, state: FSMContext, conn: sqlite3.Connection, uid: int,
                       lang: str, result: login_mod.Result, config: Config, box: SessionBox,
                       listener: Listener) -> None:
    await state.clear()
    try:
        found = await login_mod.find_bank_chat(result.client, config.bank_bot)
    finally:
        with contextlib.suppress(Exception):
            await result.client.disconnect()
    await drop_old_account(conn, uid, box, listener)
    sealed = box.seal(result.session)
    if found:
        bank_id, last_id = found
        db.save_account(conn, uid, phone=result.phone or "", session_enc=sealed,
                        bank_chat_id=bank_id, last_message_id=last_id)
        await listener.attach(uid)
        await show_menu(message, lang, t(lang, "connected"))
        await _bank_connected(message.bot, conn, config, uid)
    else:
        db.save_account(conn, uid, phone=result.phone or "", session_enc=sealed,
                        bank_chat_id=0, last_message_id=0, status="no_chat")
        await show_menu(message, lang, t(lang, "saved"))
        await message.answer(t(lang, "no_bank_chat"), reply_markup=kb.no_bank_chat(lang, config.bank_bot))


async def _bank_connected(bot: Bot | None, conn: sqlite3.Connection, config: Config, uid: int) -> None:
    merchant = db.get_merchant(conn, uid)
    if bot is None or merchant is None:
        return
    await roles.notify_admins(bot, conn, config,
                              f"🏦 «{esc(merchant.get('shop_name') or uid)}» подключил уведомления банка.")


@router.callback_query(F.data == "bank:check")
async def bank_check(cb: CallbackQuery, conn: sqlite3.Connection, config: Config,
                     box: SessionBox, listener: Listener) -> None:
    lang = lang_of(conn, cb.from_user)
    uid = cb.from_user.id
    await cb.answer(label(lang, "checking"))
    acc = db.get_account(conn, uid)
    if acc is None or acc["status"] == "lost":
        await safe_edit(cb.message, t(lang, "connection_lost"), kb.connect_bank(lang))
        return
    if acc["status"] == "active":
        await safe_edit(cb.message, t(lang, "connected"))
        return
    session = box.open(acc["session_enc"])
    if session is None:
        db.set_account_status(conn, uid, "lost")
        await safe_edit(cb.message, t(lang, "connection_lost"), kb.connect_bank(lang))
        return
    client = listener.client_factory(session)
    found = None
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise PermissionError
        found = await login_mod.find_bank_chat(client, config.bank_bot)
    except Exception as exc:
        if isinstance(exc, PermissionError) or is_dead_session_error(exc):
            db.set_account_status(conn, uid, "lost")
            await safe_edit(cb.message, t(lang, "connection_lost"), kb.connect_bank(lang))
            return
        log.warning("Проверка чата банка не удалась: %s", exc)
    finally:
        with contextlib.suppress(Exception):
            await client.disconnect()
    if found:
        db.set_account_bank(conn, uid, *found)
        await listener.attach(uid)
        await _bank_connected(cb.bot, conn, config, uid)
        await safe_edit(cb.message, t(lang, "connected"))
    else:
        await safe_edit(cb.message, t(lang, "not_found_yet") + t(lang, "no_bank_chat"),
                        kb.no_bank_chat(lang, config.bank_bot))


# ── счета продавца ──────────────────────────────────────────────────────────

@router.message(F.text.in_(both("btn_new_invoice")))
async def old_new_invoice(message: Message, state: FSMContext, conn: sqlite3.Connection,
                          config: Config) -> None:
    """Кнопка из старого меню: счета в боте больше не создаются — только через API."""
    lang = lang_of(conn, message.from_user)
    if merchant_ok(conn, message.from_user.id) is None:
        await continue_setup(message, state, conn, message.from_user, lang)
        return
    await state.clear()
    await show_menu(message, lang, t(lang, "api_only"))
    text, markup = api_view(conn, config, lang, message.from_user.id)
    await message.answer(text, reply_markup=markup, disable_web_page_preview=True)


@router.message(F.text.in_(both("btn_invoices")))
async def my_invoices(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, message.from_user)
    if merchant_ok(conn, message.from_user.id) is None:
        await continue_setup(message, state, conn, message.from_user, lang)
        return
    await state.clear()
    invoices = db.list_invoices(conn, message.from_user.id, limit=15)
    if not invoices:
        await message.answer(t(lang, "invoices_empty"), reply_markup=kb.main_menu(lang))
        return
    await message.answer(t(lang, "invoices_title"), reply_markup=kb.invoices_list(invoices))


def _own_invoice(conn: sqlite3.Connection, uid: int, invoice_id: str) -> dict | None:
    if not invoice_id.isdigit():
        return None
    inv = db.get_invoice(conn, int(invoice_id))
    return inv if inv and inv["merchant_id"] == uid else None


def page_url(config: Config, token: str) -> str | None:
    url = getattr(config, "public_url", "")
    return f"{url}/pay/{token}" if url else None


async def _render_invoice(cb: CallbackQuery, conn: sqlite3.Connection, lang: str, inv: dict,
                          config: Config) -> None:
    order = t(lang, "invoice_order", order=inv["order_id"]) if inv.get("order_id") else ""
    text = t(lang, "invoice_card", id=inv["id"], amount=format_amount(inv["amount"]),
             note=note_part(inv), status=t(lang, f"st_{inv['status']}"),
             created=local_time(inv["created_at"]), order=order,
             source=t(lang, "src_topup" if inv.get("source") == "topup" else
                      "src_bot" if inv.get("source") == "bot" else "src_api"))
    await safe_edit(cb.message, text, kb.invoice_card(lang, inv, page_url(config, inv["token"])))


@router.callback_query(F.data.startswith("inv:"))
async def invoice_open(cb: CallbackQuery, conn: sqlite3.Connection, config: Config) -> None:
    lang = lang_of(conn, cb.from_user)
    await cb.answer()
    arg = cb.data.split(":", 1)[1]
    if arg == "list":
        invoices = db.list_invoices(conn, cb.from_user.id, limit=15)
        if invoices:
            await safe_edit(cb.message, t(lang, "invoices_title"), kb.invoices_list(invoices))
        else:
            await safe_edit(cb.message, t(lang, "invoices_empty"))
        return
    inv = _own_invoice(conn, cb.from_user.id, arg)
    if inv:
        await _render_invoice(cb, conn, lang, inv, config)


@router.callback_query(F.data.startswith("invpaid:"))
async def invoice_mark_paid(cb: CallbackQuery, conn: sqlite3.Connection, bot: Bot,
                            config: Config) -> None:
    lang = lang_of(conn, cb.from_user)
    inv = _own_invoice(conn, cb.from_user.id, cb.data.split(":", 1)[1])
    if inv is None or not db.mark_paid(conn, inv["id"], by="manual"):
        await cb.answer(label(lang, "already_done"), show_alert=True)
        return
    await cb.answer(label(lang, "marked_paid", id=inv["id"]))
    inv = db.get_invoice(conn, inv["id"])
    await _render_invoice(cb, conn, lang, inv, config)
    await tell_buyer(bot, conn, inv, "buyer_paid")


@router.callback_query(F.data.startswith("invcancel:"))
async def invoice_cancel(cb: CallbackQuery, conn: sqlite3.Connection, bot: Bot,
                         config: Config) -> None:
    lang = lang_of(conn, cb.from_user)
    inv = _own_invoice(conn, cb.from_user.id, cb.data.split(":", 1)[1])
    if inv is None or not db.cancel_invoice(conn, inv["id"]):
        await cb.answer(label(lang, "already_done"), show_alert=True)
        return
    await cb.answer(label(lang, "invoice_cancelled_ok", id=inv["id"]))
    inv = db.get_invoice(conn, inv["id"])
    await _render_invoice(cb, conn, lang, inv, config)
    await tell_buyer(bot, conn, inv, "invoice_cancelled_buyer")


async def tell_buyer(bot: Bot, conn: sqlite3.Connection, inv: dict, key: str) -> None:
    if not inv.get("buyer_id"):
        return
    merchant = db.get_merchant(conn, inv["merchant_id"])
    blang = db.get_lang(conn, inv["buyer_id"]) or "ru"
    with contextlib.suppress(TelegramAPIError):
        await bot.send_message(inv["buyer_id"], t(blang, key, shop=merchant.get("shop_name") or "—",
                                                  amount=format_amount(inv["amount"])))


# ── баланс и оплата сервиса ─────────────────────────────────────────────────

def ledger_line(lang: str, row: dict) -> str:
    when = local_time(row["created_at"])
    if row["kind"] == "fee":
        what = t(lang, "led_fee", amount=format_amount(-row["amount"]), invoice=row["invoice_id"])
    elif row["kind"] == "topup":
        what = t(lang, "led_topup", amount=format_amount(row["amount"]))
    else:
        sign = "+" if row["amount"] > 0 else ""
        what = t(lang, "led_gift", amount=sign + billing.money(row["amount"]))
    return when + " · " + what


def balance_view(conn: sqlite3.Connection, lang: str, uid: int) -> tuple[str, Any]:
    st = billing.state(conn, uid)
    if st.exempt:
        return (t(lang, "balance_screen_short", balance=billing.money(st.balance))
                + "\n\n" + t(lang, "bal_exempt")), None
    if st.in_trial:
        status = t(lang, "bal_trial", until=local_time(st.trial_until))
    elif st.blocked:
        status = t(lang, "bal_empty")
    else:
        status = t(lang, "bal_enough", n=st.payments_left)
    rows = db.ledger_page(conn, uid, limit=8)
    history = (t(lang, "bal_history") + "\n"
               + tag("blockquote expandable", Safe("\n").join(ledger_line(lang, r) for r in rows))) if rows else ""
    text = t(lang, "balance_screen", balance=billing.money(st.balance), status=status, history=history,
             rules=t(lang, "balance_rules", days=db.trial_days(conn), fee=format_amount(st.fee)))
    can_topup = billing.topup_available(conn)
    if not can_topup:
        text += "\n\n" + t(lang, "topup_unavailable") + support_line(conn, lang)
    return text, kb.balance_screen(lang, billing.TOPUP_CHOICES, can_topup)


@router.message(Command("balance"))
@router.message(F.text.in_(both("btn_balance")))
async def on_balance(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, message.from_user)
    if merchant_ok(conn, message.from_user.id) is None:
        await continue_setup(message, state, conn, message.from_user, lang)
        return
    await state.clear()
    text, markup = balance_view(conn, lang, message.from_user.id)
    await message.answer(text, reply_markup=markup)


async def start_topup(message: Message, conn: sqlite3.Connection, uid: int, lang: str,
                      price: int) -> None:
    if not billing.topup_available(conn) or uid == db.billing_shop(conn):
        await message.answer(t(lang, "topup_unavailable") + support_line(conn, lang))
        return
    try:
        inv = db.create_topup(conn, uid, price)
    except NoFreeAmount:
        await message.answer(t(lang, "no_free_amount", price=format_amount(price)))
        return
    db.set_buyer(conn, inv["id"], uid)
    inv = db.get_invoice(conn, inv["id"])
    shop = db.get_merchant(conn, inv["merchant_id"])
    text, markup = pay_view(lang, inv, shop, db.utcnow())
    await message.answer(t(lang, "topup_intro"))
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("bal:"))
async def balance_buttons(cb: CallbackQuery, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, cb.from_user)
    await cb.answer()
    if merchant_ok(conn, cb.from_user.id) is None or cb.message is None:
        return
    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    if action == "show":
        text, markup = balance_view(conn, lang, cb.from_user.id)
        await cb.message.answer(text, reply_markup=markup)
    elif action == "top" and len(parts) > 2 and parts[2].isdigit():
        price = int(parts[2])
        if price in billing.TOPUP_CHOICES:
            await state.clear()
            await start_topup(cb.message, conn, cb.from_user.id, lang, price)
    elif action == "other":
        await state.set_state(Topup.amount)
        await cb.message.answer(t(lang, "ask_topup_amount"), reply_markup=kb.cancel_only(lang))


@router.message(Topup.amount, F.text)
async def topup_amount(message: Message, state: FSMContext, conn: sqlite3.Connection,
                       config: Config) -> None:
    lang = lang_of(conn, message.from_user)
    if merchant_ok(conn, message.from_user.id) is None:
        await state.clear()
        await continue_setup(message, state, conn, message.from_user, lang)
        return
    parsed = parse_price(message.text)
    price = parsed[0] if parsed else 0
    if not billing.MIN_TOPUP <= price <= config.max_amount:
        await message.answer(t(lang, "topup_bad", max=format_amount(config.max_amount)))
        return
    await state.clear()
    await start_topup(message, conn, message.from_user.id, lang, price)
    await show_menu(message, lang)


# ── покупатель ──────────────────────────────────────────────────────────────

async def open_invoice(message: Message, conn: sqlite3.Connection, config: Config, user: User,
                       token: str) -> None:
    """Ссылка t.me/бот?start=pay_… Платить в боте можно только пополнение баланса
    сервиса; по счетам магазинов покупателя отправляем на страницу оплаты."""
    lang = lang_of(conn, user)
    if db.get_lang(conn, user.id) is None:
        db.set_lang(conn, user.id, lang)
    inv = db.get_invoice_by_token(conn, token) if re.fullmatch(r"[\w-]{4,40}", token) else None
    if inv is None:
        await message.answer(t(lang, "invoice_not_found"))
        return
    if inv.get("source") != "topup":
        url = page_url(config, inv["token"])
        await message.answer(t(lang, "pay_elsewhere"),
                             reply_markup=kb.open_page(lang, url) if url else None)
        return
    if inv["merchant_id"] != user.id and inv["status"] in ("open", "expired", "closed"):
        db.set_buyer(conn, inv["id"], user.id)
    merchant = db.get_merchant(conn, inv["merchant_id"])
    text, markup = pay_view(lang, inv, merchant, db.utcnow())
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data.startswith("pay:"))
async def pay_buttons(cb: CallbackQuery, state: FSMContext, conn: sqlite3.Connection) -> None:
    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    inv = db.get_invoice(conn, int(parts[2])) if len(parts) > 2 and parts[2].isdigit() else None
    if inv is None or inv.get("source") != "topup" or inv.get("buyer_id") != cb.from_user.id:
        await cb.answer()
        return
    if action == "lang" and len(parts) > 3 and parts[3] in ("ru", "tg"):
        db.set_lang(conn, cb.from_user.id, parts[3])
    lang = lang_of(conn, cb.from_user)
    merchant = db.get_merchant(conn, inv["merchant_id"])

    if action == "rcpt":
        await cb.answer()
        await state.set_state(Buyer.receipt)
        await state.update_data(invoice_id=inv["id"])
        await cb.message.answer(t(lang, "ask_receipt"), reply_markup=kb.cancel_only(lang))
        return

    await cb.answer()
    text, markup = pay_view(lang, inv, merchant, db.utcnow())
    await safe_edit(cb.message, text, markup)


@router.message(Buyer.receipt, F.photo | F.document)
async def buyer_receipt(message: Message, state: FSMContext, conn: sqlite3.Connection,
                        bot: Bot) -> None:
    lang = lang_of(conn, message.from_user)
    if message.document and not (message.document.mime_type or "").startswith(("image/", "application/pdf")):
        await message.answer(t(lang, "receipt_need_photo"))
        return
    data = await state.get_data()
    inv = db.get_invoice(conn, int(data.get("invoice_id", 0)))
    await state.clear()
    if inv is None or inv.get("source") != "topup":
        await message.answer(t(lang, "invoice_not_found"), reply_markup=ReplyKeyboardRemove())
        return
    if message.photo:
        file_ref = "photo:" + message.photo[-1].file_id
    else:
        file_ref = "doc:" + message.document.file_id
    receipt_id = db.add_receipt(conn, inv["id"], message.from_user.id, file_ref)
    if not inv.get("buyer_id"):
        db.set_buyer(conn, inv["id"], message.from_user.id)

    mlang = db.get_lang(conn, inv["merchant_id"]) or "ru"
    caption = t(mlang, "receipt_merchant", id=inv["id"], amount=format_amount(inv["amount"]),
                note=note_part(inv), status=t(mlang, f"st_{inv['status']}"))
    markup = kb.receipt_decision(mlang, receipt_id)
    try:
        kind, file_id = file_ref.split(":", 1)
        if kind == "photo":
            await bot.send_photo(inv["merchant_id"], file_id, caption=caption, reply_markup=markup)
        else:
            await bot.send_document(inv["merchant_id"], file_id, caption=caption, reply_markup=markup)
    except TelegramAPIError:
        log.exception("Не удалось отправить чек продавцу %s", inv["merchant_id"])
    await message.answer(t(lang, "receipt_sent"), reply_markup=ReplyKeyboardRemove())


@router.message(Buyer.receipt)
async def buyer_receipt_not_photo(message: Message, conn: sqlite3.Connection) -> None:
    await message.answer(t(lang_of(conn, message.from_user), "receipt_need_photo"))


@router.callback_query(F.data.startswith("rc:"))
async def receipt_decide(cb: CallbackQuery, conn: sqlite3.Connection, bot: Bot) -> None:
    lang = lang_of(conn, cb.from_user)
    _, verdict, rid = cb.data.split(":", 2)
    receipt = db.get_receipt(conn, int(rid)) if rid.isdigit() else None
    inv = db.get_invoice(conn, receipt["invoice_id"]) if receipt else None
    if inv is None or inv["merchant_id"] != cb.from_user.id:
        await cb.answer()
        return
    accepted = verdict == "ok"
    if not db.decide_receipt(conn, receipt["id"], "accepted" if accepted else "rejected"):
        await cb.answer(label(lang, "already_done"), show_alert=True)
        return
    merchant = db.get_merchant(conn, inv["merchant_id"])
    shop = merchant.get("shop_name") or "—"
    blang = db.get_lang(conn, receipt["buyer_id"]) or "ru"
    if accepted:
        db.mark_paid(conn, inv["id"], by="receipt")
        note = t(lang, "receipt_accepted_merchant", id=inv["id"])
        buyer_text = t(blang, "receipt_accepted_buyer", shop=shop)
    else:
        note = t(lang, "receipt_rejected_merchant")
        buyer_text = t(blang, "receipt_rejected_buyer", shop=shop)
    await cb.answer(plain(note))
    with contextlib.suppress(TelegramBadRequest):
        old = Safe(cb.message.html_text) if cb.message.caption else ""     # с прежним оформлением
        await cb.message.edit_caption(caption=old + "\n\n" + note,
                                      reply_markup=None)
    if receipt["buyer_id"]:          # 0 — чек пришёл с сайта: там покупатель увидит ответ сам
        with contextlib.suppress(TelegramAPIError):
            await bot.send_message(receipt["buyer_id"], buyer_text)


# ── настройки ───────────────────────────────────────────────────────────────

@router.message(F.text.in_(both("btn_settings")))
async def settings(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, message.from_user)
    merchant = merchant_ok(conn, message.from_user.id)
    if merchant is None:
        await continue_setup(message, state, conn, message.from_user, lang)
        return
    await state.clear()
    await message.answer(settings_view(conn, lang, merchant), reply_markup=kb.settings(lang))


async def _refresh_settings(cb: CallbackQuery, conn: sqlite3.Connection, lang: str) -> None:
    merchant = db.get_merchant(conn, cb.from_user.id)
    await safe_edit(cb.message, settings_view(conn, lang, merchant), kb.settings(lang))


@router.callback_query(F.data.startswith("set:"))
async def settings_buttons(cb: CallbackQuery, state: FSMContext, conn: sqlite3.Connection,
                           config: Config) -> None:
    lang = lang_of(conn, cb.from_user)
    what = cb.data.split(":", 1)[1]
    await cb.answer()
    if merchant_ok(conn, cb.from_user.id) is None:
        return
    if what == "name":
        await state.set_state(Edit.name)
        await cb.message.answer(t(lang, "ask_new_name"), reply_markup=kb.cancel_only(lang))
    elif what == "card":
        await state.set_state(Edit.card)
        await cb.message.answer(t(lang, "ask_new_card"), reply_markup=kb.cancel_only(lang))
    elif what == "time":
        await safe_edit(cb.message, t(lang, "ask_time"), kb.lifetimes(lang))
    elif what == "round":
        await safe_edit(cb.message, t(lang, "round_explain"), kb.yes_no_round(lang))
    elif what == "lang":
        await safe_edit(cb.message, t(lang, "choose_lang"), kb.lang_choice())
    elif what == "bank":
        acc = db.get_account(conn, cb.from_user.id)
        if acc and acc["status"] == "active":
            await safe_edit(cb.message, t(lang, "bank_menu_on", phone=login_mod.mask_phone(acc["phone"])),
                            kb.bank_menu(lang))
        elif acc and acc["status"] == "no_chat":
            await safe_edit(cb.message, t(lang, "no_bank_chat"), kb.no_bank_chat(lang, config.bank_bot))
        else:
            await ask_phone(cb.message, state, lang)


@router.callback_query(F.data.startswith("time:"))
async def settings_time(cb: CallbackQuery, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, cb.from_user)
    value = cb.data.split(":", 1)[1]
    if value.isdigit() and int(value) in (10, 15, 30, 60) and merchant_ok(conn, cb.from_user.id):
        db.update_merchant(conn, cb.from_user.id, lifetime_min=int(value))
    await cb.answer(label(lang, "saved"))
    await _refresh_settings(cb, conn, lang)


@router.callback_query(F.data.startswith("round:"))
async def settings_round(cb: CallbackQuery, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, cb.from_user)
    if merchant_ok(conn, cb.from_user.id):
        db.update_merchant(conn, cb.from_user.id, allow_round=1 if cb.data.endswith(":1") else 0)
    await cb.answer(label(lang, "saved"))
    await _refresh_settings(cb, conn, lang)


@router.message(Edit.name, F.text)
async def edit_name(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, message.from_user)
    name = clean_shop_name(message.text)
    if name is None:
        await message.answer(t(lang, "bad_shop_name"))
        return
    db.update_merchant(conn, message.from_user.id, shop_name=name)
    await state.clear()
    await show_menu(message, lang, t(lang, "saved"))


@router.message(Edit.card, F.text)
async def edit_card(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, message.from_user)
    card = clean_card(message.text)
    if card is None:
        await message.answer(t(lang, "bad_card"))
        return
    db.update_merchant(conn, message.from_user.id, card_number=card)
    await state.clear()
    await show_menu(message, lang, t(lang, "saved"))


@router.callback_query(F.data.in_({"bank:re", "bank:off", "bank:off!", "bank:keep"}))
async def bank_buttons(cb: CallbackQuery, state: FSMContext, conn: sqlite3.Connection,
                       box: SessionBox, listener: Listener) -> None:
    lang = lang_of(conn, cb.from_user)
    action = cb.data.split(":", 1)[1]
    await cb.answer()
    if merchant_ok(conn, cb.from_user.id) is None:
        return
    if action == "re":
        await ask_phone(cb.message, state, lang)
    elif action == "off":
        await safe_edit(cb.message, t(lang, "confirm_disconnect"), kb.confirm_disconnect(lang))
    elif action == "off!":
        await drop_old_account(conn, cb.from_user.id, box, listener)
        db.delete_account(conn, cb.from_user.id)
        await safe_edit(cb.message, t(lang, "disconnected"))
    else:
        await _refresh_settings(cb, conn, lang)


# ── API для сайта ───────────────────────────────────────────────────────────

def docs_url(config: Config) -> str | None:
    url = getattr(config, "public_url", "")
    return f"{url}/docs" if url else None


def api_view(conn: sqlite3.Connection, config: Config, lang: str, uid: int) -> tuple[str, Any]:
    merchant = db.get_merchant(conn, uid)
    key = db.active_api_key(conn, uid)
    hook = merchant.get("webhook_url")
    health = ""
    if hook:
        h = db.webhook_health(conn, uid)
        health = t(lang, "api_health", **{k: h[k] for k in ("ok", "waiting", "failed")})
        if h["last_error"] and (h["waiting"] or h["failed"]):
            health += t(lang, "api_health_error", error=h["last_error"][:120])
    docs = docs_url(config)
    text = t(lang, "api_screen",
             api_key=t(lang, "api_key_on", hint=key["hint"], date=local_time(key["created_at"]))
             if key else t(lang, "api_key_none"),
             hook=hook or t(lang, "api_hook_none"), health=health,
             docs=docs or t(lang, "api_not_public"))
    return text, kb.api_screen(lang, has_key=key is not None, has_hook=bool(hook), docs_url=docs)


@router.message(Command("api"))
@router.message(F.text.in_(both("btn_connect_site")))
async def api_command(message: Message, state: FSMContext, conn: sqlite3.Connection,
                      config: Config) -> None:
    lang = lang_of(conn, message.from_user)
    if merchant_ok(conn, message.from_user.id) is None:
        await continue_setup(message, state, conn, message.from_user, lang)
        return
    await state.clear()
    text, markup = api_view(conn, config, lang, message.from_user.id)
    await message.answer(text, reply_markup=markup, disable_web_page_preview=True)


@router.callback_query(F.data.startswith("api:"))
async def api_buttons(cb: CallbackQuery, state: FSMContext, conn: sqlite3.Connection,
                      config: Config, webhooks: Webhooks | None = None) -> None:
    lang = lang_of(conn, cb.from_user)
    uid = cb.from_user.id
    action = cb.data.split(":", 1)[1]
    if merchant_ok(conn, uid) is None:
        await cb.answer()
        return
    merchant = db.get_merchant(conn, uid)
    if action == "new":
        await cb.answer()
        await safe_edit(cb.message, t(lang, "api_confirm_new"), kb.api_confirm(lang, "new"))
        return
    if action == "off":
        await cb.answer()
        await safe_edit(cb.message, t(lang, "api_confirm_off"), kb.api_confirm(lang, "off"))
        return
    if action == "new!":
        await cb.answer()
        key = db.create_api_key(conn, uid)
        await cb.message.answer(t(lang, "api_key_created", api_key=key), reply_markup=kb.copy_value(lang, key))
    elif action == "off!":
        db.revoke_api_keys(conn, uid)
        await cb.answer(label(lang, "api_key_off_done"), show_alert=True)
    elif action == "hook":
        await cb.answer()
        await state.set_state(ApiHook.url)
        await cb.message.answer(t(lang, "api_ask_hook"), reply_markup=kb.cancel_only(lang),
                                disable_web_page_preview=True)
        return
    elif action == "secret":
        await cb.answer()
        if merchant.get("webhook_secret"):
            await cb.message.answer(t(lang, "api_secret", secret=merchant["webhook_secret"]),
                                    reply_markup=kb.copy_value(lang, merchant["webhook_secret"]))
        return
    elif action == "test":
        if not merchant.get("webhook_url"):
            await cb.answer(label(lang, "api_need_hook"), show_alert=True)
            return
        await cb.answer(label(lang, "api_testing"))
        if webhooks is None:
            await cb.message.answer(t(lang, "api_test_fail", info="—"))
        else:
            delivered, info = await webhooks.ping(uid)
            await cb.message.answer(t(lang, "api_test_ok" if delivered else "api_test_fail", info=info))
    else:
        await cb.answer()
    text, markup = api_view(conn, config, lang, uid)
    if action in ("new!", "test"):
        await cb.message.answer(text, reply_markup=markup, disable_web_page_preview=True)
    else:
        await safe_edit(cb.message, text, markup)


@router.message(ApiHook.url, F.text)
async def api_hook_url(message: Message, state: FSMContext, conn: sqlite3.Connection,
                       config: Config) -> None:
    lang = lang_of(conn, message.from_user)
    uid = message.from_user.id
    if merchant_ok(conn, uid) is None:
        await state.clear()
        return
    raw = message.text.strip()
    if raw in ("-", "—", "–"):
        db.set_webhook(conn, uid, None)
        await state.clear()
        await show_menu(message, lang, t(lang, "api_hook_removed"))
    else:
        problem = url_problem(raw, getattr(config, "webhook_allow_private", False))
        if problem:
            await message.answer(t(lang, "api_bad_hook", problem=problem), disable_web_page_preview=True)
            return
        db.set_webhook(conn, uid, raw)
        await state.clear()
        await show_menu(message, lang, t(lang, "api_hook_saved"))
    text, markup = api_view(conn, config, lang, uid)
    await message.answer(text, reply_markup=markup, disable_web_page_preview=True)


# ── всё остальное ───────────────────────────────────────────────────────────

@router.message()
async def fallback(message: Message, state: FSMContext, conn: sqlite3.Connection) -> None:
    lang = lang_of(conn, message.from_user)
    if merchant_ok(conn, message.from_user.id):
        await show_menu(message, lang)
    elif db.get_merchant(conn, message.from_user.id):
        await continue_setup(message, state, conn, message.from_user, lang)
    else:
        await message.answer(t(lang, "not_merchant_yet"))


# ── уведомления от сервиса ──────────────────────────────────────────────────

class BotNotifier:
    """Отправляет продавцу и покупателю сообщения об оплатах."""

    def __init__(self, bot: Bot, conn: sqlite3.Connection) -> None:
        self.bot = bot
        self.conn = conn

    async def _send(self, chat_id: int, text: str, markup: Any = None) -> None:
        try:
            await self.bot.send_message(chat_id, text, reply_markup=markup)
        except TelegramAPIError as exc:
            log.warning("Не отправил сообщение %s: %s", chat_id, exc)

    def _lang(self, user_id: int) -> str:
        return db.get_lang(self.conn, user_id) or "ru"

    async def paid(self, invoice: dict, payment: dict) -> None:
        m = invoice["merchant_id"]
        lang = self._lang(m)
        await self._send(m, t(lang, "paid_merchant", id=invoice["id"],
                              amount=format_amount(invoice["amount"]), note=note_part(invoice),
                              sender=payment.get("sender") or "—",
                              time=local_time(payment["happened_at"])))
        await tell_buyer(self.bot, self.conn, invoice, "buyer_paid")

    async def unmatched(self, merchant_id: int, payment: dict) -> None:
        lang = self._lang(merchant_id)
        await self._send(merchant_id, t(lang, "unmatched_merchant",
                                        amount=format_amount(payment["amount"] or 0),
                                        sender=payment.get("sender") or "—",
                                        time=local_time(payment["happened_at"])))

    async def manual(self, merchant_id: int, payment: dict, reason_key: str) -> None:
        lang = self._lang(merchant_id)
        await self._send(merchant_id, t(lang, "manual_merchant",
                                        amount=format_amount(payment["amount"] or 0),
                                        currency=payment.get("currency") or "",
                                        sender=payment.get("sender") or "—",
                                        time=local_time(payment["happened_at"]),
                                        reason=t(lang, reason_key)))

    async def expired(self, invoice: dict) -> None:
        buyer = invoice.get("buyer_id")
        if not buyer:
            return
        lang = self._lang(buyer)
        merchant = db.get_merchant(self.conn, invoice["merchant_id"])
        text, markup = pay_view(lang, invoice, merchant, db.utcnow())
        await self._send(buyer, text, markup)

    async def lost(self, merchant_id: int) -> None:
        lang = self._lang(merchant_id)
        await self._send(merchant_id, t(lang, "connection_lost"), kb.connect_bank(lang))

    async def webhook_trouble(self, merchant_id: int, url: str, error: str) -> None:
        lang = self._lang(merchant_id)
        await self._send(merchant_id, t(lang, "api_hook_trouble", url=url, error=error))

    async def cancelled(self, invoice: dict) -> None:
        """Счёт отменили через API — сказать покупателю, если он его открывал."""
        await tell_buyer(self.bot, self.conn, invoice, "invoice_cancelled_buyer")


    async def web_receipt(self, invoice: dict, data: bytes, filename: str, is_pdf: bool) -> int | None:
        """Чек со страницы оплаты или от сайта продавца: отправить продавцу с кнопками."""
        m = invoice["merchant_id"]
        lang = self._lang(m)
        rid = db.add_receipt(self.conn, invoice["id"], 0, "upload")
        caption = t(lang, "receipt_merchant", id=invoice["id"], amount=format_amount(invoice["amount"]),
                    note=note_part(invoice), status=t(lang, f"st_{invoice['status']}")) \
            + "\n" + t(lang, "receipt_from_site")
        markup = kb.receipt_decision(lang, rid)
        file = BufferedInputFile(data, filename=filename)
        msg = None
        try:
            if not is_pdf:
                with contextlib.suppress(TelegramBadRequest):     # слишком большое/странное фото
                    msg = await self.bot.send_photo(m, file, caption=caption, reply_markup=markup)
            if msg is None:
                msg = await self.bot.send_document(m, BufferedInputFile(data, filename=filename),
                                                   caption=caption, reply_markup=markup)
        except TelegramAPIError as exc:
            log.warning("Чек по счёту %s не дошёл продавцу %s: %s", invoice["id"], m, exc)
            db.delete_receipt(self.conn, rid)
            return None
        ref = ("photo:" + msg.photo[-1].file_id) if msg.photo else \
            ("doc:" + msg.document.file_id) if msg.document else "sent"
        db.set_receipt_file(self.conn, rid, ref)
        return rid

    async def billing_credit(self, merchant_id: int, row: dict, balance: int) -> None:
        lang = self._lang(merchant_id)
        if row["kind"] == "topup":
            text = t(lang, "billing_topup_msg", amount=format_amount(row["amount"]),
                     balance=billing.money(balance))
        else:
            note = f"\n📝 {row['note']}" if row.get("note") else ""
            sign = "+" if row["amount"] > 0 else ""
            text = t(lang, "billing_gift_msg", amount=sign + billing.money(row["amount"]), note=note,
                     balance=billing.money(balance))
        await self._send(merchant_id, text)

    async def billing_trial_over(self, merchant_id: int, st: billing.State) -> None:
        lang = self._lang(merchant_id)
        if st.blocked:
            after = t(lang, "trial_over_topup")
            markup = kb.topup_now(lang) if billing.topup_available(self.conn) else None
        else:
            after, markup = t(lang, "bal_enough", n=st.payments_left), None
        await self._send(merchant_id, t(lang, "trial_over_msg", fee=format_amount(st.fee),
                                        balance=billing.money(st.balance), next=after), markup)

    async def billing_low(self, merchant_id: int, st: billing.State) -> None:
        lang = self._lang(merchant_id)
        markup = kb.topup_now(lang) if billing.topup_available(self.conn) else None
        await self._send(merchant_id, t(lang, "low_balance_msg", balance=billing.money(st.balance),
                                        n=st.payments_left or 0), markup)


class PlainFallback(BaseRequestMiddleware):
    """Страховка: если Telegram не принял оформление сообщения, отправить его простым
    текстом. Сообщение об оплате важнее жирного шрифта."""

    async def __call__(self, make_request: Any, bot: Bot, method: Any) -> Any:
        try:
            return await make_request(bot, method)
        except TelegramBadRequest as exc:
            if "can't parse entities" not in str(exc).lower():
                raise
            fixed = {f: plain(v) for f in ("text", "caption")
                     if isinstance(v := getattr(method, f, None), str)}
            if not fixed:
                raise
            log.warning("Telegram не принял оформление, отправляю простым текстом: %s", exc)
            return await make_request(bot, method.model_copy(update={**fixed, "parse_mode": None}))


class UserTracker(BaseMiddleware):
    """Запоминает каждого, кто пишет боту: имя, @ник, когда был. Для рассылки."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    async def __call__(self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
                       event: TelegramObject, data: dict[str, Any]) -> Any:
        user = getattr(event, "from_user", None)
        if user is not None and not user.is_bot:
            try:
                db.touch_user(self.conn, user.id, user.full_name, user.username)
            except sqlite3.Error:
                log.exception("Не удалось запомнить пользователя %s", user.id)
        return await handler(event, data)


def build_dispatcher(**deps: Any) -> Dispatcher:
    """Собрать бота. deps: conn, config, box, listener, logins, service,
    broadcaster, bot_username."""
    global _admin_check
    from .admin import make_router

    conn, config = deps["conn"], deps["config"]
    _admin_check = lambda user_id: roles.is_admin(conn, config, user_id)  # noqa: E731

    dispatcher = Dispatcher()
    tracker = UserTracker(conn)
    dispatcher.message.outer_middleware(tracker)
    dispatcher.callback_query.outer_middleware(tracker)
    dispatcher.include_router(make_router())   # админка раньше: её состояния важнее
    dispatcher.include_router(router)
    for key, value in deps.items():
        dispatcher[key] = value
    return dispatcher
