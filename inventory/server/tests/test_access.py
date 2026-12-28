import asyncio
import io
import json

import pytest
from conftest import BOSS, PHOTO, TOKEN, Api, init_data, op, send

from app import export
from app.db import store_tx
from app.telegram_auth import AuthError, verify


def test_signature():
    good = init_data(5)
    assert verify(good, TOKEN, 3600).id == 5
    for bad, code in ((good.replace("%22id%22%3A+5", "%22id%22%3A+6"), "bad_signature"), (init_data(5, age=9999), "expired"), (init_data(5, token="x"), "bad_signature"),
                      ("", "no_init_data"), ("zzz", "bad_init_data"), (good + "&user=1", "bad_init_data"), (init_data(5, age=-9999), "expired")):
        with pytest.raises(AuthError) as e:
            verify(bad, TOKEN, 3600)
        assert e.value.code == code


async def test_no_signature_no_entry(world):
    for h in ({}, {"Authorization": "tma user=1"}, {"Authorization": "Bearer x"}, {"Authorization": "tma " + init_data(1, token="другой")}):
        assert (await world.http.get("/api/me", headers=h)).status_code == 401


async def test_stores_are_separate(world):
    boss, one = await world.store(name="Первый")
    _, two = await world.store(name="Второй", currency="RUB")
    r1, r2 = await world.revision(boss, one), await world.revision(boss, two)
    adm = await world.join(boss, one, 1, "ADMIN")
    for m, p in (("GET", "dashboard"), ("GET", "operations"), ("GET", "staff"), ("GET", "invites"), ("GET", "journal"), ("GET", "checks"), ("GET", "revisions")):
        await adm(m, f"/stores/{two}/{p}", 404)
    await adm("PATCH", f"/stores/{two}", 404, json={"name": "x"})
    await adm("POST", f"/stores/{two}/operations", 404, json={"operations": [op(r2, value=1, currency="RUB")]})
    assert (await send(adm, one, op(r2, value=1)))[0]["code"] == "not_found"         # ревизия чужого магазина через свой
    await boss("GET", f"/stores/{one}/revisions/{r2}/stats", 404)
    # и на уровне базы: запрос без условия по магазину видит только свой
    await send(boss, two, op(r2, value=9, currency="RUB")); await send(boss, one, op(r1, value=5))
    async with store_tx(world.app.state.pool, one) as c:
        assert {r["store_id"] for r in await c.fetch("SELECT store_id FROM operations")} == {one}
        assert {r["store_id"] for r in await c.fetch("SELECT store_id FROM memberships")} == {one}
    async with world.app.state.pool.acquire() as c:
        assert not await c.fetch("SELECT 1 FROM operations")                       # забыли указать магазин: не видно ничего


async def test_currencies_never_mix(world):
    boss, kz = await world.store("KZT", "Алматы")
    _, ru = await world.store("RUB", "Омск")
    a, b = await world.revision(boss, kz), await world.revision(boss, ru)
    assert (await send(boss, ru, op(b, value=100, currency="KZT")))[0]["code"] == "currency_mismatch"
    await send(boss, kz, op(a, value=1000)); await send(boss, ru, op(b, value="99.90", currency="RUB"))
    n = await boss("GET", "/network")
    assert {t["currency"]: t["total"] for t in n["totals"]} == {"KZT": "1000.00", "RUB": "99.90"} and "total" not in n
    r = await boss("PATCH", f"/stores/{ru}", 409, json={"currency": "KZT"})
    assert r["code"] == "currency_locked"
    _, empty = await world.store("KZT", "Новый")
    await boss("POST", f"/stores/{empty}/revisions", json={"year": 2027})
    await boss("PATCH", f"/stores/{empty}", json={"currency": "RUB"})                # пока записей нет, можно
    assert (await boss("GET", f"/stores/{empty}/revisions"))[0]["currency"] == "RUB"
    r = await world.http.post("/api/stores", headers=boss.h, json={"name": "Без валюты"})
    assert r.status_code == 422 and r.json()["message"] == "Выберите валюту"


async def test_only_network_owner_creates_stores(world):
    boss, sid = await world.store()
    own = await world.join(boss, sid, 1, "OWNER")
    await own("POST", "/stores", 403, json={"name": "Свой", "currency": "KZT"})
    await own("GET", "/network", 403)


async def test_manager_gets_link_with_the_store(world):
    boss = await world.person(BOSS)
    s = await boss("POST", "/stores", json={"name": "Омск", "currency": "RUB", "manager_id": 55})
    stranger, manager = await world.person(56), await world.person(55)
    p = {"start_param": s["invite"]["link"].split("=")[1]}
    await stranger("POST", "/invites/accept", 410, json=p)
    r = await manager("POST", "/invites/accept", json=p)
    assert r["role"] == "ADMIN" and r["currency"] == "RUB"


async def test_invites(world):
    boss, sid = await world.store()
    inv = await boss("POST", f"/stores/{sid}/invites", json={"role": "EMPLOYEE", "max_uses": 2})
    p = {"start_param": inv["link"].split("=")[1]}
    raw = Api(world.http, 9)
    await raw("POST", "/invites/accept", 403, json=p)                               # сначала имя и фамилия
    a = await world.person(9)
    assert not (await a("POST", "/invites/accept", json=p))["already"]
    assert (await a("POST", "/invites/accept", json=p))["already"]                   # второй раз место не тратит
    b, c = await world.person(10), await world.person(11)
    await b("POST", "/invites/accept", json=p)
    await c("POST", "/invites/accept", 410, json=p)
    inv = await boss("POST", f"/stores/{sid}/invites", json={"role": "EMPLOYEE"})
    await boss("POST", f"/stores/{sid}/invites/{inv['id']}/revoke")
    await c("POST", "/invites/accept", 410, json={"start_param": inv["link"].split("=")[1]})
    lst = await boss("GET", f"/stores/{sid}/invites")
    assert lst[0]["state"] == "revoked" and sorted(lst[1]["joined"]) == ["Иван Иванов"] * 2 and "token" not in json.dumps(lst)


async def test_one_use_invite_race(world):
    boss, sid = await world.store()
    link = (await boss("POST", f"/stores/{sid}/invites", json={"role": "EMPLOYEE"}))["link"]
    ppl = [await world.person(i) for i in range(20, 28)]
    codes = await asyncio.gather(*(world.http.post("/api/invites/accept", headers=x.h, json={"start_param": link.split("=")[1]}) for x in ppl))
    assert sorted(r.status_code for r in codes) == [200] + [410] * 7


async def test_blocked_cannot_return_by_link(world):
    boss, sid = await world.store()
    a = await world.join(boss, sid, 1)
    await boss("PATCH", f"/stores/{sid}/staff/1", json={"status": "blocked"})
    assert (await a("GET", f"/stores/{sid}/dashboard", 403))["code"] == "blocked"
    link = (await boss("POST", f"/stores/{sid}/invites", json={"role": "EMPLOYEE"}))["link"]
    await a("POST", "/invites/accept", 403, json={"start_param": link.split("=")[1]})


async def test_role_matrix(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    p = {r: await world.join(boss, sid, i, r) for i, r in enumerate(("ADMIN", "SUPERVISOR", "EMPLOYEE", "VIEWER"), 1)}
    await p["ADMIN"]("POST", f"/stores/{sid}/invites", 403, json={"role": "EMPLOYEE"})        # без разрешения владельца нельзя
    await boss("PATCH", f"/stores/{sid}", json={"admins_can_invite": True})
    can = {"staff": "ADMIN SUPERVISOR VIEWER", "journal": "ADMIN", "invites": "ADMIN", "checks": "ADMIN SUPERVISOR", f"revisions/{rid}/stats": "ADMIN SUPERVISOR VIEWER"}
    for path, who in can.items():
        for r, a in p.items():
            await a("GET", f"/stores/{sid}/{path}", 200 if r in who else 403)
    for r, a in p.items():
        await a("PATCH", f"/stores/{sid}", 403, json={"name": "x"})
        await a("POST", f"/stores/{sid}/revisions/{rid}/finish", 403)
        assert (await send(a, sid, op(rid, value=1)))[0]["status"] == ("rejected" if r == "VIEWER" else "ok")
    await p["ADMIN"]("POST", f"/stores/{sid}/invites", 403, json={"role": "ADMIN"})           # равную роль дать нельзя
    await p["ADMIN"]("PATCH", f"/stores/{sid}/staff/1000", 403, json={"status": "blocked"})
    await p["ADMIN"]("PATCH", f"/stores/{sid}/staff/1", 409, json={"role": "OWNER"})
    await p["ADMIN"]("PATCH", f"/stores/{sid}/staff/3", json={"role": "SUPERVISOR"})
    await p["ADMIN"]("PATCH", f"/stores/{sid}/staff/3", 403, json={"role": "OWNER"})
    await boss("PATCH", f"/stores/{sid}", json={"admins_can_invite": False, "staff_see_total": False})
    await p["ADMIN"]("POST", f"/stores/{sid}/invites", 403, json={"role": "EMPLOYEE"})
    await boss("PATCH", f"/stores/{sid}/staff/3", json={"role": "EMPLOYEE"})
    d = await p["EMPLOYEE"]("GET", f"/stores/{sid}/dashboard")
    assert d["revision"]["total"] is None and d["mine"]["total"] == "1.00"
    assert all(o["total_after"] is None for o in await p["EMPLOYEE"]("GET", f"/stores/{sid}/operations"))


async def test_add_by_telegram_id(world):
    boss, sid = await world.store()
    r = await boss("POST", f"/stores/{sid}/staff", json={"user_id": 77, "role": "EMPLOYEE"})
    assert r["notified"] and world.bot.messages[-1][0] == 77
    a = await world.person(77)
    assert (await a("GET", "/me"))["stores"][0]["role"] == "EMPLOYEE"


async def test_revision_life(world):
    boss, sid = await world.store()
    r = f"/stores/{sid}/revisions"
    a = (await boss("POST", r, json={"year": 2027}))["id"]
    await boss("POST", r, 409, json={"year": 2027})
    await boss("POST", f"{r}/{a}/finish", 409)
    await boss("POST", f"{r}/{a}/start")
    b = (await boss("POST", r, json={"year": 2027, "annual": False}))["id"]
    assert (await boss("POST", f"{r}/{b}/start", 409))["code"] == "already_open"
    e1, e2 = await world.join(boss, sid, 1), await world.join(boss, sid, 2)
    await boss("PUT", f"{r}/{a}/staff", json={"everyone": False, "users": [1]})
    assert (await send(e1, sid, op(a, value=10)))[0]["status"] == "ok" and (await send(e2, sid, op(a, value=10)))[0]["code"] == "forbidden"
    await boss("POST", f"{r}/{a}/finish")
    f = next(x for x in await boss("GET", r) if x["id"] == a)
    assert f["status"] == "finished" and f["total"] == "10.00" and len(f["journal_hash"]) == 64
    assert (await send(boss, sid, op(a, value=1)))[0]["code"] == "revision_finished"
    await boss("PUT", f"{r}/{a}/staff", 409, json={"everyone": True})
    async with store_tx(world.app.state.pool, sid) as c:
        with pytest.raises(Exception, match="завершённую"):
            await c.execute("UPDATE revisions SET total = 0 WHERE id = $1", a)


async def test_exports(world):
    from openpyxl import load_workbook
    from pypdf import PdfReader
    boss, sid = await world.store(name="=HYPERLINK()")
    rid = await world.revision(boss, sid)
    await send(boss, sid, op(rid, value="125.50"), op(rid, "ADD", 500, reason="=1+1"))
    for f in ("xlsx", "pdf", "csv"):
        await boss("POST", f"/stores/{sid}/revisions/{rid}/export", json={"format": f})
    files = {n.rsplit(".")[-1]: d for _, n, d in world.bot.files}
    wb = load_workbook(io.BytesIO(files["xlsx"]))
    assert wb.sheetnames == ["Итог", "Сотрудники", "Корректировки", "Журнал"] and wb["Сотрудники"]["C2"].value == 625.5
    assert wb["Корректировки"]["L2"].value == "'=1+1" and wb["Итог"]["B1"].data_type != "f"
    text = PdfReader(io.BytesIO(files["pdf"])).pages[0].extract_text()
    assert "625.50 ₸" in text and "Алиджон Махмаджонов" in text
    assert files["csv"].startswith(b"\xef\xbb\xbf") and "625.50 ₸" in files["csv"].decode()
    url = (await boss("POST", f"/stores/{sid}/revisions/{rid}/export", json={"format": "csv", "to": "link"}))["url"].split("app.test")[1]
    assert (await world.http.get(url)).status_code == 200
    assert (await world.http.get(url[:-1] + ("0" if url[-1] != "0" else "1"))).status_code == 410
    assert export.read_token("s", export.make_token("s", 1, 1, "csv", 1, ttl=-1)) is None


async def test_annual_revision_job(world, monkeypatch):
    from datetime import datetime

    from app import jobs
    boss, sid = await world.store()

    class Jan(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2028, 1, 1, 0, 5, tzinfo=tz)
    monkeypatch.setattr(jobs, "datetime", Jan)
    assert await jobs.annual_revisions(world.app.state) == 1 and await jobs.annual_revisions(world.app.state) == 0
    await asyncio.sleep(0)
    assert sum("ревизию 2028" in m for _, m in world.bot.messages) == 1
    assert (await boss("GET", f"/stores/{sid}/revisions"))[0]["title"] == "Ревизия 2028"


async def test_photo_check_and_privacy(world):
    from decimal import Decimal

    from app import jobs
    from app.vision.reader import Reading
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    a, b = await world.join(boss, sid, 1), await world.join(boss, sid, 2)
    pic = PHOTO
    ids = [x["operation"]["id"] for x in await send(a, sid, op(rid, value=100, photo=pic), op(rid, value=200, photo=pic))]

    class V:
        def read(self, _):
            return Reading(Decimal("100.00"), "high", 0.99)
    world.app.state.vision = V()
    ch = jobs.Checker(world.app.state)
    assert await ch.step() and await ch.step() and not await ch.step()
    bad = await boss("GET", f"/stores/{sid}/checks")
    assert [x["id"] for x in bad] == [ids[1]] and bad[0]["server_value"] == "100.00"
    await b("GET", f"/stores/{sid}/operations/{ids[1]}/photo", 404)                # чужое фото
    assert (await boss("GET", f"/stores/{sid}/operations/{ids[1]}/photo")).content[:3] == b"\xff\xd8\xff"
    await boss("GET", f"/stores/{sid}/operations/{ids[0]}/photo", 404)             # совпавшее уже удалено
    assert len(list(world.app.state.cfg.photos_dir.glob("*/*.jpg"))) == 1
    await send(boss, sid, op(rid, "CORRECTION", 100, target_id=ids[1]))
    assert await boss("GET", f"/stores/{sid}/checks") == []


def test_websocket(tmp_path):
    """Живые обновления: каждый видит только то, что ему разрешено."""
    import uuid

    import asyncpg
    from conftest import ADMIN, FakeBot
    from starlette.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    from app.config import Settings
    from app.main import create_app
    name = "sia_ws_" + uuid.uuid4().hex[:8]

    async def sql(q):
        c = await asyncpg.connect(ADMIN)
        if not await c.fetchval("SELECT 1 FROM pg_roles WHERE rolname = 'sia_app'"):
            await c.execute("CREATE ROLE sia_app LOGIN PASSWORD 'app'")
        await c.execute(q); await c.close()
    asyncio.run(sql(f"CREATE DATABASE {name}"))
    host = ADMIN.split("@")[1].rsplit("/", 1)[0]
    cfg = Settings(_env_file=None, bot_token=TOKEN, bot_username="t", app_url="https://a", owner_ids=str(BOSS), database_url=f"postgresql://sia_app:app@{host}/{name}",
                   admin_database_url=ADMIN.rsplit("/", 1)[0] + "/" + name, photos_dir=tmp_path, models_dir=tmp_path / "x", web_dir=tmp_path / "y", server_vision=False, run_jobs=False)
    try:
        with TestClient(create_app(cfg, bot=FakeBot())) as t:
            def call(uid, m, p, **k):
                r = t.request(m, "/api" + p, headers={"Authorization": "tma " + init_data(uid)}, **k)
                assert r.status_code == 200, r.text
                return r.json()
            for u in (BOSS, 1):
                call(u, "PUT", "/me", json={"first_name": "Имя", "last_name": "Фамилия"})
            sid = call(BOSS, "POST", "/stores", json={"name": "М", "currency": "KZT"})["id"]
            rid = call(BOSS, "POST", f"/stores/{sid}/revisions", json={"year": 2027})["id"]
            call(BOSS, "POST", f"/stores/{sid}/revisions/{rid}/start")
            call(BOSS, "POST", f"/stores/{sid}/staff", json={"user_id": 1, "role": "EMPLOYEE"})
            call(BOSS, "PATCH", f"/stores/{sid}", json={"staff_see_total": False})

            from concurrent.futures import CancelledError
            from contextlib import contextmanager

            @contextmanager
            def connect():
                """Тестовый клиент при выходе отменяет задачу сервера и иногда сам же падает от этой отмены."""
                s = t.websocket_connect("/api/ws")
                w = s.__enter__()
                try:
                    yield w
                finally:
                    try:
                        s.__exit__(None, None, None)
                    except CancelledError:
                        pass

            def nxt(w):
                while (m := w.receive_json())["t"] in ("resync", "revision"):
                    pass
                return m
            with connect() as w1, connect() as w2:
                w1.send_json({"auth": init_data(BOSS), "store": sid}); w2.send_json({"auth": init_data(1), "store": sid})
                assert nxt(w1)["t"] == nxt(w2)["t"] == "ready"
                call(BOSS, "POST", f"/stores/{sid}/operations", json={"operations": [op(rid, value=100)]})
                call(1, "POST", f"/stores/{sid}/operations", json={"operations": [op(rid, value=50)]})
                assert nxt(w1)["total"] == "100.00"
                m = nxt(w1)
                assert m["total"] == "150.00" and m["user_id"] == 1
                m = nxt(w2)                                                        # чужая операция сюда не пришла
                assert m["mine"] == {"total": "50.00", "tags": 1} and "total" not in m
                call(BOSS, "PATCH", f"/stores/{sid}/staff/1", json={"status": "blocked"})
                assert nxt(w2)["t"] == "access"
            with connect() as w:
                w.send_json({"auth": init_data(1), "store": sid})
                with pytest.raises(WebSocketDisconnect) as e:
                    w.receive_json()
                assert e.value.code == 4403
    finally:
        asyncio.run(sql(f"DROP DATABASE {name} WITH (FORCE)"))


async def test_vision_report(world, caplog):
    """Причина сбоя сканера попадает в журнал одной строкой и без входа не принимается."""
    x = await world.person(41)
    await x("POST", "/vision-report", json={"text": "wasm: 40 мс\nподделка"})
    line = next(r.getMessage() for r in caplog.records if "сканер" in r.getMessage())
    assert "41" in line and "wasm: 40 мс подделка" in line and "\n" not in line
    assert (await world.http.post("/api/vision-report", json={"text": "x"})).status_code == 401
