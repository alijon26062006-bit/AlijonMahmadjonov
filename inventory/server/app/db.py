"""Подключение к PostgreSQL, миграции и привязка запросов к магазину."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg

MIGRATIONS = Path(__file__).parent / "migrations"
APP_ROLE = "sia_app"
SYSTEM = 0            # служебный доступ: вход, приглашения, сеть владельца, фоновые задачи


async def _init(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def create_pool(url: str, size: int = 10) -> asyncpg.Pool:
    return await asyncpg.create_pool(url, min_size=1, max_size=size, init=_init, command_timeout=30)


@asynccontextmanager
async def store_tx(pool: asyncpg.Pool, store_id: int):
    """Транзакция, которая видит строки только одного магазина."""
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT set_config('app.store', $1, true)", str(int(store_id)))
        yield conn


def system_tx(pool: asyncpg.Pool):
    return store_tx(pool, SYSTEM)


async def migrate(url: str) -> list[str]:
    """Применяет новые миграции и даёт права роли приложения."""
    conn = await asyncpg.connect(url)
    done = []
    try:
        await conn.execute("SELECT pg_advisory_lock(727001)")
        await conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT now())")
        have = {r["name"] for r in await conn.fetch("SELECT name FROM schema_migrations")}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name in have:
                continue
            async with conn.transaction():
                await conn.execute(f.read_text(encoding="utf-8"))
                await conn.execute("INSERT INTO schema_migrations (name) VALUES ($1)", f.name)
            done.append(f.name)
        if await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", APP_ROLE):
            await conn.execute(f"""
                GRANT USAGE ON SCHEMA public TO {APP_ROLE};
                GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {APP_ROLE};
                GRANT DELETE ON revision_staff TO {APP_ROLE};
                REVOKE UPDATE ON operations, audit_log FROM {APP_ROLE};
                REVOKE ALL ON schema_migrations FROM {APP_ROLE};
                GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE};
            """)
    finally:
        await conn.close()
    return done
