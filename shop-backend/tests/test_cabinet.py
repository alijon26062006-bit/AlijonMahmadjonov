"""Cabinet endpoints used by the live website: sessions, password, summary, stats, support, boot script."""
import json
from datetime import datetime, timedelta, timezone

from app import notify as notify_mod
from app.models import Order
from tests.conftest import register
from tests.test_orders import as_admin, db, setup_user  # noqa: F401  (db fixture-like helper)

STARS = {"ok": True, "kind": "telegram_stars", "price_per_star": "0.0153750", "min_amount": 50,
         "max_amount": 100000, "rates_updated_at": "x"}


def login(c, email="user@example.com", password="password123"):
    return c.post("/api/auth/login", json={"email": email, "password": password})


def test_password_change_logs_out_other_devices(client):
    register(client)
    old_cookie = client.cookies.get("session")
    r = client.post("/api/auth/password", json={"old_password": "wrong-one", "new_password": "newpassword1"})
    assert r.status_code == 400
    r = client.post("/api/auth/password", json={"old_password": "password123", "new_password": "newpassword1"})
    assert r.status_code == 200
    assert client.get("/api/auth/me").status_code == 200  # this device keeps working (new cookie)
    client.cookies.clear()
    client.cookies.set("session", old_cookie)
    assert client.get("/api/auth/me").status_code == 401  # the old session is dead
    client.cookies.clear()
    assert login(client).status_code == 401
    assert login(client, password="newpassword1").status_code == 200
    kinds = [e["kind"] for e in client.get("/api/account/logins").json()["items"]]
    assert kinds == ["login", "password", "register"]


def test_logout_everywhere(client):
    register(client)
    cookie = client.cookies.get("session")
    assert client.post("/api/auth/logout-all").status_code == 204
    client.cookies.set("session", cookie)
    assert client.get("/api/auth/me").status_code == 401


def test_boot_script(client):
    r = client.get("/api/boot.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/javascript")
    assert r.headers["cache-control"] == "no-store"
    data = json.loads(r.text.removeprefix("window.SHOP=").removesuffix(";"))
    assert data["live"] is True and data["user"] is None and data["brand"]
    register(client, username="Name_1")
    data = json.loads(client.get("/api/boot.js").text.removeprefix("window.SHOP=").removesuffix(";"))
    assert data["user"]["username"] == "Name_1" and "password_hash" not in data["user"]


def _order(s, uid, status, ptype="topup", price="1.00", ago=timedelta(0), test=False):
    import secrets
    from decimal import Decimal
    s.add(Order(public_id="T" + secrets.token_hex(6), user_id=uid, product_type=ptype, title="x", request={},
                cost=Decimal(price), price=Decimal(price), status=status, is_test=test,
                created_at=datetime.now(timezone.utc) - ago))
    s.commit()


def test_summary_and_stats(client):
    uid = setup_user(client, amount="20")
    s = db()
    _order(s, uid, "completed", price="2.00")
    _order(s, uid, "completed", "telegram_stars", price="3.00", ago=timedelta(hours=3))
    _order(s, uid, "refunded", ago=timedelta(days=2))
    _order(s, uid, "processing", ago=timedelta(days=20))
    _order(s, uid, "completed", price="9.00", test=True)  # sandbox orders never count
    m = client.get("/api/account/summary").json()
    assert m["orders_total"] == 4 and m["orders_done"] == 2 and m["spent_total"] == "5.0000"
    assert m["balance"] == "20.0000" and m["username"] == "user1"
    st = client.get("/api/account/stats", params={"period": "24h", "tz": "Asia/Dushanbe"}).json()
    assert len(st["points"]) == 24 and st["tz"] == "Asia/Dushanbe"
    assert (st["created"], st["completed"], st["refunded"], st["spent"]) == (2, 2, 0, "5.0000")
    assert st["points"][-1]["start"].endswith("+05:00")
    st = client.get("/api/account/stats", params={"period": "7d"}).json()
    assert len(st["points"]) == 7 and (st["created"], st["refunded"]) == (3, 1)
    st = client.get("/api/account/stats", params={"period": "30d"}).json()
    assert st["created"] == 4 and {t["type"] for t in st["types"]} == {"topup", "telegram_stars"}
    st = client.get("/api/account/stats", params={"period": "all", "tz": "Not/AZone"}).json()
    assert st["unit"] == "month" and len(st["points"]) >= 4 and st["created"] == 4 and st["tz"] == "UTC"
    assert st["topped_up"] == "0.0000"  # admin credit is not a crypto top-up
    assert client.get("/api/account/stats", params={"period": "1y"}).status_code == 422


def test_order_and_ledger_filters(client):
    uid = setup_user(client, amount="5")
    s = db()
    _order(s, uid, "completed", "telegram_stars")
    _order(s, uid, "completed", "telegram_premium")
    _order(s, uid, "completed", "topup")
    assert client.get("/api/orders", params={"type": "telegram"}).json()["total"] == 2
    assert client.get("/api/balance", params={"kind": "credit"}).json()["total"] == 1
    assert client.get("/api/balance", params={"kind": "debit"}).json()["total"] == 0
    assert client.get("/api/balance", params={"reason": "admin", "q": "test cr"}).json()["total"] == 1
    assert client.get("/api/balance", params={"kind": "bad"}).status_code == 422


def test_stars_quote_matches_order_price(client, mock):
    register(client)
    mock.get("/telegram/stars").respond(json=STARS)
    r = client.get("/api/catalog/telegram/stars-quote", params={"quantity": 100})
    assert r.json() == {"quantity": 100, "price": "1.70"}  # same as test_telegram_* in test_orders
    assert client.get("/api/catalog/telegram/stars-quote", params={"quantity": 10}).status_code == 422


def test_support_tickets(client):
    register(client, email="boss@example.com", username="boss")
    client.cookies.clear()
    register(client)
    r = client.post("/api/support/tickets", json={"topic": "Заказ не пришёл", "order_ref": " A1 ",
                                                   "message": "Помогите <b>пожалуйста</b>"})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["status"] == "open" and t["order_ref"] == "A1" and len(t["messages"]) == 1
    assert any("Новое обращение" in m and "&lt;b&gt;" in m for m in notify_mod.sent_log)
    assert client.post("/api/support/tickets", json={"topic": "x", "message": "   "}).status_code == 422
    tid = t["id"]
    # someone else cannot read it
    me_cookie = client.cookies.get("session")
    client.cookies.clear()
    register(client, email="other@example.com", username="other")
    assert client.get(f"/api/support/tickets/{tid}").status_code == 404
    assert client.get("/api/support/tickets").json()["items"] == []
    # admin answers
    as_admin(client)
    lst = client.get("/api/admin/tickets", params={"status": "open"}).json()
    assert lst["total"] == 1 and lst["open"] == 1 and lst["items"][0]["user"]["username"] == "user1"
    r = client.post(f"/api/admin/tickets/{tid}/reply", json={"message": "Проверили, всё пришло"})
    assert r.json()["status"] == "answered" and r.json()["messages"][-1]["author"] == "support"
    # customer sees the answer, replies, closes
    client.cookies.clear()
    client.cookies.set("session", me_cookie)
    assert client.get(f"/api/support/tickets/{tid}").json()["status"] == "answered"
    r = client.post(f"/api/support/tickets/{tid}/messages", json={"message": "Спасибо"})
    assert r.json()["status"] == "open" and len(r.json()["messages"]) == 3
    assert client.post(f"/api/support/tickets/{tid}/close").json()["status"] == "closed"
    assert client.post(f"/api/support/tickets/{tid}/messages", json={"message": "ещё"}).status_code == 409
    # no admin access for customers
    assert client.get("/api/admin/tickets").status_code == 403


def test_support_limits(client):
    register(client)
    for i in range(5):
        assert client.post("/api/support/tickets", json={"topic": f"t{i}", "message": "m"}).status_code == 201
    assert client.post("/api/support/tickets", json={"topic": "t6", "message": "m"}).status_code == 429
    tid = client.get("/api/support/tickets").json()["items"][0]["id"]
    for _ in range(9):
        assert client.post(f"/api/support/tickets/{tid}/messages", json={"message": "?"}).status_code == 201
    assert client.post(f"/api/support/tickets/{tid}/messages", json={"message": "?"}).status_code == 429
