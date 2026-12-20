import base64
import io
import time

import pytest
from PIL import Image

from app import totp
from app.config import get_settings
from tests.conftest import register
from tests.test_orders import as_admin


def png(color=(120, 90, 255), size=(64, 64), fmt="PNG") -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt)
    return f"data:image/{fmt.lower()};base64," + base64.b64encode(buf.getvalue()).decode()


def login(client, email, password="password123"):
    client.cookies.clear()
    return client.post("/api/auth/login", json={"email": email, "password": password})


def setup(client):
    """boss = admin, buyer = client. Returns buyer id; leaves the admin logged in."""
    register(client, email="boss@example.com", username="boss")
    client.cookies.clear()
    uid = register(client, email="buyer@example.com", username="buyer_1").json()["id"]
    as_admin(client)
    return uid


@pytest.fixture
def require_2fa():
    s = get_settings()
    s.staff_2fa_required = True
    yield
    s.staff_2fa_required = False


# ---------------- two-factor login ----------------

def test_staff_must_turn_on_2fa_and_then_log_in_with_code(client, require_2fa):
    setup(client)
    r = client.get("/api/admin/users")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "2fa_setup_required"
    me = client.get("/api/admin/me").json()
    assert me["role"] == "admin" and me["totp_enabled"] is False and me["totp_required"] is True
    s = client.post("/api/admin/2fa/setup").json()
    assert s["uri"].startswith("otpauth://totp/") and s["secret"] in s["uri"]
    assert client.post("/api/admin/2fa/enable", json={"code": "000000"}).status_code == 400
    assert client.post("/api/admin/2fa/enable", json={"code": totp.code_at(s["secret"])}).status_code == 200
    assert client.get("/api/admin/users").status_code == 200  # the new cookie works
    # login now needs the code
    r = login(client, "boss@example.com").json()
    assert r["need_2fa"] is True and "ticket" in r and client.cookies.get("session") is None
    # the ticket is not a session
    client.cookies.set("session", r["ticket"])
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.clear()
    assert client.post("/api/auth/login/2fa", json={"ticket": r["ticket"], "code": "123456"}).status_code == 401
    code = totp.code_at(s["secret"], time.time() + 30)  # next window: the enable code was already used
    ok = client.post("/api/auth/login/2fa", json={"ticket": r["ticket"], "code": code})
    assert ok.status_code == 200 and ok.json()["role"] == "admin"
    assert client.get("/api/admin/users").status_code == 200
    # the same code cannot be used twice
    r2 = login(client, "boss@example.com").json()
    assert client.post("/api/auth/login/2fa", json={"ticket": r2["ticket"], "code": code}).status_code == 401


def test_move_2fa_to_a_new_phone_and_switch_it_off(client, require_2fa):
    setup(client)
    old = client.post("/api/admin/2fa/setup").json()["secret"]
    assert client.post("/api/admin/2fa/enable", json={"code": totp.code_at(old)}).status_code == 200
    nxt = lambda secret: totp.code_at(secret, time.time() + 30)  # noqa: E731  (codes are single-use: next window)
    # proof needed: the password and a code from the phone that is on now
    bad = client.post("/api/admin/2fa/move/start", json={"password": "wrong-pass", "code": nxt(old)})
    assert bad.status_code == 400 and "Пароль" in bad.json()["detail"]
    assert client.post("/api/admin/2fa/move/start", json={"password": "password123", "code": "000000"}).status_code == 400
    start = client.post("/api/admin/2fa/move/start", json={"password": "password123", "code": nxt(old)})
    assert start.status_code == 200
    new = start.json()["secret"]
    assert new != old and new in start.json()["uri"]
    # until the new phone is confirmed, the old one stays on
    assert client.post("/api/admin/2fa/move/finish", json={"code": "000000"}).status_code == 400
    assert client.post("/api/admin/2fa/move/finish", json={"code": totp.code_at(new)}).status_code == 200
    assert client.get("/api/admin/users").status_code == 200  # this device stays logged in
    # the old phone no longer works, the new one does
    assert client.post("/api/admin/2fa/disable", json={"password": "password123", "code": nxt(old)}).status_code == 400
    off = client.post("/api/admin/2fa/disable", json={"password": "password123", "code": nxt(new)})
    assert off.status_code == 200 and off.json()["setup_required"] is True
    # the shop requires it for staff: the panel asks to connect an app again before anything else
    assert client.get("/api/admin/me").json()["totp_enabled"] is False
    assert client.get("/api/admin/users").json()["detail"]["code"] == "2fa_setup_required"
    again = client.post("/api/admin/2fa/setup").json()["secret"]
    assert client.post("/api/admin/2fa/enable", json={"code": totp.code_at(again)}).status_code == 200
    acts = [a["action"] for a in client.get("/api/admin/audit").json()["items"]]
    assert {"2fa_moved", "2fa_disabled"} <= set(acts)


def test_2fa_change_is_throttled(client, require_2fa):
    setup(client)
    sec = client.post("/api/admin/2fa/setup").json()["secret"]
    client.post("/api/admin/2fa/enable", json={"code": totp.code_at(sec)})
    for _ in range(5):
        assert client.post("/api/admin/2fa/disable", json={"password": "nope", "code": "123456"}).status_code == 400
    assert client.post("/api/admin/2fa/disable", json={"password": "password123", "code": "123456"}).status_code == 429


def test_totp_matches_rfc6238_vector():
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp.code_at(secret, 59) == "287082"  # RFC 6238, SHA1, 6 digits
    assert totp.verify(secret, "287082", t=59) is not None
    assert totp.verify(secret, "287082", last_step=1, t=59) is None


# ---------------- roles ----------------

def test_operator_answers_tickets_but_cannot_touch_money(client):
    uid = setup(client)
    client.cookies.clear()
    op = register(client, email="op@example.com", username="operator1").json()["id"]
    as_admin(client)
    assert client.put(f"/api/admin/users/{op}/role", json={"role": "admin"}).status_code == 422
    assert client.put(f"/api/admin/users/{op}/role", json={"role": "operator"}).json()["role"] == "operator"
    login(client, "buyer@example.com")
    t = client.post("/api/support/tickets", json={"topic": "Где заказ?", "message": "Здравствуйте"}).json()
    login(client, "op@example.com")
    assert client.get("/api/admin/users").status_code == 200
    assert client.get(f"/api/admin/users/{uid}").status_code == 200
    assert client.get("/api/admin/orders").status_code == 200
    assert client.post(f"/api/admin/tickets/{t['id']}/reply", json={"message": "Проверяем"}).status_code == 200
    for method, path, body in [("post", f"/api/admin/users/{uid}/balance", {"amount": "5", "note": "x123"}),
                               ("post", f"/api/admin/users/{uid}/block", {"blocked": True}),
                               ("put", "/api/admin/settings/markup", {"percent": "1"}),
                               ("get", "/api/admin/analytics", None), ("get", "/api/admin/banks", None),
                               ("get", "/api/admin/export/orders.csv", None), ("get", "/api/admin/audit", None),
                               ("put", f"/api/admin/users/{uid}/role", {"role": "operator"})]:
        r = getattr(client, method)(path, **({"json": body} if body else {}))
        assert r.status_code == 403, (path, r.status_code)
    as_admin(client)
    log = client.get("/api/admin/audit").json()["items"]
    assert [a["action"] for a in log][:2] == ["ticket_reply", "user_role"]
    assert log[0]["actor"] == "operator1"
    # admins cannot be demoted or blocked from the panel
    boss = client.get("/api/admin/me").json()["id"]
    assert client.put(f"/api/admin/users/{boss}/role", json={"role": "user"}).status_code == 400


# ---------------- clients ----------------

def test_client_list_card_and_full_activity(client):
    uid = setup(client)
    assert client.post(f"/api/admin/users/{uid}/balance", json={"amount": "25", "note": "бонус"}).status_code == 200
    assert client.post(f"/api/admin/users/{uid}/balance", json={"amount": "-5", "note": "ошибка"}).status_code == 200
    assert client.post(f"/api/admin/users/{uid}/balance", json={"amount": "-500", "note": "много"}).status_code == 409
    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "buyer@example.com", "password": "wrong-password"})
    login(client, "buyer@example.com")
    client.post("/api/account/api/keys", json={"name": "my shop"})
    as_admin(client)
    lst = client.get("/api/admin/users?sort=balance").json()
    row = next(x for x in lst["items"] if x["id"] == uid)
    assert row["balance"] == "20.0000" and row["spent"] == "0.00" and row["last_seen"]
    assert client.get("/api/admin/users?status=blocked").json()["total"] == 0
    assert client.get("/api/admin/users?status=staff").json()["items"][0]["username"] == "boss"
    card = client.get(f"/api/admin/users/{uid}").json()
    assert card["stats"]["api_keys"] == 1 and card["last_login"]["ip"]
    assert [e["note"] for e in card["ledger"]][:2] == ["ошибка (boss)", "бонус (boss)"]
    act = client.get(f"/api/admin/users/{uid}/activity").json()["items"]
    kinds = [(a["type"], a["kind"]) for a in act]
    for k in [("login", "register"), ("login", "login"), ("event", "login_failed"), ("event", "api_key_created"),
              ("staff", "balance_credit"), ("staff", "balance_debit"), ("balance", "admin_credit")]:
        assert k in kinds, k
    staff_row = next(a for a in act if a["kind"] == "balance_credit")
    assert staff_row["actor"] == "boss" and staff_row["details"]["amount"] == "25"
    # the failed -500 attempt left no trace in the audit log (it was rolled back)
    assert len([a for a in act if a["type"] == "staff"]) == 2
    led = client.get(f"/api/admin/users/{uid}/ledger").json()
    assert led["total"] == 2
    # block → logged out at once, login refused
    login(client, "buyer@example.com")
    buyer = client.cookies.get("session")
    as_admin(client)
    assert client.post(f"/api/admin/users/{uid}/block", json={"blocked": True, "note": "мошенник"}).status_code == 200
    client.cookies.clear()
    client.cookies.set("session", buyer)
    assert client.get("/api/auth/me").status_code == 401
    assert login(client, "buyer@example.com").status_code == 403


def test_user_api_changes_only_sent_fields(client):
    uid = setup(client)
    client.put(f"/api/admin/users/{uid}/api", json={"markup_percent": "4"})
    r = client.put(f"/api/admin/users/{uid}/api", json={"api_enabled": False}).json()
    assert float(r["markup_percent"]) == 4 and r["api_enabled"] is False


# ---------------- bank transfers ----------------

def test_bank_requisites_receipt_and_approval(client):
    uid = setup(client)
    assert client.post("/api/admin/banks", json={"bank_name": "Bank", "holder": "Ali", "number": "1234",
                                                 "icon": "data:image/png;base64,PHN2Zz48L3N2Zz4="}).status_code == 422
    b = client.post("/api/admin/banks", json={"bank_name": "Алиф Банк", "holder": "Иван И.", "number": "5058 1234 5678 9012",
                                              "details": "Перевод по номеру карты", "min_usd": "5", "max_usd": "500",
                                              "icon": png()}).json()
    assert b["icon_url"].startswith("/api/files/banks/") and b["active"] is True
    ic = client.get(b["icon_url"])
    assert ic.status_code == 200 and ic.headers["content-type"] == "image/png" and ic.content[:4] == b"\x89PNG"
    assert client.get("/api/files/banks/..%2F..%2Fetc%2Fpasswd").status_code == 404
    login(client, "buyer@example.com")
    m = client.get("/api/payments/methods").json()["items"]
    bank = next(x for x in m if x["method"] == "bank")
    assert bank["banks"][0]["bank_name"] == "Алиф Банк" and "number" not in bank["banks"][0]
    assert client.post("/api/payments", json={"method": "bank", "bank_id": b["id"], "amount": "2"}).status_code == 422
    p = client.post("/api/payments", json={"method": "bank", "bank_id": b["id"], "amount": "50"}).json()
    assert p["status"] == "pending" and p["bank"]["number"] == "5058 1234 5678 9012" and p["has_receipt"] is False
    assert client.post(f"/api/payments/{p['id']}/receipt", json={"image": "data:text/html;base64,PGgxPmhpPC9oMT4="}).status_code == 422
    photo = png((10, 200, 10), (800, 600), "JPEG")
    r = client.post(f"/api/payments/{p['id']}/receipt", json={"image": photo}).json()
    assert r["status"] == "review" and r["has_receipt"] is True
    p2 = client.post("/api/payments", json={"method": "bank", "bank_id": b["id"], "amount": "30"}).json()
    client.post(f"/api/payments/{p2['id']}/receipt", json={"image": photo})  # the same picture again
    as_admin(client)
    q = client.get("/api/admin/payments?status=review").json()["items"]
    assert {x["id"] for x in q} == {p["id"], p2["id"]}
    assert next(x for x in q if x["id"] == p2["id"])["duplicate_receipt"] == [p["id"]]
    rc = client.get(f"/api/admin/payments/{p['id']}/receipt")
    assert rc.status_code == 200 and rc.headers["content-type"] == "image/jpeg" and "sandbox" in rc.headers["content-security-policy"]
    assert client.get("/api/admin/stats").json()["payments_review"] == 2
    ok = client.post(f"/api/admin/payments/{p['id']}/approve", json={"amount": "49.50", "note": "пришло 49.50"})
    assert ok.status_code == 200 and ok.json()["status"] == "completed" and ok.json()["credited"] == "49.5000"
    assert client.post(f"/api/admin/payments/{p['id']}/approve", json={}).status_code == 409  # only once
    rj = client.post(f"/api/admin/payments/{p2['id']}/reject", json={"reason": "Перевод не найден в банке"})
    assert rj.json()["status"] == "rejected"
    assert client.get(f"/api/admin/users/{uid}").json()["balance"] == "49.5000"
    login(client, "buyer@example.com")
    mine = {x["id"]: x for x in client.get("/api/payments").json()["items"]}
    assert mine[p2["id"]]["reject_reason"] == "Перевод не найден в банке" and mine[p["id"]]["status"] == "completed"
    assert client.post(f"/api/payments/{p2['id']}/receipt", json={"image": photo}).status_code == 409
    # a used bank is only switched off, not deleted
    as_admin(client)
    assert client.delete(f"/api/admin/banks/{b['id']}").status_code == 204
    assert client.get("/api/admin/banks").json()["items"][0]["active"] is False
    login(client, "buyer@example.com")
    assert all(x["method"] != "bank" for x in client.get("/api/payments/methods").json()["items"])
    as_admin(client)
    acts = [a["action"] for a in client.get("/api/admin/audit").json()["items"]]
    assert acts[:4] == ["bank_disable", "payment_reject", "payment_approve", "bank_create"]


def test_bank_update_replaces_icon(client):
    setup(client)
    b = client.post("/api/admin/banks", json={"bank_name": "Эсхата", "holder": "A B", "number": "0000111",
                                              "icon": png()}).json()
    old = b["icon_url"]
    body = {"bank_name": "Эсхата Банк", "holder": "A B", "number": "0000111", "icon": png((1, 2, 3))}
    nb = client.put(f"/api/admin/banks/{b['id']}", json=body).json()
    assert nb["icon_url"] != old and client.get(old).status_code == 404 and client.get(nb["icon_url"]).status_code == 200
    log = client.get("/api/admin/audit?action=bank_update").json()["items"][0]
    assert log["details"]["changes"]["bank_name"] == {"old": "Эсхата", "new": "Эсхата Банк"}
    # never used → really deleted
    assert client.delete(f"/api/admin/banks/{b['id']}").status_code == 204
    assert client.get("/api/admin/banks").json()["items"] == []


# ---------------- analytics and export ----------------

def test_analytics_and_csv_export(client, mock):
    from tests.test_orders import FIELDS, OFFERS
    uid = setup(client)
    client.post(f"/api/admin/users/{uid}/balance", json={"amount": "10", "note": "=HYPERLINK(\"http://x\")"})
    mock.get("/topups/offers").respond(json=OFFERS)
    mock.post("/topups/order").respond(json={"ok": True, "order": {"id": "s-1", "status": "completed"}})
    login(client, "buyer@example.com")
    r = client.post("/api/orders/topup", json={"category_id": "pubg", "offer_id": "60uc", "fields": FIELDS})
    assert r.status_code == 201 and r.json()["status"] == "completed", r.text
    as_admin(client)
    a = client.get("/api/admin/analytics?period=7d").json()
    assert a["unit"] == "day" and len(a["series"]) == 7
    assert a["totals"]["orders"] == 1 and a["totals"]["revenue"] == "1.00" and a["totals"]["new_buyers"] == 1
    assert a["top_products"][0]["name"] == "PUBG Mobile" and a["top_clients"][0]["username"] == "buyer_1"
    assert a["series"][-1]["orders"] == 1 and a["totals"]["conversion"] == "50.0"  # 1 of 2 new accounts bought
    m = client.get("/api/admin/analytics?period=12m").json()
    assert m["unit"] == "month" and len(m["series"]) == 12
    assert client.get("/api/admin/analytics?tz=Mars/Base").status_code == 422
    csv_ = client.get("/api/admin/export/transactions.csv")
    assert csv_.status_code == 200 and "attachment" in csv_.headers["content-disposition"]
    text = csv_.content.decode("utf-8")
    assert text.startswith("﻿") and ";" in text.splitlines()[0]
    assert "'=HYPERLINK" in text and ";=HYPERLINK" not in text  # Excel will not run it
    orders = client.get("/api/admin/export/orders.csv").content.decode()
    assert "PUBG Mobile" in orders and "buyer_1" in orders
    assert client.get("/api/admin/export/secrets.csv").status_code == 404
    assert client.get("/api/admin/audit?action=export").json()["total"] == 2


def test_big_receipt_photo_is_stored_small_and_readable(client, engine):
    """A 12-megapixel photo of a receipt is kept at 1600 px and under 450 KB — the admin and the bot open it fast."""
    from PIL import ImageDraw
    from app import uploads
    from app.models import Payment
    from sqlalchemy.orm import Session
    setup(client)
    b = client.post("/api/admin/banks", json={"bank_name": "Алиф Банк", "holder": "Иван И.", "number": "5058 1234",
                                              "min_usd": "1", "max_usd": "500"}).json()
    login(client, "buyer@example.com")
    p = client.post("/api/payments", json={"method": "bank", "bank_id": b["id"], "amount": "50"}).json()
    im = Image.new("RGB", (4032, 3024))
    d = ImageDraw.Draw(im)
    for y in range(0, 3024, 6):  # a photo: light changes across it, lines of small text-like marks
        d.line([(0, y), (4032, y)], fill=(200 + y % 40, 190 + y % 50, 180 + y % 60))
    for y in range(100, 3000, 60):
        for x in range(100, 3900, 37):
            d.rectangle([x, y, x + 20 + (x * y) % 9, y + 28], fill=(20 + x % 30, 20, 30 + y % 40))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    raw = buf.getvalue()
    assert len(raw) > 2_000_000
    r = client.post(f"/api/payments/{p['id']}/receipt",
                    json={"image": "data:image/jpeg;base64," + base64.b64encode(raw).decode()})
    assert r.status_code == 200, r.text
    with Session(engine) as db:
        name = db.query(Payment).filter_by(public_id=p["id"]).one().receipt
    path = uploads.path_of("receipts", name)
    size = path.stat().st_size
    with Image.open(path) as kept:
        assert max(kept.size) == 1600 and kept.format == "JPEG"
    assert size <= 450_000 and size < len(raw) / 5
