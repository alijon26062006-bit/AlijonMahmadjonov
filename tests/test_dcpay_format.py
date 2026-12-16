"""Оформление сообщений: разметка Telegram (HTML), экранирование и цветные кнопки."""

from __future__ import annotations

import re
from html.parser import HTMLParser

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage, SendPhoto

from dcpay_server import db
from dcpay_server import keyboards as kb
from dcpay_server.bot import PlainFallback, pay_view
from dcpay_server.texts import STYLE, STYLED, TEXTS, Safe, esc, label, plain, t, tag
from test_dcpay_bot import ADMIN, BUYER, SELLER, build_env, make_invoice, onboard, web_receipt
from test_dcpay_server import credit

ALLOWED = {"b", "i", "u", "s", "code", "pre", "blockquote", "tg-spoiler", "a"}
NASTY = "<Обувь & Co>"


class Checker(HTMLParser):
    """Проверяет то же, что и Telegram: теги известны, закрыты и вложены по правилам."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.tags = [], []

    def handle_starttag(self, name, attrs):
        assert name in ALLOWED, f"тег <{name}> Telegram не знает"
        assert not {"code", "pre"} & set(self.stack), f"<{name}> внутри code/pre"
        if name in ("code", "pre"):
            assert set(self.stack) <= {"blockquote"}, f"<{name}> внутри {self.stack}"
        if name == "blockquote":
            assert "blockquote" not in self.stack, "цитата в цитате"
        self.stack.append(name)
        self.tags.append(name)

    def handle_endtag(self, name):
        assert self.stack and self.stack[-1] == name, f"</{name}> закрыт не по порядку: {self.stack}"
        self.stack.pop()


def check_html(text: str) -> list[str]:
    c = Checker()
    c.feed(text)
    c.close()
    assert not c.stack, f"не закрыты: {c.stack}"
    bare = re.sub(r"</?[a-z-]+(?: [a-z]+)?>|&(?:lt|gt|amp|quot);", "", text)
    assert "<" not in bare and ">" not in bare and "&" not in bare, f"неэкранированные символы: {text!r}"
    return c.tags


def fields(template: str) -> dict[str, str]:
    return {name: "X" for name in re.findall(r"\{(\w+)\}", template)}


# ── таблица оформления ──────────────────────────────────────────────────────

@pytest.mark.parametrize("key", sorted(TEXTS))
def test_every_text_is_valid_telegram_html_in_both_languages(key):
    kw = fields(TEXTS[key][0])
    ru, tg = check_html(t("ru", key, **kw)), check_html(t("tg", key, **kw))
    assert ru == tg                                   # оба языка оформлены одинаково


def test_style_keys_exist_and_buttons_stay_plain():
    assert set(STYLE) <= set(TEXTS)
    assert not [k for k in STYLE if k.startswith(("btn_", "st_", "led_"))]
    for key in TEXTS:
        if key.startswith("btn_"):
            assert STYLED[key] == TEXTS[key] or "&" in "".join(TEXTS[key])
    # всплывающие ответы — простой текст
    for key in ("lang_saved", "checking", "already_done", "saved", "api_key_off_done",
                "api_need_hook", "api_testing", "bot_description"):
        assert key not in STYLE


def test_main_screens_use_different_fonts():
    pay = t("ru", "pay_screen", shop="Обувь", note="", amount="50.01", card="4444 5555 6666 7777", left=15)
    assert "<code>50.01</code> TJS" in pay                       # сумма копируется нажатием
    assert "<code>4444 5555 6666 7777</code>" in pay             # и карта
    assert "<b>«Обувь»</b>" in pay and "<blockquote>⚠️" in pay
    assert t("ru", "welcome").startswith("<b>👋 Здравствуйте!</b>")
    assert "<code>dcp_x</code>" in t("tg", "api_key_created", api_key="dcp_x")
    assert plain(pay).count("50.01") == 2 and "<" not in plain(pay)


# ── экранирование ───────────────────────────────────────────────────────────

def test_user_text_cannot_break_markup():
    text = t("ru", "pay_screen", shop=NASTY, note="\n📝 <b>скидка</b> & подарок", amount="50",
             card="1", left=1)
    check_html(text)
    assert "&lt;Обувь &amp; Co&gt;" in text and "&lt;b&gt;скидка" in text
    assert NASTY in plain(text)
    assert label("ru", "btn_topup_amount", amount=NASTY) == f"💳 {NASTY} сомони"     # кнопки — как есть


def test_safe_strings_escape_what_is_added_to_them():
    head = t("ru", "saved")
    assert isinstance(head, Safe)
    both_sides = "<a> " + head + " <b>"
    assert isinstance(both_sides, Safe) and both_sides == "&lt;a&gt; ✅ Сохранено &lt;b&gt;"
    nested = t("ru", "support_line", contact=t("ru", "bal_trial", until="<1>"))
    assert nested.count("&lt;1&gt;") == 1 and "&amp;" not in nested          # не экранируется дважды
    assert Safe("\n").join([tag("b", "x&y"), "p<q"]) == "<b>x&amp;y</b>\np&lt;q"
    assert tag("blockquote expandable", "a") == "<blockquote expandable>a</blockquote>"
    assert esc(5) == "5" and esc(head) is head


# ── страховка: Telegram не принял разметку ──────────────────────────────────

async def test_plain_fallback_resends_without_markup():
    calls = []

    async def make_request(bot, method):
        calls.append(method)
        if len(calls) == 1:
            raise TelegramBadRequest(method=method, message="Bad Request: can't parse entities: bla")
        return "ok"

    method = SendMessage(chat_id=1, text="<b>Оплачено</b> &lt;3")
    assert await PlainFallback()(make_request, None, method) == "ok"
    assert calls[1].text == "Оплачено <3" and calls[1].parse_mode is None

    async def other_error(bot, method):
        raise TelegramBadRequest(method=method, message="Bad Request: chat not found")

    with pytest.raises(TelegramBadRequest):
        await PlainFallback()(other_error, None, method)


# ── бот целиком: всё, что уходит в Telegram, — правильный HTML ──────────────

@pytest.fixture
def env(tmp_path):
    yield from build_env(tmp_path)


async def test_every_sent_message_is_valid_html_even_with_nasty_names(env):
    await onboard(env)
    db.update_merchant(env.conn, SELLER, shop_name=NASTY)
    db.set_setting(env.conn, "support", "<support&co>")
    for text in ("⚙️ Настройки", "💰 Баланс", "❓ Помощь", "/api"):
        await env.say(SELLER, text)
    await env.press(SELLER, "api:new!")
    inv, token = await make_invoice(env, "50 сумка <1> & 2")
    env.conn.execute("UPDATE invoices SET order_id='<A&1>' WHERE id=?", (inv["id"],))
    await env.say(SELLER, "📋 Мои счета")
    await env.press(SELLER, "inv:1")

    await env.say(BUYER, f"/start pay_{token}")
    rid = await web_receipt(env, inv)
    await env.press(SELLER, f"rc:ok:{rid}")

    _, token2 = await make_invoice(env, "70")
    amount = db.get_invoice(env.conn, 2)["amount"]
    await env.service.on_bank_message(SELLER, 200, credit(f"{amount / 100:.2f}"), db.utcnow())
    await env.service.on_bank_message(SELLER, 201, credit("3.33"), db.utcnow())      # счёта нет

    db.touch_user(env.conn, SELLER, "<i>Имя & Ко", "nick")
    db.add_ledger(env.conn, SELLER, "gift", 500, note="<бонус>")
    for data in ("adm:home", "adm:st", "adm:ml:0", f"adm:m:{SELLER}", f"adm:mi:{SELLER}", "adm:inv",
                 "adm:pay", "adm:ad", "adm:sv", "adm:bl", "adm:bc"):
        await env.press(ADMIN, data)
    await env.say(SELLER, "/balance")

    sent = [x for chat in (SELLER, BUYER, ADMIN) for x in env.rec.html_to(chat) if x]
    assert len(sent) > 40
    for text in sent:
        check_html(text)
    assert any("&lt;A&amp;1&gt;" in x for x in env.rec.html_to(SELLER))
    assert any("<i>Имя & Ко" in plain(x) for x in env.rec.html_to(ADMIN))
    receipt = env.rec.of(SendPhoto, SELLER)[0].caption
    assert receipt.startswith("<b>📎") and "сумка &lt;1&gt; &amp; 2" in receipt


async def test_topup_screen_has_copyable_amount_and_card(env):
    await onboard(env)
    db.update_merchant(env.conn, SELLER, shop_name="Сервис")
    inv = db.create_invoice(env.conn, SELLER, 5000, source="topup")
    text, _ = pay_view("ru", inv, db.get_merchant(env.conn, SELLER), db.utcnow())
    assert "<code>50.00</code> TJS" in text and "<code>4444 5555 6666 7777</code>" in text


# ── цветные кнопки ──────────────────────────────────────────────────────────

def test_button_colors():
    menu = kb.main_menu("ru")
    assert menu.keyboard[0][0].style == "primary" and menu.keyboard[1][0].style is None
    assert kb.cancel_only("tg").keyboard[0][0].style == "danger"
    accept, reject = (row[0] for row in kb.receipt_decision("ru", 1).inline_keyboard)
    assert (accept.style, reject.style) == ("success", "danger")
    card = kb.invoice_card("ru", {"id": 1, "status": "open", "amount": 5000}, "https://pay.tj/pay/x")
    assert [row[0].style for row in card.inline_keyboard] == ["success", "danger", None, None]
    assert {b.style for row in kb.balance_screen("ru", (1000, 2000), True).inline_keyboard[:1] for b in row} \
        == {"primary"}
    assert set(kb.BUTTON_STYLE.values()) <= {"primary", "success", "danger"}
    assert set(kb.BUTTON_STYLE) <= set(TEXTS)

