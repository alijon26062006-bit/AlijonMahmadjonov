import hashlib
import hmac
import json
import os
import socket
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app import db as dbmod, webhooks
from app.config import get_settings
from app.models import ApiKey, LedgerEntry, Order, WebhookDelivery
from app.orders_service import sync_pending
from app.webhooks import send_due
from tests.conftest import register
from tests.test_orders import FIELDS, OFFERS, as_admin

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


def setup_dev(client, balance="10", markup=None, enable=True):
    """Admin + developer; admin credits the developer and switches API on. Leaves the developer logged in."""
    client.cookies.clear()
    register(client, email="boss@example.com", username="boss")
    client.cookies.clear()
    uid = register(client, email="dev@example.com", username="dev01").json()["id"]
    as_admin(client)
    if balance:
        client.post(f"/api/admin/users/{uid}/balance", json={"amount": balance, "note": "test credit"})
    if enable:
        r = client.put(f"/api/admin/users/{uid}/api", json={"api_enabled": True, "markup_percent": markup})
        assert r.status_code == 200, r.text
    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "dev@example.com", "password": "password123"})
    return uid


def new_key(client, test=False, **kw):
    r = client.post("/api/account/api/keys", json={"name": "my shop", "test": test, **kw})
    assert r.status_code == 201, r.text
    return r.json()["key"]


def api(client, key, method, path, **kw):
    headers = kw.pop("headers", {})
    saved = dict(client.cookies)
    client.cookies.clear()  # API must work without the website session
    try:
        return client.request(method, "/api/v1" + path, headers={"X-API-Key": key, **headers}, **kw)
    finally:
        for k, v in saved.items():
            client.cookies.set(k, v)


TOPUP = {"type": "topup", "category_id": "pubg", "offer_id": "60uc", "fields": FIELDS}


def test_api_open_to_all_by_default_admin_can_close(client):
    uid = setup_dev(client, enable=False)
    d = client.get("/api/account/api").json()
    assert d["allowed"] is True and d["access_mode"] == "all"  # any client can sell our goods in their shop
    assert client.post("/api/account/api/keys", json={"name": "x"}).status_code == 201
    as_admin(client)
    # the admin may switch the whole shop to "approval only"…
    assert client.put("/api/admin/settings/api", json={"mode": "approval"}).json()["mode"] == "approval"
    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "dev@example.com", "password": "password123"})
    assert client.get("/api/account/api").json()["allowed"] is False
    assert client.post("/api/account/api/keys", json={"name": "y"}).status_code == 403
    # …and then open it for one client
    as_admin(client)
    client.put(f"/api/admin/users/{uid}/api", json={"api_enabled": True})
    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "dev@example.com", "password": "password123"})
    assert client.get("/api/account/api").json()["allowed"] is True
    # back to "follow the shop mode" (null)
    as_admin(client)
    client.put(f"/api/admin/users/{uid}/api", json={"api_enabled": None})
    assert client.put("/api/admin/settings/api", json={"mode": "all"}).json()["mode"] == "all"
    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "dev@example.com", "password": "password123"})
    assert client.get("/api/account/api").json()["allowed"] is True


def test_key_shown_once_hash_stored_and_revocable(client):
    setup_dev(client)
    key = new_key(client)
    assert key.startswith("sk_live_") and len(key) > 40
    listed = client.get("/api/account/api").json()["keys"]
    assert len(listed) == 1 and "key" not in listed[0] and key.startswith(listed[0]["prefix"])
    row = db().scalar(select(ApiKey))
    assert row.key_hash == hashlib.sha256(key.encode()).hexdigest() and key not in row.key_hash
    me = api(client, key, "GET", "/me").json()
    assert me["balance"] == "10.00" and me["mode"] == "live" and me["currency"] == "USD"
    assert client.delete(f"/api/account/api/keys/{listed[0]['id']}").status_code == 204
    r = api(client, key, "GET", "/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"


def test_errors_have_codes(client):
    setup_dev(client)
    r = client.get("/api/v1/me")
    assert r.status_code == 401 and r.json() == {"error": {"code": "unauthorized",
                                                           "message": "Нужен ключ API в заголовке X-API-Key"}}
    assert api(client, "sk_live_wrong", "GET", "/me").status_code == 401
    key = new_key(client)
    r = api(client, key, "POST", "/orders", json=TOPUP)  # no Idempotency-Key
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    r = api(client, key, "POST", "/orders", json={"type": "nope"}, headers={"Idempotency-Key": "abcdefgh1"})
    assert r.status_code == 422


def test_bearer_header_works(client):
    setup_dev(client)
    key = new_key(client)
    client.cookies.clear()
    assert client.get("/api/v1/me", headers={"Authorization": f"Bearer {key}"}).status_code == 200


def test_admin_switch_off_blocks_existing_keys(client):
    uid = setup_dev(client)
    key = new_key(client)
    as_admin(client)
    client.put(f"/api/admin/users/{uid}/api", json={"api_enabled": False})
    r = api(client, key, "GET", "/me")
    assert r.status_code == 403 and r.json()["error"]["code"] == "api_disabled"


def test_personal_markup_in_api_and_site(client, mock):
    setup_dev(client, markup="5")
    mock.get("/topups/offers").respond(json=OFFERS)
    mock.get("/topups/validate-id").respond(json={"ok": True, "items": []})
    key = new_key(client)
    r = api(client, key, "GET", "/catalog/topups/pubg")
    assert r.status_code == 200, r.text
    assert r.json()["offers"][0]["price"] == "0.96"  # 0.9077 + 5%
    assert client.get("/api/catalog/topups/pubg").json()["offers"][0]["price"] == "0.96"  # logged-in site
    client.cookies.clear()
    assert client.get("/api/catalog/topups/pubg").json()["offers"][0]["price"] == "1.00"  # guest: 10%


def test_order_idempotency(client, mock):
    setup_dev(client)
    mock.get("/topups/offers").respond(json=OFFERS)
    route = mock.post("/topups/order").respond(json={"ok": True, "order": {"id": "s-1", "status": "processing"}})
    mock.get("/orders/s-1").respond(json={"ok": True, "order": {"id": "s-1", "status": "processing"}})
    key = new_key(client)
    h = {"Idempotency-Key": "order-0001"}
    r1 = api(client, key, "POST", "/orders", json=TOPUP, headers=h)
    assert r1.status_code == 201, r1.text
    o = r1.json()
    assert o["status"] == "processing" and o["client_ref"] == "order-0001" and o["price"] == "1.00"
    assert "cost" not in o and "supplier" not in json.dumps(o)
    r2 = api(client, key, "POST", "/orders", json=TOPUP, headers=h)
    assert r2.status_code == 200 and r2.json()["id"] == o["id"] and r2.headers["Idempotent-Replayed"] == "true"
    assert route.call_count == 1
    assert api(client, key, "GET", "/me").json()["balance"] == "9.00"
    other = {**TOPUP, "offer_id": "big"}
    r3 = api(client, key, "POST", "/orders", json=other, headers=h)
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "idempotency_conflict"
    assert api(client, key, "GET", "/orders/by-ref/order-0001").json()["id"] == o["id"]
    lst = api(client, key, "GET", "/orders").json()
    assert lst["total"] == 1
    tx = api(client, key, "GET", "/balance/transactions").json()["items"]
    assert tx[0]["reason"] == "order" and tx[0]["order_id"] == o["id"]


def test_order_error_codes(client, mock):
    setup_dev(client, balance="0.5")
    mock.get("/topups/offers").respond(json=OFFERS)
    key = new_key(client)
    r = api(client, key, "POST", "/orders", json=TOPUP, headers={"Idempotency-Key": "order-0002"})
    assert r.status_code == 402 and r.json()["error"]["code"] == "insufficient_balance"
    r = api(client, key, "POST", "/orders", json={**TOPUP, "expected_price": "0.50"},
            headers={"Idempotency-Key": "order-0003"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "price_changed"


def test_sandbox_orders_move_no_money(client, mock):
    setup_dev(client)
    mock.get("/topups/offers").respond(json=OFFERS)
    route = mock.post("/topups/order").respond(json={"ok": True})
    test_key = new_key(client, test=True)
    live_key = new_key(client)
    assert test_key.startswith("sk_test_")
    ok = api(client, test_key, "POST", "/orders", json=TOPUP, headers={"Idempotency-Key": "t-000001"}).json()
    bad = api(client, test_key, "POST", "/orders",
              json={**TOPUP, "fields": {**FIELDS, "player_id": "test_fail"}},
              headers={"Idempotency-Key": "t-000002"}).json()
    assert ok["test"] is True and ok["status"] == "processing"
    assert route.call_count == 0
    assert api(client, test_key, "GET", "/me").json()["balance"] == "10.00"
    s = db()
    for o in s.scalars(select(Order)).all():
        o.created_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    s.commit()
    sync_pending(db())
    assert api(client, test_key, "GET", f"/orders/{ok['id']}").json()["status"] == "completed"
    assert api(client, test_key, "GET", f"/orders/{bad['id']}").json()["status"] == "refunded"
    assert api(client, test_key, "GET", "/me").json()["balance"] == "10.00"
    assert db().scalar(select(LedgerEntry).where(LedgerEntry.reason != "admin")) is None
    # test orders are invisible for the live key and on the website, and not in admin stats
    assert api(client, live_key, "GET", "/orders").json()["total"] == 0
    assert api(client, live_key, "GET", f"/orders/{ok['id']}").status_code == 404
    assert client.get("/api/orders").json()["total"] == 0
    as_admin(client)
    assert client.get("/api/admin/stats").json()["completed_orders"] == 0


def test_rate_limit(client, monkeypatch):
    setup_dev(client)
    key = new_key(client)
    monkeypatch.setattr(get_settings(), "api_rate_per_minute", 3)
    codes = [api(client, key, "GET", "/me").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    r = api(client, key, "GET", "/me")
    assert r.json()["error"]["code"] == "rate_limited" and int(r.headers["Retry-After"]) >= 1


def test_ip_allowlist(client):
    setup_dev(client)
    assert client.post("/api/account/api/keys", json={"name": "x", "ip_allowlist": "not an ip"}).status_code == 422
    key = new_key(client, ip_allowlist="203.0.113.5, 198.51.100.0/24")
    r = api(client, key, "GET", "/me")
    assert r.status_code == 403 and r.json()["error"]["code"] == "ip_not_allowed"


# ---------------- webhooks ----------------

@pytest.fixture
def hook(monkeypatch):
    got = []
    state = {"status": 200}

    def handler(req: httpx.Request):
        got.append(req)
        return httpx.Response(state["status"])

    monkeypatch.setattr(webhooks, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(webhooks, "resolver", lambda host, port, proto=0: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34" if host == "hooks.example.com" else "10.0.0.5", port))])
    return got, state


def test_webhook_url_rules(client, hook):
    setup_dev(client)
    put = lambda url: client.put("/api/account/api/webhook", json={"url": url})  # noqa: E731
    assert put("http://hooks.example.com/x").status_code == 422
    assert put("https://internal.example.com/x").status_code == 422  # resolves to 10.0.0.5
    r = put("https://hooks.example.com/x")
    assert r.status_code == 200 and r.json()["secret"].startswith("whsec_")
    got, _ = hook
    t = client.post("/api/account/api/webhook/test").json()
    assert t == {"ok": True, "error": None} and got[-1].headers["X-Webhook-Event"] == "ping"


def test_webhook_sent_signed_and_retried(client, mock, hook):
    got, state = hook
    setup_dev(client)
    secret = client.put("/api/account/api/webhook", json={"url": "https://hooks.example.com/x"}).json()["secret"]
    mock.get("/topups/offers").respond(json=OFFERS)
    mock.post("/topups/order").respond(json={"ok": True, "order": {"id": "s-9", "status": "completed"}})
    key = new_key(client)
    o = api(client, key, "POST", "/orders", json=TOPUP, headers={"Idempotency-Key": "wh-000001"}).json()
    assert o["status"] == "completed"
    state["status"] = 500
    assert send_due(db()) == 1
    d = db().scalar(select(WebhookDelivery))
    assert d.status == "pending" and d.attempts == 1 and "500" in d.last_error
    assert send_due(db()) == 0  # not due yet (retry in 1 minute)
    s = db()
    d = s.scalar(select(WebhookDelivery))
    d.next_try_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    s.commit()
    state["status"] = 200
    assert send_due(db()) == 1
    assert db().scalar(select(WebhookDelivery)).status == "sent"
    req = got[-1]
    ts = req.headers["X-Webhook-Timestamp"]
    expected = "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + req.content, hashlib.sha256).hexdigest()
    assert req.headers["X-Webhook-Signature"] == expected
    body = json.loads(req.content)
    assert body["event"] == "order.completed" and body["data"]["id"] == o["id"]
    assert body["data"]["client_ref"] == "wh-000001"


def test_web_orders_do_not_send_webhooks(client, mock, hook):
    setup_dev(client)
    client.put("/api/account/api/webhook", json={"url": "https://hooks.example.com/x"})
    mock.get("/topups/offers").respond(json=OFFERS)
    mock.post("/topups/order").respond(json={"ok": True, "order": {"id": "s-10", "status": "completed"}})
    assert client.post("/api/orders/topup", json={"category_id": "pubg", "offer_id": "60uc",
                                                  "fields": FIELDS}).status_code == 201
    assert db().scalar(select(WebhookDelivery)) is None


def test_docs_page_available(client):
    assert client.get("/api/v1/docs").status_code == 200
    spec = client.get("/api/v1/openapi.json").json()
    assert "/orders" in spec["paths"] and "/me" in spec["paths"]


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql"),
                    reason="row locks need PostgreSQL")
def test_parallel_same_idempotency_key_one_order(client, mock):
    setup_dev(client)
    mock.get("/topups/offers").respond(json=OFFERS)
    mock.post("/topups/order").respond(json={"ok": True, "order": {"id": "p", "status": "processing"}})
    key = new_key(client)
    client.cookies.clear()
    barrier = threading.Barrier(5)
    codes = []

    def go():
        barrier.wait()
        codes.append(client.post("/api/v1/orders", json=TOPUP,
                                 headers={"X-API-Key": key, "Idempotency-Key": "race-0001"}).status_code)

    ts = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    assert sorted(codes) == [200, 200, 200, 200, 201]
    assert len(db().scalars(select(Order)).all()) == 1
    assert db().scalar(select(LedgerEntry).where(LedgerEntry.reason == "order")) is not None
    assert len(db().scalars(select(LedgerEntry).where(LedgerEntry.reason == "order")).all()) == 1


def test_new_product_types_via_api(client, mock):
    setup_dev(client, balance="20")
    from tests.test_products import GC
    mock.get("/giftcards/cards").respond(json=GC)
    live, test = new_key(client), new_key(client, test=True)
    assert api(client, live, "GET", "/catalog/giftcards/gp-us").json()["offers"][0]["price"] == "10.45"
    # sandbox: fake codes, no money, nothing sent to the supplier
    order_route = mock.post("/giftcards/order")
    r = api(client, test, "POST", "/orders", headers={"Idempotency-Key": "gc-test-0001"},
            json={"type": "gift_card", "category_id": "gp-us", "card_id": "10", "quantity": 2})
    assert r.status_code == 201, r.text
    oid = r.json()["id"]
    s = db()
    o = s.scalar(select(Order).where(Order.public_id == oid))
    o.created_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    s.commit()
    sync_pending(s)
    s.expire_all()
    o = s.scalar(select(Order).where(Order.public_id == oid))
    assert o.status == "completed" and len(o.delivery["codes"]) == 2 and o.delivery["codes"][0].startswith("TEST-")
    assert order_route.call_count == 0
    bad = api(client, live, "POST", "/orders", headers={"Idempotency-Key": "steam-0001"},
              json={"type": "steam_gift", "app_id": 1, "sub_id": 2, "region": "KZ", "invite_url": "https://x.com/p/1"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_request"
