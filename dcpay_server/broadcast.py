"""Рассылка: любое сообщение админа — всем выбранным пользователям.

Сообщение копируется как есть (copyMessage), поэтому подходит всё, что
умеет Telegram: текст, фото, видео, кружок, голосовое, аудио, файл, GIF,
стикер, опрос — вместе с подписью и форматированием. К нему можно добавить
кнопки-ссылки.

Telegram разрешает боту около 30 сообщений в секунду, шлём 25. Кто
остановил бота, помечается и в следующие рассылки не попадает (пока снова
не напишет боту).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import sqlite3
import time
from dataclasses import dataclass, field

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from . import db

log = logging.getLogger("dcpay.broadcast")

SEND_DELAY = 1 / 25
PROGRESS_EVERY = 3.0          # секунд между обновлениями счётчика
MAX_ROWS = 10
MAX_PER_ROW = 4

_URL_RE = re.compile(r"^(https?://|tg://)\S+$", re.I)
_SEP_RE = re.compile(r"\s+[-—–]\s+")


class ButtonsError(ValueError):
    """Ошибка в тексте кнопок — с понятным объяснением для админа."""


def parse_buttons(text: str) -> InlineKeyboardMarkup:
    """Разобрать кнопки, которые админ написал текстом.

        Сайт - https://example.com
        Канал - t.me/my_channel | Чат - t.me/my_chat

    Каждая строка — ряд кнопок, кнопки в ряду — через «|».
    """
    rows: list[list[InlineKeyboardButton]] = []
    for n, line in enumerate((text or "").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        row = []
        for part in line.split("|"):
            part = part.strip()
            pieces = _SEP_RE.split(part, maxsplit=1)
            if len(pieces) != 2 or not pieces[0].strip():
                raise ButtonsError(f"Строка {n}: нужно «Текст - ссылка», а написано «{part}».")
            label, url = pieces[0].strip(), pieces[1].strip()
            if url.lower().startswith(("t.me/", "telegram.me/", "www.")):
                url = "https://" + url
            if url.startswith("@") and len(url) > 1:
                url = "https://t.me/" + url[1:]
            if not _URL_RE.match(url):
                raise ButtonsError(f"Строка {n}: «{url}» — не ссылка. Ссылка начинается с https://")
            if len(label) > 64:
                raise ButtonsError(f"Строка {n}: текст кнопки длиннее 64 символов.")
            row.append(InlineKeyboardButton(text=label, url=url))
        if len(row) > MAX_PER_ROW:
            raise ButtonsError(f"Строка {n}: больше {MAX_PER_ROW} кнопок в одном ряду.")
        rows.append(row)
    if not rows:
        raise ButtonsError("Не нашёл ни одной кнопки.")
    if len(rows) > MAX_ROWS:
        raise ButtonsError(f"Больше {MAX_ROWS} рядов кнопок.")
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dataclass
class Progress:
    total: int
    delivered: int = 0
    blocked: int = 0
    failed: int = 0
    stopped: bool = False
    started: float = field(default_factory=time.monotonic)

    @property
    def done(self) -> int:
        return self.delivered + self.blocked + self.failed

    def text(self, finished: bool = False) -> str:
        if finished:
            head = "⏹ Рассылка остановлена" if self.stopped else "✅ Рассылка закончена"
        else:
            head = f"📣 Идёт рассылка: {self.done} из {self.total}"
        lines = [head, "",
                 f"✅ Доставлено: {self.delivered}",
                 f"🚫 Остановили бота: {self.blocked}",
                 f"⚠️ Не доставлено: {self.failed}"]
        if finished:
            minutes, seconds = divmod(int(time.monotonic() - self.started), 60)
            lines.append(f"⏱ Время: {minutes} мин {seconds} сек")
        return "\n".join(lines)


class Broadcaster:
    """Одна рассылка за раз, в фоне. Админ видит счётчик и может остановить."""

    def __init__(self, bot: Bot, conn: sqlite3.Connection) -> None:
        self.bot = bot
        self.conn = conn
        self.progress: Progress | None = None
        self._task: asyncio.Task | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def stop(self) -> bool:
        if not self.running or self.progress is None:
            return False
        self.progress.stopped = True
        return True

    def start(self, *, admin_id: int, audience: str, user_ids: list[int], from_chat_id: int,
              message_id: int, markup: InlineKeyboardMarkup | None, status_chat_id: int,
              status_message_id: int, stop_markup: InlineKeyboardMarkup | None = None) -> asyncio.Task:
        if self.running:
            raise RuntimeError("уже идёт рассылка")
        self.progress = Progress(total=len(user_ids))
        broadcast_id = db.start_broadcast(self.conn, admin_id, audience, len(user_ids))
        self._task = asyncio.create_task(self._run(
            broadcast_id, user_ids, from_chat_id, message_id, markup,
            status_chat_id, status_message_id, stop_markup))
        return self._task

    async def _send_one(self, user_id: int, from_chat_id: int, message_id: int,
                        markup: InlineKeyboardMarkup | None) -> str:
        for attempt in range(3):
            try:
                await self.bot.copy_message(chat_id=user_id, from_chat_id=from_chat_id,
                                            message_id=message_id, reply_markup=markup)
                return "ok"
            except TelegramRetryAfter as exc:
                await asyncio.sleep(exc.retry_after + 1)
            except TelegramForbiddenError:
                return "blocked"
            except TelegramBadRequest as exc:
                if "chat not found" in str(exc).lower() or "user is deactivated" in str(exc).lower():
                    return "blocked"
                return "failed"
            except TelegramAPIError:
                if attempt == 2:
                    return "failed"
                await asyncio.sleep(1)
        return "failed"

    async def _run(self, broadcast_id: int, user_ids: list[int], from_chat_id: int,
                   message_id: int, markup: InlineKeyboardMarkup | None, status_chat_id: int,
                   status_message_id: int, stop_markup: InlineKeyboardMarkup | None) -> None:
        p = self.progress
        last_update = 0.0
        try:
            for user_id in user_ids:
                if p.stopped:
                    break
                result = await self._send_one(user_id, from_chat_id, message_id, markup)
                if result == "ok":
                    p.delivered += 1
                elif result == "blocked":
                    p.blocked += 1
                    db.mark_bot_blocked(self.conn, user_id)
                else:
                    p.failed += 1
                if time.monotonic() - last_update >= PROGRESS_EVERY:
                    last_update = time.monotonic()
                    await self._status(status_chat_id, status_message_id, p.text(), stop_markup)
                await asyncio.sleep(SEND_DELAY)
        except Exception:
            log.exception("Рассылка %s упала", broadcast_id)
        finally:
            db.finish_broadcast(self.conn, broadcast_id, delivered=p.delivered, blocked=p.blocked,
                                failed=p.failed, status="stopped" if p.stopped else "done")
            await self._status(status_chat_id, status_message_id, p.text(finished=True), None)

    async def _status(self, chat_id: int, message_id: int, text: str,
                      markup: InlineKeyboardMarkup | None) -> None:
        with contextlib.suppress(TelegramAPIError):
            await self.bot.edit_message_text(text=text, chat_id=chat_id, message_id=message_id,
                                             reply_markup=markup)
