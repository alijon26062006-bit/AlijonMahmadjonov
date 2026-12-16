"""Кнопки бота. Все подписи берутся из texts на языке пользователя."""

from __future__ import annotations

from urllib.parse import quote

from aiogram.types import (
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from dcpay.amounts import format_amount

from .texts import BANK_BOT, label


# Цвет кнопки (Telegram: primary — синяя, success — зелёная, danger — красная).
# Старые приложения Telegram цвет просто не показывают.
BUTTON_STYLE = {
    "btn_new_invoice": "primary", "btn_send_phone": "primary", "btn_cancel": "danger",
    "btn_check_again": "primary", "btn_share": "primary",
    "btn_mark_paid": "success", "btn_cancel_invoice": "danger",
    "btn_accept": "success", "btn_reject": "danger",
    "btn_copy_amount": "primary", "btn_copy_card": "primary",
    "btn_connect": "success", "btn_reconnect": "primary",
    "btn_disconnect": "danger", "btn_yes_disconnect": "danger",
    "btn_topup_amount": "primary", "btn_topup_now": "success",
    "btn_api_create": "success", "btn_api_off": "danger",
    "btn_yes_new": "success", "btn_yes_off": "danger", "btn_copy_key": "primary",
}


def _ib(text: str, data: str, style: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data, style=style)


def _tb(lang: str, key: str, data: str, **kw: object) -> InlineKeyboardButton:
    """Кнопка с подписью по ключу и цветом из BUTTON_STYLE."""
    return _ib(label(lang, key, **kw), data, BUTTON_STYLE.get(key))


def _rb(lang: str, key: str, **extra: object) -> KeyboardButton:
    return KeyboardButton(text=label(lang, key), style=BUTTON_STYLE.get(key), **extra)


def lang_choice(prefix: str = "lang") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        _ib(label("ru", "btn_ru"), f"{prefix}:ru"),
        _ib(label("tg", "btn_tg"), f"{prefix}:tg"),
    ]])


ADMIN_BUTTON = "🛠 Админ-панель"


def main_menu(lang: str, admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [_rb(lang, "btn_new_invoice")],
        [_rb(lang, "btn_invoices"), _rb(lang, "btn_settings")],
        [_rb(lang, "btn_balance"), _rb(lang, "btn_help")],
    ]
    if admin:
        rows.append([KeyboardButton(text=ADMIN_BUTTON)])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        is_persistent=True,
    )


def cancel_only(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[_rb(lang, "btn_cancel")]],
                               resize_keyboard=True)


def share_phone(lang: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [_rb(lang, "btn_send_phone", request_contact=True)],
            [_rb(lang, "btn_cancel")],
        ],
        resize_keyboard=True,
    )


def code_pad(lang: str) -> InlineKeyboardMarkup:
    """Клавиатура для кода: цифры нажимаются кнопками, код не уходит сообщением."""
    rows = [[_ib(d, f"kp:{d}") for d in row] for row in ("123", "456", "789")]
    rows.append([_ib("⌫", "kp:del"), _ib("0", "kp:0"), _ib("✅", "kp:ok", "success")])
    rows.append([_tb(lang, "btn_resend", "kp:resend"), _tb(lang, "btn_cancel", "kp:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def resend_only(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_tb(lang, "btn_resend", "kp:resend"), _tb(lang, "btn_cancel", "kp:cancel")],
    ])


def no_bank_chat(lang: str, bank_bot: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label(lang, "btn_open_bank_bot"), url=f"https://t.me/{bank_bot}")],
        [_tb(lang, "btn_check_again", "bank:check")],
    ])


def invoice_link(bot_username: str, token: str) -> str:
    return f"https://t.me/{bot_username}?start=pay_{token}"


def share_button(lang: str, link: str, amount: int, shop: str) -> InlineKeyboardButton:
    text = label(lang, "share_text", amount=format_amount(amount), shop=shop)
    url = f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(text, safe='')}"
    return InlineKeyboardButton(text=label(lang, "btn_share"), style=BUTTON_STYLE.get("btn_share"), url=url)


def invoice_created(lang: str, link: str, amount: int, shop: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[share_button(lang, link, amount, shop)]])


STATUS_ICON = {"open": "⏳", "expired": "⌛", "closed": "⌛", "paid": "✅", "cancelled": "❌"}


def invoices_list(invoices: list[dict]) -> InlineKeyboardMarkup:
    rows = [[_ib(f"{STATUS_ICON.get(inv['status'], '•')} №{inv['id']} · {format_amount(inv['amount'])} TJS"
                 + (f" · {inv['note'][:18]}" if inv.get("note") else ""),
                 f"inv:{inv['id']}")] for inv in invoices]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def invoice_card(lang: str, invoice: dict, link: str, shop: str) -> InlineKeyboardMarkup:
    rows = []
    if invoice["status"] in ("open", "expired", "closed"):
        rows.append([_tb(lang, "btn_mark_paid", f"invpaid:{invoice['id']}")])
        rows.append([_tb(lang, "btn_cancel_invoice", f"invcancel:{invoice['id']}")])
    if invoice["status"] == "open":
        rows.append([share_button(lang, link, invoice["amount"], shop)])
    rows.append([_tb(lang, "btn_back", "inv:list")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pay_screen(lang: str, invoice: dict, card: str) -> InlineKeyboardMarkup:
    """Экран покупателя: копировать сумму и карту, чек, язык."""
    other = "tg" if lang == "ru" else "ru"
    rows = []
    if invoice["status"] == "open":
        rows.append([InlineKeyboardButton(text=label(lang, "btn_copy_amount"), style=BUTTON_STYLE.get("btn_copy_amount"),
                                          copy_text=CopyTextButton(text=format_amount(invoice["amount"])))])
        rows.append([InlineKeyboardButton(text=label(lang, "btn_copy_card"), style=BUTTON_STYLE.get("btn_copy_card"),
                                          copy_text=CopyTextButton(text=card))])
    if invoice["status"] in ("open", "expired", "closed"):
        rows.append([_tb(lang, "btn_send_receipt", f"pay:rcpt:{invoice['id']}")])
    bottom = [_ib(label(other, f"btn_{other}"), f"pay:lang:{invoice['id']}:{other}")]
    if invoice["status"] == "open":
        bottom.insert(0, _tb(lang, "btn_refresh", f"pay:ref:{invoice['id']}"))
    rows.append(bottom)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def receipt_decision(lang: str, receipt_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_tb(lang, "btn_accept", f"rc:ok:{receipt_id}")],
        [_tb(lang, "btn_reject", f"rc:no:{receipt_id}")],
    ])


def settings(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_tb(lang, "btn_set_name", "set:name"), _tb(lang, "btn_set_card", "set:card")],
        [_tb(lang, "btn_set_bank", "set:bank"), _tb(lang, "btn_set_time", "set:time")],
        [_tb(lang, "btn_set_round", "set:round"), _tb(lang, "btn_set_lang", "set:lang")],
        [_tb(lang, "btn_set_api", "api:show")],
    ])


def balance_screen(lang: str, choices: tuple[int, ...], can_topup: bool) -> InlineKeyboardMarkup | None:
    if not can_topup:
        return None
    btns = [_tb(lang, "btn_topup_amount", f"bal:top:{c}", amount=format_amount(c).removesuffix(".00"))
            for c in choices]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([_tb(lang, "btn_topup_other", "bal:other")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def topup_now(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_tb(lang, "btn_topup_now", "bal:show")]])


def api_screen(lang: str, *, has_key: bool, has_hook: bool, docs_url: str | None) -> InlineKeyboardMarkup:
    rows = [[_tb(lang, "btn_api_new", "api:new")] if has_key
            else [_tb(lang, "btn_api_create", "api:new!")]]
    rows.append([_tb(lang, "btn_api_hook", "api:hook")])
    if has_hook:
        rows.append([_tb(lang, "btn_api_test", "api:test"), _tb(lang, "btn_api_secret", "api:secret")])
    if docs_url:
        rows.append([InlineKeyboardButton(text=label(lang, "btn_api_docs"), url=docs_url)])
    if has_key:
        rows.append([_tb(lang, "btn_api_off", "api:off")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def api_confirm(lang: str, action: str) -> InlineKeyboardMarkup:
    yes = "btn_yes_new" if action == "new" else "btn_yes_off"
    return InlineKeyboardMarkup(inline_keyboard=[[
        _tb(lang, yes, f"api:{action}!"), _tb(lang, "btn_no", "api:show"),
    ]])


def copy_value(lang: str, value: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=label(lang, "btn_copy_key"), style=BUTTON_STYLE.get("btn_copy_key"),
                             copy_text=CopyTextButton(text=value)),
    ]])


def lifetimes(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib(label(lang, "min", n=n), f"time:{n}") for n in (10, 15, 30, 60)],
    ])


def yes_no_round(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        _tb(lang, "btn_yes", "round:1"), _tb(lang, "btn_no", "round:0"),
    ]])


def bank_menu(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_tb(lang, "btn_reconnect", "bank:re")],
        [_tb(lang, "btn_disconnect", "bank:off")],
    ])


def confirm_disconnect(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        _tb(lang, "btn_yes_disconnect", "bank:off!"), _tb(lang, "btn_no", "bank:keep"),
    ]])


def connect_bank(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_tb(lang, "btn_connect", "bank:re")]])


__all__ = ["BANK_BOT"]
