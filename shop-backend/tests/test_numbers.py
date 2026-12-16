"""Short running numbers: D-01 orders, P-01 top-ups, S-01 support; search forgives how people type them."""
import os
import subprocess
import sys

import pytest
import sqlalchemy as sa

from app import tgbot
from app.refs import canonical, kind_of, next_ref, squash
from tests.test_orders import FIELDS, OFFERS, as_admin, setup_user
from tests.test_payments import trc  # noqa: F401  (fixture)
from tests.test_tgbot import OWNER, bot, said, send, text  # noqa: F401  (fixture)


def test_helpers_forgive_typing():
    assert squash("д-01") == "D01" and squash(" p 7 ") == "P7" and squash("С-03") == "S03"
    assert canonical("d1") == "D-01" and canonical("Д-001") == "D-01" and canonical("p-123") == "P-123"
    assert canonical("PUBG") is None and canonical("D") is None
    assert kind_of("d-5") == "order" and kind_of("п 7") == "topup" and kind_of("с-2") == "ticket"
    assert kind_of("t-1") == "order"  # sandbox order
    assert kind_of("GM-1A2B3C4D5E") == "order" and kind_of("PAY-7K4M9QX2") == "topup"  # older numbers
    assert kind_of("PUBG Mobile") is None and kind_of("user1") is None


def test_counters_start_at_01_and_never_repeat(engine):
    from sqlalchemy.orm import Session
    db = Session(engine)
    assert [next_ref(db, "D") for _ in range(3)] == ["D-01", "D-02", "D-03"]
    assert next_ref(db, "P") == "P-01"  # each kind counts on its own
    db.rollback()  # a purchase that failed does not use up a number
    assert next_ref(db, "D") == "D-01"
    for _ in range(98):
        last = next_ref(db, "D")
    assert last == "D-99" and next_ref(db, "D") == "D-100"
    db.close()


def place_order(client, mock):
    mock.get("/topups/offers").respond(json=OFFERS)
    mock.post("/topups/order").respond(json={"ok": True, "order": {"id": "s-1", "status": "processing"}})
    r = client.post("/api/orders/topup", json={"category_id": "pubg", "offer_id": "60uc", "fields": FIELDS,
                                               "expected_price": "1.00"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_orders_topups_tickets_get_numbers_and_are_found_by_them(client, mock, trc):  # noqa: F811
    setup_user(client)
    assert place_order(client, mock) == "D-01"
    oid = place_order(client, mock)
    assert oid == "D-02"
    # client's own search: «д2», «d-02», «D2» all find exactly D-02 (not D-01, not D-20)
    for q in ("д2", "d-02", "D 2"):
        assert [o["id"] for o in client.get("/api/orders", params={"q": q}).json()["items"]] == [oid], q
    assert client.get("/api/orders", params={"q": "D-77"}).json()["items"] == []
    assert len(client.get("/api/orders", params={"q": "PUBG"}).json()["items"]) == 2  # by name still works
    # balance history: the debit carries the order number
    tx = client.get("/api/balance", params={"q": "d2"}).json()["items"]
    assert tx and tx[0]["ref"] == oid
    # top-up
    p = client.post("/api/payments", json={"method": "trc20", "amount": "10"}).json()
    assert p["id"] == "P-01"
    # support ticket: own number; the order number typed sloppily is stored properly
    t = client.post("/api/support/tickets", json={"topic": "Заказ", "order_ref": "д 2", "message": "Где UC?"}).json()
    assert t["number"] == "S-01" and t["order_ref"] == oid
    assert client.get("/api/support/tickets").json()["items"][0]["number"] == "S-01"
    other = client.post("/api/support/tickets", json={"topic": "Другое", "order_ref": "чужой 123", "message": "?"}).json()
    assert other["number"] == "S-02" and other["order_ref"] == "чужой 123"
    # admin finds each by its number
    as_admin(client)
    assert [x["id"] for x in client.get("/api/admin/orders", params={"q": "д-2"}).json()["items"]] == [oid]
    assert [x["id"] for x in client.get("/api/admin/payments", params={"q": "п1"}).json()["items"]] == ["P-01"]
    assert [x["number"] for x in client.get("/api/admin/tickets", params={"q": "s1"}).json()["items"]] == ["S-01"]
    assert [x["number"] for x in client.get("/api/admin/tickets", params={"q": oid}).json()["items"]] == ["S-01"]


def test_bot_finds_order_topup_ticket_by_number(client, mock, bot, trc):  # noqa: F811
    setup_user(client)
    oid = place_order(client, mock)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "10"}).json()
    t = client.post("/api/support/tickets", json={"topic": "Помогите", "message": "Не пришло"}).json()
    send(text("д1"))
    assert f"Заказ {oid}" in said(bot)[-1] and "Прибыль" not in said(bot)[-1] and "прибыль" in said(bot)[-1]
    send(text("p-01"))
    assert f"Пополнение {p['id']}" in said(bot)[-1] and "ждём перевод" in said(bot)[-1]
    send(text("S1"))
    assert f"Обращение {t['number']}" in said(bot)[-1] and "Не пришло" in said(bot)[-1]
    send(text("D-77"))
    assert "не найден" in said(bot)[-1]
    send(text("user1"))  # not a number → client search as before
    assert "Найдено" in said(bot)[-1]


def test_migration_numbers_old_tickets_and_continues_the_count():
    """Old tickets get S-01, S-02 … in the order they were written; the next new one is S-03.
    Runs on PostgreSQL (what the server uses), in its own schema of the test database."""
    from tests.conftest import TEST_DB
    if not TEST_DB.startswith("postgresql"):
        pytest.skip("the migrations are for PostgreSQL")
    admin = sa.create_engine(TEST_DB)
    with admin.begin() as c:
        c.execute(sa.text("DROP SCHEMA IF EXISTS mig_test CASCADE"))
        c.execute(sa.text("CREATE SCHEMA mig_test"))
    url = TEST_DB + ("&" if "?" in TEST_DB else "?") + "options=-csearch_path%3Dmig_test"
    env = {**os.environ, "DATABASE_URL": url, "SHOP_ENV_FILE": "/nonexistent.env"}
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    run = lambda rev: subprocess.run([sys.executable, "-m", "alembic", "upgrade", rev], env=env, check=True,  # noqa: E731
                                     capture_output=True, cwd=here)
    try:
        run("53f87f02953d")
        eng = sa.create_engine(url)
        with eng.begin() as c:
            c.execute(sa.text("INSERT INTO users (id, email, username, password_hash, role, balance, is_blocked, created_at)"
                              " VALUES (1, 'a@example.com', 'a', 'x', 'user', 0, false, '2026-01-01')"))
            for i, day in ((1, "2026-02-01"), (2, "2026-01-01")):
                c.execute(sa.text("INSERT INTO tickets (id, user_id, topic, status, created_at, updated_at)"
                                  " VALUES (:i, 1, 't', 'open', :d, :d)"), {"i": i, "d": day})
        run("head")
        with eng.begin() as c:
            assert c.execute(sa.text("SELECT id, public_id FROM tickets ORDER BY id")).all() == [(1, "S-02"), (2, "S-01")]
            assert dict(c.execute(sa.text("SELECT name, value FROM counters")).all()) == {"D": 0, "P": 0, "S": 2, "T": 0}
        from sqlalchemy.orm import Session
        with Session(eng) as db:
            assert next_ref(db, "S") == "S-03" and next_ref(db, "D") == "D-01"
        eng.dispose()
    finally:
        with admin.begin() as c:
            c.execute(sa.text("DROP SCHEMA IF EXISTS mig_test CASCADE"))
        admin.dispose()
