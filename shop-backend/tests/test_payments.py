import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app import db as dbmod, notify as notify_mod
from app.chains import BybitUidWatcher, ChainError, TronGridWatcher
from app.models import IncomingTransfer, LedgerEntry, Payment
from app.payments_service import (GRACE, check_all, check_method, expire_payments, set_watchers)
from app.routers import payments as payments_router
from tests.conftest import register
from tests.test_orders import as_admin, balance

USDT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
ADDR = "TShopTestAddress1111111111111111111"
_SESSIONS = []


def db():
    s = next(dbmod.get_db())
    _SESSIONS.append(s)
    return s


@pytest.fixture(autouse=True)
def _close_sessions(engine):
    yield
    while _SESSIONS:
        _SESSIONS.pop().close()


class FakeWatcher:
    def __init__(self):
        self.transfers = []
        self.fail = False
        self.calls = 0

    def add(self, amount, tx, when=None, sender="TSender"):
        self.transfers.append({"tx_id": tx, "amount": Decimal(str(amount)), "from_address": sender,
                               "happened_at": when or datetime.now(timezone.utc), "raw": {"tx": tx}})

    def fetch(self, since):
        self.calls += 1
        if self.fail:
            raise ChainError("TronGrid ответил 503")
        return [t for t in self.transfers if t["happened_at"] >= since]


@pytest.fixture
def trc(client):
    w = FakeWatcher()
    set_watchers({"trc20": w})
    payments_router._last_manual_check.clear()
    return w


def login_buyer(client, email="user@example.com", username="user1"):
    client.cookies.clear()
    r = register(client, email=email, username=username)
    if r.status_code != 201:
        client.post("/api/auth/login", json={"email": email, "password": "password123"})
    return client.get("/api/auth/me").json()["id"]


def make_admin(client):
    client.cookies.clear()
    register(client, email="boss@example.com", username="boss")


def run_check():
    check_all(db())


def test_methods_lists_only_configured(client, trc):
    r = client.get("/api/payments/methods").json()["items"]
    assert [m["method"] for m in r] == ["trc20"]
    assert r[0]["min"] == "1.00" and r[0]["ttl_minutes"] == 30


def test_invoice_has_unique_tail_and_wallet(client, trc):
    login_buyer(client)
    amounts = set()
    for _ in range(3):
        r = client.post("/api/payments", json={"method": "trc20", "amount": "50"})
        assert r.status_code == 201, r.text
        p = r.json()
        assert p["pay_to"] == ADDR and p["status"] == "pending" and p["amount"] == "50.00"
        pay = Decimal(p["pay_amount"])
        assert Decimal("50.0001") <= pay <= Decimal("50.0099")
        amounts.add(pay)
    assert len(amounts) == 3
    # 4th open invoice is refused
    r = client.post("/api/payments", json={"method": "trc20", "amount": "50"})
    assert r.status_code == 429


@pytest.mark.parametrize("amount,code", [("0.5", 422), ("30001", 422), ("10.123", 422)])
def test_invoice_validation(client, trc, amount, code):
    login_buyer(client)
    assert client.post("/api/payments", json={"method": "trc20", "amount": amount}).status_code == code


def test_unknown_or_unconfigured_method(client, trc):
    login_buyer(client)
    assert client.post("/api/payments", json={"method": "bybit_uid", "amount": "10"}).status_code == 400
    client.cookies.clear()
    assert client.post("/api/payments", json={"method": "trc20", "amount": "10"}).status_code == 401


def test_exact_transfer_is_credited_once(client, trc):
    login_buyer(client)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "25"}).json()
    trc.add(p["pay_amount"], "tx-1")
    run_check()
    run_check()  # seeing the same transfer again must not credit twice
    got = client.get(f"/api/payments/{p['id']}").json()
    assert got["status"] == "completed" and got["credited"] == p["pay_amount"]
    assert balance(client) == f"{Decimal(p['pay_amount']):.4f}"
    s = db()
    rows = s.scalars(select(LedgerEntry).where(LedgerEntry.reason == "topup")).all()
    assert len(rows) == 1 and rows[0].ref == p["id"]
    t = s.scalar(select(IncomingTransfer).where(IncomingTransfer.tx_id == "tx-1"))
    assert t.status == "matched"
    assert any("Пополнение" in m for m in notify_mod.sent_log)


def test_amount_with_trailing_zeros_matches(client, trc):
    login_buyer(client)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "10"}).json()
    trc.add(Decimal(p["pay_amount"]).quantize(Decimal("0.000001")), "tx-z")  # 10.003700 from the chain
    run_check()
    assert client.get(f"/api/payments/{p['id']}").json()["status"] == "completed"


def test_wrong_amount_goes_to_admin_then_assigned_once(client, trc):
    make_admin(client)
    uid = login_buyer(client)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "20"}).json()
    trc.add("20", "tx-round")  # customer forgot the tail
    run_check()
    assert client.get(f"/api/payments/{p['id']}").json()["status"] == "pending"
    assert balance(client) == "0.0000"
    assert any("без счёта" in m for m in notify_mod.sent_log)
    as_admin(client)
    tr = client.get("/api/admin/transfers").json()["items"]
    assert len(tr) == 1 and tr[0]["amount"] == "20.0000" and tr[0]["status"] == "unmatched"
    r = client.post(f"/api/admin/transfers/{tr[0]['id']}/assign", json={"payment_id": p["id"], "note": "без хвостика"})
    assert r.status_code == 200, r.text
    r2 = client.post(f"/api/admin/transfers/{tr[0]['id']}/assign", json={"user_id": uid, "note": "ещё раз"})
    assert r2.status_code == 409
    login_buyer(client)
    assert balance(client) == "20.0000"
    got = client.get(f"/api/payments/{p['id']}").json()
    assert got["status"] == "completed" and got["credited"] == "20.0000"


def test_assign_directly_to_user_and_ignore(client, trc):
    make_admin(client)
    uid = login_buyer(client)
    trc.add("7.5", "tx-a")
    trc.add("0.01", "tx-spam")
    run_check()
    as_admin(client)
    items = {t["tx_id"]: t for t in client.get("/api/admin/transfers").json()["items"]}
    assert client.post(f"/api/admin/transfers/{items['tx-a']['id']}/assign",
                       json={"user_id": uid, "note": "клиент прислал скрин"}).status_code == 200
    assert client.post(f"/api/admin/transfers/{items['tx-spam']['id']}/ignore",
                       json={"note": "спам"}).status_code == 200
    assert client.get("/api/admin/transfers").json()["total"] == 0
    login_buyer(client)
    assert balance(client) == "7.5000"


def test_late_or_early_transfer_not_auto_credited(client, trc):
    login_buyer(client)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "30"}).json()
    s = db()
    pay = s.scalar(select(Payment).where(Payment.public_id == p["id"]))
    created = pay.created_at if pay.created_at.tzinfo else pay.created_at.replace(tzinfo=timezone.utc)
    trc.add(p["pay_amount"], "tx-early", when=created - timedelta(minutes=30))
    run_check()
    assert client.get(f"/api/payments/{p['id']}").json()["status"] == "pending"
    # invoice expires; a later transfer with that amount is not auto-credited
    pay.expires_at = datetime.now(timezone.utc) - GRACE - timedelta(minutes=1)
    s.commit()
    assert expire_payments(db()) == 1
    trc.add(p["pay_amount"], "tx-late")
    run_check()
    assert client.get(f"/api/payments/{p['id']}").json()["status"] == "expired"
    assert balance(client) == "0.0000"
    statuses = {t.tx_id: t.status for t in db().scalars(select(IncomingTransfer)).all()}
    assert statuses == {"tx-early": "unmatched", "tx-late": "unmatched"}


def test_transfer_within_grace_after_expiry_is_credited(client, trc):
    login_buyer(client)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "12"}).json()
    s = db()
    pay = s.scalar(select(Payment).where(Payment.public_id == p["id"]))
    pay.expires_at = datetime.now(timezone.utc) - timedelta(minutes=2)  # shown as expired, still in grace
    s.commit()
    assert client.get(f"/api/payments/{p['id']}").json()["status"] == "expired"
    trc.add(p["pay_amount"], "tx-slow")
    run_check()
    assert client.get(f"/api/payments/{p['id']}").json()["status"] == "completed"


def test_amount_not_reused_after_expiry(client, trc):
    login_buyer(client)
    seen = set()
    for _ in range(6):
        p = client.post("/api/payments", json={"method": "trc20", "amount": "5"}).json()
        seen.add(p["pay_amount"])
        s = db()
        pay = s.scalar(select(Payment).where(Payment.public_id == p["id"]))
        pay.expires_at = datetime.now(timezone.utc) - GRACE - timedelta(minutes=1)
        s.commit()
        expire_payments(db())
    assert len(seen) == 6


def test_watcher_error_is_reported_not_crashing(client, trc):
    make_admin(client)
    trc.fail = True
    run_check()
    run_check()
    assert sum("Не получается проверить" in m for m in notify_mod.sent_log) == 1  # no spam
    as_admin(client)
    st = client.get("/api/admin/payments/status").json()["methods"]
    assert st[0]["method"] == "trc20" and st[0]["ok"] is False


def test_other_users_invoice_hidden_and_manual_check(client, trc):
    login_buyer(client)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "9"}).json()
    trc.add(p["pay_amount"], "tx-9")
    calls = trc.calls
    assert client.post(f"/api/payments/{p['id']}/check").json()["status"] == "completed"
    assert trc.calls == calls + 1
    login_buyer(client, email="other@example.com", username="other1")
    assert client.get(f"/api/payments/{p['id']}").status_code == 404
    assert client.get("/api/payments").json()["total"] == 0


def test_admin_stats_include_topups(client, trc):
    make_admin(client)
    login_buyer(client)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "40"}).json()
    trc.add(p["pay_amount"], "tx-40")
    run_check()
    as_admin(client)
    st = client.get("/api/admin/stats?days=1").json()
    assert st["topups_count"] == 1 and st["topups_total"] == f"{Decimal(p['pay_amount']):.4f}"
    assert st["customer_balances"] == f"{Decimal(p['pay_amount']):.4f}"
    users = client.get("/api/admin/users?q=user1").json()
    assert users["total"] == 1 and users["items"][0]["balance"] == f"{Decimal(p['pay_amount']):.4f}"
    detail = client.get(f"/api/admin/users/{users['items'][0]['id']}").json()
    assert detail["payments"][0]["status"] == "completed" and detail["ledger"][0]["reason"] == "topup"


def test_blocked_user_cannot_pay(client, trc):
    make_admin(client)
    uid = login_buyer(client)
    buyer = client.cookies.get("session")
    as_admin(client)
    assert client.post(f"/api/admin/users/{uid}/block", json={"blocked": True}).status_code == 200
    client.cookies.clear()
    client.cookies.set("session", buyer)
    # blocking logs the client out everywhere at once; logging in again is refused
    assert client.post("/api/payments", json={"method": "trc20", "amount": "10"}).status_code == 401


# ---------------- provider response parsing (formats from public docs) ----------------

def test_trongrid_parsing_filters_fake_tokens_and_pages():
    pages = [
        {"success": True, "data": [
            {"transaction_id": "a1", "token_info": {"address": USDT, "decimals": 6, "symbol": "USDT"},
             "block_timestamp": 1765000000000, "from": "TFrom", "to": ADDR, "type": "Transfer", "value": "50003700"},
            {"transaction_id": "fake", "token_info": {"address": "TFakeToken", "decimals": 6, "symbol": "USDT"},
             "block_timestamp": 1765000000000, "from": "TFrom", "to": ADDR, "type": "Transfer", "value": "50003700"},
        ], "meta": {"fingerprint": "fp2"}},
        {"success": True, "data": [
            {"transaction_id": "a2", "token_info": {"address": USDT, "decimals": 6},
             "block_timestamp": 1765000001000, "from": "TFrom", "to": ADDR, "type": "Transfer", "value": "1000000"},
        ], "meta": {}},
    ]
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        assert req.url.path == f"/v1/accounts/{ADDR}/transactions/trc20"
        assert req.url.params["only_confirmed"] == "true" and req.url.params["contract_address"] == USDT
        return httpx.Response(200, json=pages[1] if req.url.params.get("fingerprint") == "fp2" else pages[0])

    w = TronGridWatcher("https://tron.test", ADDR, USDT, transport=httpx.MockTransport(handler))
    out = w.fetch(datetime.now(timezone.utc) - timedelta(hours=1))
    assert [(t["tx_id"], t["amount"]) for t in out] == [("a1", Decimal("50.0037")), ("a2", Decimal("1"))]
    assert len(seen) == 2


def test_trongrid_http_error_raises_chain_error():
    w = TronGridWatcher("https://tron.test", ADDR, USDT,
                        transport=httpx.MockTransport(lambda r: httpx.Response(429, json={"success": False})))
    with pytest.raises(ChainError):
        w.fetch(datetime.now(timezone.utc))


def test_bybit_parsing_and_signature():
    def handler(req: httpx.Request):
        assert req.url.path == "/v5/asset/deposit/query-internal-record"
        for h in ("X-BAPI-API-KEY", "X-BAPI-SIGN", "X-BAPI-TIMESTAMP", "X-BAPI-RECV-WINDOW"):
            assert req.headers.get(h)
        assert "secret" not in str(req.url) and req.headers["X-BAPI-API-KEY"] == "key"
        return httpx.Response(200, json={"retCode": 0, "retMsg": "success", "result": {"rows": [
            {"id": "1001", "type": 1, "coin": "USDT", "amount": "15.0042", "status": 2, "address": "user@mail",
             "createdTime": "1765000000000", "txID": ""},
            {"id": "1002", "type": 1, "coin": "USDT", "amount": "9", "status": 1, "address": "x",
             "createdTime": "1765000000000"},
            {"id": "1003", "type": 1, "coin": "BTC", "amount": "1", "status": 2, "address": "x",
             "createdTime": "1765000000000"},
        ], "nextPageCursor": ""}})

    w = BybitUidWatcher("https://bybit.test", "key", "secret", transport=httpx.MockTransport(handler))
    out = w.fetch(datetime.now(timezone.utc) - timedelta(hours=1))
    assert [(t["tx_id"], t["amount"]) for t in out] == [("bybit:1001", Decimal("15.0042"))]


def test_bybit_error_code_raises():
    w = BybitUidWatcher("https://bybit.test", "key", "secret", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"retCode": 10003, "retMsg": "API key is invalid."})))
    with pytest.raises(ChainError):
        w.fetch(datetime.now(timezone.utc))


@pytest.mark.skipif(not __import__("os").environ.get("TEST_DATABASE_URL", "").startswith("postgresql"),
                    reason="row locks need PostgreSQL")
def test_parallel_checks_credit_once(client, trc):
    import threading
    login_buyer(client)
    p = client.post("/api/payments", json={"method": "trc20", "amount": "100"}).json()
    trc.add(p["pay_amount"], "tx-race")
    barrier = threading.Barrier(5)

    def worker():
        s = next(dbmod.get_db())
        try:
            barrier.wait()
            check_method(s, "trc20", trc)
        finally:
            s.close()

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert balance(client) == f"{Decimal(p['pay_amount']):.4f}"
    assert len(db().scalars(select(LedgerEntry).where(LedgerEntry.reason == "topup")).all()) == 1
