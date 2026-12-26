"""Somoni for bank transfers: official rate of the National Bank + the owner's markup, or a rate typed by hand."""
from decimal import Decimal

import httpx
import pytest
import respx

from app import fx, notify as notify_mod
from app.fx import FxError, fetch_nbt as real_fetch_nbt, parse_nbt  # the real one (tests run with a stub)
from app.tgbot import _receipt_caption
from tests.test_admin_panel import login, setup
from tests.test_orders import as_admin

XML = """<?xml version="1.0" encoding="utf-8" ?>
<ValCurs Date="2026-12-19" name="Котировки валют устанавливаемые ежедневно">
<Valute ID="51"><CharCode>AMD</CharCode><Nominal>100</Nominal><Name>Армянский драм</Name><Value>2.5755</Value></Valute>
<Valute ID="840"><CharCode>USD</CharCode><Nominal>1</Nominal><Name>Доллар США</Name><Value>9.2683</Value></Valute>
</ValCurs>""".encode()


def test_reads_the_national_bank_answer():
    assert parse_nbt(XML) == (Decimal("9.2683"), "2026-12-19")
    assert parse_nbt(XML, "AMD") == (Decimal("0.0258"), "2026-12-19")  # «2.5755 for 100» → per one
    for bad in (b"<html>busy</html>", b"not xml", XML.replace(b"9.2683", b"0.0001"), XML.replace(b"USD", b"XXX")):
        with pytest.raises(FxError):
            parse_nbt(bad)


def test_fetches_over_http():
    with respx.mock:
        route = respx.get("https://nbt.test/kurs").respond(content=XML)
        assert real_fetch_nbt() == (Decimal("9.2683"), "2026-12-19")
        assert route.calls[0].request.url.params["export"] == "xmlout"
        respx.get("https://nbt.test/kurs").respond(500)
        with pytest.raises(FxError):
            real_fetch_nbt()
        respx.get("https://nbt.test/kurs").mock(side_effect=httpx.ConnectTimeout("slow"))
        with pytest.raises(FxError):
            real_fetch_nbt()


def make_bank(client, currency="TJS", name="Алиф Банк"):
    r = client.post("/api/admin/banks", json={"bank_name": name, "holder": "Иван И.", "number": "5058 1234",
                                              "min_usd": "1", "max_usd": "500", "currency": currency})
    assert r.status_code == 201, r.text
    return r.json()


def pay(client, bank_id, amount):
    r = client.post("/api/payments", json={"method": "bank", "bank_id": bank_id, "amount": amount})
    assert r.status_code == 201, r.text
    return r.json()


def test_client_sees_somoni_and_the_invoice_keeps_its_rate(client):
    setup(client)
    as_admin(client)
    tjs, usd = make_bank(client)["id"], make_bank(client, "USD", "Эсхата (доллары)")["id"]
    login(client, "buyer@example.com")
    assert client.get("/api/payments/rate").json() == {"usd_tjs": "9.2683", "source": "nbt", "date": "2026-12-20"}
    bank = next(x for x in client.get("/api/payments/methods").json()["items"] if x["method"] == "bank")
    assert bank["rate"]["usd_tjs"] == "9.2683" and [b["currency"] for b in bank["banks"]] == ["TJS", "USD"]
    p = pay(client, tjs, "100")
    assert (p["amount"], p["amount_tjs"], p["rate_tjs"]) == ("100.00", "926.83", "9.2683")
    assert pay(client, tjs, "10.01")["amount_tjs"] == "92.78"  # 92.775… rounded up to a diram
    d = pay(client, usd, "100")
    assert d["amount_tjs"] is None and d["bank"]["currency"] == "USD"
    # the owner adds 2 % (banks sell dollars dearer): new invoices change, the made one does not
    as_admin(client)
    f = client.put("/api/admin/settings/fx", json={"markup_percent": "2"}).json()
    assert f["rate"] == "9.4537" and f["nbt_rate"] == "9.2683" and f["example_100"] == "945.37"
    assert client.get(f"/api/admin/payments?q={p['id']}").json()["items"][0]["amount_tjs"] == "926.83"
    login(client, "buyer@example.com")
    assert client.get(f"/api/payments/{p['id']}").json()["amount_tjs"] == "926.83"
    # a rate typed by hand wins over the official one
    as_admin(client)
    f = client.put("/api/admin/settings/fx", json={"markup_percent": "2", "manual_rate": "9.5"}).json()
    assert f["rate"] == "9.5000" and f["source"] == "manual" and f["example_100"] == "950.00"
    assert client.put("/api/admin/settings/fx", json={"markup_percent": "50"}).status_code == 422
    assert client.put("/api/admin/settings/fx", json={"manual_rate": "0.5"}).status_code == 422
    # back to automatic
    f = client.put("/api/admin/settings/fx", json={"markup_percent": "0", "manual_rate": None}).json()
    assert f["rate"] == "9.2683" and f["source"] == "nbt"


def test_receipt_card_in_the_bot_shows_somoni(client, engine):
    from sqlalchemy.orm import Session
    from app.models import Payment
    setup(client)
    as_admin(client)
    b = make_bank(client)["id"]
    login(client, "buyer@example.com")
    p = pay(client, b, "100")
    with Session(engine) as db:
        text = _receipt_caption(db, db.query(Payment).filter_by(public_id=p["id"]).one())
    assert "926.83 сомони" in text and "9.2683" in text


def test_no_rate_at_all_stops_only_somoni_invoices(client, monkeypatch):
    def down(day=None):
        raise FxError("нет связи")
    monkeypatch.setattr(fx, "fetch_nbt", down)
    setup(client)
    as_admin(client)
    tjs, usd = make_bank(client)["id"], make_bank(client, "USD", "Доллары")["id"]
    assert client.get("/api/admin/settings/fx").json()["rate"] is None
    login(client, "buyer@example.com")
    assert client.get("/api/payments/rate").status_code == 503
    r = client.post("/api/payments", json={"method": "bank", "bank_id": tjs, "amount": "100"})
    assert r.status_code == 503 and "Курс" in r.json()["detail"]
    assert pay(client, usd, "100")["amount_tjs"] is None  # dollar accounts keep working
    assert any("курс сомони" in m.lower() for m in notify_mod.sent_log)  # the owner is told


def test_outage_keeps_the_last_known_rate(client, monkeypatch):
    setup(client)
    as_admin(client)
    first = client.post("/api/admin/settings/fx/refresh").json()
    assert first["nbt_rate"] == "9.2683" and first["refreshed"] is True

    def down(day=None):
        raise FxError("нет связи")
    monkeypatch.setattr(fx, "fetch_nbt", down)
    again = client.post("/api/admin/settings/fx/refresh").json()
    assert again["refreshed"] is False and again["rate"] == "9.2683"  # yesterday's rate is still used


def test_http_client_logs_do_not_carry_urls():
    import logging

    import app.main  # noqa: F401  (sets the log levels)

    # Telegram puts the bot token in the request URL; httpx writes URLs only at INFO
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
