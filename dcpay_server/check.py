"""Проверка ключей для установщика: python -m dcpay_server.check [bot|api|all]

Код выхода: 0 — всё работает, 1 — не подошёл токен бота,
2 — не подошли api_id/api_hash, 3 — не подошло ни то, ни другое,
4 — нет связи. Печатает «BOT ok <имя>», когда бот найден.
"""

from __future__ import annotations

import asyncio
import os
import sys

from dotenv import load_dotenv

from .config import ENV_FILE


async def check_bot(token: str) -> tuple[bool | None, str]:
    from aiogram import Bot
    from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError
    from aiogram.utils.token import TokenValidationError

    try:
        bot = Bot(token)
    except TokenValidationError:
        return False, ""
    try:
        me = await bot.get_me()
        return True, me.username or ""
    except TelegramUnauthorizedError:
        return False, ""
    except TelegramNetworkError:
        return None, ""
    finally:
        await bot.session.close()


async def check_api(api_id: str, api_hash: str) -> bool | None:
    from telethon import TelegramClient, errors, functions
    from telethon.sessions import StringSession

    if not api_id.isdigit() or len(api_hash) != 32:
        return False
    client = TelegramClient(StringSession(), int(api_id), api_hash)
    try:
        await asyncio.wait_for(client.connect(), 20)
        await asyncio.wait_for(client(functions.help.GetConfigRequest()), 20)
        return True
    except (errors.ApiIdInvalidError, errors.ApiIdPublishedFloodError):
        return False
    except Exception:
        return None
    finally:
        await client.disconnect()


async def main(what: str = "all") -> int:
    """what: bot — только токен, api — только api_id/api_hash, all — оба."""
    load_dotenv(ENV_FILE)
    bot_ok, api_ok = True, True
    if what in ("bot", "all"):
        bot_ok, name = await check_bot(os.getenv("DCPAY_BOT_TOKEN", "").strip())
        if bot_ok:
            print(f"BOT ok {name}")
    if what in ("api", "all"):
        api_ok = await check_api(os.getenv("TG_API_ID", "").strip(), os.getenv("TG_API_HASH", "").strip())
    if bot_ok is None or api_ok is None:
        print("Нет связи с Telegram", file=sys.stderr)
        return 4
    return (0 if bot_ok else 1) + (0 if api_ok else 2)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "all")))
