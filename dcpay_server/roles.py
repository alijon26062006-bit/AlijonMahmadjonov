"""Кто админ и как написать всем админам сразу."""

from __future__ import annotations

import contextlib
import sqlite3
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from . import db


def root_admins(config: Any) -> frozenset[int]:
    return frozenset(getattr(config, "root_admins", frozenset()))


def is_owner(config: Any, user_id: int) -> bool:
    """Владелец и админы из .env: управляют админами и забирают копию базы."""
    return user_id in root_admins(config)


def is_admin(conn: sqlite3.Connection, config: Any, user_id: int) -> bool:
    return is_owner(config, user_id) or user_id in db.list_admins(conn)


def all_admins(conn: sqlite3.Connection, config: Any) -> list[int]:
    return sorted(set(root_admins(config)) | set(db.list_admins(conn)))


async def notify_admins(bot: Bot, conn: sqlite3.Connection, config: Any, text: str,
                        markup: Any = None) -> None:
    for admin_id in all_admins(conn, config):
        with contextlib.suppress(TelegramAPIError):
            await bot.send_message(admin_id, text, reply_markup=markup)
