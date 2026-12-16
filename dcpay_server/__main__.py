"""Запуск: python -m dcpay_server. Бот, слушатель уведомлений банка и
закрытие просроченных счетов — в одном процессе."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand, BotCommandScopeChat

from . import api, billing, db, roles
from .admin import ADMIN_COMMANDS
from .bot import BotNotifier, PlainFallback, build_dispatcher
from .broadcast import Broadcaster
from .config import load_config
from .crypto import SessionBox
from .listener import Listener, make_client
from .login import LoginManager
from .objects import Links
from .service import Service
from .texts import label
from .webhooks import Webhooks

TICK_SECONDS = 20


async def configure(bot: Bot, admin_ids: list[int]) -> None:
    """Меню команд и описание бота, которое видно до нажатия «Старт».
    У админов в меню команд есть ещё /admin."""
    with contextlib.suppress(Exception):
        await bot.set_my_commands([
            BotCommand(command="start", description="Начать / Оғоз"),
            BotCommand(command="balance", description="Баланс / Баланс"),
            BotCommand(command="help", description="Помощь / Кумак"),
        ])
        await bot.set_my_description(label("ru", "bot_description"))
        await bot.set_my_short_description(label("ru", "bot_description")[:120])
    for admin_id in admin_ids:
        with contextlib.suppress(Exception):
            await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=admin_id))


async def tick_forever(service: Service, notifier: BotNotifier) -> None:
    log = logging.getLogger("dcpay")
    while True:
        try:
            await service.tick()
        except Exception:
            log.exception("Ошибка при закрытии просроченных счетов")
        try:
            await billing.tick(service.conn, notifier)
        except Exception:
            log.exception("Ошибка в оплате сервиса")
        await asyncio.sleep(TICK_SECONDS)


async def run() -> None:
    config = load_config()
    log = logging.getLogger("dcpay")
    conn = db.connect(config.db_path)
    box = SessionBox(config.secret_key)

    # Все сообщения — с оформлением Telegram (HTML): жирный, моноширинный, цитаты.
    bot = Bot(config.bot_token, default=DefaultBotProperties(parse_mode="HTML"))
    bot.session.middleware(PlainFallback())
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
    links = Links(me.username, config.public_url)
    webhooks = Webhooks(conn, links, allow_private=config.webhook_allow_private,
                        on_trouble=notifier.webhook_trouble)
    dispatcher = build_dispatcher(conn=conn, config=config, box=box, listener=listener,
                                  logins=logins, service=service, broadcaster=broadcaster,
                                  webhooks=webhooks, bot_username=me.username)
    app = api.make_app(api.Deps(conn=conn, links=links, webhooks=webhooks,
                                max_amount=config.max_amount,
                                allow_private_webhooks=config.webhook_allow_private),
                       on_cancel=notifier.cancelled, on_receipt=notifier.web_receipt)
    try:
        runner = await api.serve(app, config.api_host, config.api_port)
        log.info("API: http://%s:%s (снаружи: %s)", config.api_host, config.api_port,
                 config.public_url or "адрес не задан — DCPAY_PUBLIC_URL")
    except OSError as exc:
        # Бот и приём оплат работают и без API — не падаем из-за занятого порта.
        runner = None
        log.error("API не запустился на %s:%s (%s). Порт занят другой программой? "
                  "Запусти установку ещё раз — она подберёт свободный.",
                  config.api_host, config.api_port, exc)
    if config.owner_id and db.billing_shop(conn) is None:
        # Пополнения баланса продавцов идут счётом в магазин владельца.
        db.set_setting(conn, "billing_shop", str(config.owner_id))
    if not config.owner_id:
        log.warning("Владелец не задан (DCPAY_OWNER_ID). Запусти bash setup_dcpay.sh, чтобы назначить.")
    log.info("Бот @%s запущен. База: %s", me.username, config.db_path)

    background = [
        asyncio.create_task(listener.start()),
        asyncio.create_task(listener.poll_forever()),
        asyncio.create_task(tick_forever(service, notifier)),
        asyncio.create_task(webhooks.run_forever()),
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
        if runner is not None:
            with contextlib.suppress(Exception):
                await runner.cleanup()
        with contextlib.suppress(Exception):
            await webhooks.close()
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
