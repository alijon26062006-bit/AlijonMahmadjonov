"""Ревизии: годовые и дополнительные, их ход, итог и выгрузка."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from .. import export, ledger
from ..deps import Store, audit
from ..ledger import CONTROL
from ..errors import ApiError, conflict, forbidden, not_found
from .operations import WHEN
from .stores import money

router = APIRouter()


class RevisionIn(BaseModel):
    year: int = Field(ge=2020, le=2100)
    title: str = Field("", max_length=80)
    annual: bool = True


@router.get("/stores/{store_id}/revisions")
async def revisions(ctx: Store):
    async with ctx.tx() as c:
        rows = await c.fetch("""SELECT r.*, (SELECT count(*) FROM revision_users u WHERE u.revision_id = r.id AND u.tags > 0) AS people
                                FROM revisions r ORDER BY (status IN ('active','paused')) DESC, year DESC, id DESC""")
        staff = await c.fetch("SELECT revision_id, user_id FROM revision_staff")
    if "see_all" not in ctx.perms:
        rows = [r for r in rows if r["status"] != "draft"]
        keep = ("id", "year", "title", "status", "annual", "currency", "started_at", "finished_at")
        return [{k: r[k] for k in keep} for r in rows]
    return [{**money(r), "staff": [s["user_id"] for s in staff if s["revision_id"] == r["id"]]} for r in rows]


@router.post("/stores/{store_id}/revisions")
async def create(ctx: Store, body: RevisionIn):
    ctx.need("revision", "Ревизиями управляет владелец")
    title = CONTROL.sub(" ", body.title).strip() or (f"Ревизия {body.year}" if body.annual else f"Дополнительная ревизия {body.year}")
    try:
        async with ctx.tx() as c:
            rid = await c.fetchval("INSERT INTO revisions (store_id, currency, year, title, annual, created_by) VALUES ($1,$2,$3,$4,$5,$6) RETURNING id",
                                   ctx.store["id"], ctx.store["currency"], body.year, title, body.annual, ctx.user["id"])
            await audit(c, ctx.store["id"], ctx.user, "revision_created", revision_id=rid, title=title)
    except asyncpg.UniqueViolationError:
        raise conflict("year_exists", f"Годовая ревизия {body.year} уже создана") from None
    return {"id": rid}


class StaffIn(BaseModel):
    everyone: bool
    users: list[int] = Field(default_factory=list, max_length=1000)


@router.put("/stores/{store_id}/revisions/{rid}/staff")
async def assign(ctx: Store, rid: int, body: StaffIn):
    ctx.need("revision")
    async with ctx.tx() as c:
        rev = await _get(c, rid, lock=True)
        if rev["status"] == "finished":
            raise conflict("revision_finished", "Ревизия уже завершена")
        members = {r["user_id"] for r in await c.fetch("SELECT user_id FROM memberships WHERE status = 'active'")}
        users = [] if body.everyone else sorted(set(body.users) & members)
        if not body.everyone and not users:
            raise ApiError(422, "nobody", "Выберите хотя бы одного сотрудника")
        await c.execute("UPDATE revisions SET everyone = $2 WHERE id = $1", rid, body.everyone)
        await c.execute("DELETE FROM revision_staff WHERE revision_id = $1", rid)
        await c.executemany("INSERT INTO revision_staff (revision_id, store_id, user_id) VALUES ($1,$2,$3)", [(rid, ctx.store["id"], u) for u in users])
        await audit(c, ctx.store["id"], ctx.user, "revision_staff", revision_id=rid, everyone=body.everyone, users=users)
        await ledger.notify(c, ctx.store["id"], {"t": "revision", "revision_id": rid})
    return {"ok": True}


async def _get(c, rid: int, lock: bool = False):
    rev = await c.fetchrow("SELECT * FROM revisions WHERE id = $1" + (" FOR UPDATE" if lock else ""), rid)
    if not rev:
        raise not_found("Ревизия не найдена")
    return rev


MOVES = {"start": ({"draft"}, "active"), "pause": ({"active"}, "paused"), "resume": ({"paused"}, "active"), "finish": ({"active", "paused"}, "finished")}
SAY = {"start": "▶️ Началась", "pause": "⏸ На паузе", "resume": "▶️ Продолжается", "finish": "🏁 Завершена"}


class ExportIn(BaseModel):
    format: Literal["xlsx", "pdf", "csv"]
    to: Literal["chat", "link"] = "chat"


@router.post("/stores/{store_id}/revisions/{rid}/export")
async def export_report(request: Request, ctx: Store, rid: int, body: ExportIn):
    ctx.need("export", "Отчёты может выгружать владелец или управляющий")
    st = request.app.state
    st.limiter.check(("export", ctx.user["id"]), 10)
    if body.to == "link":
        return {"url": f"{st.cfg.app_url}/api/download/{export.make_token(st.cfg.bot_token, ctx.store['id'], rid, body.format, ctx.user['id'])}",
                "name": f"report_{rid}.{body.format}"}
    name, data = await build(st, ctx, rid, body.format)
    if not await st.notifier.send_file(ctx.user["id"], name, data):
        raise ApiError(502, "not_sent", "Бот не смог отправить файл. Откройте чат с ботом, нажмите «Старт» и повторите")
    async with ctx.tx() as c:
        await audit(c, ctx.store["id"], ctx.user, "export", revision_id=rid, format=body.format)
    return {"ok": True}


async def build(st, ctx, rid: int, fmt: str) -> tuple[str, bytes]:
    async with ctx.tx() as c:
        data = await export.collect(c, ctx.store, rid)
    if not data:
        raise not_found("Ревизия не найдена")
    import asyncio
    return export.file_name(data, fmt), await asyncio.to_thread(export.RENDER[fmt], data)


@router.get("/download/{token}")
async def download(request: Request, token: str):
    """Короткая подписанная ссылка: телефон скачивает файл без заголовка входа."""
    from urllib.parse import quote

    from ..deps import full_name, load_ctx
    st = request.app.state
    t = export.read_token(st.cfg.bot_token, token)
    if not t:
        raise ApiError(410, "link_expired", "Ссылка устарела. Скачайте отчёт заново")
    async with st.pool.acquire() as c:
        u = dict(await c.fetchrow("SELECT * FROM users WHERE id = $1", t["u"]))
    ctx = await load_ctx(st.pool, {**u, "name": full_name(u), "network": u["id"] in st.cfg.owner_ids}, t["s"])   # права могли отозвать
    ctx.need("export")
    name, data = await build(st, ctx, t["r"], t["f"])
    async with ctx.tx() as c:
        await audit(c, ctx.store["id"], ctx.user, "export", revision_id=t["r"], format=t["f"])
    return Response(data, media_type=export.MIME[t["f"]], headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.get("/stores/{store_id}/revisions/{rid}/stats")
async def stats(ctx: Store, rid: int):
    ctx.need("see_all")
    async with ctx.tx() as c:
        rev = await _get(c, rid)
        days = await c.fetch(f"""SELECT (({WHEN}) AT TIME ZONE $2)::date AS day, sum(amount) AS total,
                                       count(*) FILTER (WHERE type = 'SCAN') - count(*) FILTER (WHERE type = 'VOID' AND item_before IS NOT NULL
                                           AND (SELECT type FROM operations t WHERE t.id = o.target_id) = 'SCAN') AS tags,
                                       count(DISTINCT actor_id) AS people
                                FROM operations o WHERE revision_id = $1 GROUP BY 1 ORDER BY 1""", rid, ctx.store["timezone"])
        checks = await c.fetch("""SELECT k.status, count(*) AS n FROM operation_checks k JOIN operations o ON o.id = k.operation_id
                                  WHERE o.revision_id = $1 GROUP BY 1""", rid)
        auto = await c.fetchval("SELECT count(*) FROM operations WHERE revision_id = $1 AND type = 'SCAN' AND method = 'auto'", rid)
    return {"revision": money(rev), "days": [money(d) for d in days], "checks": {r["status"]: r["n"] for r in checks}, "auto": auto}


# Последним: шаблон {action} иначе перехватит /export
@router.post("/stores/{store_id}/revisions/{rid}/{action}")
async def move(request: Request, ctx: Store, rid: int, action: Literal["start", "pause", "resume", "finish"]):
    ctx.need("revision", "Ревизиями управляет владелец")
    if action == "finish" and ctx.role != "OWNER":
        raise forbidden("Завершить ревизию может только владелец")
    allowed, status = MOVES[action]
    try:
        async with ctx.tx() as c:
            rev = await _get(c, rid, lock=True)
            if rev["status"] not in allowed:
                raise conflict("bad_status", "Сейчас это действие недоступно. Обновите страницу")
            digest = None
            if action == "finish":
                digest, total = await ledger.journal_hash(c, rid)
                if total != rev["total"]:               # не должно случиться никогда; если случилось, итог не фиксируем
                    raise ApiError(500, "ledger_mismatch", f"Итог {rev['total']} не сошёлся с журналом {total}. Ревизия не завершена")
            await c.execute("""UPDATE revisions SET status = $2,
                                 started_at = CASE WHEN $3 = 'start' THEN now() ELSE started_at END,
                                 paused_at = CASE WHEN $3 = 'pause' THEN now() WHEN $3 = 'resume' THEN NULL ELSE paused_at END,
                                 finished_at = CASE WHEN $3 = 'finish' THEN now() END,
                                 finished_by = CASE WHEN $3 = 'finish' THEN $4::bigint END, journal_hash = $5 WHERE id = $1""",
                            rid, status, action, ctx.user["id"], digest)
            await audit(c, ctx.store["id"], ctx.user, f"revision_{action}", revision_id=rid, title=rev["title"], total=str(rev["total"]))
            await ledger.notify(c, ctx.store["id"], {"t": "revision", "revision_id": rid})
            people = [] if action == "resume" else [r["user_id"] for r in await c.fetch(
                "SELECT user_id FROM memberships WHERE status = 'active' AND role <> 'VIEWER' AND user_id <> $1", ctx.user["id"])]
    except asyncpg.UniqueViolationError:
        raise conflict("already_open", "Уже идёт другая ревизия. Сначала завершите её") from None
    for uid in people:
        request.app.state.notifier.later(uid, f"{SAY[action]}: «{rev['title']}», магазин «{ctx.store['name']}».", open_app=action == "start")
    return {"ok": True, "status": status}
