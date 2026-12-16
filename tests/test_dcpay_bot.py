"""Сквозная проверка бота оплаты через настоящий Dispatcher aiogram.

Telegram подделан: всё, что бот «отправляет», складывается в список.
Сценарии повторяют живых людей: продавец настраивается и подключает банк,
создаёт счёт, покупатель открывает ссылку, банк присылает уведомление.
"""

import importlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import (
    CopyMessage,
    DeleteMessage,
    EditMessageCaption,
    EditMessageText,
    SendDocument,
    SendMessage,
    SendPhoto,
)
from aiogram.types import CallbackQuery, Chat, Contact, Message, PhotoSize, Update, User

from dcpay_server import db, login, service
from dcpay_server.broadcast import Broadcaster
from dcpay_server.crypto import SessionBox
from dcpay_server.listener import Listener
from dcpay_server.objects import Links
from dcpay_server.texts import plain
from dcpay.amounts import parse_price
from dcpay_server.webhooks import Webhooks
from test_dcpay_server import BANK_ID, FakeTg, credit

TOKEN = "42:TESTTESTTESTTESTTESTTESTTESTTESTTEST"
ADMIN = 7000      # владелец бота
SELLER = 7001
BUYER = 7002
GONE = 7005       # остановил бота — Telegram отвечает «Forbidden»
UTC = timezone.utc


class Recorder:
    def __init__(self):
        self.sent = []
        self.forbidden = {GONE}

    async def __call__(self, bot, method, timeout=None):
        if getattr(method, "chat_id", None) in self.forbidden:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
        self.sent.append(method)
        chat_id = getattr(method, "chat_id", None) or SELLER
        extra = {}
        if isinstance(method, SendPhoto):
            extra["photo"] = [PhotoSize(file_id=f"tg-photo-{len(self.sent)}", file_unique_id="p",
                                        width=10, height=10)]
        return Message(message_id=len(self.sent) + 1000, date=datetime.now(),
                       chat=Chat(id=chat_id, type="private"),
                       text=getattr(method, "text", None), **extra).as_(bot)

    async def close(self):
        pass

    def html_to(self, chat_id):
        """Сообщения как их получает Telegram — с тегами оформления."""
        out = []
        for m in self.sent:
            if getattr(m, "chat_id", None) != chat_id:
                continue
            if isinstance(m, (SendMessage, EditMessageText)):
                out.append(m.text)
            elif isinstance(m, (SendPhoto, SendDocument, EditMessageCaption)):
                out.append(m.caption)
            elif isinstance(m, CopyMessage):
                out.append(f"<копия {m.from_chat_id}:{m.message_id}>")
        return out

    def texts_to(self, chat_id):
        """Сообщения как их видит человек — без тегов."""
        return [plain(x) if x else x for x in self.html_to(chat_id)]

    def of(self, kind, chat_id=None):
        return [m for m in self.sent if isinstance(m, kind)
                and (chat_id is None or getattr(m, "chat_id", None) == chat_id)]

    def last(self, chat_id):
        return self.texts_to(chat_id)[-1]

    def last_markup(self, chat_id):
        for m in reversed(self.sent):
            if getattr(m, "chat_id", None) == chat_id and getattr(m, "reply_markup", None):
                return m.reply_markup
        return None


class Env:
    def __init__(self, dispatcher, bot, rec, conn, tg, listener, svc, broadcaster, config, hooks):
        self.dp, self.bot, self.rec, self.conn = dispatcher, bot, rec, conn
        self.tg, self.listener, self.service = tg, listener, svc
        self.broadcaster, self.config, self.hooks = broadcaster, config, hooks
        self._n = 0

    def _id(self):
        self._n += 1
        return self._n

    async def say(self, user_id, text=None, **extra):
        n = self._id()
        extra.setdefault("message_id", n)
        msg = Message(date=datetime.now(), chat=Chat(id=user_id, type="private"),
                      from_user=User(id=user_id, is_bot=False, first_name="Тест",
                                     language_code=extra.pop("language_code", "ru")),
                      text=text, **extra)
        await self.dp.feed_update(self.bot, Update(update_id=n, message=msg))

    async def press(self, user_id, data):
        n = self._id()
        msg = Message(message_id=500, date=datetime.now(), chat=Chat(id=user_id, type="private"),
                      text="…", caption="чек")
        cbq = CallbackQuery(id=str(n), from_user=User(id=user_id, is_bot=False, first_name="Тест"),
                            chat_instance="ci", data=data, message=msg)
        await self.dp.feed_update(self.bot, Update(update_id=n, callback_query=cbq))


def build_env(tmp_path):
    """Собирает бота с фейковым Telegram. Генератор: после yield закрывает базу."""
    from dcpay_server import bot as bot_module

    bot_module = importlib.reload(bot_module)      # роутер aiogram — один на Dispatcher
    conn = db.connect(tmp_path / "pay.db")
    box = SessionBox(SessionBox.new_key())
    rec = Recorder()
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    bot.session = rec

    tg = {"client": FakeTg()}
    notifier = bot_module.BotNotifier(bot, conn)
    svc = service.Service(conn, notifier)
    listener = Listener(conn, box, svc.on_bank_message, notifier.lost, lambda s: tg["client"])
    logins = login.LoginManager(lambda: tg["client"])
    config = SimpleNamespace(bank_bot="dc_next_bot", max_amount=50_000_00, owner_id=ADMIN,
                             admin_ids=frozenset(), root_admins=frozenset({ADMIN}), data_dir=tmp_path,
                             public_url="https://pay.example.tj", webhook_allow_private=True)
    broadcaster = Broadcaster(bot, conn)
    hooks = Webhooks(conn, Links("PayTestBot", config.public_url), allow_private=True,
                     on_trouble=notifier.webhook_trouble)
    dispatcher = bot_module.build_dispatcher(conn=conn, config=config, box=box, listener=listener,
                                             logins=logins, service=svc, broadcaster=broadcaster,
                                             webhooks=hooks, bot_username="PayTestBot")
    yield Env(dispatcher, bot, rec, conn, tg, listener, svc, broadcaster, config, hooks)
    conn.close()


@pytest.fixture
def env(tmp_path):
    yield from build_env(tmp_path)


async def onboard(env, lang="ru", password=None):
    """Продавец проходит всю настройку и подключает банк."""
    env.tg["client"] = FakeTg(password=password, history=(100,))
    await env.say(SELLER, "/start")
    await env.press(SELLER, f"lang:{lang}")
    await env.say(SELLER, "Обувь Алиджон")
    await env.say(SELLER, "4444 5555 6666 7777")
    await env.say(SELLER, contact=Contact(phone_number="992931234567", first_name="A", user_id=SELLER))
    for d in "12345":
        await env.press(SELLER, f"kp:{d}")
    if password:
        await env.say(SELLER, password)


async def make_invoice(env, text="50"):
    """Счёт, как его создаёт сайт продавца через API (в боте счета не создаются)."""
    price, note = parse_price(text)
    inv = db.create_invoice(env.conn, SELLER, price, note=note, source="api")
    return inv, inv["token"]


PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


async def web_receipt(env, inv):
    """Покупатель прислал чек на странице оплаты (или сайт продавца — через API)."""
    return await env.service.notifier.web_receipt(db.get_invoice(env.conn, inv["id"]), PNG,
                                                  "receipt.png", False)


# ── продавец ─────────────────────────────────────────────────────────────────

async def test_seller_setup_in_russian_ends_with_bank_connected(env):
    await onboard(env)
    texts = env.rec.texts_to(SELLER)
    assert "Выберите язык" in texts[0]
    assert any("Шаг 1 из 3" in t for t in texts)
    assert any("Шаг 2 из 3" in t for t in texts)
    assert any("Шаг 3 из 3" in t and "@dc_next_bot" in t for t in texts)
    assert any("Нажимайте цифры кода кнопками" in t for t in texts)
    assert "Уведомления банка подключены" in env.rec.last(SELLER)

    acc = db.get_account(env.conn, SELLER)
    assert acc["status"] == "active" and acc["bank_chat_id"] == BANK_ID
    assert acc["last_message_id"] == 100            # старые уведомления не считаются оплатой
    assert b"SESSION" not in acc["session_enc"]     # сессия зашифрована
    assert env.listener.connected == 1


async def test_seller_setup_in_tajik(env):
    await onboard(env, lang="tg")
    texts = env.rec.texts_to(SELLER)
    assert any("Қадами 1 аз 3" in t for t in texts)
    assert "Огоҳиномаҳои бонк пайваст шуданд" in env.rec.last(SELLER)
    menu = env.rec.last_markup(SELLER)
    assert menu.keyboard[0][0].text == "🔌 Пайвасти сайт / бот"


async def test_cloud_password_is_deleted_from_chat(env):
    await onboard(env, password="мойпароль")
    deleted = [m for m in env.rec.sent if isinstance(m, DeleteMessage)]
    assert deleted, "сообщение с паролем должно быть удалено"
    assert not any("мойпароль" in (t or "") for t in env.rec.texts_to(SELLER))
    assert db.get_account(env.conn, SELLER)["status"] == "active"


async def test_code_typed_as_text_is_deleted_with_warning(env):
    env.tg["client"] = FakeTg()
    await env.say(SELLER, "/start")
    await env.press(SELLER, "lang:ru")
    await env.say(SELLER, "Обувь")
    await env.say(SELLER, "4444555566667777")
    await env.say(SELLER, "+992 93 123 45 67")
    await env.say(SELLER, "12345")
    assert any(isinstance(m, DeleteMessage) for m in env.rec.sent)
    assert "кнопками" in env.rec.last(SELLER)


async def test_no_bank_chat_shows_how_to_start_bank_bot_then_check_again(env):
    env.tg["client"] = FakeTg(history=())          # с ботом банка ещё не общался
    await env.say(SELLER, "/start")
    await env.press(SELLER, "lang:ru")
    await env.say(SELLER, "Обувь")
    await env.say(SELLER, "4444555566667777")
    await env.say(SELLER, "+992931234567")
    for d in "12345":
        await env.press(SELLER, f"kp:{d}")
    assert "Откройте @dc_next_bot" in env.rec.last(SELLER)
    assert db.get_account(env.conn, SELLER)["status"] == "no_chat"

    env.tg["client"] = FakeTg(history=(300,))      # нажал «Старт» у бота банка
    await env.press(SELLER, "bank:check")
    assert "подключены" in env.rec.last(SELLER)
    acc = db.get_account(env.conn, SELLER)
    assert acc["status"] == "active" and acc["last_message_id"] == 300


async def test_wrong_code_lets_you_try_again(env):
    env.tg["client"] = FakeTg(code="55555")
    await env.say(SELLER, "/start")
    await env.press(SELLER, "lang:ru")
    await env.say(SELLER, "Обувь")
    await env.say(SELLER, "4444555566667777")
    await env.say(SELLER, "+992931234567")
    for d in "12345":
        await env.press(SELLER, f"kp:{d}")
    assert "Код неверный" in env.rec.last(SELLER)
    for d in "55555":
        await env.press(SELLER, f"kp:{d}")
    assert "подключены" in env.rec.last(SELLER)


async def test_bad_card_and_name_are_explained(env):
    await env.say(SELLER, "/start")
    await env.press(SELLER, "lang:ru")
    await env.say(SELLER, "x")
    assert "от 2 до 40" in env.rec.last(SELLER)
    await env.say(SELLER, "Обувь")
    await env.say(SELLER, "1234")
    assert "16 цифр" in env.rec.last(SELLER)


async def test_bot_does_not_create_invoices(env):
    await onboard(env)
    menu = [b.text for row in env.rec.last_markup(SELLER).keyboard for b in row]
    assert "🔌 Подключить сайт / бот" in menu and "🧾 Новый счёт" not in menu
    assert "Подключить сайт / бот" in env.rec.last(SELLER)          # после подключения банка

    await env.say(SELLER, "🧾 Новый счёт")                           # кнопка из старого меню
    texts = env.rec.texts_to(SELLER)
    assert "больше не создаются" in texts[-2] and "Подключить сайт / бот" in texts[-1]
    await env.say(SELLER, "50")
    assert env.conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0] == 0

    await env.say(SELLER, "🔌 Подключить сайт / бот")
    assert "Создать ключ" in str(env.rec.last_markup(SELLER))


# ── оплата: на сайте продавца, бот только сообщает ──────────────────────────

async def test_bank_notification_pays_api_invoice_and_tells_seller(env):
    await onboard(env)
    inv, token = await make_invoice(env, "50")
    client = env.tg["client"]
    client.history.append(101)
    msg = SimpleNamespace(id=101, out=False, fwd_from=None, sender_id=BANK_ID,
                          message=credit("50.00", code="X1"), date=datetime.now(UTC))
    await env.listener._handle(SELLER, msg)

    assert "💰 Оплачено!" in env.rec.last(SELLER)
    assert "9921022***8383" in env.rec.last(SELLER)
    assert env.rec.texts_to(BUYER) == []                             # покупатель не в боте
    inv = db.get_invoice_by_token(env.conn, token)
    assert inv["status"] == "paid" and inv["paid_by"] == "auto"


async def test_old_bot_link_sends_buyer_to_payment_page(env):
    await onboard(env)
    inv, token = await make_invoice(env, "20")
    await env.say(BUYER, f"/start pay_{token}")
    assert "оплачивается на странице магазина" in env.rec.last(BUYER)
    button = env.rec.last_markup(BUYER).inline_keyboard[0][0]
    assert button.url == f"https://pay.example.tj/pay/{token}"
    assert db.get_invoice(env.conn, inv["id"])["buyer_id"] is None

    tajik = BUYER + 50
    await env.say(tajik, f"/start pay_{token}", language_code="tg")
    assert "саҳифаи мағоза" in env.rec.last(tajik)
    await env.press(tajik, f"pay:rcpt:{inv['id']}")                 # старые кнопки не работают
    await env.press(tajik, f"pay:ref:{inv['id']}")
    assert len(env.rec.texts_to(tajik)) == 1


async def test_unknown_link_is_explained(env):
    await env.say(BUYER, "/start pay_nosuchtoken")
    assert "Счёт не найден" in env.rec.last(BUYER)


async def test_web_receipt_goes_to_seller_and_is_accepted(env):
    await onboard(env)
    inv, _ = await make_invoice(env, "70 сумка")
    rid = await web_receipt(env, inv)
    photo = [m for m in env.rec.sent if isinstance(m, SendPhoto)][-1]
    assert photo.chat_id == SELLER and "Покупатель прислал чек" in plain(photo.caption)
    assert "Чек прислали с сайта" in plain(photo.caption) and "70.00 TJS" in plain(photo.caption)
    assert db.get_receipt(env.conn, rid)["file_id"].startswith("photo:tg-photo-")
    assert [b.callback_data for row in photo.reply_markup.inline_keyboard for b in row] == \
        [f"rc:ok:{rid}", f"rc:no:{rid}"]

    await env.press(SELLER, f"rc:ok:{rid}")
    assert db.get_invoice(env.conn, inv["id"])["status"] == "paid"
    assert db.get_invoice(env.conn, inv["id"])["paid_by"] == "receipt"
    assert db.get_receipt(env.conn, rid)["status"] == "accepted"
    await env.press(SELLER, f"rc:ok:{rid}")                          # повторное нажатие ничего не ломает
    assert env.rec.texts_to(0) == []                                  # «покупателю 0» ничего не шлём


async def test_web_receipt_rejected(env):
    await onboard(env)
    inv, _ = await make_invoice(env, "70")
    rid = await web_receipt(env, inv)
    await env.press(SELLER, f"rc:no:{rid}")
    assert db.get_invoice(env.conn, inv["id"])["status"] == "open"
    assert db.get_receipt(env.conn, rid)["status"] == "rejected"
    assert "Отклонено" in env.rec.last(SELLER)


async def test_web_receipt_pdf_is_sent_as_document(env):
    await onboard(env)
    inv, _ = await make_invoice(env, "70")
    rid = await env.service.notifier.web_receipt(inv, b"%PDF-1.4 ...", "receipt.pdf", True)
    doc = [m for m in env.rec.sent if isinstance(m, SendDocument)][-1]
    assert doc.chat_id == SELLER and rid


async def test_web_receipt_not_delivered_is_forgotten(env):
    await onboard(env)
    inv, _ = await make_invoice(env, "70")
    env.rec.forbidden.add(SELLER)
    assert await web_receipt(env, inv) is None
    assert db.last_receipt(env.conn, inv["id"]) is None


async def test_stranger_cannot_accept_someone_elses_receipt(env):
    await onboard(env)
    inv, _ = await make_invoice(env, "70")
    rid = await web_receipt(env, inv)
    await env.press(BUYER, f"rc:ok:{rid}")
    assert db.get_invoice(env.conn, inv["id"])["status"] == "open"


async def test_seller_marks_paid_and_cancels_from_list(env):
    await onboard(env)
    i1, _ = await make_invoice(env, "10")
    i2, _ = await make_invoice(env, "20")
    await env.say(SELLER, "📋 Мои счета")
    assert "Последние счета" in env.rec.last(SELLER)
    await env.press(SELLER, f"inv:{i1['id']}")
    assert "через API" in env.rec.last(SELLER)
    page = [b.url for row in env.rec.last_markup(SELLER).inline_keyboard for b in row if b.url]
    assert page == [f"https://pay.example.tj/pay/{i1['token']}"]
    await env.press(SELLER, f"invpaid:{i1['id']}")
    await env.press(SELLER, f"invcancel:{i2['id']}")
    assert db.get_invoice(env.conn, i1["id"])["paid_by"] == "manual"
    assert db.get_invoice(env.conn, i2["id"])["status"] == "cancelled"
    await env.press(BUYER, f"invpaid:{i2['id']}")    # чужой не может
    assert db.get_invoice(env.conn, i2["id"])["status"] == "cancelled"


async def test_unmatched_money_is_reported_to_seller(env):
    await onboard(env)
    msg = SimpleNamespace(id=150, out=False, fwd_from=None, sender_id=BANK_ID,
                          message=credit("33.00", code="Z"), date=datetime.now(UTC))
    await env.listener._handle(SELLER, msg)
    assert "Пришло 33.00 TJS" in env.rec.last(SELLER)


async def test_expired_api_invoice_sends_nothing_to_telegram(env):
    await onboard(env)
    await make_invoice(env, "15")
    before = len(env.rec.sent)
    env.service.clock = lambda: datetime.now(UTC) + timedelta(hours=1)
    await env.service.tick()
    assert len(env.rec.sent) == before


# ── настройки ────────────────────────────────────────────────────────────────

async def test_settings_change_time_round_and_language(env):
    await onboard(env)
    await env.say(SELLER, "⚙️ Настройки")
    assert "Обувь Алиджон" in env.rec.last(SELLER) and "4444 •••• •••• 7777" in env.rec.last(SELLER)
    await env.press(SELLER, "time:30")
    await env.press(SELLER, "round:0")
    m = db.get_merchant(env.conn, SELLER)
    assert m["lifetime_min"] == 30 and m["allow_round"] == 0
    inv, _ = await make_invoice(env, "50")
    assert inv["amount"] == 5001
    created, expires = (datetime.fromisoformat(inv[k]) for k in ("created_at", "expires_at"))
    assert expires - created == timedelta(minutes=30)

    await env.press(SELLER, "lang:tg")
    await env.say(SELLER, "⚙️ Танзимот")
    assert "Мағоза" in env.rec.last(SELLER)


async def test_disconnect_logs_out_of_sellers_telegram(env):
    await onboard(env)
    client = env.tg["client"]
    await env.press(SELLER, "bank:off")
    assert "Точно отключить" in env.rec.last(SELLER)
    await env.press(SELLER, "bank:off!")
    assert client.logged_out
    assert db.get_account(env.conn, SELLER) is None
    assert env.listener.connected == 0


async def test_cancel_returns_to_menu(env):
    await onboard(env)
    await env.press(SELLER, "set:name")
    await env.say(SELLER, "↩️ Отмена")
    assert env.rec.last(SELLER) == "Отменено."
    await env.say(SELLER, "Новое имя")               # уже не ждём название
    assert "Выберите действие" in env.rec.last(SELLER)
    assert db.get_merchant(env.conn, SELLER)["shop_name"] == "Обувь Алиджон"


async def test_admin_panel_only_for_admin(env):
    await onboard(env)
    await env.say(ADMIN, "/admin")
    assert "Продавцов: 1" in env.rec.last(ADMIN)
    await env.say(SELLER, "/admin")                  # продавец — не админ
    assert "Админ-панель" not in env.rec.last(SELLER)
    menu = env.rec.last_markup(SELLER)
    assert all(b.text != "🛠 Админ-панель" for row in menu.keyboard for b in row)
