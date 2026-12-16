"""Partner API v2: same paths / fields / {ok: …} envelope as the common reseller format, our prices and keys."""
import json

from sqlalchemy import select

from app.models import Order
from app.payments_service import set_watchers
from tests.test_dev_api import db, new_key, setup_dev, hook  # noqa: F401  (fixtures)
from tests.test_orders import FIELDS, OFFERS
from tests.test_products import GC, GK


def v2(client, key, method, path, **kw):
    headers = kw.pop("headers", {})
    saved = dict(client.cookies)
    client.cookies.clear()
    try:
        return client.request(method, "/api/v2" + path, headers={"X-API-Key": key, **headers} if key else headers, **kw)
    finally:
        for k, v in saved.items():
            client.cookies.set(k, v)


def test_auth_and_error_envelope(client):
    setup_dev(client)
    r = v2(client, None, "GET", "/me")
    assert r.status_code == 401 and r.json() == {"ok": False, "error": r.json()["error"], "code": "unauthorized"}
    key = new_key(client)
    me = v2(client, key, "GET", "/me").json()
    assert me["ok"] is True and me["login"] == "dev01" and me["mode"] == "live"
    assert me["summary"] == {"totalSpent": "0.0000", "totalOrders": 0}
    assert v2(client, key, "GET", "/balance").json() == {"ok": True, "balance": "10.0000", "currency": "USD"}
    # Bearer works too
    assert client.get("/api/v2/balance", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    # validation errors use the same envelope, status 400
    bad = v2(client, key, "POST", "/topups/order", json={"category_id": "pubg"})
    assert bad.status_code == 400 and bad.json()["ok"] is False and bad.json()["code"] == "invalid_request"
    tx = v2(client, key, "GET", "/transactions").json()
    assert tx["ok"] and tx["limit"] == 50 and tx["items"][0]["type"] == "credit"
    t0 = tx["items"][0]
    assert t0["balanceBefore"] == "0.0000" and t0["balanceAfter"] == "10.0000"
    assert v2(client, key, "GET", f"/transactions/{t0['id']}").json()["transaction"]["id"] == t0["id"]
    assert v2(client, key, "GET", "/transactions/999999").json()["code"] == "not_found"


def test_topups_catalog_and_order_with_idempotency(client, mock):
    setup_dev(client)
    mock.get("/topups").respond(json={"ok": True, "items": [
        {"category_id": f"c{i}", "name": f"Game {i}", "imageurl": "https://img/x.png"} for i in range(5)],
        "meta": {"has_more": False}})
    mock.get("/topups/offers").respond(json=OFFERS)
    mock.get("/topups/validate-id").respond(json={"ok": True, "items": []})
    route = mock.post("/topups/order").respond(json={"ok": True, "order": {"id": "s-1", "status": "processing"}})
    mock.get("/orders/s-1").respond(json={"ok": True, "order": {"id": "s-1", "status": "processing"}})
    key = new_key(client)
    p1 = v2(client, key, "GET", "/topups?limit=2").json()
    assert p1["kind"] == "topup" and [i["category_id"] for i in p1["items"]] == ["c0", "c1"]
    assert p1["meta"]["total"] == 5 and p1["meta"]["has_more"] is True
    p3 = v2(client, key, "GET", f"/topups?limit=2&cursor={p1['meta']['next_cursor']}").json()
    p3 = v2(client, key, "GET", f"/topups?limit=2&cursor={p3['meta']['next_cursor']}").json()
    assert [i["category_id"] for i in p3["items"]] == ["c4"] and p3["meta"]["next_cursor"] is None
    assert "imageurl" not in p1["items"][0] and "image" not in p1["items"][0]  # only on request
    ui = v2(client, key, "GET", "/topups?include_ui=1").json()["items"][0]
    assert ui["imageurl"] == "http://localhost:8000/api/catalog/img/topup/c0"  # our address, never the supplier's
    det = v2(client, key, "GET", "/topups/offers?category_id=c1&include_ui=1").json()
    assert det["imageurl"] == "http://localhost:8000/api/catalog/img/topup/c1"
    assert v2(client, key, "GET", "/topups?cursor=garbage").json()["code"] == "invalid_cursor"
    off = v2(client, key, "GET", "/topups/offers?category_id=pubg").json()
    assert off["offers"][0] == {"offer_id": "60uc", "name": "60 UC", "price_usd": "1.00"}
    assert off["fields"][0]["key"] == "player_id"
    body = {"category_id": "pubg", "offer_id": "60uc", "fields": FIELDS}
    h = {"Idempotency-Key": "3f1c7c1e-6a1b-4a8e-9a43-0c1d2e3f4a5b"}
    r1 = v2(client, key, "POST", "/topups/order", json=body, headers=h)
    assert r1.status_code == 200, r1.text
    o = r1.json()["order"]
    assert r1.json()["ok"] and o["status"] == "processing" and o["price_usd"] == "1.00"
    assert "cost" not in o and "s-1" not in json.dumps(o)
    r2 = v2(client, key, "POST", "/topups/order", json=body, headers=h)
    assert r2.json()["order"]["id"] == o["id"] and r2.headers["Idempotent-Replayed"] == "true"
    assert route.call_count == 1
    r3 = v2(client, key, "POST", "/topups/order", json={**body, "offer_id": "big"}, headers=h)
    assert r3.status_code == 409 and r3.json()["code"] == "idempotency_conflict"
    # a very long key (up to 255) is accepted and found again
    long = "x" * 200
    r4 = v2(client, key, "POST", "/topups/order", json=body, headers={"Idempotency-Key": long})
    assert r4.status_code == 200
    assert v2(client, key, "GET", f"/orders/by-key/{long}").json()["order"]["id"] == r4.json()["order"]["id"]
    # without a key every request is a new order
    assert v2(client, key, "POST", "/topups/order", json=body).json()["order"]["id"] not in (o["id"],)
    lst = v2(client, key, "GET", "/orders").json()
    assert lst["ok"] and lst["total"] == 3 and lst["limit"] == 50
    assert v2(client, key, "GET", f"/orders/{o['id']}").json()["order"]["id"] == o["id"]
    assert v2(client, key, "GET", "/orders/NOPE").status_code == 404
    assert v2(client, key, "GET", "/balance").json()["balance"] == "7.0000"


def test_errors_keep_codes(client, mock):
    setup_dev(client, balance="0.5")
    mock.get("/topups/offers").respond(json=OFFERS)
    key = new_key(client)
    body = {"category_id": "pubg", "offer_id": "60uc", "fields": FIELDS}
    r = v2(client, key, "POST", "/topups/order", json=body)
    assert r.status_code == 402 and r.json()["code"] == "insufficient_balance" and r.json()["ok"] is False
    r = v2(client, key, "POST", "/topups/order", json={**body, "expected_price": "0.5"})
    assert r.json()["code"] == "price_changed"


def test_giftcards_gamekeys_and_sandbox(client, mock):
    setup_dev(client, balance="30")
    mock.get("/giftcards").respond(json={"ok": True, "items": [{"category_id": "gp-us", "name": "Google Play (US)"}]})
    mock.get("/giftcards/cards").respond(json=GC)
    mock.get("/gamekeys/keys").respond(json=GK)
    mock.get("/gamekeys/region-restriction").respond(json={"ok": True, "region_type": "CIS", "available": [
        {"code": "KZ", "name": "Kazakhstan"}], "unavailable": []})
    gc_route = mock.post("/giftcards/order").respond(json={"ok": True, "order": {"id": "s-2", "status": "completed",
                                                                                 "cards": [{"code": "AAAA"}]}})
    live, test = new_key(client), new_key(client, test=True)
    cards = v2(client, live, "GET", "/giftcards/cards?category_id=gp-us").json()
    assert cards["offers"] == [{"card_id": "10", "name": "$10", "price_usd": "10.45", "stock": 5,
                                "min_order_quantity": 1, "max_order_quantity": 5}]
    assert v2(client, live, "GET", "/giftcards/cards?card_id=gp-us").json()["category_id"] == "gp-us"  # old alias
    keys = v2(client, live, "GET", "/gamekeys/keys?game_id=g1").json()
    assert keys["GameName"] == "Some Game" and keys["keys"][0]["key_id"] == "k1" and keys["keys"][0]["price_usd"] == "3.30"
    reg = v2(client, live, "GET", "/gamekeys/region-restriction?game_id=g1").json()
    assert reg["has_availability"] is True and reg["region_type"] == "CIS"
    # sandbox: no money, nothing sent to the supplier
    t = v2(client, test, "POST", "/giftcards/order", json={"category_id": "gp-us", "card_id": "10", "quantity": 1})
    assert t.status_code == 200 and t.json()["order"]["test"] is True and gc_route.call_count == 0
    assert v2(client, test, "GET", "/balance").json()["balance"] == "30.0000"
    assert v2(client, live, "GET", "/orders").json()["total"] == 0  # test orders are separate
    r = v2(client, live, "POST", "/giftcards/order", json={"category_id": "gp-us", "card_id": "10", "quantity": 2})
    o = r.json()["order"]
    assert o["status"] == "completed" and o["delivery"] == {"cards": [{"code": "AAAA"}]} and o["price_usd"] == "20.90"


def test_telegram_steam_manual(client, mock):
    setup_dev(client, balance="50")
    mock.get("/telegram/stars").respond(json={"ok": True, "price_per_star": "0.0150000", "min_amount": 50,
                                              "max_amount": 100000, "rates_updated_at": "2026-12-01T00:00:00Z"})
    mock.get("/telegram/premium").respond(json={"ok": True, "plans": [{"months": 3, "price_usd": "12"}]})
    mock.get("/steam-topup/rates").respond(json={"ok": True, "base": "USD", "rates": {"USD": 1, "RUB": 80, "UAH": 41,
                                                                                    "KZT": 500}, "updated_at": "x"})
    mock.post("/steam-topup/check-login").respond(json={"ok": True, "can_refill": True})
    mock.get("/steam-gifts/games").respond(json={"ok": True, "games": [{"name": "A", "appid": 10}, {"name": "B", "appid": 20}]})
    mock.get("/manual-services").respond(json={"ok": True, "items": [{"id": "m1", "name": "Boost", "kind": "transfer",
                                                                      "chat": True, "info": ""}]})
    key = new_key(client)
    st = v2(client, key, "GET", "/telegram/stars").json()
    assert st["kind"] == "telegram_stars" and st["price_per_star"] == "0.0165000" and st["min_amount"] == 50
    assert v2(client, key, "GET", "/telegram/premium").json()["plans"] == [{"months": 3, "price_usd": "13.20"}]
    bad = v2(client, key, "POST", "/telegram/stars/buy", json={"telegram_username": "@x", "quantity": 50})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_username"
    rates = v2(client, key, "GET", "/steam-topup/rates").json()
    assert rates["base"] == "USD" and rates["rates"]["RUB"] == 80.0
    q = v2(client, key, "GET", "/steam-topup/quote?currency=RUB&amount=800").json()
    assert q["nominal_usd"] == "10.00" and q["price_usd"] == "11.00"
    assert v2(client, key, "POST", "/steam-topup/check-login", json={"steamLogin": "gamer_1"}).json()["can_refill"] is True
    g = v2(client, key, "GET", "/steam-gifts/games?limit=1").json()
    assert g["games"] == [{"name": "A", "appid": 10}] and g["meta"] == {"total": 2, "returned": 1, "truncated": True}
    assert v2(client, key, "GET", "/manual-services").json()["items"][0]["id"] == "m1"
    inv = v2(client, key, "POST", "/steam-gifts/order", json={"invite_url": "https://x.com/p/1", "sub_id": 1,
                                                               "app_id": 10, "region": "KZ"})
    assert inv.status_code == 400 and inv.json()["code"] == "invalid_invite_url"


def test_payments_and_webhook(client, hook):  # noqa: F811
    setup_dev(client)
    key, test = new_key(client), new_key(client, test=True)
    set_watchers({"trc20": object()})
    m = v2(client, key, "GET", "/payments/methods").json()
    assert m["items"][0]["code"] == "usdt" and m["items"][0]["minAmountUsd"] > 0
    r = v2(client, key, "POST", "/payments/create", json={"method": "usdt", "amount": 25})
    assert r.status_code == 201, r.text
    p = r.json()["payment"]
    assert p["network"] == "trc20" and p["amount"] == "25.00" and p["uniqueAmount"].startswith("25.00")
    assert p["address"].startswith("T") and p["paymentUrl"].endswith("/#pay/" + p["id"]) and p["status"] == "pending"
    assert v2(client, key, "GET", f"/payments/{p['id']}").json()["payment"]["id"] == p["id"]
    assert v2(client, key, "POST", "/payments/direct", json={"network": "trc20", "amount": 30}).status_code == 201
    assert v2(client, key, "POST", "/payments/create", json={"method": "ton", "amount": 5}).json()["code"] == "method_unavailable"
    assert v2(client, test, "POST", "/payments/create", json={"method": "usdt", "amount": 5}).json()["code"] == "test_key"
    # webhook settings through the API
    assert v2(client, key, "GET", "/account/webhook").json() == {"ok": True, "webhook": None}
    bad = v2(client, key, "PUT", "/account/webhook", json={"url": "http://hooks.example.com/x"})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_url"
    w = v2(client, key, "PUT", "/account/webhook", json={"url": "https://hooks.example.com/x"}).json()["webhook"]
    assert w["secret"].startswith("whsec_") and w["enabled"] is True
    new = v2(client, key, "POST", "/account/webhook/secret/regenerate").json()["secret"]
    assert new != w["secret"]
    t = v2(client, key, "POST", "/account/webhook/test").json()
    assert t["ok"] is True and t["status"] == 200
    dl = v2(client, key, "GET", "/account/webhook/deliveries").json()["deliveries"]
    assert dl[0]["event"] == "ping" and dl[0]["status"] == "sent"
    assert v2(client, key, "DELETE", "/account/webhook").json() == {"ok": True}
    assert v2(client, key, "GET", "/account/webhook").json()["webhook"] is None


def test_swagger_and_schema(client):
    r = client.get("/api/v2/docs")
    assert r.status_code == 200 and "swagger" in r.text.lower()
    spec = client.get("/api/v2/openapi.json").json()
    paths = spec["paths"]
    for p in ["/me", "/balance", "/transactions", "/orders/{orderId}", "/topups", "/topups/offers", "/topups/order",
              "/topups/validate-id", "/giftcards/cards", "/gamekeys/keys", "/steam-topup/order", "/steam-gifts/games",
              "/telegram/stars/buy", "/manual-services/order", "/payments/create", "/account/webhook"]:
        assert p in paths, p
    text = json.dumps(spec, ensure_ascii=False).lower()
    assert "funpay" not in text and "subscription/" not in text


def test_admin_switch_blocks_v2(client):
    uid = setup_dev(client)
    key = new_key(client)
    from app.models import User
    with db() as s:  # sessions must be closed, or PostgreSQL cannot drop the tables after the test
        s.get(User, uid).api_enabled = False
        s.commit()
    r = v2(client, key, "GET", "/me")
    assert r.status_code == 403 and r.json()["code"] == "api_disabled" and r.json()["blockReason"] is None
    with db() as s:
        assert s.scalar(select(Order)) is None


def test_swagger_has_key_button_and_real_errors(client):
    spec = client.get("/api/v2/openapi.json").json()
    assert spec["servers"] == [{"url": "/api/v2"}]  # «Try it out» calls /api/v2/…, not /…
    assert spec["components"]["securitySchemes"]["ApiKey"] == {
        "type": "apiKey", "in": "header", "name": "X-API-Key", "description": spec["components"]["securitySchemes"]["ApiKey"]["description"]}
    for ops in spec["paths"].values():
        for op in ops.values():
            assert op["security"] == [{"ApiKey": []}]
            assert "422" not in op["responses"] and "400" in op["responses"]
    assert "HTTPValidationError" not in spec["components"]["schemas"]


def test_docs_page_lists_exactly_the_api_methods(client):
    """The developer docs page (shop-demo/src/docs.src.html) must describe every v2 method and nothing else."""
    import re
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "shop-demo" / "src" / "docs.src.html").read_text(encoding="utf-8")
    documented = set(re.findall(r"\bm:'(GET|POST|PUT|DELETE)',p:'([^']+)'", src))
    spec = client.get("/api/v2/openapi.json").json()
    real = {(m.upper(), p) for p, ops in spec["paths"].items() for m in ops}
    assert documented == real, (sorted(real - documented), sorted(documented - real))
    low = src.lower()
    for word in ("funpay", "официальн", "fazer", "fzr"):
        assert word not in low, word
    assert "не связан с правообладателями игр" in src


def test_cabinet_points_to_v2_docs(client):
    setup_dev(client)
    d = client.get("/api/account/api").json()
    assert d["base_url"].endswith("/api/v2") and d["docs_url"].endswith("/docs") and d["swagger_url"].endswith("/api/v2/docs")
