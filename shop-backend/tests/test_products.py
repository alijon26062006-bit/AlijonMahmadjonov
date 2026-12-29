"""Gift cards, game keys, Steam top-up, Steam gifts, manual services: catalogue prices and orders."""
import json

import httpx

from app.orders_service import sync_pending
from tests.test_orders import as_admin, balance, db, setup_user  # noqa: F401

GC = {"ok": True, "kind": "gift_card", "category_id": "gp-us", "name": "Google Play (US)", "note": "",
      "offers": [{"card_id": "10", "name": "$10", "price_usd": "9.5000", "stock": 5, "min_order_quantity": 1,
                  "max_order_quantity": 50},
                 {"card_id": "25", "name": "$25", "price_usd": "24", "stock": 0, "min_order_quantity": 1,
                  "max_order_quantity": 10}]}
GK = {"ok": True, "kind": "game_key", "game_id": "g1", "GameName": "Some Game", "region": "Global", "platform": "PC",
      "region_restriction": True, "keys": [{"key_id": "k1", "name": "Standard", "price_usd": "3.00", "stock": 2,
                                            "min_order_quantity": 1, "max_order_quantity": 5}]}


def test_giftcard_catalogue_and_order(client, mock):
    setup_user(client, amount="30")
    mock.get("/giftcards").respond(json={"ok": True, "items": [{"category_id": "gp-us", "name": "Google Play (US)",
                                                                "imageurl": "https://x/y.png"}], "meta": {"has_more": False}})
    mock.get("/giftcards/cards").respond(json=GC)
    lst = client.get("/api/catalog/giftcards").json()
    assert lst == {"items": [{"id": "gp-us", "name": "Google Play (US)", "note": "",
                              "image": "/api/catalog/img/giftcard/gp-us"}]}  # cover via our address
    det = client.get("/api/catalog/giftcards/gp-us").json()
    assert det["offers"] == [{"id": "10", "name": "$10", "price": "10.45", "stock": 5, "min": 1, "max": 5}]
    route = mock.post("/giftcards/order").respond(json={"ok": True, "order": {"id": "s-1", "status": "completed",
                                                                              "cards": [{"code": "AAAA-BBBB"}]}})
    r = client.post("/api/orders/giftcard", json={"category_id": "gp-us", "card_id": "10", "quantity": 2,
                                                  "expected_price": "20.90"})
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["status"] == "completed" and o["delivery"] == {"cards": [{"code": "AAAA-BBBB"}]} and o["price"] == "20.90"
    assert balance(client) == "9.1000"
    sent = route.calls.last.request
    assert json.loads(sent.content) == {"category_id": "gp-us", "card_id": "10", "quantity": 2}
    assert sent.headers["Idempotency-Key"] == o["id"]
    # out of stock / too many
    assert client.post("/api/orders/giftcard", json={"category_id": "gp-us", "card_id": "25"}).status_code == 409
    assert client.post("/api/orders/giftcard", json={"category_id": "gp-us", "card_id": "10", "quantity": 6}).status_code == 422
    assert client.post("/api/orders/giftcard", json={"category_id": "gp-us", "card_id": "10",
                                                     "expected_price": "1.00"}).status_code == 409


def test_gamekey_order_timeout_is_retried_with_same_key(client, mock):
    setup_user(client, amount="10")
    mock.get("/gamekeys/keys").respond(json=GK)
    route = mock.post("/gamekeys/order")
    route.mock(side_effect=[httpx.ReadTimeout("slow"),
                            httpx.Response(200, json={"ok": True, "order": {"id": "s-9", "status": "processing"}})])
    assert client.get("/api/catalog/gamekeys/g1").json()["offers"][0]["price"] == "3.30"
    r = client.post("/api/orders/gamekey", json={"game_id": "g1", "key_id": "k1", "expected_price": "3.30"})
    assert r.status_code == 201 and r.json()["status"] == "processing"
    oid = r.json()["id"]
    sync_pending(db())
    assert route.call_count == 2
    assert {c.request.headers["Idempotency-Key"] for c in route.calls} == {oid}
    assert balance(client) == "6.7000"


def test_steam_topup_quote_and_order(client, mock):
    setup_user(client, amount="20")
    mock.get("/steam-topup/rates").respond(json={"ok": True, "base": "USD", "rates": {"USD": 1, "RUB": 80.5,
                                                                                      "UAH": 41.2, "KZT": 517}})
    q = client.get("/api/catalog/steam/quote", params={"currency": "RUB", "amount": "500"}).json()
    assert q["usd"] == "6.22" and q["price"] == "6.85"  # 500/80.5 = 6.2112 -> 6.22; *1.1 = 6.842 -> 6.85
    route = mock.post("/steam-topup/order").respond(status_code=201, json={"ok": True, "order": {"id": "s-2", "status": "processing"}})
    r = client.post("/api/orders/steam-topup", json={"login": "gamer_01", "currency": "RUB", "amount": "500",
                                                     "expected_price": "6.85"})
    assert r.status_code == 201, r.text
    assert json.loads(route.calls.last.request.content) == {"steamLogin": "gamer_01", "currency": "RUB", "amount": "500.0000"}
    assert client.post("/api/orders/steam-topup", json={"login": "gamer_01", "currency": "USD",
                                                        "amount": "1.005"}).status_code == 422
    assert client.post("/api/orders/steam-topup", json={"login": "bad login", "currency": "USD",
                                                        "amount": "1"}).status_code == 422
    mock.post("/steam-topup/check-login").respond(json={"ok": True, "can_refill": True, "unverified": False})
    assert client.post("/api/catalog/steam/check-login", json={"login": "gamer_01"}).json() == {"can_refill": True,
                                                                                               "unverified": False}


def test_steam_gift(client, mock):
    setup_user(client, amount="20")
    games = mock.get("/steam-gifts/games").respond(json={"ok": True, "games": [{"name": "Game A", "appid": 730}]})
    assert client.get("/api/catalog/steam-gifts").json() == {"items": [{"id": "730", "name": "Game A"}]}
    client.get("/api/catalog/steam-gifts")
    assert games.call_count == 1  # cached (supplier allows 1 request / 3 min)
    mock.get("/steam-gifts/games/730").respond(json={"ok": True, "appid": 730, "offers": [
        {"sub_id": 11, "name": "Standard", "regions": [{"region": "KZ", "price": "5.00"}, {"region": "TR", "price": "4.00"}]}]})
    det = client.get("/api/catalog/steam-gifts/730").json()
    assert det["offers"][0]["regions"] == [{"region": "KZ", "price": "5.50"}, {"region": "TR", "price": "4.40"}]
    route = mock.post("/steam-gifts/order").respond(status_code=201, json={"ok": True, "order": {"id": "s-3", "status": "processing"}})
    bad = client.post("/api/orders/steam-gift", json={"app_id": 730, "sub_id": 11, "region": "KZ", "invite_url": "https://evil.com/p/x"})
    assert bad.status_code == 422
    r = client.post("/api/orders/steam-gift", json={"app_id": 730, "sub_id": 11, "region": "KZ",
                                                    "invite_url": "s.team/p/abcd-efgh/XYZ", "expected_price": "5.50"})
    assert r.status_code == 201, r.text
    assert json.loads(route.calls.last.request.content)["invite_url"] == "https://s.team/p/abcd-efgh/XYZ"
    assert client.post("/api/orders/steam-gift", json={"app_id": 730, "sub_id": 11, "region": "US",
                                                       "invite_url": "s.team/p/abcd-efgh"}).status_code == 409


def test_manual_service_and_chat(client, mock):
    setup_user(client, amount="20")
    mock.get("/manual-services").respond(json={"ok": True, "items": [{"id": "m1", "name": "Accounts", "kind": "replenishment",
                                                                      "chat": True, "info": "", "imageurl": None}]})
    mock.get("/manual-services/m1/offers").respond(json={"ok": True, "manual_service_id": "m1",
        "category": {"id": "m1", "name": "Accounts", "kind": "replenishment", "chat": True},
        "items": [{"id": "p1", "name": "Pack", "price_usd": "2.00", "delivery_minutes": 30, "note_product": ""}],
        "info": "Read me", "fields": [{"code": "email", "name": "E-mail"}]})
    det = client.get("/api/catalog/manual/m1").json()
    assert det["fields"] == [{"key": "email", "label": "E-mail"}] and det["offers"][0]["price"] == "2.20"
    assert client.post("/api/orders/manual", json={"service_id": "m1", "product_id": "p1"}).status_code == 422
    mock.post("/manual-services/order").respond(json={"ok": True, "order_id": "mo-5", "kind": "manual_replenishment",
                                                      "status": "created", "chat_required": True})
    r = client.post("/api/orders/manual", json={"service_id": "m1", "product_id": "p1", "fields": {"email": "a@b.c"},
                                                "expected_price": "2.20"})
    assert r.status_code == 201 and r.json()["status"] == "processing", r.text
    oid = r.json()["id"]
    mock.get("/manual-services/orders/mo-5/chat").respond(json={"ok": True, "chat_read_only": False, "messages": [
        {"sender": "operator", "body": "Hi", "image_urls": []},
        {"sender": "operator", "body": None, "image_url": "https://supplier.example/i.png", "image_urls": []}]})
    send = mock.post("/manual-services/orders/mo-5/chat").respond(json={"ok": True, "message": {}})
    chat = client.get(f"/api/orders/{oid}/chat").json()
    assert [m["body"] for m in chat["messages"]] == ["Hi", "[изображение]"]
    assert client.post(f"/api/orders/{oid}/chat", json={"message": "hello"}).status_code == 200
    assert b'name="body"' in send.calls.last.request.content  # multipart form field
    # path injection is refused before any request
    assert client.get("/api/catalog/manual/..").status_code in (404, 405)


def test_supplier_path_segment_guard():
    import pytest
    from app.supplier import SupplierError, _seg
    assert _seg("abc-1") == "abc-1"
    for bad in ("..", "a/b", "", "a b"):
        with pytest.raises(SupplierError):
            _seg(bad)
