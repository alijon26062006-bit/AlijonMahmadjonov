"""Бот оплаты: база, сверка, вход в Telegram, слушатель, тексты."""

import re
import string
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from telethon import errors

from dcpay import matcher, parser
from dcpay.amounts import MAX_TAIL, NoFreeAmount, parse_price
from dcpay_server import db, login, service
from dcpay_server.crypto import SessionBox
from dcpay_server.listener import Listener, is_dead_session_error
from dcpay_server.texts import TEXTS, t

UTC = timezone.utc
T0 = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
SHOP = 111
BANK_ID = 5_000_000


def credit(amount: str, *, code="1", fee="0.00", currency="TJS"):
    credited = f"{float(amount) - float(fee):.2f}"
    return (f"Zachislenie\nSumma {amount} {currency}\nKomis {fee} {currency}\n"
            f"Zachislenie {credited} {currency}\nData 15:00 16.12.26\n"
            f"Otpravitel 9921022***8383\nKod {code}\nKarta 4713380000001234\nBalans 1.00 TJS")


@pytest.fixture
def pconn(tmp_path):
    conn = db.connect(tmp_path / "pay.db")
    db.ensure_merchant(conn, SHOP, now=T0)
    db.update_merchant(conn, SHOP, shop_name="Обувь", card_number="4444555566667777")
    yield conn
    conn.close()


# ── тексты ───────────────────────────────────────────────────────────────────

def _fields(s: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(s) if f}


@pytest.mark.parametrize("key", sorted(TEXTS))
def test_every_text_has_both_languages_with_same_placeholders(key):
    ru, tg = TEXTS[key]
    assert ru.strip() and tg.strip()
    assert _fields(ru) == _fields(tg), key


def test_tajik_texts_are_really_tajik():
    """Таджикский текст не должен оказаться русским по ошибке копирования."""
    same = [k for k, (ru, tg) in TEXTS.items()
            if ru == tg and not k.startswith(("btn_ru", "btn_tg", "choose_lang"))]
    assert same == []
    assert any(ch in "ҳқғҷӯӣ" for ch in TEXTS["welcome"][1])


def test_text_lookup_defaults_to_russian():
    assert t(None, "btn_help") == "❓ Помощь"
    assert t("tg", "btn_help") == "❓ Кумак"


# ── сумма от продавца ────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw, expected", [
    ("50", (5000, "")),
    ("120.50 сумка", (12050, "сумка")),
    ("1 000,5", (100050, "")),
    ("5,01", (501, "")),
    ("50 туфли женские", (5000, "туфли женские")),
])
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


@pytest.mark.parametrize("raw", ["", "0", "abc", "12.345", "сумка 50"])
def test_parse_price_rejects(raw):
    assert parse_price(raw) is None


# ── счета и уникальные суммы ─────────────────────────────────────────────────

def test_invoices_get_unique_kopecks_and_reuse_freed_amount(pconn):
    a = db.create_invoice(pconn, SHOP, 5000, now=T0)
    b = db.create_invoice(pconn, SHOP, 5000, now=T0)
    c = db.create_invoice(pconn, SHOP, 5000, now=T0)
    assert [a["amount"], b["amount"], c["amount"]] == [5000, 5001, 5002]

    assert db.mark_paid(pconn, a["id"], by="auto", now=T0)
    d = db.create_invoice(pconn, SHOP, 5000, now=T0)
    assert d["amount"] == 5000           # 50.00 освободилась после оплаты


def test_other_price_is_independent(pconn):
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    assert db.create_invoice(pconn, SHOP, 10000, now=T0)["amount"] == 10000


def test_no_round_amounts_setting(pconn):
    db.update_merchant(pconn, SHOP, allow_round=0)
    assert db.create_invoice(pconn, SHOP, 5000, now=T0)["amount"] == 5001


def test_expired_invoice_keeps_amount_until_late_payment_window_passes(pconn):
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)        # живёт 15 минут
    db.expire_due(pconn, T0 + timedelta(minutes=16))
    assert db.get_invoice(pconn, inv["id"])["status"] == "expired"
    # Через минуту после окончания сумма ещё занята — вдруг оплата опоздала.
    assert db.create_invoice(pconn, SHOP, 5000, now=T0 + timedelta(minutes=16))["amount"] == 5001
    # Через 5 минут после окончания — свободна.
    later = T0 + timedelta(minutes=21)
    assert db.create_invoice(pconn, SHOP, 5000, now=later)["amount"] == 5000
    assert db.get_invoice(pconn, inv["id"])["status"] == "closed"


def test_all_hundred_amounts_taken(pconn):
    for _ in range(MAX_TAIL + 1):
        db.create_invoice(pconn, SHOP, 5000, now=T0)
    with pytest.raises(NoFreeAmount):
        db.create_invoice(pconn, SHOP, 5000, now=T0)


def test_database_itself_forbids_two_live_invoices_with_same_amount(pconn):
    import sqlite3

    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)
    with pytest.raises(sqlite3.IntegrityError):
        pconn.execute(
            """INSERT INTO invoices(merchant_id, token, price, amount, status, created_at,
                                    expires_at, free_at) VALUES(?,?,?,?,'open',?,?,?)""",
            (SHOP, "other", 5000, inv["amount"], inv["created_at"], inv["expires_at"], inv["free_at"]))


def test_tokens_are_unguessable(pconn):
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)
    assert len(inv["token"]) >= 12 and re.fullmatch(r"[\w-]+", inv["token"])


# ── сверка ───────────────────────────────────────────────────────────────────

def _event(amount: int, when: datetime):
    return parser.BankEvent(kind=parser.CREDIT, title="Zachislenie", amount=amount, fee=0,
                            credited=amount, currency="TJS", happened_at=when)


def _inv(**kw):
    base = dict(status="open", amount=5001, currency="TJS",
                created_at=db.iso(T0), expires_at=db.iso(T0 + timedelta(minutes=15)))
    base.update(kw)
    return base


def test_match_needs_exact_amount():
    assert matcher.is_match(_event(5001, T0 + timedelta(minutes=3)), _inv())
    assert not matcher.is_match(_event(5000, T0 + timedelta(minutes=3)), _inv())


def test_payment_long_before_invoice_is_someone_elses():
    assert not matcher.is_match(_event(5001, T0 - timedelta(minutes=10)), _inv())
    assert matcher.is_match(_event(5001, T0 - timedelta(minutes=1)), _inv())  # часы расходятся


def test_late_payment_within_five_minutes_still_counts():
    late = T0 + timedelta(minutes=18)
    assert matcher.is_match(_event(5001, late), _inv(status="expired"))
    assert not matcher.is_match(_event(5001, T0 + timedelta(minutes=25)), _inv(status="expired"))


def test_closed_paid_cancelled_never_match():
    for status in ("closed", "paid", "cancelled"):
        assert not matcher.is_match(_event(5001, T0 + timedelta(minutes=1)), _inv(status=status))


# ── сервис: уведомление банка → оплата ───────────────────────────────────────

class FakeNotifier:
    def __init__(self):
        self.events = []

    async def paid(self, invoice, payment):
        self.events.append(("paid", invoice["id"], payment["amount"]))

    async def unmatched(self, merchant_id, payment):
        self.events.append(("unmatched", merchant_id, payment["amount"]))

    async def manual(self, merchant_id, payment, reason_key):
        self.events.append(("manual", merchant_id, reason_key))

    async def expired(self, invoice):
        self.events.append(("expired", invoice["id"]))


@pytest.fixture
def svc(pconn):
    clock = {"now": T0}
    notifier = FakeNotifier()
    s = service.Service(pconn, notifier, clock=lambda: clock["now"])
    s.clock_box = clock
    return s, notifier


async def test_exact_payment_is_accepted_automatically(pconn, svc):
    s, notes = svc
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)          # 50.01
    out = await s.on_bank_message(SHOP, 10, credit("50.01", code="A"), T0 + timedelta(minutes=2))
    assert out == service.MATCHED
    assert notes.events == [("paid", inv["id"], 5001)]
    got = db.get_invoice(pconn, inv["id"])
    assert got["status"] == "paid" and got["paid_by"] == "auto"


async def test_same_notification_is_never_counted_twice(pconn, svc):
    s, notes = svc
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    await s.on_bank_message(SHOP, 10, credit("50.00", code="A"), T0 + timedelta(minutes=1))
    # то же сообщение ещё раз (подстраховочное дочитывание)
    assert await s.on_bank_message(SHOP, 10, credit("50.00", code="A"), T0) == service.DUPLICATE
    # банк прислал ту же операцию вторым сообщением
    assert await s.on_bank_message(SHOP, 11, credit("50.00", code="A"), T0) == service.DUPLICATE
    assert len(notes.events) == 1


async def test_money_without_invoice_is_reported_as_unmatched(pconn, svc):
    s, notes = svc
    out = await s.on_bank_message(SHOP, 10, credit("30.00", code="B"), T0)
    assert out == service.UNMATCHED
    assert notes.events == [("unmatched", SHOP, 3000)]


async def test_payment_with_fee_goes_to_manual_check(pconn, svc):
    s, notes = svc
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    out = await s.on_bank_message(SHOP, 10, credit("50.00", code="C", fee="0.50"), T0)
    assert out == service.MANUAL
    assert notes.events == [("manual", SHOP, "reason_fee")]


async def test_debits_and_ads_are_ignored(pconn, svc):
    s, notes = svc
    assert await s.on_bank_message(SHOP, 10, "Oshibka spisanya\nSumma 10.00 USD", T0) == service.IGNORED
    assert await s.on_bank_message(SHOP, 11, "Акция! Кешбэк 5%", T0) == service.IGNORED
    assert notes.events == []


async def test_expired_invoice_tells_the_buyer(pconn, svc):
    s, notes = svc
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)
    db.set_buyer(pconn, inv["id"], 999)
    s.clock_box["now"] = T0 + timedelta(minutes=16)
    assert await s.tick() == 1
    assert notes.events == [("expired", inv["id"])]


async def test_late_payment_after_expiry_still_accepted(pconn, svc):
    s, notes = svc
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)
    s.clock_box["now"] = T0 + timedelta(minutes=16)
    await s.tick()
    out = await s.on_bank_message(SHOP, 10, credit("50.00", code="L"), T0 + timedelta(minutes=17))
    assert out == service.MATCHED
    assert db.get_invoice(pconn, inv["id"])["status"] == "paid"


# ── шифрование ───────────────────────────────────────────────────────────────

def test_sessions_are_stored_encrypted():
    box = SessionBox(SessionBox.new_key())
    sealed = box.seal("1BVtsOK-secret-session")
    assert b"secret" not in sealed
    assert box.open(sealed) == "1BVtsOK-secret-session"
    assert SessionBox(SessionBox.new_key()).open(sealed) is None   # чужой ключ


# ── вход в Telegram ──────────────────────────────────────────────────────────

class FakeTg:
    """Поддельный клиент Telethon."""

    def __init__(self, *, code="12345", password=None, bank=True, history=(100,)):
        self.code, self.password, self.bank = code, password, bank
        self.history = list(history)
        self.handlers = []
        self.connected = False
        self.logged_out = False
        self.session = SimpleNamespace(save=lambda: "SESSION")

    async def connect(self):
        self.connected = True

    async def disconnect(self):
        self.connected = False

    async def send_code_request(self, phone):
        return SimpleNamespace(phone_code_hash="hash", type=SimpleNamespace(length=len(self.code)))

    async def sign_in(self, phone=None, code=None, phone_code_hash=None, password=None):
        if password is not None:
            if password != self.password:
                raise errors.PasswordHashInvalidError(request=None)
            return
        if code != self.code:
            raise errors.PhoneCodeInvalidError(request=None)
        if self.password:
            raise errors.SessionPasswordNeededError(request=None)

    async def is_user_authorized(self):
        return True

    async def get_entity(self, name):
        if not self.bank:
            raise ValueError("no such user")
        return SimpleNamespace(id=BANK_ID, bot=True)

    async def get_input_entity(self, name):
        if not self.bank:
            raise ValueError("no such user")
        return SimpleNamespace(user_id=getattr(self, "bank_id", BANK_ID))

    async def get_messages(self, entity, limit=1, min_id=0):
        ids = [i for i in self.history if i > (min_id or 0)]
        msgs = [SimpleNamespace(id=i, out=False, fwd_from=None, sender_id=BANK_ID,
                                message=credit("1.00", code=str(i)), date=T0) for i in ids]
        return list(reversed(msgs))[:limit]

    def add_event_handler(self, callback, event):
        self.handlers.append(callback)

    async def log_out(self):
        self.logged_out = True


@pytest.mark.parametrize("raw, expected", [
    ("+992 93 123 45 67", "+992931234567"),
    ("93 123 4567", "+992931234567"),
    ("992931234567", "+992931234567"),
    ("12", None),
])
def test_normalize_phone(raw, expected):
    assert login.normalize_phone(raw) == expected


def test_mask_phone_hides_the_middle():
    assert login.mask_phone("+992931234567") == "+992 *** ** 67"


async def test_login_with_code_typed_on_keypad():
    client = FakeTg()
    lm = login.LoginManager(lambda: client)
    assert (await lm.start(1, "+992931234567")).status == login.OK
    for d in "1234":
        lm.press(1, d)
    lm.press(1, "9")
    lm.press(1, "del")
    assert lm.get(1).mask() == "● ● ● ● ○"
    lm.press(1, "5")
    assert lm.code_complete(1)
    res = await lm.submit_code(1)
    assert res.status == login.OK and res.session == "SESSION" and res.phone == "+992931234567"
    assert lm.get(1) is None


async def test_login_wrong_code_then_right():
    lm = login.LoginManager(lambda: FakeTg())
    await lm.start(1, "+992931234567")
    for d in "11111":
        lm.press(1, d)
    assert (await lm.submit_code(1)).status == login.WRONG
    assert lm.get(1).digits == ""                # можно набирать заново
    for d in "12345":
        lm.press(1, d)
    assert (await lm.submit_code(1)).status == login.OK


async def test_login_with_cloud_password():
    lm = login.LoginManager(lambda: FakeTg(password="секрет"))
    await lm.start(1, "+992931234567")
    for d in "12345":
        lm.press(1, d)
    assert (await lm.submit_code(1)).status == login.NEED_PASSWORD
    assert (await lm.submit_password(1, "не то")).status == login.WRONG
    assert (await lm.submit_password(1, "секрет")).status == login.OK


async def test_find_bank_chat_starts_after_last_message():
    assert await login.find_bank_chat(FakeTg(history=(5, 77)), "dc_next_bot") == (BANK_ID, 77)
    assert await login.find_bank_chat(FakeTg(bank=False), "dc_next_bot") is None
    assert await login.find_bank_chat(FakeTg(history=()), "dc_next_bot") is None


# ── слушатель: только настоящие сообщения бота банка ─────────────────────────

@pytest.fixture
def listening(pconn):
    box = SessionBox(SessionBox.new_key())
    db.save_account(pconn, SHOP, phone="+992931234567", session_enc=box.seal("S"),
                    bank_chat_id=BANK_ID, last_message_id=100)
    seen, lost = [], []

    async def on_message(merchant_id, msg_id, text, date):
        seen.append(msg_id)
        return "ok"

    async def on_lost(merchant_id):
        lost.append(merchant_id)

    return Listener(pconn, box, on_message, on_lost, lambda s: FakeTg()), seen, lost


def _msg(i, **kw):
    base = dict(id=i, out=False, fwd_from=None, sender_id=BANK_ID, message="x", date=T0)
    base.update(kw)
    return SimpleNamespace(**base)


async def test_listener_accepts_only_genuine_bank_messages(pconn, listening):
    lst, seen, _ = listening
    await lst._handle(SHOP, _msg(101))
    await lst._handle(SHOP, _msg(102, fwd_from=object()))     # пересланное — подделка
    await lst._handle(SHOP, _msg(103, sender_id=42))          # не бот банка
    await lst._handle(SHOP, _msg(104, out=True))              # своё исходящее
    await lst._handle(SHOP, _msg(100))                        # старое, уже учтено
    assert seen == [101]
    assert db.get_account(pconn, SHOP)["last_message_id"] == 104


async def test_listener_catches_up_after_restart(pconn, listening):
    lst, seen, _ = listening
    lst.client_factory = lambda s: FakeTg(history=(99, 100, 101, 102))
    assert await lst.attach(SHOP)
    assert seen == [101, 102]


async def test_dead_session_marks_account_lost(pconn, listening):
    lst, _, lost = listening

    class Dead(FakeTg):
        async def is_user_authorized(self):
            return False

    lst.client_factory = lambda s: Dead()
    assert not await lst.attach(SHOP)
    assert lost == [SHOP]
    assert db.get_account(pconn, SHOP)["status"] == "lost"


async def test_listener_refuses_if_bank_username_now_points_to_another_bot(pconn, listening):
    lst, seen, lost = listening
    impostor = FakeTg(history=(101,))
    impostor.bank_id = 666
    lst.client_factory = lambda s: impostor
    assert not await lst.attach(SHOP)
    assert seen == [] and lost == []


def test_dead_session_errors_are_recognized():
    assert is_dead_session_error(errors.AuthKeyUnregisteredError(request=None))
    assert not is_dead_session_error(ValueError())
