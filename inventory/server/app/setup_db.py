"""Роль приложения и таблицы. Запуск: python -m app.setup_db (один раз при каждом обновлении).

Нужны SIA_ADMIN_DATABASE_URL (администратор базы) и SIA_DATABASE_URL (роль sia_app и её пароль).
Сам сервер работает только под sia_app и пароля администратора не знает.
"""
import asyncio
import os
from urllib.parse import unquote, urlsplit

import asyncpg

from .db import APP_ROLE, migrate


async def main() -> None:
    admin, app = os.environ["SIA_ADMIN_DATABASE_URL"], urlsplit(os.environ["SIA_DATABASE_URL"])
    if app.username != APP_ROLE or not app.password:
        raise SystemExit(f"SIA_DATABASE_URL должен вести под ролью {APP_ROLE} и с паролем")
    c = await asyncpg.connect(admin)
    try:
        if not await c.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", APP_ROLE):
            await c.execute(f"CREATE ROLE {APP_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
        sql = await c.fetchval("SELECT format('ALTER ROLE %I PASSWORD %L', $1::text, $2::text)", APP_ROLE, unquote(app.password))
        await c.execute(sql)
    finally:
        await c.close()
    done = await migrate(admin)
    print("База готова.", "Применено: " + ", ".join(done) if done else "Новых изменений нет.")


if __name__ == "__main__":
    asyncio.run(main())
