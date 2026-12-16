"""Назначить владельца при установке: «откройте бота и нажмите Старт».

    python -m dcpay_server.claim_owner

Ждёт, пока кто-нибудь нажмёт «Старт» в боте, показывает в терминале его
имя и спрашивает «Это вы?». После «да» печатает его Telegram id в stdout
(одной строкой — его забирает установщик) и пишет ему в Telegram, что он
теперь владелец. Всё остальное — в stderr, чтобы видел человек у терминала.

Код выхода: 0 — владелец назначен, 1 — токен не подошёл, 2 — никто не нажал
за отведённое время, 4 — нет связи с Telegram.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time

from dotenv import load_dotenv

from .config import ENV_FILE

WAIT_SECONDS = 15 * 60


def say(text: str = "") -> None:
    print(text, file=sys.stderr, flush=True)


def ask_yes(question: str) -> bool:
    """Спросить «да/нет» прямо у терминала (stdin может быть занят)."""
    sys.stderr.write(question)
    sys.stderr.flush()
    try:
        with open("/dev/tty") as tty:
            answer = tty.readline()
    except OSError:
        answer = sys.stdin.readline()
    return answer.strip().lower() in ("", "д", "да", "y", "yes", "ҳа", "ha")


async def main() -> int:
    from aiogram import Bot
    from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError

    load_dotenv(ENV_FILE)
    bot = Bot(os.getenv("DCPAY_BOT_TOKEN", "").strip())
    try:
        try:
            me = await bot.get_me()
            # Старые нажатия не считаем: ждём новое.
            await bot.delete_webhook(drop_pending_updates=True)
        except TelegramUnauthorizedError:
            return 1
        except TelegramNetworkError:
            return 4

        say("")
        say(f"  👉 Откройте в Telegram бота @{me.username}")
        say(f"     (ссылка: https://t.me/{me.username})")
        say("     и нажмите «Старт» (или отправьте /start).")
        say("")
        say("  ⏳ Жду нажатия…")

        offset = None
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            try:
                updates = await bot.get_updates(offset=offset, timeout=25, allowed_updates=["message"])
            except TelegramNetworkError:
                await asyncio.sleep(3)
                continue
            for update in updates:
                offset = update.update_id + 1
                msg = update.message
                if not (msg and msg.chat.type == "private" and msg.from_user
                        and (msg.text or "").startswith("/start")):
                    continue
                user = msg.from_user
                nick = f" (@{user.username})" if user.username else ""
                say("")
                say(f"  Нажал «Старт»: {user.full_name}{nick}, id {user.id}")
                if not ask_yes("  Это вы? [Enter — да / н — нет]: "):
                    say("  Хорошо, жду следующего нажатия…")
                    continue
                await bot.send_message(
                    user.id,
                    "✅ Вы — владелец этого бота.\n\n"
                    "Через минуту, когда установка закончится, откройте админ-панель: /admin\n"
                    "Там статистика, продавцы, рассылка и все настройки.")
                # Подтверждаем Telegram, что это нажатие обработано.
                await bot.get_updates(offset=offset, timeout=0)
                print(user.id, flush=True)
                return 0
        return 2
    finally:
        await bot.session.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
