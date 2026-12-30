"""Операции с суммами, история, распознавание и сверка фото."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from .. import ledger
from ..deps import Store, audit
from ..errors import ApiError, forbidden, not_found
from ..vision.image_guard import jpeg_ok
from .stores import money

log = logging.getLogger("sia")
router = APIRouter()
# Записанное без связи относится к тому дню, когда сканировали, а не когда дошло. Время телефона не может выйти за время ревизии.
WHEN = """CASE WHEN o.offline AND o.client_time IS NOT NULL THEN LEAST(o.created_at, GREATEST(o.client_time, (SELECT started_at FROM revisions v WHERE v.id = o.revision_id)))
          ELSE o.created_at END"""
OP_FIELDS = ("id", "client_key", "revision_id", "user_id", "actor_id", "actor_name", "type", "amount", "total_before", "total_after", "item_before", "item_after",
             "target_id", "reason", "method", "confidence", "ai_value", "offline", "created_at")


def public(op, perms: set[str]) -> dict:
    d = money({k: op[k] for k in OP_FIELDS})
    if "see_total" not in perms:                 # итог магазина скрыт от сотрудников настройкой
        d["total_before"] = d["total_after"] = None
    return d


class Batch(BaseModel):
    operations: list[ledger.OperationIn] = Field(min_length=1, max_length=50)


@router.post("/stores/{store_id}/operations")
async def post_operations(request: Request, ctx: Store, body: Batch):
    """Принимает пачку операций. Каждая в своей транзакции, у каждой свой ответ."""
    request.app.state.limiter.check(("ops", ctx.user["id"]), 240)
    out = []
    for op in body.operations:
        key = str(op.client_key)
        try:
            async with ctx.tx() as c:
                raw = _photo(op.photo) if op.type == "SCAN" and op.photo else None
                row, fresh = await ledger.apply(c, ctx.store, ctx.user, ctx.perms, op, proof=raw is not None or _read_here(request, ctx, op))
                photo = _save_photo(request, ctx.store["id"], raw) if fresh and raw else None
                if photo:
                    await c.execute("INSERT INTO operation_checks (operation_id, store_id, photo) VALUES ($1,$2,$3)", row["id"], ctx.store["id"], photo)
                elif fresh and op.type == "SCAN" and op.method == "auto" and not _read_here(request, ctx, op):        # «прочитал сам», а снимка нет: это увидит руководитель
                    await c.execute("INSERT INTO operation_checks (operation_id, store_id, status, checked_at) VALUES ($1,$2,'unreadable',now())", row["id"], ctx.store["id"])
            out.append({"client_key": key, "status": "ok" if fresh else "duplicate", "operation": public(row, ctx.perms)})
            if photo:
                request.app.state.checker.wake()
        except ApiError as e:
            out.append({"client_key": key, "status": "rejected", "code": e.code, "message": e.message})
        except asyncpg.DataError:                                     # одна плохая запись не держит всю пачку
            out.append({"client_key": key, "status": "rejected", "code": "bad_data", "message": "Запись повреждена и не принята"})
        except asyncpg.UniqueViolationError:
            out.append({"client_key": key, "status": "rejected", "code": "key_reused", "message": "Этот ключ операции уже использован"})
    return {"results": out}


def _read_here(request: Request, ctx, op) -> bool:
    """Эту цену для этой записи прочитал сам сервер через Claude: снимок не хранится, но подменить сумму нельзя."""
    snap = request.app.state.snap
    return bool(snap) and snap.seen.get((ctx.store["id"], ctx.user["id"], str(op.client_key))) == op.value


def _photo(data: str) -> bytes | None:
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw if jpeg_ok(raw) else None


def _save_photo(request: Request, store_id: int, raw: bytes) -> str | None:
    name = f"{store_id}/{uuid.uuid4().hex}.jpg"
    path = request.app.state.cfg.photos_dir / name
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.write_bytes(raw)
    except OSError:                                        # кончилось место: сумма важнее снимка
        log.exception("фото не сохранилось")
        return None
    return name


@router.get("/stores/{store_id}/operations")
async def history(ctx: Store, revision_id: int | None = None, user_id: int | None = None,
                  type: Annotated[list[Literal["SCAN", "ADD", "SUBTRACT", "CORRECTION", "VOID", "SKIP"]] | None, Query()] = None,
                  day_from: date | None = None, day_to: date | None = None, before: int | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 50):
    if "see_all" not in ctx.perms:
        user_id = ctx.user["id"]
    tz = ZoneInfo(ctx.store["timezone"])
    start = datetime.combine(day_from, datetime.min.time(), tz) if day_from else None
    end = datetime.combine(day_to + timedelta(days=1), datetime.min.time(), tz) if day_to else None
    async with ctx.tx() as c:
        rows = await c.fetch(f"""
            SELECT o.*, l.type AS last_type, l.item_after AS last_value, k.status AS check_status
            FROM operations o
            LEFT JOIN LATERAL (SELECT type, item_after FROM operations x WHERE x.target_id = o.id ORDER BY x.id DESC LIMIT 1) l ON true
            LEFT JOIN operation_checks k ON k.operation_id = o.id
            WHERE ($1::bigint IS NULL OR o.revision_id = $1) AND ($2::bigint IS NULL OR o.user_id = $2)
              AND ($3::text[] IS NULL OR o.type = ANY($3)) AND ($4::timestamptz IS NULL OR {WHEN} >= $4)
              AND ($5::timestamptz IS NULL OR {WHEN} < $5) AND ($6::bigint IS NULL OR o.id < $6)
            ORDER BY o.id DESC LIMIT $7""", revision_id, user_id, type, start, end, before, limit)
    return [{**public(r, ctx.perms), "voided": r["last_type"] == "VOID",
             "current": str(r["last_value"] if r["last_type"] == "CORRECTION" else r["item_after"]) if r["item_after"] is not None else None,
             "check": r["check_status"] if "correct_others" in ctx.perms else None} for r in rows]


async def assigned(c, ctx, rid: int) -> bool:
    return "correct_others" in ctx.perms or bool(await c.fetchval("""SELECT 1 FROM revisions r WHERE r.id = $1 AND (r.everyone OR EXISTS
        (SELECT 1 FROM revision_staff s WHERE s.revision_id = r.id AND s.user_id = $2))""", rid, ctx.user["id"]))


@router.get("/stores/{store_id}/revisions/{rid}/fingerprints")
async def fingerprints(ctx: Store, rid: int, after: Annotated[int, Query(ge=0, lt=2 ** 62)] = 0):
    """Облики уже учтённых ценников, чтобы узнавать их и после перезапуска, и у соседа. gone: запись отменили."""
    ctx.need("scan")
    async with ctx.tx() as c:
        if not await assigned(c, ctx, rid):
            raise forbidden("Вас не назначили на эту ревизию")
        gone = await c.fetch("""SELECT v.id, o.client_key FROM operations v JOIN operations o ON o.id = v.target_id
                                WHERE v.revision_id = $1 AND v.type = 'VOID' AND v.id > $2 ORDER BY v.id DESC LIMIT 3000""", rid, after) if after else []
        rows = await c.fetch("""SELECT o.id, o.client_key, o.fingerprint, COALESCE(l.item_after, o.item_after) AS value FROM operations o
                                LEFT JOIN LATERAL (SELECT type, item_after FROM operations x WHERE x.target_id = o.id ORDER BY x.id DESC LIMIT 1) l ON true
                                WHERE o.revision_id = $1 AND o.type = 'SCAN' AND o.fingerprint IS NOT NULL AND o.id > $2 AND l.type IS DISTINCT FROM 'VOID'
                                ORDER BY o.id DESC LIMIT 3000""", rid, after)
    return [{"id": r["id"], "key": r["client_key"], "fp": r["fingerprint"], "value": str(r["value"]), "gone": False} for r in rows] + [
            {"id": r["id"], "key": r["client_key"], "fp": None, "value": None, "gone": True} for r in gone]


@router.post("/stores/{store_id}/recognize")
async def recognize(request: Request, ctx: Store):
    """Второе мнение по трудному ценнику: тяжёлые модели сервера и, если включено, Claude."""
    ctx.need("scan")
    st = request.app.state
    st.limiter.check(("read", ctx.user["id"]), 90)
    raw = await request.body()
    if not 500 < len(raw) < 1_500_000 or raw[:3] != b"\xff\xd8\xff":
        raise ApiError(422, "bad_photo", "Не удалось открыть фото")
    if not st.vision:
        raise ApiError(503, "no_vision", "Проверка на сервере выключена")
    r = await asyncio.to_thread(st.vision.read, raw)
    if r.level != "high" and st.cloud and _cloud_quota(st, ctx.store["id"]):
        from ..vision.cloud import combine
        r = combine(r, await st.cloud.read(raw))
    return {"value": str(r.value) if r.value is not None else None, "level": r.level, "confidence": r.confidence, "currency": r.currency,
            "alternatives": [str(a) for a in r.alternatives], "reasons": r.reasons, "text": r.text, "source": r.source}


SNAP = {"key": "Claude не принимает запросы. Владельцу: проверьте ключ и деньги на счёте Anthropic", "busy": "Claude перегружен. Подождите несколько секунд", "offline": "Сервер не может связаться с Claude"}


@router.post("/stores/{store_id}/snap")
async def snap(request: Request, ctx: Store, key: uuid.UUID):
    """Снимок с камеры -> цена. Снимок нигде не сохраняется."""
    ctx.need("scan")
    st = request.app.state
    if not st.snap:
        raise ApiError(503, "no_key", "На сервере нет ключа Anthropic")
    st.limiter.check(("snap", ctx.user["id"]), 300)
    raw = await request.body()
    if not 500 < len(raw) < 1_500_000 or not jpeg_ok(raw):
        raise ApiError(422, "bad_photo", "Не удалось открыть фото")
    day = (ctx.store["id"], date.today())
    if day not in st.snap_used:
        st.snap_used = {k: v for k, v in st.snap_used.items() if k[1] == day[1]} | {day: 0}
    st.snap_used[day] += 1
    if st.snap_used[day] > st.cfg.snaps_per_store_day:
        raise ApiError(503, "snap_limit", "Дневной предел снимков магазина исчерпан")
    from ..vision.snap import SnapError
    try:
        value, currency, sure, name, torn = await st.snap.read(raw)
    except SnapError as e:
        raise ApiError(503, "snap_" + e.code, SNAP[e.code])
    if value is not None and sure:
        st.snap.remember((ctx.store["id"], ctx.user["id"], str(key)), value)
    return {"value": str(value) if value is not None else None, "currency": currency, "sure": sure, "name": name, "torn": torn}


def _cloud_quota(st, store_id: int) -> bool:
    key = (store_id, date.today())
    st.cloud_used[key] = st.cloud_used.get(key, 0) + 1
    return st.cloud_used[key] <= st.cfg.cloud_reads_per_store_day


# ── сверка: сервер перечитал фото и не согласен ────────────────────────────

@router.get("/stores/{store_id}/checks")
async def checks(ctx: Store, status: Literal["mismatch", "unreadable"] = "mismatch"):
    ctx.need("correct_others")
    async with ctx.tx() as c:
        rows = await c.fetch("""SELECT o.*, k.server_value, k.server_currency, k.photo IS NOT NULL AS has_photo,
                                   COALESCE((SELECT item_after FROM operations x WHERE x.target_id = o.id ORDER BY x.id DESC LIMIT 1), o.item_after) AS current
                                FROM operation_checks k JOIN operations o ON o.id = k.operation_id
                                WHERE k.status = $1 ORDER BY o.id DESC LIMIT 100""", status)
    return [{**public(r, ctx.perms), "server_value": str(r["server_value"]) if r["server_value"] is not None else None,
             "server_currency": r["server_currency"], "has_photo": r["has_photo"], "current": str(r["current"])} for r in rows]


@router.post("/stores/{store_id}/checks/{op_id}/accept")
async def accept_check(ctx: Store, op_id: int):
    """Руководитель посмотрел фото: сотрудник был прав."""
    ctx.need("correct_others")
    async with ctx.tx() as c:
        if not await c.fetchval("UPDATE operation_checks SET status = 'resolved' WHERE operation_id = $1 AND status IN ('mismatch', 'unreadable') RETURNING 1", op_id):
            raise not_found()
        await audit(c, ctx.store["id"], ctx.user, "check_accepted", operation_id=op_id)
    return {"ok": True}


@router.get("/stores/{store_id}/operations/{op_id}/photo")
async def photo(request: Request, ctx: Store, op_id: int):
    async with ctx.tx() as c:
        r = await c.fetchrow("SELECT k.photo, o.user_id FROM operation_checks k JOIN operations o ON o.id = k.operation_id WHERE k.operation_id = $1", op_id)
    if not r or not r["photo"] or ("correct_others" not in ctx.perms and r["user_id"] != ctx.user["id"]):
        raise not_found("Фото уже удалено")
    if not re.fullmatch(r"\d+/[0-9a-f]{32}\.jpg", r["photo"]):
        raise not_found()
    path = request.app.state.cfg.photos_dir / r["photo"]
    if not path.exists():
        raise not_found("Фото уже удалено")
    return Response(path.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/stores/{store_id}/journal")
async def journal(ctx: Store, before: int | None = None):
    ctx.need("journal")
    async with ctx.tx() as c:
        rows = await c.fetch("SELECT id, actor_name, action, details, created_at FROM audit_log WHERE ($1::bigint IS NULL OR id < $1) ORDER BY id DESC LIMIT 60", before)
    return [dict(r) for r in rows]
