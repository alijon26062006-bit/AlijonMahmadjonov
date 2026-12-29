"""`python -m app.cli supplier-check`: a clear verdict for every way the supplier connection can fail."""
from types import SimpleNamespace

import httpx
import pytest

from app import cli

KEY = "fc_testkey1234567890abcd"


def run(monkeypatch, capsys, key, handler):
    monkeypatch.setattr(cli, "get_settings", lambda: SimpleNamespace(supplier_api_url="https://sup.example", supplier_api_key=key))
    code = cli.supplier_check(transport=httpx.MockTransport(handler) if handler else None)
    out = capsys.readouterr().out
    assert KEY not in out  # the key is never printed
    return code, out


def ok_handler(sub_active=True, topups_status=200):
    def h(req: httpx.Request):
        assert req.headers["X-API-Key"] == KEY
        p = req.url.path
        if p == "/api/v2/me":
            return httpx.Response(200, json={"ok": True, "plan": "bronze", "subscriptionActive": sub_active, "planExpiresAt": "2027-01-01"})
        if p == "/api/v2/balance":
            return httpx.Response(200, json={"ok": True, "balance": "12.50", "currency": "USD"})
        if p == "/api/v2/topups":
            if topups_status != 200:
                return httpx.Response(topups_status, json={"ok": False, "error": "Subscription inactive", "code": "subscription_inactive"})
            return httpx.Response(200, json={"ok": True, "items": [{"category_id": "pubg"}], "meta": {}})
        return httpx.Response(404, json={"ok": False, "error": "nope"})
    return h


def test_all_good(monkeypatch, capsys):
    code, out = run(monkeypatch, capsys, KEY, ok_handler())
    assert code == 0 and "Поставщик подключён" in out and "12.50" in out


@pytest.mark.parametrize("key,code", [("", 3), ("   ", 3), (f'"{KEY}"', 4), (f"{KEY} ", 4), (f"<{KEY}>", 4)])
def test_missing_or_malformed_key(monkeypatch, capsys, key, code):
    got, _ = run(monkeypatch, capsys, key, None)
    assert got == code


def test_key_rejected(monkeypatch, capsys):
    code, out = run(monkeypatch, capsys, KEY, lambda r: httpx.Response(401, json={"ok": False, "error": "Invalid API key"}))
    assert code == 4 and "Invalid API key" in out


def test_subscription_inactive(monkeypatch, capsys):
    assert run(monkeypatch, capsys, KEY, ok_handler(sub_active=False))[0] == 6
    assert run(monkeypatch, capsys, KEY, ok_handler(topups_status=403))[0] == 6


def test_unreachable(monkeypatch, capsys):
    def h(req):
        raise httpx.ConnectError("no route", request=req)
    code, out = run(monkeypatch, capsys, KEY, h)
    assert code == 5 and "не может связаться" in out


def test_protection_page(monkeypatch, capsys):
    code, out = run(monkeypatch, capsys, KEY, lambda r: httpx.Response(403, text="<html>checking your browser</html>"))
    assert code == 7 and "защит" in out
