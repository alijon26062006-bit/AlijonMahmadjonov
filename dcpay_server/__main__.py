"""Запуск: python -m dcpay_server. Бот, слушатель уведомлений банка и
закрытие просроченных счетов — в одном процессе."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeChat

from . import db, roles
from .admin import ADMIN_COMMANDS
from .bot import BotNotifier, build_dispatcher
from .broadcast import Broadcaster
from .config import load_config
from .crypto import SessionBox
from .listener import Listener, make_client
from .login import LoginManager
from .service import Service
from .texts import t

TICK_SECONDS = 20


async def configure(bot: Bot, admin_ids: list[int]) -> None:
    """Меню команд и описание бота, которое видно до нажатия «Старт».
    У админов в меню команд есть ещё /admin."""
    with contextlib.suppress(Exception):
        await bot.set_my_commands([
            BotCommand(command="start", description="Начать / Оғоз"),
            BotCommand(command="help", description="Помощь / Кумак"),
        ])
        await bot.set_my_description(t("ru", "bot_description"))
        await bot.set_my_short_description(t("ru", "bot_description")[:120])
    for admin_id in admin_ids:
        with contextlib.suppress(Exception):
            await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=admin_id))


async def tick_forever(service: Service) -> None:
    log = logging.getLogger("dcpay")
    while True:
        try:
            await service.tick()
        except Exception:
            log.exception("Ошибка при закрытии просроченных счетов")
        await asyncio.sleep(TICK_SECONDS)


async def run() -> None:
    config = load_config()
    log = logging.getLogger("dcpay")
    conn = db.connect(config.db_path)
    box = SessionBox(config.secret_key)

    bot = Bot(config.bot_token)
    notifier = BotNotifier(bot, conn)
    service = Service(conn, notifier)
    listener = Listener(
        conn, box,
        on_message=service.on_bank_message,
        on_lost=notifier.lost,
        client_factory=lambda session: make_client(session, config.api_id, config.api_hash),
        bank_bot=config.bank_bot,
    )
    logins = LoginManager(lambda: make_client("", config.api_id, config.api_hash))

    broadcaster = Broadcaster(bot, conn)

    me = await bot.get_me()
    await configure(bot, roles.all_admins(conn, config))
    dispatcher = build_dispatcher(conn=conn, config=config, box=box, listener=listener,
                                  logins=logins, service=service, broadcaster=broadcaster,
                                  bot_username=me.username)
    if not config.owner_id:
        log.warning("Владелец не задан (DCPAY_OWNER_ID). Запусти bash setup_dcpay.sh, чтобы назначить.")
    log.info("Бот @%s запущен. База: %s", me.username, config.db_path)

    background = [
        asyncio.create_task(listener.start()),
        asyncio.create_task(listener.poll_forever()),
        asyncio.create_task(tick_forever(service)),
    ]
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
    finally:
        for task in background:
            task.cancel()
        for task in background:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        await listener.stop()
        with contextlib.suppress(Exception):
            await bot.session.close()
        conn.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("telethon").setLevel(logging.WARNING)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run())


if __name__ == "__main__":
    main()
