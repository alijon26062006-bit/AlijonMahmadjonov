"""Оплата сервиса: 3 дня бесплатно, потом 0.10 TJS за каждый оплаченный счёт с баланса."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from aiohttp.test_utils import TestClient, TestServer

from dcpay_server import billing, db, webhooks
from dcpay_server.api import Deps, make_app
from dcpay_server.objects import Links
from test_dcpay_bot import ADMIN, SELLER, build_env, onboard

OWNER = 900
SHOP = 901
LINKS = Links("PayTestBot", "https://pay.example.tj")


def make_shop(conn, uid, name="Обувь", card="4444555566667777"):
    db.ensure_merchant(conn, uid)
    db.update_merchant(conn, uid, shop_name=name, card_number=card)


def end_trial(conn, uid):
    past = db.iso(db.utcnow() - timedelta(minutes=1))
    conn.execute("UPDATE merchants SET trial_until=? WHERE id=?", (past, uid))


def pay(conn, uid, price=5000):
    inv = db.create_invoice(conn, uid, price)
    assert db.mark_paid(conn, inv["id"], by="manual")
    return inv


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "billing.db")
    make_shop(c, OWNER, "Сервис", "1111222233334444")
    make_shop(c, SHOP)
    db.set_setting(c, "billing_shop", str(OWNER))
    yield c
    c.close()


class Notes:
    def __init__(self):
        self.calls = []

    async def billing_credit(self, mid, row, balance):
        self.calls.append(("credit", mid, row["kind"], row["amount"], balance))

    async def billing_trial_over(self, mid, st):
        self.calls.append(("trial_over", mid, st.balance))

    async def billing_low(self, mid, st):
        self.calls.append(("low", mid, st.balance))


# ── база: кто и когда платит ────────────────────────────────────────────────

def test_new_shop_gets_three_free_days(conn):
    left = datetime.fromisoformat(db.get_merchant(conn, SHOP)["trial_until"]) - db.utcnow()
    assert timedelta(days=2, hours=23) < left <= timedelta(days=3)
    st = billing.state(conn, SHOP)
    assert st.in_trial and not st.blocked and st.fee == 10 and st.balance == 0


def test_no_fee_during_trial(conn):
    pay(conn, SHOP)
    assert db.balance(conn, SHOP) == 0
    assert db.ledger_page(conn, SHOP) == []


def test_fee_after_trial_once_per_paid_invoice(conn):
    end_trial(conn, SHOP)
    db.add_ledger(conn, SHOP, "gift", 100)
    inv = pay(conn, SHOP)
    pay(conn, SHOP, 7000)
    assert db.balance(conn, SHOP) == 100 - 20
    fees = [r for r in db.ledger_page(conn, SHOP) if r["kind"] == "fee"]
    assert len(fees) == 2 and fees[-1]["invoice_id"] == inv["id"] and fees[-1]["amount"] == -10
    assert not db.mark_paid(conn, inv["id"], by="manual")       # повторно не списывается
    assert db.balance(conn, SHOP) == 80


def test_unpaid_invoices_cost_nothing(conn):
    end_trial(conn, SHOP)
    inv = db.create_invoice(conn, SHOP, 5000)
    db.cancel_invoice(conn, inv["id"])
    assert db.balance(conn, SHOP) == 0


def test_owner_shop_and_billing_off_are_free(conn):
    end_trial(conn, OWNER)
    pay(conn, OWNER)
    assert db.balance(conn, OWNER) == 0
    assert billing.state(conn, OWNER).exempt

    end_trial(conn, SHOP)
    db.set_setting(conn, "billing", "off")
    pay(conn, SHOP)
    assert db.balance(conn, SHOP) == 0
    st = billing.state(conn, SHOP)
    assert st.exempt and not st.blocked


def test_fee_setting_is_used(conn):
    end_trial(conn, SHOP)
    db.set_setting(conn, "fee", "25")
    db.add_ledger(conn, SHOP, "gift", 100)
    pay(conn, SHOP)
    assert db.balance(conn, SHOP) == 75
    db.set_setting(conn, "fee", "0")
    pay(conn, SHOP)
    assert db.balance(conn, SHOP) == 75 and billing.state(conn, SHOP).exempt


def test_blocked_when_balance_below_fee(conn):
    end_trial(conn, SHOP)
    st = billing.state(conn, SHOP)
    assert st.blocked and st.payments_left == 0
    db.add_ledger(conn, SHOP, "gift", 35)
    st = billing.state(conn, SHOP)
    assert not st.blocked and st.payments_left == 3


def test_topup_invoice_goes_to_owner_and_credits_seller(conn):
    end_trial(conn, SHOP)
    inv = db.create_topup(conn, SHOP, 2000)
    assert inv["merchant_id"] == OWNER and inv["source"] == "topup"
    assert "Обувь" in inv["note"]
    db.mark_paid(conn, inv["id"], by="auto")
    assert db.balance(conn, SHOP) == inv["amount"]           # вместе с дирамами-хвостиком
    assert db.balance(conn, OWNER) == 0                      # с пополнения комиссии нет
    row = db.ledger_page(conn, SHOP)[0]
    assert row["kind"] == "topup" and row["invoice_id"] == inv["id"] and row["notified"] == 0


def test_topup_without_billing_shop(conn):
    db.set_setting(conn, "billing_shop", "")
    assert not billing.topup_available(conn)
    with pytest.raises(LookupError):
        db.create_topup(conn, SHOP, 1000)


def test_extend_trial(conn):
    end_trial(conn, SHOP)
    until = db.extend_trial(conn, SHOP, 3)
    st = billing.state(conn, SHOP)
    assert st.in_trial and st.trial_until == until
    assert db.extend_trial(conn, SHOP, 3) > until            # продление прибавляется


def test_migration_gives_old_shops_trial(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE merchants(id INTEGER PRIMARY KEY, created_at TEXT NOT NULL)")
    raw.execute("INSERT INTO merchants VALUES(5, '2025-01-01T00:00:00+00:00')")
    raw.commit()
    raw.close()
    conn = db.connect(path)
    st = billing.state(conn, 5)
    assert st.in_trial                                       # старым продавцам — 3 дня с сегодня
    conn.close()


# ── сообщения продавцу ──────────────────────────────────────────────────────

async def test_tick_tells_about_topup_trial_and_low_balance(conn):
    notes = Notes()
    await billing.tick(conn, notes)
    assert notes.calls == []                                 # пока бесплатно — тишина

    end_trial(conn, SHOP)
    await billing.tick(conn, notes)
    await billing.tick(conn, notes)
    assert notes.calls == [("trial_over", SHOP, 0)]          # один раз

    inv = db.create_topup(conn, SHOP, 1000)
    db.mark_paid(conn, inv["id"], by="manual")
    notes.calls.clear()
    await billing.tick(conn, notes)
    assert notes.calls == [("credit", SHOP, "topup", inv["amount"], inv["amount"])]

    notes.calls.clear()
    for _ in range(95):                                      # тратим до < 10 оплат
        pay(conn, SHOP, 100)
    await billing.tick(conn, notes)
    await billing.tick(conn, notes)
    assert [c[0] for c in notes.calls] == ["low"]

    db.add_ledger(conn, SHOP, "gift", 500, note="бонус")   # пополнили — снова можно предупредить
    assert db.get_merchant(conn, SHOP)["low_notified"] == 0
    notes.calls.clear()
    await billing.tick(conn, notes)
    assert notes.calls[0][:3] == ("credit", SHOP, "gift")


# ── API ─────────────────────────────────────────────────────────────────────

@pytest.fixture
async def api(conn):
    hooks = webhooks.Webhooks(conn, LINKS, allow_private=True)
    client = TestClient(TestServer(make_app(Deps(conn=conn, links=LINKS, webhooks=hooks,
                                                 allow_private_webhooks=True))))
    await client.start_server()
    client.auth = {"Authorization": f"Bearer {db.create_api_key(conn, SHOP)}"}
    yield client
    await hooks.close()
    await client.close()


async def test_api_402_when_balance_low(api, conn):
    r = await api.post("/api/v1/invoices", json={"amount": "50"}, headers=api.auth)
    assert r.status == 201                                   # пробный период

    end_trial(conn, SHOP)
    r = await api.post("/api/v1/invoices", json={"amount": "50"}, headers=api.auth)
    assert r.status == 402
    err = (await r.json())["error"]
    assert err["code"] == "balance_low" and err["fee"] == "0.10" and err["balance"] == "0.00"

    db.add_ledger(conn, SHOP, "gift", 10)
    r = await api.post("/api/v1/invoices", json={"amount": "50"}, headers=api.auth)
    assert r.status == 201


async def test_api_me_shows_billing(api, conn):
    me = await (await api.get("/api/v1/me", headers=api.auth)).json()
    b = me["billing"]
    assert b["trial"] is True and b["fee"] == "0.10" and b["can_create_invoices"] is True
    end_trial(conn, SHOP)
    db.add_ledger(conn, SHOP, "gift", 470)
    b = (await (await api.get("/api/v1/me", headers=api.auth)).json())["billing"]
    assert b["trial"] is False and b["balance"] == "4.70" and b["payments_left"] == 47


async def test_openapi_and_docs_mention_balance_low(api):
    spec = await (await api.get("/openapi.json")).json()
    assert "402" in spec["paths"]["/api/v1/invoices"]["post"]["responses"]
    assert "Billing" in spec["components"]["schemas"]
    assert "balance_low" in await (await api.get("/docs")).text()


# ── бот продавца ────────────────────────────────────────────────────────────

@pytest.fixture
def env(tmp_path):
    for e in build_env(tmp_path):
        make_shop(e.conn, ADMIN, "Сервис", "1111222233334444")
        db.set_setting(e.conn, "billing_shop", str(ADMIN))
        yield e


def buttons(markup):
    return [b for row in (getattr(markup, "inline_keyboard", None) or []) for b in row]


async def test_balance_screen_in_trial(env):
    await onboard(env)
    menu = env.rec.last_markup(SELLER)
    assert any(b.text == "💰 Баланс" for row in menu.keyboard for b in row)
    await env.say(SELLER, "💰 Баланс")
    text = env.rec.last(SELLER)
    assert "Баланс: 0.00" in text and "Бесплатно до" in text and "0.10" in text
    datas = [b.callback_data for b in buttons(env.rec.last_markup(SELLER))]
    assert "bal:top:1000" in datas and "bal:other" in datas


async def test_new_invoice_blocked_after_trial_and_topup_unblocks(env):
    await onboard(env)
    end_trial(env.conn, SELLER)
    await env.say(SELLER, "🧾 Новый счёт")
    assert "Не могу создать счёт" in env.rec.last(SELLER)
    assert [b.callback_data for b in buttons(env.rec.last_markup(SELLER))] == ["bal:show"]

    await env.press(SELLER, "bal:top:2000")
    texts = env.rec.texts_to(SELLER)
    assert any("пополнение баланса" in t for t in texts)
    assert "Сервис" in texts[-1] and "1111 2222 3333 4444" in texts[-1]
    inv = env.conn.execute("SELECT * FROM invoices WHERE source='topup'").fetchone()
    assert inv["merchant_id"] == ADMIN and inv["buyer_id"] == SELLER

    db.mark_paid(env.conn, inv["id"], by="manual")
    await billing.tick(env.conn, env.service.notifier)
    texts = env.rec.texts_to(SELLER)
    assert "Баланс пополнен: +20.0" in texts[-2]
    assert "Бесплатный период закончился" in texts[-1] and "Осталось оплат: примерно 200" in texts[-1]
    await env.say(SELLER, "🧾 Новый счёт")
    assert "Не могу создать счёт" not in env.rec.last(SELLER)


async def test_topup_custom_amount(env):
    await onboard(env)
    await env.press(SELLER, "bal:other")
    await env.say(SELLER, "0.5")
    assert "от 1 до" in env.rec.last(SELLER)
    await env.say(SELLER, "30")
    inv = env.conn.execute("SELECT * FROM invoices WHERE source='topup'").fetchone()
    assert inv["price"] == 3000


async def test_owner_has_no_fee(env):
    await env.say(ADMIN, "/balance")
    assert "без комиссии" in env.rec.last(ADMIN)


async def test_topup_unavailable_without_owner_shop(env):
    await onboard(env)
    db.set_setting(env.conn, "billing_shop", "")
    await env.say(SELLER, "/balance")
    assert "Пополнение сейчас недоступно" in env.rec.last(SELLER)
    assert not any(b.callback_data.startswith("bal:") for b in buttons(env.rec.last_markup(SELLER)))


async def test_help_shows_price(env):
    await onboard(env)
    await env.say(SELLER, "/help")
    assert "3 дн. бесплатно" in env.rec.last(SELLER) and "0.10" in env.rec.last(SELLER)


# ── админка ─────────────────────────────────────────────────────────────────

async def test_admin_gift_and_extend_trial(env):
    await onboard(env)
    end_trial(env.conn, SELLER)
    await env.press(ADMIN, f"adm:m:{SELLER}")
    assert "Баланс: 0.00 TJS" in env.rec.last(ADMIN) and "не хватает" in env.rec.last(ADMIN)
    datas = [b.callback_data for b in buttons(env.rec.last_markup(ADMIN))]
    assert f"adm:mg:{SELLER}" in datas and f"adm:mt:{SELLER}" in datas

    await env.press(ADMIN, f"adm:mg:{SELLER}")
    await env.say(ADMIN, "abc")
    assert "Не понял" in env.rec.last(ADMIN)
    await env.say(ADMIN, "20 подарок")
    assert db.balance(env.conn, SELLER) == 2000
    row = db.ledger_page(env.conn, SELLER)[0]
    assert row["kind"] == "gift" and row["note"] == "подарок" and row["admin_id"] == ADMIN
    await env.press(ADMIN, f"adm:mg:{SELLER}")
    await env.say(ADMIN, "-5")
    assert db.balance(env.conn, SELLER) == 1500

    await env.press(ADMIN, f"adm:mt:{SELLER}")
    assert billing.state(env.conn, SELLER).in_trial


async def test_admin_billing_settings(env):
    await env.press(ADMIN, "adm:sv")
    assert "adm:bl" in [b.callback_data for b in buttons(env.rec.last_markup(ADMIN))]
    await env.press(ADMIN, "adm:bl")
    await env.press(ADMIN, "adm:blfee")
    await env.say(ADMIN, "0.25")
    assert db.fee(env.conn) == 25 and "0.25 TJS" in env.rec.last(ADMIN)
    await env.press(ADMIN, "adm:bldays")
    await env.say(ADMIN, "7")
    assert db.trial_days(env.conn) == 7
    await env.press(ADMIN, "adm:blon")
    assert not db.billing_on(env.conn)
    await env.press(ADMIN, "adm:blon")
    assert db.billing_on(env.conn)


async def test_stranger_cannot_use_admin_billing(env):
    await onboard(env)
    await env.press(SELLER, "adm:blon")
    await env.press(SELLER, f"adm:mg:{SELLER}")
    assert db.billing_on(env.conn) and db.balance(env.conn, SELLER) == 0
