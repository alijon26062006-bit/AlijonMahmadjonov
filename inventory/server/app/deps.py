"""Кто пришёл, в какой магазин и что ему можно."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Annotated

import asyncpg
from fastapi import Depends, Header, Request

from .config import Settings
from .db import store_tx, system_tx
from .errors import ApiError, forbidden, not_found
from .roles import permissions
from .telegram_auth import AuthError, TgUser, verify

AUTH_TEXT = {"expired": "Сессия устарела. Закройте и снова откройте приложение в Telegram",
             "no_init_data": "Откройте приложение через Telegram"}


class Limiter:
    """Ограничение частоты: не больше n запросов за окно на одного человека."""

    def __init__(self):
        self.hits: dict[tuple, deque] = defaultdict(deque)

    def check(self, key: tuple, limit: int, window: float = 60.0) -> None:
        now, q = time.monotonic(), self.hits[key]
        while q and q[0] < now - window:
            q.popleft()
        if len(q) >= limit:
            raise ApiError(429, "too_many", "Слишком много запросов. Подождите минуту")
        q.append(now)
        if len(self.hits) > 20_000:
            for k in [k for k, v in self.hits.items() if not v or v[-1] < now - 600]:
                del self.hits[k]


def authenticate(cfg: Settings, init_data: str) -> TgUser:
    try:
        return verify(init_data, cfg.bot_token, cfg.init_data_hours * 3600)
    except AuthError as e:
        raise ApiError(401, e.code, AUTH_TEXT.get(e.code, "Telegram не подтвердил вход")) from None


async def tg_user(request: Request, authorization: Annotated[str, Header()] = "") -> TgUser:
    scheme, _, data = authorization.partition(" ")
    user = authenticate(request.app.state.cfg, data if scheme.lower() == "tma" else "")
    request.app.state.limiter.check(("all", user.id), 600)
    return user


def full_name(u) -> str:
    return " ".join(x for x in (u["first_name"], u["last_name"]) if x).strip() or (u["username"] or f"ID {u['id']}")


async def current_user(request: Request, tg: Annotated[TgUser, Depends(tg_user)]) -> dict:
    """Строка пользователя. Незнакомец заводится, но доступа ни к чему не получает."""
    async with system_tx(request.app.state.pool) as c:
        u = await c.fetchrow("SELECT * FROM users WHERE id = $1", tg.id)
        if not u:
            u = await c.fetchrow("""INSERT INTO users (id, first_name, last_name, username) VALUES ($1,$2,$3,$4)
                                    ON CONFLICT (id) DO UPDATE SET last_seen = now() RETURNING *""", tg.id, tg.first_name, tg.last_name, tg.username)
        elif u["username"] != tg.username or not u["first_name"]:
            u = await c.fetchrow("""UPDATE users SET username = $2, first_name = CASE WHEN first_name = '' THEN $3 ELSE first_name END,
                                    last_seen = now() WHERE id = $1 RETURNING *""", tg.id, tg.username, tg.first_name)
    d = dict(u)
    d["name"] = full_name(d)
    d["network"] = tg.id in request.app.state.cfg.owner_ids
    return d


@dataclass
class Ctx:
    """Человек внутри магазина."""
    pool: asyncpg.Pool
    user: dict
    store: dict
    role: str
    perms: set[str]

    def need(self, perm: str, message: str | None = None) -> None:
        if perm not in self.perms:
            raise forbidden(message) if message else forbidden()

    def tx(self):
        return store_tx(self.pool, self.store["id"])


async def load_ctx(pool: asyncpg.Pool, user: dict, store_id: int) -> Ctx:
    if not 0 < store_id < 2 ** 62:
        raise not_found("Магазин не найден")
    async with store_tx(pool, store_id) as c:
        store = await c.fetchrow("SELECT * FROM stores WHERE id = $1", store_id)
        m = await c.fetchrow("SELECT * FROM memberships WHERE store_id = $1 AND user_id = $2", store_id, user["id"])
        # Чужой и несуществующий магазин отвечают одинаково, чтобы номера нельзя было перебирать.
        if not store or not (user["network"] or (m and m["status"] != "removed")):
            raise not_found("Магазин не найден")
        if m and m["status"] == "blocked" and not user["network"]:
            raise ApiError(403, "blocked", "Ваш доступ к магазину заблокирован")
        if store["archived"] and not user["network"]:
            raise ApiError(403, "archived", "Магазин закрыт")
        if user["network"] and (not m or m["role"] != "OWNER" or m["status"] != "active"):
            await c.execute("""INSERT INTO memberships (store_id, user_id, role) VALUES ($1,$2,'OWNER')
                               ON CONFLICT (store_id, user_id) DO UPDATE SET role = 'OWNER', status = 'active', invited_by = NULL""", store_id, user["id"])
        elif not m["last_active"] or time.time() - m["last_active"].timestamp() > 45:
            await c.execute("UPDATE memberships SET last_active = now() WHERE store_id = $1 AND user_id = $2", store_id, user["id"])
    role = "OWNER" if user["network"] else m["role"]
    return Ctx(pool, user, dict(store), role, permissions(role, store))


async def store_ctx(store_id: int, request: Request, user: Annotated[dict, Depends(current_user)]) -> Ctx:
    if not user["registered"]:
        raise ApiError(403, "not_registered", "Сначала укажите имя и фамилию")
    return await load_ctx(request.app.state.pool, user, store_id)


User = Annotated[dict, Depends(current_user)]
Store = Annotated[Ctx, Depends(store_ctx)]


async def audit(conn, ctx_store: int, user: dict, action: str, **details) -> None:
    await conn.execute("INSERT INTO audit_log (store_id, actor_id, actor_name, action, details) VALUES ($1,$2,$3,$4,$5)",
                       ctx_store, user["id"], user["name"], action, details)
