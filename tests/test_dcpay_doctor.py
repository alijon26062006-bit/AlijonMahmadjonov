"""Диагностика «почему не прошла оплата»: журнал сообщений банка, отчёт, /doctor."""

from datetime import timedelta
from types import SimpleNamespace

import pytest

from dcpay_server import db, doctor, service
from dcpay_server.crypto import SessionBox
from dcpay_server.listener import Listener

from test_dcpay_bot import ADMIN, SELLER, build_env, make_invoice, onboard
from test_dcpay_server import BANK_ID, SHOP, T0, FakeNotifier, credit


@pytest.fixture
def pconn(tmp_path):
    conn = db.connect(tmp_path / "pay.db")
    db.ensure_merchant(conn, SHOP, now=T0)
    db.update_merchant(conn, SHOP, shop_name="Обувь", card_number="4444555566667777")
    yield conn
    conn.close()


@pytest.fixture
def svc(pconn):
    return service.Service(pconn, FakeNotifier(), clock=lambda: T0 + timedelta(minutes=3))


def connect_bank(conn, last=100):
    box = SessionBox(SessionBox.new_key())
    db.save_account(conn, SHOP, phone="+992931234567", session_enc=box.seal("S"),
                    bank_chat_id=BANK_ID, last_message_id=last)


def log_of(conn):
    return {r["tg_message_id"]: r for r in db.recent_bank_log(conn, SHOP, 50)}


# ── журнал: что стало с каждым сообщением банка ──────────────────────────────

async def test_every_bank_message_is_logged_with_its_outcome(pconn, svc):
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)
    await svc.on_bank_message(SHOP, 10, credit("50.00", code="21251945248"), T0 + timedelta(minutes=1))
    await svc.on_bank_message(SHOP, 11, credit("70.00", code="B"), T0 + timedelta(minutes=1))
    await svc.on_bank_message(SHOP, 12, credit("30.00", code="C", fee="1.00"), T0 + timedelta(minutes=1))
    await svc.on_bank_message(SHOP, 13, "Spisanie\nSumma 5.00 TJS", T0)
    await svc.on_bank_message(SHOP, 14, "✅ Пополнение\nСумма 50.01 TJS", T0)
    await svc.on_bank_message(SHOP, 15, "Акция! Кэшбэк 5%", T0)
    log = log_of(pconn)
    assert log[10]["outcome"] == "matched" and log[10]["invoice_id"] == inv["id"]
    assert log[10]["credited"] == 5000 and log[10]["code"] == "…5248"      # код скрыт
    assert log[11]["outcome"] == "unmatched"
    assert log[12]["outcome"] == "manual" and "комисси" in log[12]["reason"]
    assert log[13]["outcome"] == "ignored" and log[13]["reason"] == "списание с карты"
    assert log[14]["outcome"] == "ignored" and "формат не распознан" in log[14]["reason"]
    assert log[15]["reason"] == "не уведомление о деньгах"


async def test_second_payment_with_same_kod_is_explained(pconn, svc):
    await svc.on_bank_message(SHOP, 10, credit("50.00", code="777"), T0)
    assert await svc.on_bank_message(SHOP, 11, credit("80.00", code="777"), T0) == service.DUPLICATE
    assert log_of(pconn)[11]["reason"].startswith("Kod совпал с платежом #1")
    connect_bank(pconn)
    _, bad = doctor.merchant_report(pconn, SHOP, T0)
    assert any("Kod не уникален" in b for b in bad)


async def test_listener_logs_messages_it_skips(pconn):
    connect_bank(pconn)

    async def boom(*a):
        raise RuntimeError("сломалось")

    lst = Listener(pconn, SessionBox(SessionBox.new_key()), boom, None, lambda s: None)
    msg = dict(out=False, fwd_from=None, sender_id=BANK_ID, message="Zachislenie\nSumma 1 TJS", date=T0)
    await lst._handle(SHOP, SimpleNamespace(id=101, **{**msg, "fwd_from": object()}))
    await lst._handle(SHOP, SimpleNamespace(id=102, **{**msg, "sender_id": 42}))
    await lst._handle(SHOP, SimpleNamespace(id=103, **msg))
    log = log_of(pconn)
    assert log[101]["outcome"] == "not_from_bank" and log[101]["reason"] == "пересланное"
    assert "отправитель 42" in log[102]["reason"]
    assert log[103]["outcome"] == "error" and "сломалось" in log[103]["reason"]
    assert db.get_account(pconn, SHOP)["last_message_id"] == 102    # ошибочное перечитаем


def test_log_keeps_only_recent_messages(pconn):
    for i in range(db.BANK_LOG_KEEP + 20):
        db.log_bank_message(pconn, SHOP, i, outcome="ignored", now=T0)
    assert pconn.execute("SELECT COUNT(*) FROM bank_log").fetchone()[0] == db.BANK_LOG_KEEP


def test_mask_digits_hides_cards_phones_and_codes():
    assert db.mask_digits("Karta 4713380012628620") == "Karta …8620"
    assert db.mask_digits("Otpravitel 9921022***8383") == "Otpravitel …8383"
    assert db.mask_digits("Summa 500.00 TJS · счёт 12") == "Summa 500.00 TJS · счёт 12"


# ── почему зачисление не подошло к счёту ─────────────────────────────────────

async def unmatched(pconn, svc, amount, at):
    await svc.on_bank_message(SHOP, 50, credit(amount, code="U"), at)
    p = db.merchant_payments(pconn, SHOP, 1)[0]
    assert p["status"] == "unmatched"
    return doctor.explain_unmatched(pconn, SHOP, p)


async def test_explains_wrong_tail(pconn, svc):
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)       # 50.01
    db.mark_paid(pconn, db.live_candidates(pconn, SHOP, 5000)[0]["id"], by="manual", now=T0)
    why = await unmatched(pconn, svc, "50.02", T0 + timedelta(minutes=1))
    assert f"счёт №{inv['id']} был на 50.01" in why and "дирамы" in why


async def test_explains_late_payment(pconn, svc):
    inv = db.create_invoice(pconn, SHOP, 5000, lifetime_min=15, now=T0)
    db.expire_due(pconn, T0 + timedelta(minutes=16))
    why = await unmatched(pconn, svc, "50.00", T0 + timedelta(minutes=40))
    assert f"счёт №{inv['id']}" in why and "слишком поздно" in why


async def test_explains_second_transfer_of_paid_amount(pconn, svc):
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0)
    await svc.on_bank_message(SHOP, 10, credit("50.00", code="P1"), T0 + timedelta(minutes=1))
    assert db.get_invoice(pconn, inv["id"])["status"] == "paid"
    why = await unmatched(pconn, svc, "50.00", T0 + timedelta(minutes=2))
    assert "уже был оплачен" in why


async def test_explains_no_invoice(pconn, svc):
    assert "не было счёта на 33.00" in await unmatched(pconn, svc, "33.00", T0)


# ── отчёт о магазине ─────────────────────────────────────────────────────────

def test_report_without_bank_says_so(pconn):
    lines, bad = doctor.merchant_report(pconn, SHOP, T0)
    assert any("НЕ подключён" in x for x in lines)
    assert any("не подключён Telegram" in b for b in bad)


@pytest.mark.parametrize("status, words", [("lost", "связь с Telegram продавца потеряна"),
                                           ("no_chat", "нажать Start")])
def test_report_bank_problems(pconn, status, words):
    connect_bank(pconn)
    db.set_account_status(pconn, SHOP, status)
    _, bad = doctor.merchant_report(pconn, SHOP, T0)
    assert any(words in b for b in bad)


def test_report_notices_account_not_on_air(pconn):
    connect_bank(pconn)
    lst = SimpleNamespace(is_attached=lambda mid: False, connected=0)
    lines, bad = doctor.merchant_report(pconn, SHOP, T0, lst)
    assert any("НЕ на связи" in x for x in lines)
    assert any("не держит связь" in b for b in bad)


def test_report_invoices_without_any_bank_message(pconn):
    connect_bank(pconn)
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    lines, bad = doctor.merchant_report(pconn, SHOP, T0 + timedelta(minutes=1))
    assert any("ждёт РОВНО 50.00 TJS" in x for x in lines)
    assert any("ни одного уведомления о зачислении" in b and "…7777" in b for b in bad)


def test_report_empty_balance_blocks_api(pconn):
    connect_bank(pconn)
    pconn.execute("UPDATE merchants SET trial_until=?", (db.iso(T0 - timedelta(days=1)),))
    _, bad = doctor.merchant_report(pconn, SHOP, T0)
    assert any("402 balance_low" in b for b in bad)


def test_report_failing_webhook(pconn):
    connect_bank(pconn)
    db.set_webhook(pconn, SHOP, "https://shop.tj/hook")
    inv = db.create_invoice(pconn, SHOP, 5000, now=T0, source="api")
    ev = db.add_event(pconn, SHOP, "invoice.paid", invoice_id=inv["id"], now=T0)
    db.event_failed(pconn, ev, "HTTP 500", now=T0)
    _, bad = doctor.merchant_report(pconn, SHOP, T0)
    assert any("сайт не принимает уведомления" in b and "HTTP 500" in b for b in bad)


async def test_healthy_shop_has_no_problems(pconn, svc):
    connect_bank(pconn)
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    await svc.on_bank_message(SHOP, 101, credit("50.00", code="OK"), T0 + timedelta(minutes=1))
    text = doctor.full_report(pconn, T0 + timedelta(minutes=2), [SHOP])
    assert "явных проблем не нашёл" in text
    assert "✅ засчитано → счёт №1" in text


def test_describe_message_predicts_what_service_does():
    acc = {"bank_chat_id": BANK_ID, "last_message_id": 100}
    ok = SimpleNamespace(id=101, out=False, fwd_from=None, sender_id=BANK_ID, date=T0,
                         message=credit("50.00", code="9"))
    fee = SimpleNamespace(id=99, out=False, fwd_from=None, sender_id=BANK_ID, date=T0,
                          message=credit("50.00", code="9", fee="1.00"))
    fwd = SimpleNamespace(id=102, out=False, fwd_from=object(), sender_id=BANK_ID, date=T0,
                          message="Zachislenie")
    assert "зачисление 50.00 TJS — можно засчитать" in doctor.describe_message(ok, acc)
    assert "ещё НЕ обработано" in doctor.describe_message(ok, acc)
    line = doctor.describe_message(fee, acc)
    assert "удержана комиссия" in line and "· обработано" in line
    assert "[пересланное]" in doctor.describe_message(fwd, acc)


def test_chunks_respect_telegram_limit():
    text = "\n".join(f"строка {i} " + "x" * 50 for i in range(300)) + "\n" + "y" * 9000
    parts = doctor.chunks(text, 3900)
    assert all(len(p) <= 3900 for p in parts)
    assert "".join(p.replace("\n", "") for p in parts) == text.replace("\n", "")


# ── /doctor в боте ───────────────────────────────────────────────────────────

@pytest.fixture
def env(tmp_path):
    yield from build_env(tmp_path)


async def test_admin_doctor_reads_bank_chat_live(env):
    await onboard(env)
    inv, _ = await make_invoice(env, "50")
    env.tg["client"].history = [100, 101]
    await env.say(ADMIN, f"/doctor {SELLER}")
    text = "\n".join(x for x in env.rec.texts_to(ADMIN) if x)
    assert "🩺 Проверка приёма оплат" in text
    assert "«Обувь Алиджон»" in text and "на связи ✅" in text
    assert f"ждёт РОВНО {inv['amount'] / 100:.2f} TJS" in text
    assert "Сейчас в чате @dc_next_bot" in text and "№101" in text
    assert "4713380000001234" not in text and "931234567" not in text    # номера скрыты
    sent = [m for m in env.rec.sent if getattr(m, "chat_id", None) == ADMIN and "Проверка" in (m.text or "")]
    assert sent and sent[0].parse_mode is None       # простой текст: «<» в названиях не ломает


async def test_doctor_button_and_strangers(env):
    await onboard(env)
    await env.press(ADMIN, "adm:dx")
    assert any("🔎 Итог" in (x or "") for x in env.rec.texts_to(ADMIN))
    await env.say(SELLER, "/doctor")
    assert not any("Проверка приёма оплат" in (x or "") for x in env.rec.texts_to(SELLER))


async def test_summary_explains_fresh_payments_only(pconn, svc):
    connect_bank(pconn)
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    db.create_invoice(pconn, SHOP, 5000, now=T0)
    await svc.on_bank_message(SHOP, 101, credit("50.00", code="A"), T0 + timedelta(minutes=1))
    await svc.on_bank_message(SHOP, 102, credit("50.10", code="B"), T0 + timedelta(minutes=2))
    await svc.on_bank_message(SHOP, 103, credit("20.00", code="C", fee="0.50"), T0 + timedelta(minutes=2))
    text = doctor.full_report(pconn, T0 + timedelta(minutes=5), [SHOP])
    summary = text.split("🔎 Итог")[1]
    assert "зачисление 50.10" in summary and "счёт №2 был на 50.01" in summary
    assert "зачисление 19.50" in summary and "удержана комиссия" in summary
    assert "Банк: подключён" in text and "{" not in text
    later = doctor.full_report(pconn, T0 + timedelta(days=3), [SHOP])
    assert "зачисление 50.10" not in later.split("🔎 Итог")[1]
