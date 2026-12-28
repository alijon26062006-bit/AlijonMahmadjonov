"""Проверки по итогам независимого аудита: каждая находка закреплена тестом."""
import base64
import struct
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from conftest import BOSS, Api, jpeg, op, send
from starlette.testclient import TestClient  # noqa: F401

from app import export, jobs
from app.api.people import START
from app.db import store_tx, system_tx
from app.hub import Client, Hub
from app.vision.image_guard import jpeg_ok, jpeg_size
from app.vision.reader import Reading


def resized(w, h):
    """Настоящий маленький JPEG, в заголовке которого написан другой размер."""
    d = jpeg(); i = d.find(b"\xff\xc0")
    return d[:i + 5] + struct.pack(">HH", h, w) + d[i + 9:]


def test_jpeg_header():
    assert jpeg_size(jpeg(640, 360)) == (640, 360) and jpeg_ok(jpeg())
    for bad in (resized(65000, 65000), resized(12000, 100), resized(4, 4), b"\xff\xd8\xff", b"\xff\xd8\xff" + b"0" * 900, b"", b"PNG"):
        assert not jpeg_ok(bad)


async def test_one_person_cannot_break_the_total(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    emp, other = await world.join(boss, sid, 1), await world.join(boss, sid, 2)
    [a] = await send(emp, sid, op(rid, "ADD", 1, reason="проба"))
    [r] = await send(emp, sid, op(rid, "CORRECTION", "999999999999.99", target_id=a["operation"]["id"]))
    assert r["code"] == "too_big"
    async with system_tx(world.app.state.pool) as c:
        await c.execute("UPDATE revisions SET total = 999999999999.00 WHERE id = $1", rid)
    r = await send(other, sid, op(rid, value=500), op(rid, value="0.50"))            # вторая запись пачки не страдает от первой
    assert [x["status"] for x in r] == ["rejected", "ok"] and r[0]["code"] == "total_too_big"


async def test_bad_characters_and_numbers(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    r = await send(boss, sid, op(rid, "ADD", 5, reason="ab\u0001c\u0000d"), op(rid, value=7, ai_text="1\u00002"))
    assert [x["status"] for x in r] == ["ok", "ok"]
    await boss("POST", f"/stores/{sid}/operations", 422, json={"operations": [op(2 ** 70, value=1)]})
    for f in ("xlsx", "csv", "pdf"):
        await boss("POST", f"/stores/{sid}/revisions/{rid}/export", json={"format": f})
    assert len(world.bot.files) == 3
    assert export._safe("=1\u0001") == "'=1 "


async def test_auto_needs_a_photo(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    await send(boss, sid, op(rid, value=10), op(rid, value=20, photo=None), op(rid, value=30, photo=base64.b64encode(resized(30000, 30000)).decode()))
    assert (await boss("GET", f"/stores/{sid}/dashboard"))["revision"]["doubtful"] == 2
    assert {x["item_after"] for x in await boss("GET", f"/stores/{sid}/checks?status=unreadable")} == {"20.00", "30.00"}


async def test_one_bad_photo_does_not_stop_checks(world, tmp_path):
    boss, one = await world.store(name="Первый"); _, two = await world.store(name="Второй")
    await send(boss, one, op(await world.revision(boss, one), value=10)); await send(boss, two, op(await world.revision(boss, two), value=20))
    from decimal import Decimal
    calls = []

    class V:
        def read(self, raw):
            calls.append(1)
            if len(calls) == 1:
                raise MemoryError("бомба")
            return Reading(Decimal("20.00"), "high", 0.99)
    st = world.app.state; st.vision = V(); ch = jobs.Checker(st)
    while await ch.step():
        assert len(calls) < 5
    async with system_tx(st.pool) as c:
        assert [r["status"] for r in await c.fetch("SELECT status FROM operation_checks ORDER BY operation_id")] == ["unreadable", "match"]


async def test_links_of_a_fired_manager_stop_working(world):
    boss, sid = await world.store()
    own = await world.join(boss, sid, 1, "OWNER")
    link = (await own("POST", f"/stores/{sid}/invites", json={"role": "OWNER", "max_uses": 500, "hours": 700}))["link"].split("startapp=")[1]
    assert START.match(link)
    await boss("PATCH", f"/stores/{sid}/staff/1", json={"status": "removed"})
    await own("POST", "/invites/accept", 410, json={"start_param": link})
    new = await world.person(7)
    await new("POST", "/invites/accept", 410, json={"start_param": link})
    # ссылка, выданная владельцем до увольнения, тоже не возвращает; новая после увольнения возвращает
    old = (await boss("POST", f"/stores/{sid}/invites", json={"role": "EMPLOYEE", "max_uses": 5}))["link"].split("startapp=")[1]
    await own("POST", "/invites/accept", json={"start_param": old})
    await boss("PATCH", f"/stores/{sid}/staff/1", json={"status": "removed"})
    await own("POST", "/invites/accept", 410, json={"start_param": old})


async def test_admin_links_follow_owner_setting(world):
    boss, sid = await world.store()
    await boss("PATCH", f"/stores/{sid}", json={"admins_can_invite": True})
    adm = await world.join(boss, sid, 1, "ADMIN")
    link = (await adm("POST", f"/stores/{sid}/invites", json={"role": "EMPLOYEE"}))["link"].split("startapp=")[1]
    await boss("PATCH", f"/stores/{sid}", json={"admins_can_invite": False})
    await (await world.person(5))("POST", "/invites/accept", 410, json={"start_param": link})


async def test_fingerprints_are_not_a_back_door(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    emp = await world.join(boss, sid, 1); viewer = await world.join(boss, sid, 2, "VIEWER")
    [a, b] = await send(boss, sid, op(rid, value=10, fingerprint="x1"), op(rid, value=20, fingerprint="x2"))
    url = f"/stores/{sid}/revisions/{rid}/fingerprints"
    seen = await emp("GET", url)
    assert {r["value"] for r in seen} == {"10.00", "20.00"} and not any(r["gone"] for r in seen)
    await viewer("GET", url, 403)
    await send(boss, sid, op(rid, "VOID", target_id=a["operation"]["id"]))              # отмену узнают и остальные телефоны
    assert [(r["key"], r["gone"]) for r in await emp("GET", f"{url}?after={max(r['id'] for r in seen)}")] == [(a["client_key"], True)]
    await boss("PUT", f"/stores/{sid}/revisions/{rid}/staff", json={"everyone": False, "users": [BOSS]})
    await emp("GET", url, 403)


async def test_pause_cannot_be_bypassed_with_sums(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    before = datetime.now(timezone.utc).isoformat()
    await boss("POST", f"/stores/{sid}/revisions/{rid}/pause")
    r = await send(boss, sid, op(rid, "ADD", 5000, reason="проба", offline=True, client_time=before), op(rid, value=5, offline=True, client_time=before))
    assert [x["status"] for x in r] == ["rejected", "ok"]
    assert (await boss("GET", f"/stores/{sid}/dashboard"))["revision"]["doubtful"] == 1


async def test_same_key_other_sum(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    first = op(rid, value=5)
    assert [x["status"] for x in await send(boss, sid, first, first)] == ["ok", "duplicate"]
    assert (await send(boss, sid, {**first, "value": "9999"}))[0]["code"] == "key_reused"


async def test_rename_leaves_a_trace(world):
    boss, sid = await world.store(); emp = await world.join(boss, sid, 1)
    await emp("PUT", "/me", json={"first_name": "Алиджон", "last_name": "Махмаджонов"})
    assert any(j["action"] == "renamed" and j["details"]["was"] == "Али Валиев" for j in await boss("GET", f"/stores/{sid}/journal"))


async def test_settings_change_reaches_open_apps(world):
    boss, sid = await world.store()
    got, hub = [], Hub(world.app.state)
    cl = Client(None, SimpleNamespace(user={"id": 1})); hub.rooms[sid].add(cl); hub._put = lambda c, m: got.append(m)
    for uid in (0, 1, 2):
        hub._push({"t": "access", "store_id": sid, "user_id": uid})
    assert got == [{"t": "access"}] * 2


async def test_download_is_logged(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    url = (await boss("POST", f"/stores/{sid}/revisions/{rid}/export", json={"format": "csv", "to": "link"}))["url"]
    r = await world.http.get(url.split("app.test")[1])
    assert r.status_code == 200
    assert any(j["action"] == "export" for j in await boss("GET", f"/stores/{sid}/journal"))


async def test_fix_before_check_is_not_a_mismatch(world):
    from decimal import Decimal
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    [a] = await send(boss, sid, op(rid, value=100))
    await send(boss, sid, op(rid, "CORRECTION", 200, target_id=a["operation"]["id"]))
    world.app.state.vision = SimpleNamespace(read=lambda _: Reading(Decimal("200.00"), "high", 0.99))
    assert not await jobs.Checker(world.app.state).step()
    assert await boss("GET", f"/stores/{sid}/checks") == []


async def test_full_disk_keeps_the_sum(world, tmp_path):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    (tmp_path / "file").write_text("x"); world.app.state.cfg.photos_dir = tmp_path / "file"
    assert (await send(boss, sid, op(rid, value=5)))[0]["status"] == "ok"


async def test_stale_currency_is_refused(world):
    from app import ledger
    from app.errors import ApiError
    boss, sid = await world.store("KZT"); rid = (await boss("POST", f"/stores/{sid}/revisions", json={"year": 2027}))["id"]
    async with store_tx(world.app.state.pool, sid) as c:
        old = dict(await c.fetchrow("SELECT * FROM stores WHERE id = $1", sid))
    await boss("PATCH", f"/stores/{sid}", json={"currency": "RUB"}); await boss("POST", f"/stores/{sid}/revisions/{rid}/start")
    with pytest.raises(ApiError) as e:
        async with store_tx(world.app.state.pool, sid) as c:
            await ledger.apply(c, old, {"id": BOSS, "name": "x"}, {"scan"}, ledger.OperationIn(**op(rid, value=500)))
    assert e.value.code == "currency_mismatch"


async def test_offline_goes_to_its_own_day(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    async with system_tx(world.app.state.pool) as c:
        await c.execute("UPDATE revisions SET started_at = now() - interval '5 days' WHERE id = $1", rid)
    then = datetime.now(timezone.utc) - timedelta(days=2)
    await send(boss, sid, op(rid, value=5, offline=True, client_time=then.isoformat()), op(rid, value=7, offline=True, client_time="2001-01-01T00:00:00Z"), op(rid, value=9))
    assert [d["total"] for d in (await boss("GET", f"/stores/{sid}/revisions/{rid}/stats"))["days"]] == ["7.00", "5.00", "9.00"]


def test_excel_is_fast():
    """20 000 строк: раньше время росло квадратично."""
    from decimal import Decimal
    from zoneinfo import ZoneInfo
    now, one = datetime.now(timezone.utc), Decimal("1.00")
    o = dict(id=1, created_at=now, type="SCAN", amount=one, item_before=None, item_after=one, total_before=one, total_after=one, owner="А", actor_name="А", actor_id=1, reason="", target_id=None, method="auto", confidence=0.9)
    d = {"tz": ZoneInfo("Asia/Almaty"), "ops": [o] * 20000, "users": [], "store": {"name": "М", "city": ""},
         "rev": dict(currency="KZT", title="Р", year=2027, status="active", started_at=now, finished_at=None, total=one, tags=1, doubtful=0, corrections=0, skips=0, journal_hash=None)}
    t = time.process_time(); export.xlsx(d)
    assert time.process_time() - t < 30


async def test_wrong_currency_on_the_photo_goes_to_the_manager(world):
    """Число совпало, но на снимке рубли, а магазин считает в тенге."""
    from decimal import Decimal
    boss, sid = await world.store("KZT"); rid = await world.revision(boss, sid)
    await send(boss, sid, op(rid, value=100))
    world.app.state.vision = SimpleNamespace(read=lambda _: Reading(Decimal("100.00"), "high", 0.99, currency="RUB"))
    assert await jobs.Checker(world.app.state).step()
    [c] = await boss("GET", f"/stores/{sid}/checks")
    assert (c["server_value"], c["server_currency"], c["has_photo"]) == ("100.00", "RUB", True)


def test_tilted_tag_keeps_its_order():
    import numpy as np
    from app.vision.ocr import lines_of
    a = np.radians(20); r = np.float32([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
    box = lambda x, y, w, h: np.float32([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]) @ r
    one, two = lines_of([box(0, 0, 300, 40), box(310, 0, 50, 40)], [("1", 1.0), ("2", 1.0)])
    assert abs(one["y"] - two["y"]) < 1 and abs(one["h"] - 40) < 1 and two["x"] - one["x"] - one["w"] > 5
