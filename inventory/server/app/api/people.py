"""Профиль, вход в магазин, приглашения, сотрудники."""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator

from ..deps import Store, User, audit, full_name
from .. import ledger
from ..db import system_tx
from ..errors import ApiError, conflict, forbidden, not_found
from ..roles import ROLE_NAMES, can_grant, can_manage, permissions

log = logging.getLogger("sia.people")
router = APIRouter()
Role = Literal["OWNER", "ADMIN", "SUPERVISOR", "EMPLOYEE", "VIEWER"]
START = re.compile(r"^inv_([A-Za-z0-9_-]{20,60})$")


class Profile(BaseModel):
    first_name: str = Field(min_length=1, max_length=40)
    last_name: str = Field(min_length=1, max_length=40)

    @field_validator("first_name", "last_name")
    @classmethod
    def clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v or not re.fullmatch(r"[^\W\d_](?:[^\W\d_]|[ '’ʼ.\-])*", v):
            raise ValueError("Только буквы")
        return v


@router.get("/me")
async def me(request: Request, user: User):
    async with system_tx(request.app.state.pool) as c:
        if user["network"]:
            rows = await c.fetch("""SELECT s.id, s.name, s.city, s.currency, s.archived, 'OWNER' AS role, 'active' AS status
                                    FROM stores s ORDER BY s.archived, s.name""")
        else:
            rows = await c.fetch("""SELECT s.id, s.name, s.city, s.currency, s.archived, m.role, m.status FROM memberships m
                                    JOIN stores s ON s.id = m.store_id
                                    WHERE m.user_id = $1 AND m.status <> 'removed' AND NOT s.archived ORDER BY s.name""", user["id"])
    return {"id": user["id"], "name": user["name"], "first_name": user["first_name"], "last_name": user["last_name"],
            "registered": user["registered"], "network_owner": user["network"], "stores": [dict(r) for r in rows]}


class VisionReport(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.post("/vision-report")
async def vision_report(request: Request, user: User, body: VisionReport):
    """Телефон сообщает, чем считает и с какой скоростью, или почему сканер не запустился. Только в журнал: docker compose logs api"""
    request.app.state.limiter.check(("vision", user["id"]), 20)
    phone = request.headers.get("user-agent", "")[:200]
    log.warning("сканер, человек %s: %s | %s", user["id"], *("".join(c if c.isprintable() else " " for c in t) for t in (body.text, phone)))
    return {"ok": True}


@router.put("/me")
async def save_me(request: Request, user: User, body: Profile):
    async with system_tx(request.app.state.pool) as c:
        await c.execute("UPDATE users SET first_name = $2, last_name = $3, registered = true WHERE id = $1",
                        user["id"], body.first_name, body.last_name)
        now = f"{body.first_name} {body.last_name}"
        if user["registered"] and now != user["name"]:             # чужим именем не прикрыться: смену видит руководитель
            for m in await c.fetch("SELECT store_id FROM memberships WHERE user_id = $1 AND status <> 'removed'", user["id"]):
                await audit(c, m["store_id"], user, "renamed", was=user["name"], now=now)
    return {"ok": True, "name": f"{body.first_name} {body.last_name}"}


# ── приглашения ────────────────────────────────────────────────────────────

def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def invite_link(cfg, token: str) -> str:
    """Ссылка ведёт в бота, он присылает кнопку приглашения. Если мини-апп заведён через /newapp, открывается сразу он."""
    app = f"/{cfg.webapp_short_name}" if cfg.webapp_short_name else ""
    key = "startapp" if app else "start"
    return f"https://t.me/{cfg.bot_username}{app}?{key}=inv_{token}"


class Accept(BaseModel):
    start_param: str = Field(max_length=100)


@router.post("/invites/accept")
async def accept(request: Request, user: User, body: Accept):
    request.app.state.limiter.check(("invite", user["id"]), 12)
    m = START.match(body.start_param)
    bad = ApiError(410, "invite_invalid", "Приглашение не действует. Попросите новую ссылку")
    if not m:
        raise bad
    if not user["registered"]:
        raise ApiError(403, "not_registered", "Сначала укажите имя и фамилию")
    async with system_tx(request.app.state.pool) as c:
        inv = await c.fetchrow("SELECT * FROM invites WHERE token_hash = $1 FOR UPDATE", token_hash(m[1]))
        if not inv:
            raise bad
        store = await c.fetchrow("SELECT * FROM stores WHERE id = $1", inv["store_id"])
        have = await c.fetchrow("SELECT * FROM memberships WHERE store_id = $1 AND user_id = $2", store["id"], user["id"])
        result = {"store_id": store["id"], "store": store["name"], "currency": store["currency"]}
        if have and have["status"] == "active":          # уже внутри: ссылка ничего не меняет, роль не повышает
            return {**result, "role": have["role"], "already": True}
        if have and have["status"] == "blocked":
            raise ApiError(403, "blocked", "Ваш доступ к этому магазину заблокирован")
        if (inv["revoked_at"] or inv["expires_at"] < datetime.now(timezone.utc) or inv["uses"] >= inv["max_uses"]
                or store["archived"] or (inv["only_user"] and inv["only_user"] != user["id"])
                or (have and have["changed_at"] and have["changed_at"] > inv["created_at"])):       # удалили позже, чем выдали ссылку
            raise bad
        # ссылка действует, пока её автор сам вправе дать такую роль
        if inv["created_by"] not in request.app.state.cfg.owner_ids:
            by = await c.fetchrow("SELECT role, status FROM memberships WHERE store_id = $1 AND user_id = $2 FOR SHARE", store["id"], inv["created_by"])
            if not by or by["status"] != "active" or "invite" not in permissions(by["role"], store) or not can_grant(by["role"], inv["role"]):
                raise bad
        await c.execute("UPDATE invites SET uses = uses + 1 WHERE id = $1", inv["id"])
        await c.execute("""INSERT INTO memberships (store_id, user_id, role, invited_by) VALUES ($1,$2,$3,$4)
                           ON CONFLICT (store_id, user_id) DO UPDATE SET role = $3, status = 'active', invited_by = $4, joined_at = now()""",
                        store["id"], user["id"], inv["role"], inv["created_by"])
        await audit(c, store["id"], user, "joined", role=inv["role"], invite_id=inv["id"])
    request.app.state.notifier.later(inv["created_by"], f"👤 {user['name']}: теперь в магазине «{store['name']}». Роль: {ROLE_NAMES[inv['role']]}.")
    return {**result, "role": inv["role"], "already": False}


class InviteIn(BaseModel):
    role: Role
    max_uses: int = Field(1, ge=1, le=500)
    hours: int = Field(72, ge=1, le=24 * 30)
    only_user: int | None = Field(None, gt=0, lt=2 ** 52)
    note: str = Field("", max_length=80)


async def create_invite(c, cfg, user: dict, store_id: int, body: InviteIn) -> dict:
    if not cfg.bot_username:
        raise ApiError(503, "no_bot", "Сервер ещё не знает имя бота. Запустите бота и повторите")
    token = secrets.token_urlsafe(24)
    row = await c.fetchrow("""INSERT INTO invites (store_id, token_hash, role, only_user, note, max_uses, expires_at, created_by)
                              VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING id, expires_at""",
                           store_id, token_hash(token), body.role, body.only_user, body.note.strip(),
                           1 if body.only_user else body.max_uses, datetime.now(timezone.utc) + timedelta(hours=body.hours), user["id"])
    await audit(c, store_id, user, "invite_created", role=body.role, invite_id=row["id"], max_uses=body.max_uses, note=body.note.strip())
    return {"id": row["id"], "link": invite_link(cfg, token), "expires_at": row["expires_at"]}


@router.post("/stores/{store_id}/invites")
async def new_invite(request: Request, ctx: Store, body: InviteIn):
    ctx.need("invite", "Приглашать сотрудников вам не разрешено")
    if not can_grant(ctx.role, body.role):
        raise forbidden("Нельзя дать роль не ниже своей")
    request.app.state.limiter.check(("newinvite", ctx.user["id"]), 20)
    async with ctx.tx() as c:
        return await create_invite(c, request.app.state.cfg, ctx.user, ctx.store["id"], body)


@router.get("/stores/{store_id}/invites")
async def list_invites(ctx: Store):
    ctx.need("invite")
    async with ctx.tx() as c:
        rows = await c.fetch("""SELECT i.id, i.role, i.note, i.max_uses, i.uses, i.expires_at, i.revoked_at, i.created_at, i.only_user,
                                       u.first_name, u.last_name, u.username, u.id AS uid
                                FROM invites i JOIN users u ON u.id = i.created_by ORDER BY i.id DESC LIMIT 100""")
        joined = await c.fetch("""SELECT actor_name AS name, created_at, details FROM audit_log WHERE action = 'joined' ORDER BY id DESC LIMIT 100""")
    now, out = datetime.now(timezone.utc), []
    for r in rows:
        state = "revoked" if r["revoked_at"] else "used" if r["uses"] >= r["max_uses"] else "expired" if r["expires_at"] < now else "active"
        out.append({"id": r["id"], "role": r["role"], "note": r["note"], "uses": r["uses"], "max_uses": r["max_uses"], "only_user": r["only_user"],
                    "expires_at": r["expires_at"], "created_at": r["created_at"], "state": state, "by": full_name({**dict(r), "id": r["uid"]}),
                    "joined": [j["name"] for j in joined if j["details"].get("invite_id") == r["id"]]})
    return out


@router.post("/stores/{store_id}/invites/{invite_id}/revoke")
async def revoke(ctx: Store, invite_id: int):
    ctx.need("invite")
    async with ctx.tx() as c:
        inv = await c.fetchrow("SELECT role FROM invites WHERE id = $1", invite_id)
        if not inv:
            raise not_found("Приглашение не найдено")
        if not can_grant(ctx.role, inv["role"]):
            raise forbidden()
        if await c.fetchval("UPDATE invites SET revoked_at = now() WHERE id = $1 AND revoked_at IS NULL RETURNING id", invite_id):
            await audit(c, ctx.store["id"], ctx.user, "invite_revoked", invite_id=invite_id)
    return {"ok": True}


# ── сотрудники ─────────────────────────────────────────────────────────────

@router.get("/stores/{store_id}/staff")
async def staff(ctx: Store, revision_id: int | None = None):
    ctx.need("see_all")
    async with ctx.tx() as c:
        rows = await c.fetch("""
            SELECT u.id, u.first_name, u.last_name, u.username, u.registered, m.role, m.status, m.joined_at,
                   COALESCE(m.last_active > now() - interval '3 minutes', false) AS online,
                   COALESCE(r.total, 0) AS total, COALESCE(r.tags, 0) AS tags, COALESCE(r.doubtful, 0) AS doubtful,
                   COALESCE(r.corrections, 0) AS corrections, COALESCE(r.skips, 0) AS skips
            FROM memberships m JOIN users u ON u.id = m.user_id
            LEFT JOIN revision_users r ON r.user_id = u.id AND r.revision_id = COALESCE($1,
                (SELECT id FROM revisions WHERE status IN ('active', 'paused')))
            WHERE m.status <> 'removed' OR r.tags > 0 OR r.total <> 0 ORDER BY total DESC, u.first_name""", revision_id)
    return [{**{k: r[k] for k in ("id", "username", "registered", "role", "status", "online", "joined_at", "tags", "doubtful", "corrections", "skips")},
             "total": str(r["total"]), "name": full_name(r), "editable": "staff" in ctx.perms and r["id"] != ctx.user["id"] and can_manage(ctx.role, r["role"])}
            for r in rows]


class AddStaff(BaseModel):
    user_id: int = Field(gt=0, lt=2 ** 52)
    role: Role


@router.post("/stores/{store_id}/staff")
async def add_staff(request: Request, ctx: Store, body: AddStaff):
    """Добавить человека по Telegram ID, без ссылки."""
    ctx.need("invite", "Приглашать сотрудников вам не разрешено")
    if not can_grant(ctx.role, body.role):
        raise forbidden("Нельзя дать роль не ниже своей")
    async with ctx.tx() as c:
        await c.execute("INSERT INTO users (id) VALUES ($1) ON CONFLICT DO NOTHING", body.user_id)
        have = await c.fetchrow("SELECT role, status FROM memberships WHERE user_id = $1", body.user_id)
        if have and have["status"] == "active":
            raise conflict("already_member", "Этот человек уже в магазине")
        if have and not can_manage(ctx.role, have["role"]):
            raise forbidden()
        await c.execute("""INSERT INTO memberships (store_id, user_id, role, invited_by) VALUES ($1,$2,$3,$4)
                           ON CONFLICT (store_id, user_id) DO UPDATE SET role = $3, status = 'active', invited_by = $4""",
                        ctx.store["id"], body.user_id, body.role, ctx.user["id"])
        await audit(c, ctx.store["id"], ctx.user, "staff_added", user_id=body.user_id, role=body.role)
    told = await request.app.state.notifier.send(body.user_id, f"Вас добавили в магазин «{ctx.store['name']}». Роль: {ROLE_NAMES[body.role]}.", open_app=True)
    return {"ok": True, "notified": told}


class PatchStaff(BaseModel):
    role: Role | None = None
    status: Literal["active", "blocked", "removed"] | None = None


@router.patch("/stores/{store_id}/staff/{user_id}")
async def patch_staff(request: Request, ctx: Store, user_id: int, body: PatchStaff):
    ctx.need("staff")
    if user_id == ctx.user["id"]:
        raise conflict("self", "Нельзя менять доступ самому себе")
    if user_id in request.app.state.cfg.owner_ids:
        raise forbidden("Это владелец сети")
    async with ctx.tx() as c:
        m = await c.fetchrow("SELECT m.*, u.first_name, u.last_name, u.username, u.id FROM memberships m JOIN users u ON u.id = m.user_id WHERE user_id = $1 FOR UPDATE OF m", user_id)
        if not m:
            raise not_found("Сотрудник не найден")
        if not can_manage(ctx.role, m["role"]) or (body.role and not can_grant(ctx.role, body.role)):
            raise forbidden("Нельзя менять того, кто не ниже вас")
        await c.execute("""UPDATE memberships SET role = COALESCE($2, role), status = COALESCE($3, status),
                               changed_at = CASE WHEN $3 IN ('blocked', 'removed') THEN now() ELSE changed_at END WHERE user_id = $1""", user_id, body.role, body.status)
        if body.status in ("blocked", "removed") or (body.role and body.role != m["role"]):
            await c.execute("UPDATE invites SET revoked_at = now() WHERE created_by = $1 AND revoked_at IS NULL", user_id)
        await ledger.notify(c, ctx.store["id"], {"t": "access", "user_id": user_id})
        await audit(c, ctx.store["id"], ctx.user, "staff_changed", user_id=user_id, name=full_name(m),
                    was={"role": m["role"], "status": m["status"]}, now=body.model_dump(exclude_none=True))
    return {"ok": True}
