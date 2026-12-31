"""Сеть магазинов владельца, настройки магазина, главная панель."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

import asyncpg
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator

from .. import ledger
from ..db import system_tx
from ..deps import Store, User, audit
from ..errors import ApiError, conflict, forbidden
from .people import InviteIn, create_invite

router = APIRouter()


def money(row) -> dict:
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in dict(row).items()}


def _tz(v: str | None) -> str | None:
    if v is not None:
        try:
            ZoneInfo(v)
        except Exception:
            raise ValueError("Неизвестный часовой пояс") from None
    return v


def _clean(v: str | None, info) -> str | None:
    v = " ".join(ledger.CONTROL.sub(" ", v).split()) if v is not None else v
    if v == "" and info.field_name == "name":
        raise ValueError("Пустое название")
    return v


class StoreIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    city: str = Field("", max_length=60)
    currency: Literal["KZT", "RUB"]             # без значения по умолчанию: валюту выбирают явно
    timezone: str | None = None
    manager_id: int | None = Field(None, gt=0, lt=2 ** 52)   # Telegram ID управляющего, если известен

    _check_tz = field_validator("timezone")(_tz)
    _text = field_validator("name", "city", mode="after")(_clean)


@router.post("/stores")
async def create_store(request: Request, user: User, body: StoreIn):
    """Новый магазин и сразу ссылка для его управляющего. Только владелец сети."""
    if not user["network"]:
        raise forbidden("Магазины создаёт владелец сети")
    if not user["registered"]:
        raise ApiError(403, "not_registered", "Сначала укажите имя и фамилию")
    cfg = request.app.state.cfg
    tz = body.timezone or ("Europe/Moscow" if body.currency == "RUB" else cfg.timezone_default)
    limit = Decimal(1_000_000 if body.currency == "RUB" else 10_000_000)
    async with system_tx(request.app.state.pool) as c:
        sid = await c.fetchval("INSERT INTO stores (name, city, currency, timezone, max_price, created_by) VALUES ($1,$2,$3,$4,$5,$6) RETURNING id",
                               body.name.strip(), body.city.strip(), body.currency, tz, limit, user["id"])
        await c.execute("INSERT INTO memberships (store_id, user_id, role) VALUES ($1,$2,'OWNER')", sid, user["id"])
        await audit(c, sid, user, "store_created", name=body.name.strip(), currency=body.currency)
        invite = await create_invite(c, cfg, user, sid, InviteIn(role="ADMIN", hours=168, only_user=body.manager_id)) if cfg.bot_username else None
    return {"id": sid, "currency": body.currency, "invite": invite}


@router.get("/network")
async def network(request: Request, user: User):
    """Все магазины сразу. Итоги отдельно по каждой валюте, общего числа нет намеренно."""
    if not user["network"]:
        raise forbidden()
    async with system_tx(request.app.state.pool) as c:
        rows = await c.fetch("""
            SELECT s.id, s.name, s.city, s.currency, s.archived, r.id AS revision_id, r.title, r.year, r.status, COALESCE(r.total, 0) AS total,
                   COALESCE(r.tags, 0) AS tags, r.finished_at,
                   (SELECT count(*) FROM memberships m WHERE m.store_id = s.id AND m.status = 'active' AND m.role <> 'OWNER') AS staff,
                   (SELECT count(*) FROM memberships m WHERE m.store_id = s.id AND m.last_active > now() - interval '3 minutes') AS online,
                   (SELECT count(*) FROM operation_checks k WHERE k.store_id = s.id AND k.status = 'mismatch') AS mismatches
            FROM stores s LEFT JOIN LATERAL (SELECT * FROM revisions r WHERE r.store_id = s.id AND r.status <> 'draft'
                ORDER BY (r.status IN ('active', 'paused')) DESC, r.id DESC LIMIT 1) r ON true
            ORDER BY s.archived, s.currency, s.name""")
    totals: dict[str, dict] = defaultdict(lambda: {"total": Decimal(0), "tags": 0, "stores": 0})
    for r in rows:
        if not r["archived"]:
            t = totals[r["currency"]]
            t["total"] += r["total"]; t["tags"] += r["tags"]; t["stores"] += 1
    return {"stores": [money(r) for r in rows], "totals": [{"currency": k, **v, "total": str(v["total"])} for k, v in sorted(totals.items())]}


class StorePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=80)
    city: str | None = Field(None, max_length=60)
    currency: Literal["KZT", "RUB"] | None = None
    timezone: str | None = None
    archived: bool | None = None
    admins_can_invite: bool | None = None
    admins_manage_revision: bool | None = None
    staff_see_total: bool | None = None
    max_price: Decimal | None = Field(None, gt=0, le=999_999_999_999, max_digits=14, decimal_places=2)

    _check_tz = field_validator("timezone")(_tz)
    _text = field_validator("name", "city", mode="after")(_clean)


@router.patch("/stores/{store_id}")
async def patch_store(request: Request, ctx: Store, body: StorePatch):
    ctx.need("settings")
    ch = body.model_dump(exclude_none=True)
    if "archived" in ch and not ctx.user["network"]:
        raise forbidden("Закрыть магазин может только владелец сети")
    if not ch:
        return {"ok": True}
    async with ctx.tx() as c:
        await c.fetchrow("SELECT id FROM stores WHERE id = $1 FOR UPDATE", ctx.store["id"])
        if ch.get("currency", ctx.store["currency"]) != ctx.store["currency"]:
            if not ctx.user["network"]:
                raise forbidden("Валюту меняет только владелец сети")
            await c.execute("SELECT id FROM revisions FOR UPDATE")
            if await c.fetchval("SELECT 1 FROM operations LIMIT 1") or await c.fetchval("SELECT 1 FROM revisions WHERE status = 'finished' LIMIT 1"):
                raise conflict("currency_locked", "В магазине уже есть записи. Валюту менять нельзя: создайте отдельный магазин")
        sets = ", ".join(f"{k} = ${i + 2}" for i, k in enumerate(ch))      # имена полей из модели, не от клиента
        await c.execute(f"UPDATE stores SET {sets} WHERE id = $1", ctx.store["id"], *ch.values())
        await audit(c, ctx.store["id"], ctx.user, "settings_changed", **{k: str(v) for k, v in ch.items()})
        await ledger.notify(c, ctx.store["id"], {"t": "access", "user_id": 0})      # открытые приложения войдут заново с новыми правами
    return {"ok": True}


STORE_FIELDS = ("id", "name", "city", "currency", "timezone", "archived", "admins_can_invite", "admins_manage_revision", "staff_see_total", "max_price")


@router.get("/stores/{store_id}/dashboard")
async def dashboard(request: Request, ctx: Store):
    async with ctx.tx() as c:
        rev = await c.fetchrow("SELECT * FROM revisions WHERE status IN ('active', 'paused')")
        nxt = None if rev else await c.fetchrow("SELECT id, title, year, status FROM revisions WHERE status = 'draft' ORDER BY (year < $1), abs(year - $1), id LIMIT 1", datetime.now(ZoneInfo(ctx.store["timezone"])).year)      # забытая прошлогодняя не заслоняет новую
        mine = await c.fetchrow("SELECT * FROM revision_users WHERE revision_id = $1 AND user_id = $2", rev["id"], ctx.user["id"]) if rev else None
        assigned = not rev or rev["everyone"] or "correct_others" in ctx.perms or bool(
            await c.fetchval("SELECT 1 FROM revision_staff WHERE revision_id = $1 AND user_id = $2", rev["id"], ctx.user["id"]))
        online = await c.fetchval("SELECT count(*) FROM memberships WHERE status = 'active' AND last_active > now() - interval '3 minutes'")
        bad = await c.fetchval("SELECT count(*) FROM operation_checks WHERE status = 'mismatch'") if "correct_others" in ctx.perms else 0
        seq = await c.fetchval("SELECT max(id) FROM operations WHERE revision_id = $1", rev["id"]) if rev else 0
    see = "see_total" in ctx.perms
    return {
        "store": money({k: ctx.store[k] for k in STORE_FIELDS}), "role": ctx.role, "permissions": sorted(ctx.perms), "me": {"id": ctx.user["id"], "name": ctx.user["name"]},
        "revision": rev and {"id": rev["id"], "title": rev["title"], "year": rev["year"], "status": rev["status"], "assigned": assigned,
                             "started_at": rev["started_at"], "total": str(rev["total"]) if see else None, "tags": rev["tags"] if see else None,
                             "doubtful": rev["doubtful"] if see else None, "corrections": rev["corrections"] if see else None, "skips": rev["skips"] if see else None},
        "next_revision": nxt and dict(nxt),
        "mine": {"total": str(mine["total"]) if mine else "0.00", **{k: mine[k] if mine else 0 for k in ("tags", "doubtful", "corrections", "skips")}},
        "snap": bool(request.app.state.snap), "online": online, "mismatches": bad, "seq": seq or 0, "server_time": datetime.now(ZoneInfo(ctx.store["timezone"]))}
