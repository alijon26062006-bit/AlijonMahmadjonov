"""Сообщения людям от имени бота."""

from __future__ import annotations

import asyncio
import html
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

log = logging.getLogger("sia.notify")


class Notifier:
    def __init__(self, bot: Bot, app_url: str):
        self.bot, self.app_url = bot, app_url
        self.tasks: set[asyncio.Task] = set()

    def button(self) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Открыть приложение", web_app=WebAppInfo(url=self.app_url))]])

    async def send(self, user_id: int, text: str, open_app: bool = False) -> bool:
        """False, если человек ещё не открывал бота или Telegram недоступен."""
        try:
            await self.bot.send_message(user_id, html.escape(text, quote=False), parse_mode="HTML", reply_markup=self.button() if open_app else None)
            return True
        except (TelegramAPIError, OSError, asyncio.TimeoutError) as e:
            log.info("не доставлено %s: %s", user_id, type(e).__name__)
            return False

    def later(self, user_id: int, text: str, open_app: bool = False) -> None:
        t = asyncio.create_task(self.send(user_id, text, open_app))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def send_file(self, user_id: int, name: str, data: bytes) -> bool:
        try:
            await self.bot.send_document(user_id, BufferedInputFile(data, name))
            return True
        except (TelegramAPIError, OSError, asyncio.TimeoutError) as e:
            log.warning("файл не доставлен %s: %s", user_id, type(e).__name__)
            return False
