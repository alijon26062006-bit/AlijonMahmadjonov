"""Чеки без Telegram-бота: со страницы оплаты и от сайта продавца через API."""

from __future__ import annotations

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from dcpay_server import db, webhooks
from dcpay_server.api import MAX_RECEIPT, Deps, make_app, sniff
from dcpay_server.objects import Links

SHOP = 501
OTHER = 502
LINKS = Links("PayTestBot", "https://pay.example.tj")
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\0" * 64
PDF = b"%PDF-1.4\n" + b"\0" * 64


def make_shop(conn, uid, name, card):
    db.ensure_merchant(conn, uid)
    db.update_merchant(conn, uid, shop_name=name, card_number=card)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "r.db")
    make_shop(c, SHOP, "Обувь", "4444555566667777")
    make_shop(c, OTHER, "Другой", "1111222233334444")
    yield c
    c.close()


@pytest.fixture
async def api(conn):
    got = []
    state = {"deliver": True}

    async def on_receipt(inv, data, filename, is_pdf):
        """Как бот: сохраняет чек и «отправляет» продавцу."""
        if not state["deliver"]:
            return None
        rid = db.add_receipt(conn, inv["id"], 0, "upload")
        got.append((inv["id"], data, filename, is_pdf))
        return rid

    hooks = webhooks.Webhooks(conn, LINKS, allow_private=True)
    client = TestClient(TestServer(make_app(Deps(conn=conn, links=LINKS, webhooks=hooks),
                                            on_receipt=on_receipt)))
    await client.start_server()
    client.auth = {"Authorization": f"Bearer {db.create_api_key(conn, SHOP)}"}
    client.got, client.state = got, state
    yield client
    await hooks.close()
    await client.close()


async def new_invoice(api, amount="50"):
    r = await api.post("/api/v1/invoices", json={"amount": amount}, headers=api.auth)
    assert r.status == 201
    inv = await r.json()
    return inv, inv["pay_page_url"].rsplit("/", 1)[1]


def form(data, filename="check.png", ctype="image/png"):
    f = aiohttp.FormData()
    f.add_field("file", data, filename=filename, content_type=ctype)
    return f


def test_sniff_checks_content_not_name():
    assert sniff(PNG) == ("png", False) and sniff(JPG) == ("jpg", False)
    assert sniff(PDF) == ("pdf", True)
    assert sniff(b"RIFF\0\0\0\0WEBPVP8 ") == ("webp", False)
    assert sniff(b"<html>") is None and sniff(b"MZ\x90\0") is None


# ── страница оплаты ─────────────────────────────────────────────────────────

async def test_buyer_sends_receipt_from_payment_page(api, conn):
    inv, token = await new_invoice(api)
    page = await (await api.get(f"/pay/{token}")).text()
    assert "/receipt" in page and "t.me/" not in page                     # чек — на странице, не в Telegram

    r = await api.post(f"/pay/{token}/receipt", data=form(PNG))
    assert r.status == 201
    body = await r.json()
    assert body["object"] == "receipt" and body["status"] == "pending"
    assert api.got == [(inv["id"], PNG, "receipt.png", False)]

    st = await (await api.get(f"/pay/{token}/status")).json()
    assert st["receipt_status"] == "pending" and "telegram_url" not in st

    db.decide_receipt(conn, body["id"], "rejected")
    st = await (await api.get(f"/pay/{token}/status")).json()
    assert st["receipt_status"] == "rejected"


async def test_pdf_receipt_and_raw_body(api):
    inv, token = await new_invoice(api)
    r = await api.post(f"/pay/{token}/receipt", data=PDF, headers={"Content-Type": "application/pdf"})
    assert r.status == 201 and api.got[-1][2:] == ("receipt.pdf", True)


@pytest.mark.parametrize("data,code,status", [
    (b"", "file_required", 400),
    (b"<script>alert(1)</script>", "invalid_file", 400),
])
async def test_bad_receipts_are_refused(api, data, code, status):
    _, token = await new_invoice(api)
    r = await api.post(f"/pay/{token}/receipt", data=form(data, "x.png"))
    assert r.status == status and (await r.json())["error"]["code"] == code
    assert api.got == []


async def test_too_big_receipt(api):
    _, token = await new_invoice(api)
    r = await api.post(f"/pay/{token}/receipt", data=form(PNG + b"\0" * MAX_RECEIPT))
    assert r.status == 413 and (await r.json())["error"]["code"] == "file_too_large"


async def test_receipt_limits_and_invoice_state(api, conn):
    inv, token = await new_invoice(api)
    for _ in range(3):
        assert (await api.post(f"/pay/{token}/receipt", data=form(PNG))).status == 201
    r = await api.post(f"/pay/{token}/receipt", data=form(PNG))
    assert r.status == 429 and (await r.json())["error"]["code"] == "too_many_receipts"

    db.mark_paid(conn, inv["id"], by="manual")
    r = await api.post(f"/pay/{token}/receipt", data=form(PNG))
    assert (await r.json())["error"]["code"] == "invoice_already_paid"

    inv2, token2 = await new_invoice(api, "60")
    await api.post(f"/api/v1/invoices/{inv2['id']}/cancel", headers=api.auth)
    r = await api.post(f"/pay/{token2}/receipt", data=form(PNG))
    assert (await r.json())["error"]["code"] == "invoice_cancelled"

    r = await api.post("/pay/nosuchtoken/receipt", data=form(PNG))
    assert r.status == 404


async def test_receipt_not_delivered(api):
    _, token = await new_invoice(api)
    api.state["deliver"] = False
    r = await api.post(f"/pay/{token}/receipt", data=form(PNG))
    assert r.status == 503 and (await r.json())["error"]["code"] == "receipt_not_delivered"


# ── API: сайт или бот продавца передаёт чек ─────────────────────────────────

async def test_shop_forwards_receipt_via_api(api, conn):
    inv, _ = await new_invoice(api)
    r = await api.post(f"/api/v1/invoices/{inv['id']}/receipt", data=form(JPG, "a.jpg", "image/jpeg"),
                       headers=api.auth)
    assert r.status == 201
    rid = (await r.json())["id"]
    got = await (await api.get(f"/api/v1/invoices/{inv['id']}", headers=api.auth)).json()
    assert got["receipt"] == {"object": "receipt", "id": rid, "invoice_id": inv["id"],
                              "status": "pending", "created_at": got["receipt"]["created_at"]}

    db.decide_receipt(conn, rid, "accepted")
    db.mark_paid(conn, inv["id"], by="receipt")
    got = await (await api.get(f"/api/v1/invoices/{inv['id']}", headers=api.auth)).json()
    assert got["status"] == "paid" and got["paid_by"] == "receipt" and got["receipt"]["status"] == "accepted"


async def test_api_receipt_needs_key_and_own_invoice(api, conn):
    inv, _ = await new_invoice(api)
    r = await api.post(f"/api/v1/invoices/{inv['id']}/receipt", data=form(PNG))
    assert r.status == 401
    other = db.create_invoice(conn, OTHER, 1000, source="api")
    r = await api.post(f"/api/v1/invoices/{other['id']}/receipt", data=form(PNG), headers=api.auth)
    assert r.status == 404


async def test_json_requests_still_limited_to_32kb(api):
    big = {"amount": "50", "description": "x" * 40_000}
    r = await api.post("/api/v1/invoices", json=big, headers=api.auth)
    assert r.status == 413 and (await r.json())["error"]["code"] == "body_too_large"


async def test_without_receipt_handler(conn):
    client = TestClient(TestServer(make_app(Deps(conn=conn, links=LINKS))))
    await client.start_server()
    try:
        inv = db.create_invoice(conn, SHOP, 1000, source="api")
        r = await client.post(f"/pay/{inv['token']}/receipt", data=form(PNG))
        assert r.status == 503
    finally:
        await client.close()
