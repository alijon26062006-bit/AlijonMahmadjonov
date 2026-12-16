"""API для сайтов: ключи, счета, вебхуки с подписью, страница оплаты, документация."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from dcpay_server import db, service, webhooks
from dcpay_server.api import Deps, make_app
from dcpay_server.objects import Links

SHOP = 501
OTHER = 502
LINKS = Links("PayTestBot", "https://pay.example.tj")

CREDIT = ("Zachislenie\nSumma {amount} TJS\nKomis 0.00 TJS\nZachislenie {amount} TJS\n"
          "Data 15:00 16.12.26\nOtpravitel 9921022***8383\nKod {code}\n"
          "Karta 4713380000001234\nBalans 1.00 TJS")


class Notifier:
    def __init__(self):
        self.calls = []

    async def paid(self, invoice, payment):
        self.calls.append(("paid", invoice["id"]))

    async def unmatched(self, merchant_id, payment):
        self.calls.append(("unmatched", merchant_id))

    async def manual(self, merchant_id, payment, reason_key):
        self.calls.append(("manual", merchant_id))

    async def expired(self, invoice):
        self.calls.append(("expired", invoice["id"]))


def make_shop(conn, uid=SHOP, name="Обувь", card="4444555566667777"):
    db.ensure_merchant(conn, uid)
    db.update_merchant(conn, uid, shop_name=name, card_number=card)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "api.db")
    make_shop(c)
    make_shop(c, OTHER, "Другой", "1111222233334444")
    yield c
    c.close()


@pytest.fixture
async def api(conn):
    trouble = []

    async def on_trouble(mid, url, err):
        trouble.append((mid, url, err))

    hooks = webhooks.Webhooks(conn, LINKS, allow_private=True, on_trouble=on_trouble)
    deps = Deps(conn=conn, links=LINKS, webhooks=hooks, allow_private_webhooks=True)
    client = TestClient(TestServer(make_app(deps)))
    await client.start_server()
    client.key = db.create_api_key(conn, SHOP)
    client.auth = {"Authorization": f"Bearer {client.key}"}
    client.hooks = hooks
    client.trouble = trouble
    client.deps = deps
    yield client
    await hooks.close()
    await client.close()


@pytest.fixture
async def receiver():
    """Сайт продавца: принимает вебхуки, отвечает кодом из .status."""
    got = []
    state = {"status": 200}

    async def hook(request):
        got.append((dict(request.headers), await request.read()))
        return web.Response(status=state["status"], text="ok")

    app = web.Application()
    app.router.add_post("/hook", hook)
    server = TestServer(app)
    await server.start_server()
    yield {"url": str(server.make_url("/hook")), "got": got, "state": state}
    await server.close()


async def create(api, **body):
    return await api.post("/api/v1/invoices", json=body, headers=api.auth)


# ── ключи ───────────────────────────────────────────────────────────────────

async def test_no_key_wrong_key_and_revoked_key(api, conn):
    r = await api.get("/api/v1/me")
    assert r.status == 401 and (await r.json())["error"]["code"] == "unauthorized"
    r = await api.get("/api/v1/me", headers={"Authorization": "Bearer dcp_nope"})
    assert (await r.json())["error"]["code"] == "invalid_api_key"

    r = await api.get("/api/v1/me", headers={"X-Api-Key": api.key})
    assert r.status == 200
    me = await r.json()
    assert me["name"] == "Обувь" and me["card_number"] == "4444 5555 6666 7777"
    assert me["bank_connected"] is False

    new = db.create_api_key(conn, SHOP)               # новый ключ — старый перестаёт работать
    assert (await api.get("/api/v1/me", headers=api.auth)).status == 401
    assert (await api.get("/api/v1/me", headers={"Authorization": f"Bearer {new}"})).status == 200
    db.revoke_api_keys(conn, SHOP)
    assert (await api.get("/api/v1/me", headers={"Authorization": f"Bearer {new}"})).status == 401


def test_key_is_stored_only_as_hash(conn):
    key = db.create_api_key(conn, SHOP)
    row = db.active_api_key(conn, SHOP)
    assert key.startswith("dcp_") and len(key) >= 40
    assert key not in json.dumps(dict(row)) and row["hint"].startswith(key[:8])
    assert db.key_owner(conn, key)["id"] == SHOP


async def test_blocked_shop(api, conn):
    db.update_merchant(conn, SHOP, blocked=1)
    r = await api.get("/api/v1/me", headers=api.auth)
    assert r.status == 403 and (await r.json())["error"]["code"] == "shop_blocked"


# ── счета ───────────────────────────────────────────────────────────────────

async def test_create_invoice_gives_unique_amounts(api):
    r1 = await create(api, amount="50", order_id="A-1", description="Кроссовки",
                      metadata={"cart": [1, 2]}, return_url="https://shop.tj/thanks")
    assert r1.status == 201
    inv = await r1.json()
    assert inv["amount"] == "50.00" and inv["price"] == "50.00" and inv["status"] == "open"
    assert inv["order_id"] == "A-1" and inv["metadata"] == {"cart": [1, 2]}
    assert inv["description"] == "Кроссовки" and inv["source"] == "api"
    assert inv["pay_url"].startswith("https://pay.example.tj/pay/")         # не в Telegram-боте
    assert inv["pay_page_url"] == inv["pay_url"] and inv["receipt"] is None
    assert inv["card_number"] == "4444 5555 6666 7777"

    inv2 = await (await create(api, amount=50)).json()
    inv3 = await (await create(api, amount_dirams=5000)).json()
    assert [inv2["amount"], inv3["amount"]] == ["50.01", "50.02"]


async def test_same_order_id_returns_same_invoice(api):
    a = await create(api, amount="10.50", order_id="X")
    b = await create(api, amount="10.50", order_id="X")
    assert a.status == 201 and b.status == 200
    assert (await a.json())["id"] == (await b.json())["id"]
    c = await create(api, amount="11", order_id="X")
    assert c.status == 409 and (await c.json())["error"]["code"] == "order_id_conflict"


async def test_cancelled_order_can_be_created_again(api):
    a = await (await create(api, amount="7", order_id="Y")).json()
    r = await api.post(f"/api/v1/invoices/{a['id']}/cancel", headers=api.auth)
    assert (await r.json())["status"] == "cancelled"
    b = await create(api, amount="7", order_id="Y")
    assert b.status == 201 and (await b.json())["id"] != a["id"]


@pytest.mark.parametrize("body,code", [
    ({}, "amount_required"),
    ({"amount": "abc"}, "invalid_amount"),
    ({"amount": "1.005"}, "invalid_amount"),
    ({"amount": -5}, "invalid_amount"),
    ({"amount": True}, "amount_required"),
    ({"amount": "9999999"}, "amount_too_large"),
    ({"amount": "5", "lifetime_minutes": 2}, "invalid_lifetime"),
    ({"amount": "5", "metadata": [1]}, "invalid_metadata"),
    ({"amount": "5", "order_id": "a\nb<script>"}, "invalid_order_id"),
    ({"amount": "5", "return_url": "javascript:alert(1)"}, "invalid_return_url"),
])
async def test_bad_input(api, body, code):
    r = await create(api, **body)
    assert r.status == 400
    assert (await r.json())["error"]["code"] == code


async def test_form_encoded_and_bad_json(api):
    r = await api.post("/api/v1/invoices", data={"amount": "12,5", "order_id": "F"}, headers=api.auth)
    assert r.status == 201 and (await r.json())["amount"] == "12.50"
    r = await api.post("/api/v1/invoices", data="{oops", headers={**api.auth,
                                                                  "Content-Type": "application/json"})
    assert (await r.json())["error"]["code"] == "invalid_json"


async def test_shop_not_ready(api, conn):
    db.update_merchant(conn, SHOP, card_number=None)
    r = await create(api, amount="5")
    assert r.status == 409 and (await r.json())["error"]["code"] == "shop_not_ready"


async def test_lifetime_and_no_free_amount(api, conn):
    inv = await (await create(api, amount="3", lifetime_minutes=60)).json()
    from datetime import datetime
    span = datetime.fromisoformat(inv["expires_at"]) - datetime.fromisoformat(inv["created_at"])
    assert span == timedelta(minutes=60)
    for _ in range(99):
        db.create_invoice(conn, SHOP, 300)
    r = await create(api, amount="3")
    assert r.status == 409 and (await r.json())["error"]["code"] == "no_free_amount"


async def test_list_filter_and_pages(api):
    ids = [(await (await create(api, amount=str(n))).json())["id"] for n in range(1, 6)]
    await api.post(f"/api/v1/invoices/{ids[0]}/cancel", headers=api.auth)
    page = await (await api.get("/api/v1/invoices?limit=2", headers=api.auth)).json()
    assert [i["id"] for i in page["data"]] == [ids[4], ids[3]] and page["has_more"]
    nxt = await (await api.get(f"/api/v1/invoices?limit=2&before={page['next_before']}",
                               headers=api.auth)).json()
    assert [i["id"] for i in nxt["data"]] == [ids[2], ids[1]]
    cancelled = await (await api.get("/api/v1/invoices?status=cancelled", headers=api.auth)).json()
    assert [i["id"] for i in cancelled["data"]] == [ids[0]]
    r = await api.get("/api/v1/invoices?status=bogus", headers=api.auth)
    assert r.status == 400


async def test_cannot_see_other_shop_invoice(api, conn):
    other = db.create_invoice(conn, OTHER, 500)
    assert (await api.get(f"/api/v1/invoices/{other['id']}", headers=api.auth)).status == 404
    assert (await api.post(f"/api/v1/invoices/{other['id']}/cancel", headers=api.auth)).status == 404
    assert (await api.get("/api/v1/invoices/abc", headers=api.auth)).status == 404


async def test_cannot_cancel_paid(api, conn):
    inv = await (await create(api, amount="5")).json()
    db.mark_paid(conn, inv["id"], by="manual")
    r = await api.post(f"/api/v1/invoices/{inv['id']}/cancel", headers=api.auth)
    assert r.status == 409 and (await r.json())["error"]["code"] == "invoice_not_cancellable"


async def test_bank_notification_marks_api_invoice_paid(api, conn):
    inv = await (await create(api, amount="50", order_id="Z")).json()
    svc = service.Service(conn, Notifier())
    assert await svc.on_bank_message(SHOP, 10, CREDIT.format(amount="50.00", code="777"),
                                     db.utcnow()) == service.MATCHED
    got = await (await api.get(f"/api/v1/invoices/{inv['id']}", headers=api.auth)).json()
    assert got["status"] == "paid" and got["paid_by"] == "auto"
    assert got["payment"]["amount"] == "50.00" and got["payment"]["bank_code"] == "777"
    pays = await (await api.get("/api/v1/payments", headers=api.auth)).json()
    assert pays["data"][0]["invoice_id"] == inv["id"]


async def test_unknown_route_is_json(api):
    r = await api.get("/api/v1/nope", headers=api.auth)
    assert r.status == 404 and (await r.json())["error"]["code"] == "not_found"
    r = await api.delete("/api/v1/invoices", headers=api.auth)
    assert r.status == 405


async def test_rate_limit(api, monkeypatch):
    from dcpay_server import api as api_mod
    monkeypatch.setattr(api_mod, "RATE_BURST", 3)
    monkeypatch.setattr(api_mod, "RATE_PER_SECOND", 0.001)
    codes = [(await api.get("/api/v1/me", headers=api.auth)).status for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[-1] == 429


# ── события и вебхуки ───────────────────────────────────────────────────────

async def test_events_feed_without_webhook(api, conn):
    inv = await (await create(api, amount="5")).json()
    db.mark_paid(conn, inv["id"], by="manual")
    feed = await (await api.get("/api/v1/events", headers=api.auth)).json()
    assert [e["type"] for e in feed["data"]] == ["invoice.paid"]
    ev = feed["data"][0]
    assert ev["data"]["invoice"]["id"] == inv["id"] and ev["delivery"]["status"] == "off"
    again = await (await api.get(f"/api/v1/events?after={feed['next_after']}", headers=api.auth)).json()
    assert again["data"] == []


async def test_webhook_signed_delivery(api, conn, receiver):
    r = await api.put("/api/v1/webhook", json={"url": receiver["url"]}, headers=api.auth)
    hook = await r.json()
    assert hook["url"] == receiver["url"] and hook["secret"].startswith("whsec_")

    inv = await (await create(api, amount="20", order_id="W-1")).json()
    await api.post(f"/api/v1/invoices/{inv['id']}/cancel", headers=api.auth)
    assert await api.hooks.run_once() == 1

    headers, body = receiver["got"][0]
    assert headers["X-DCPay-Event"] == "invoice.cancelled"
    assert webhooks.verify(hook["secret"], headers["X-DCPay-Signature"], body)
    assert not webhooks.verify("whsec_wrong", headers["X-DCPay-Signature"], body)
    event = json.loads(body)
    assert event["data"]["invoice"]["order_id"] == "W-1"
    assert db.get_event(conn, event["id"])["delivery"] == "delivered"
    assert await api.hooks.run_once() == 0          # второй раз не шлём


async def test_webhook_retries_then_gives_up_and_warns(api, conn, receiver):
    await api.put("/api/v1/webhook", json={"url": receiver["url"]}, headers=api.auth)
    receiver["state"]["status"] = 500
    inv = await (await create(api, amount="20")).json()
    db.mark_paid(conn, inv["id"], by="manual")
    ev_id = (await (await api.get("/api/v1/events", headers=api.auth)).json())["data"][0]["id"]

    for _ in range(len(db.RETRY_DELAYS) + 1):
        conn.execute("UPDATE events SET next_attempt_at='2000-01-01T00:00:00+00:00' WHERE id=?", (ev_id,))
        await api.hooks.run_once()
    ev = db.get_event(conn, ev_id)
    assert ev["delivery"] == "failed" and "HTTP 500" in ev["last_error"]
    assert len(receiver["got"]) == len(db.RETRY_DELAYS) + 1
    bodies = {b for _, b in receiver["got"]}
    assert len(bodies) == 1                          # каждая попытка — то же тело
    assert api.trouble and api.trouble[0][0] == SHOP

    receiver["state"]["status"] = 204
    r = await api.post(f"/api/v1/events/{ev_id}/resend", headers=api.auth)
    assert r.status == 200
    await api.hooks.run_once()
    assert db.get_event(conn, ev_id)["delivery"] == "delivered"


async def test_webhook_test_ping(api, receiver):
    r = await api.post("/api/v1/webhook/test", headers=api.auth)
    assert (await r.json())["error"]["code"] == "webhook_not_set"
    await api.put("/api/v1/webhook", json={"url": receiver["url"]}, headers=api.auth)
    res = await (await api.post("/api/v1/webhook/test", headers=api.auth)).json()
    assert res["delivered"] is True
    assert json.loads(receiver["got"][0][1])["type"] == "ping"
    feed = await (await api.get("/api/v1/events", headers=api.auth)).json()
    assert feed["data"] == []                       # ping не попадает в ленту
    assert await api.hooks.run_once() == 0


@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://10.0.0.5/x", "http://localhost/x",
                                 "http://169.254.169.254/latest", "ftp://shop.tj/x", "shop.tj",
                                 "http://user:pw@shop.tj/x", "http://[::1]/x", "http://intranet/x"])
def test_internal_webhook_urls_refused(url):
    assert webhooks.url_problem(url) is not None


def test_public_webhook_url_ok():
    assert webhooks.url_problem("https://shop.tj/dcpay/webhook") is None


async def test_put_webhook_rejects_bad_url(api):
    r = await api.put("/api/v1/webhook", json={"url": "ftp://x"}, headers=api.auth)
    assert r.status == 400 and (await r.json())["error"]["code"] == "invalid_url"


async def test_resolver_blocks_private_dns():
    resolver = webhooks.PublicOnlyResolver()
    with pytest.raises(webhooks.UnsafeAddress):
        await resolver.resolve("localhost", 80)
    await resolver.close()


# ── страница оплаты и документация ──────────────────────────────────────────

async def test_pay_page_and_status(api, conn):
    inv = await (await create(api, amount="15", description="<b>сумка</b>",
                              return_url="https://shop.tj/ok")).json()
    token = inv["pay_page_url"].rsplit("/", 1)[1]
    r = await api.get(f"/pay/{token}")
    html = await r.text()
    assert r.status == 200 and "15.00" in html and "<b>сумка</b>" not in html
    st = await (await api.get(f"/pay/{token}/status")).json()
    assert st["status"] == "open" and st["card_number"] == "4444 5555 6666 7777"
    assert st["return_url"] is None and st["seconds_left"] > 0
    db.mark_paid(conn, inv["id"], by="manual")
    st = await (await api.get(f"/pay/{token}/status")).json()
    assert st["status"] == "paid" and st["return_url"] == "https://shop.tj/ok"
    assert (await api.get("/pay/nope-nope")).status == 404


async def test_docs_and_openapi(api):
    html = await (await api.get("/docs")).text()
    assert "https://pay.example.tj/api/v1/invoices" in html and "X-DCPay-Signature" in html
    spec = await (await api.get("/openapi.json")).json()
    assert spec["servers"][0]["url"] == "https://pay.example.tj"
    assert "/api/v1/invoices" in spec["paths"] and "invoice.paid" in spec["webhooks"]
    assert (await (await api.get("/api/v1/health")).json())["ok"] is True
