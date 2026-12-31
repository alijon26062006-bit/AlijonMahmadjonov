import asyncio
import random
from decimal import Decimal as D

import asyncpg
import pytest
from conftest import op, send

from app.db import store_tx


async def dash(a, sid):
    return await a("GET", f"/stores/{sid}/dashboard")


async def test_sum_from_the_brief(world):
    """125.50 + 200 + 350 + 75 + 1000 = 1750.50, без ошибок округления."""
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    ali = await world.join(boss, sid, 1)
    r = await send(ali, sid, *[op(rid, value=v) for v in ("125.50", "200", "350", "75", "1000")])
    assert [x["status"] for x in r] == ["ok"] * 5
    d = await dash(ali, sid)
    assert d["revision"]["total"] == d["mine"]["total"] == "1750.50" and d["mine"]["tags"] == 5


async def test_three_people_at_once(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    p = [await world.join(boss, sid, i, first=n) for i, n in ((1, "Али"), (2, "Фарид"), (3, "Саид"))]
    await asyncio.gather(*(send(a, sid, op(rid, value=v)) for a, v in zip(p, ("125.50", "200", "300"))))
    assert (await dash(boss, sid))["revision"]["total"] == "625.50"


async def test_many_parallel_operations_never_lose_money(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    people = [await world.join(boss, sid, i) for i in range(1, 6)]
    rnd = random.Random(1)
    vals = [[D(rnd.randint(1, 999999)) / 100 for _ in range(30)] for _ in people]

    async def work(a, vs):
        ops = [op(rid, value=v) for v in vs]
        # каждая операция уходит дважды и вперемешку: так бывает при плохой связи
        jobs = ops + ops
        random.Random(a.uid).shuffle(jobs)
        await asyncio.gather(*(send(a, sid, o) for o in jobs))
    await asyncio.gather(*(work(a, v) for a, v in zip(people, vals)))
    d = await dash(boss, sid)
    assert D(d["revision"]["total"]) == sum(map(sum, vals)) and d["revision"]["tags"] == 150
    staff = {s["id"]: D(s["total"]) for s in await boss("GET", f"/stores/{sid}/staff")}
    assert all(staff[i + 1] == sum(v) for i, v in enumerate(vals))
    async with store_tx(world.app.state.pool, sid) as c:
        rows = await c.fetch("SELECT total_before, total_after, amount FROM operations ORDER BY id")
    assert all(a["total_after"] == b["total_before"] for a, b in zip(rows, rows[1:]))      # цепочка без разрывов


async def test_repeat_is_not_added_twice(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    o = op(rid, value=500)
    a, b = (await send(boss, sid, o))[0], (await send(boss, sid, o))[0]
    assert (a["status"], b["status"]) == ("ok", "duplicate") and a["operation"]["id"] == b["operation"]["id"]
    other = await world.join(boss, sid, 7)
    assert (await send(other, sid, o))[0]["code"] == "key_reused"
    assert (await dash(boss, sid))["revision"]["total"] == "500.00"


async def test_manual_add_and_subtract(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    await send(boss, sid, op(rid, "ADD", 10000, reason="Начальный остаток"))
    a, b = await send(boss, sid, op(rid, "ADD", 500, reason="Товар со склада"), op(rid, "SUBTRACT", 200, reason="Брак"))
    assert (a["operation"]["total_before"], a["operation"]["total_after"]) == ("10000.00", "10500.00")
    assert (b["operation"]["total_before"], b["operation"]["total_after"], b["operation"]["amount"]) == ("10500.00", "10300.00", "-200.00")
    assert b["operation"]["reason"] == "Брак" and b["operation"]["actor_name"] == "Алиджон Махмаджонов" and b["operation"]["actor_id"] == 1000
    assert (await send(boss, sid, op(rid, "ADD", 5)))[0]["code"] == "reason_required"
    assert (await send(boss, sid, op(rid, "SUBTRACT", 999999, reason="ошибка")))[0]["code"] == "below_zero"


async def test_correction_and_void(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    ali = await world.join(boss, sid, 1)
    bad = (await send(ali, sid, op(rid, value=1250)))[0]["operation"]["id"]
    r = (await send(ali, sid, op(rid, "CORRECTION", 125, target_id=bad)))[0]["operation"]
    assert (r["item_before"], r["item_after"], r["amount"]) == ("1250.00", "125.00", "-1125.00")
    r = (await send(ali, sid, op(rid, "CORRECTION", 130, target_id=bad)))[0]["operation"]
    assert r["item_before"] == "125.00"
    r = (await send(boss, sid, op(rid, "VOID", target_id=bad)))[0]["operation"]           # руководитель отменяет чужую запись
    assert r["user_id"] == 1 and r["actor_id"] == 1000 and r["amount"] == "-130.00"
    assert (await send(ali, sid, op(rid, "VOID", target_id=bad)))[0]["code"] == "already_void"
    d = await dash(ali, sid)
    assert d["mine"] == {"total": "0.00", "tags": 0, "doubtful": 0, "corrections": 2, "skips": 0}
    h = await ali("GET", f"/stores/{sid}/operations")
    assert [x["type"] for x in h] == ["VOID", "CORRECTION", "CORRECTION", "SCAN"] and h[-1]["voided"]      # все следы на месте


async def test_correct_a_subtraction(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    await send(boss, sid, op(rid, value=1000))
    m = (await send(boss, sid, op(rid, "SUBTRACT", 200, reason="брак")))[0]["operation"]["id"]
    await send(boss, sid, op(rid, "CORRECTION", 300, target_id=m))
    assert (await dash(boss, sid))["revision"]["total"] == "700.00"
    await send(boss, sid, op(rid, "VOID", target_id=m))
    assert (await dash(boss, sid))["revision"]["total"] == "1000.00"


async def test_employee_cannot_touch_others(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    a, b = await world.join(boss, sid, 1), await world.join(boss, sid, 2)
    o = (await send(a, sid, op(rid, value=100)))[0]["operation"]["id"]
    assert (await send(b, sid, op(rid, "VOID", target_id=o)))[0]["code"] == "forbidden"
    assert all(x["user_id"] == 2 for x in await b("GET", f"/stores/{sid}/operations", params={"user_id": 1}))


async def test_counters(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    await send(boss, sid, op(rid, value=1), op(rid, value=2, method="confirmed"), op(rid, value=3, method="edited", ai_value="8"), op(rid, "SKIP"))
    d = (await dash(boss, sid))["revision"]
    assert (d["tags"], d["doubtful"], d["corrections"], d["skips"]) == (3, 3, 1, 1)


@pytest.mark.parametrize("bad", [{"value": "-5"}, {"value": "0"}, {"value": "NaN"}, {"value": "1.234"}, {"value": "abc"}, {"value": "Infinity"}, {"value": None}])
async def test_bad_amounts(world, bad):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    r = await world.http.post(f"/api/stores/{sid}/operations", headers=boss.h, json={"operations": [{**op(rid), **bad}]})
    assert r.status_code == 422 or r.json()["results"][0]["status"] == "rejected"
    assert (await dash(boss, sid))["revision"]["total"] == "0.00"


async def test_price_limit(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    await boss("PATCH", f"/stores/{sid}", json={"max_price": "5000"})
    assert (await send(boss, sid, op(rid, value=5001)))[0]["code"] == "too_big"


async def test_journal_cannot_be_rewritten(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    await send(boss, sid, op(rid, value=100))
    adm = await asyncpg.connect(world.app.state.cfg.admin_database_url)         # даже администратор базы
    for q in ("UPDATE operations SET amount = 1", "DELETE FROM operations", "TRUNCATE operations CASCADE"):
        with pytest.raises(asyncpg.PostgresError):
            await adm.execute(q)
    await adm.close()
    async with store_tx(world.app.state.pool, sid) as c:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await c.execute("DELETE FROM operations")


async def test_offline_queue(world):
    from datetime import datetime, timezone
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    t = datetime.now(timezone.utc).isoformat()
    await boss("POST", f"/stores/{sid}/revisions/{rid}/pause")
    assert (await send(boss, sid, op(rid, value=1)))[0]["code"] == "revision_paused"
    assert (await send(boss, sid, op(rid, value=70, offline=True, client_time=t)))[0]["status"] == "ok"     # отсканировано до паузы
    await boss("POST", f"/stores/{sid}/revisions/{rid}/finish")
    assert (await send(boss, sid, op(rid, value=1, offline=True, client_time=t)))[0]["code"] == "revision_finished"


async def test_big_totals_keep_adding(world):
    boss, sid = await world.store(); rid = await world.revision(boss, sid)
    for _ in range(20):
        assert (await send(boss, sid, op(rid, "ADD", 200_000_000_000, reason="склад")))[0]["status"] == "ok"
    await send(boss, sid, op(rid, value="0.50"))
    assert (await dash(boss, sid))["revision"]["total"] == "4000000000000.50"
