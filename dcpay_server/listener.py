"""Слушатель: держит подключёнными Telegram-аккаунты продавцов и читает
в каждом ТОЛЬКО чат с ботом банка.

Два способа узнать о новом уведомлении:
  * сразу — Telegram сам присылает событие о новом сообщении;
  * подстраховка — раз в POLL_SECONDS дочитываем всё, что пришло после
    последнего учтённого сообщения. Так после перезапуска или обрыва связи
    ни одно уведомление не теряется.

Учитываются только сообщения, которые прислал сам бот банка. Пересланные
сообщения и сообщения из других чатов отбрасываются — подделать оплату,
переслав чужое уведомление, нельзя.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sqlite3
from collections.abc import Awaitable, Callable
from typing import Any

from . import db
from .crypto import SessionBox

log = logging.getLogger("dcpay.listener")

POLL_SECONDS = 90
CATCH_UP_LIMIT = 100

# Ошибки, после которых сессия больше не работает: продавец завершил сеанс,
# сменил пароль или аккаунт удалён.
_DEAD_SESSION = (
    "AuthKeyUnregisteredError", "SessionRevokedError", "SessionExpiredError",
    "UserDeactivatedError", "UserDeactivatedBanError", "AuthKeyDuplicatedError",
    "AuthKeyInvalidError",
)


def is_dead_session_error(exc: BaseException) -> bool:
    return type(exc).__name__ in _DEAD_SESSION


def make_client(session: str, api_id: int, api_hash: str) -> Any:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    # Имя устройства видно продавцу в «Настройки → Устройства» Telegram:
    # по нему он узнает это подключение и сможет его завершить.
    return TelegramClient(
        StringSession(session), api_id, api_hash,
        device_model="DC Pay (бот оплаты)", system_version="server", app_version="1.0",
        receive_updates=True,
    )


class Listener:
    def __init__(self, conn: sqlite3.Connection, box: SessionBox,
                 on_message: Callable[[int, int, str, Any], Awaitable[str]],
                 on_lost: Callable[[int], Awaitable[None]],
                 client_factory: Callable[[str], Any],
                 bank_bot: str = "dc_next_bot") -> None:
        self.conn = conn
        self.box = box
        self.on_message = on_message
        self.on_lost = on_lost
        self.client_factory = client_factory
        self.bank_bot = bank_bot
        self._clients: dict[int, Any] = {}
        self._peers: dict[int, Any] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    @property
    def connected(self) -> int:
        return len(self._clients)

    def is_attached(self, merchant_id: int) -> bool:
        return merchant_id in self._clients

    async def recent_messages(self, merchant_id: int, limit: int = 5) -> list[Any] | None:
        """Последние сообщения из чата банка — для диагностики. None — аккаунт не на связи.

        Читаем тем же подключением, что и слушатель: второе подключение с той же
        сессией Telegram может счесть угоном и завершить её."""
        client = self._clients.get(merchant_id)
        peer = self._peers.get(merchant_id)
        if client is None or peer is None:
            return None
        return list(await client.get_messages(peer, limit=limit))

    async def start(self) -> None:
        accounts = db.active_accounts(self.conn)
        log.info("Подключаю аккаунты продавцов: %s", len(accounts))
        for acc in accounts:
            await self.attach(acc["merchant_id"])
            await asyncio.sleep(0.2)   # не подключать сотни аккаунтов в одну секунду

    async def attach(self, merchant_id: int) -> bool:
        await self.detach(merchant_id)
        acc = db.get_account(self.conn, merchant_id)
        if acc is None or acc["status"] != "active" or not acc["bank_chat_id"]:
            return False
        session = self.box.open(acc["session_enc"])
        if session is None:
            log.error("Продавец %s: сессия не расшифровывается (сменили ключ?)", merchant_id)
            await self._lost(merchant_id)
            return False

        bank_id = int(acc["bank_chat_id"])
        client = self.client_factory(session)
        try:
            await client.connect()
            if not await client.is_user_authorized():
                await self._disconnect(client)
                await self._lost(merchant_id)
                return False
            # Сессия-строка не помнит собеседников, поэтому бота банка находим
            # по имени. И сверяем id: если под этим именем вдруг окажется другой
            # бот, читать его нельзя.
            peer = await client.get_input_entity(self.bank_bot)
        except Exception as exc:
            await self._disconnect(client)
            if is_dead_session_error(exc):
                await self._lost(merchant_id)
            else:
                log.warning("Продавец %s: не подключился (%s), повторю позже", merchant_id, exc)
            return False
        if getattr(peer, "user_id", None) != bank_id:
            log.error("Продавец %s: @%s теперь другой бот (%s вместо %s) — не подключаю",
                      merchant_id, self.bank_bot, getattr(peer, "user_id", None), bank_id)
            await self._disconnect(client)
            return False

        from telethon import events

        async def on_new(event: Any) -> None:
            await self._handle(merchant_id, event.message)

        client.add_event_handler(on_new, events.NewMessage(chats=[peer], incoming=True))
        self._clients[merchant_id] = client
        self._peers[merchant_id] = peer
        log.info("Продавец %s подключён", merchant_id)
        await self.catch_up(merchant_id)
        return True

    async def detach(self, merchant_id: int, *, logout: bool = False) -> bool:
        """Отключить аккаунт. True — он был подключён."""
        client = self._clients.pop(merchant_id, None)
        self._peers.pop(merchant_id, None)
        if client is None:
            return False
        if logout:
            with contextlib.suppress(Exception):
                await client.log_out()      # завершает сеанс в Telegram продавца
        await self._disconnect(client)
        return True

    async def logout_session(self, session: str) -> None:
        """Завершить сеанс, который не подключён к слушателю (например, без чата банка)."""
        client = self.client_factory(session)
        try:
            await client.connect()
            await client.log_out()
        except Exception:
            pass
        finally:
            await self._disconnect(client)

    async def catch_up(self, merchant_id: int) -> None:
        """Дочитать сообщения бота банка, пришедшие после последнего учтённого."""
        client = self._clients.get(merchant_id)
        peer = self._peers.get(merchant_id)
        acc = db.get_account(self.conn, merchant_id)
        if client is None or peer is None or acc is None:
            return
        try:
            messages = await client.get_messages(
                peer, min_id=int(acc["last_message_id"]), limit=CATCH_UP_LIMIT)
        except Exception as exc:
            if is_dead_session_error(exc):
                await self.detach(merchant_id)
                await self._lost(merchant_id)
            else:
                log.warning("Продавец %s: не дочитал чат банка (%s)", merchant_id, exc)
            return
        for msg in sorted(messages, key=lambda m: m.id):
            await self._handle(merchant_id, msg)

    async def poll_forever(self) -> None:
        while True:
            await asyncio.sleep(POLL_SECONDS)
            for merchant_id in list(self._clients):
                await self.catch_up(merchant_id)
            # Аккаунты, которые не подключились из-за сети, — пробуем снова.
            for acc in db.active_accounts(self.conn):
                if acc["merchant_id"] not in self._clients:
                    await self.attach(acc["merchant_id"])

    async def stop(self) -> None:
        for merchant_id in list(self._clients):
            await self.detach(merchant_id)

    async def _handle(self, merchant_id: int, msg: Any) -> None:
        lock = self._locks.setdefault(merchant_id, asyncio.Lock())
        async with lock:
            acc = db.get_account(self.conn, merchant_id)
            if acc is None or msg.id <= acc["last_message_id"]:
                return
            genuine = (
                not getattr(msg, "out", False)
                and getattr(msg, "fwd_from", None) is None
                and getattr(msg, "sender_id", None) == acc["bank_chat_id"]
            )
            if genuine:
                try:
                    outcome = await self.on_message(merchant_id, msg.id, msg.message or "", msg.date)
                    log.info("Продавец %s, сообщение %s: %s", merchant_id, msg.id, outcome)
                except Exception as exc:
                    # Не двигаем отметку: подстраховка повторит, а база не даст учесть дважды.
                    log.exception("Продавец %s: ошибка при разборе сообщения %s", merchant_id, msg.id)
                    self._log(merchant_id, msg, "error", f"{type(exc).__name__}: {exc}")
                    return
            else:
                why = ("своё исходящее" if getattr(msg, "out", False) else
                       "пересланное" if getattr(msg, "fwd_from", None) is not None else
                       f"отправитель {getattr(msg, 'sender_id', None)}, а не бот банка")
                log.info("Продавец %s, сообщение %s: пропущено (%s)", merchant_id, msg.id, why)
                self._log(merchant_id, msg, "not_from_bank", why)
            db.advance_last_message(self.conn, merchant_id, msg.id)

    def _log(self, merchant_id: int, msg: Any, outcome: str, reason: str) -> None:
        with contextlib.suppress(Exception):
            first = ((getattr(msg, "message", None) or "").strip().splitlines() or [""])[0]
            db.log_bank_message(self.conn, merchant_id, msg.id, outcome=outcome,
                                sent_at=getattr(msg, "date", None), title=first, reason=reason)

    async def _lost(self, merchant_id: int) -> None:
        db.set_account_status(self.conn, merchant_id, "lost")
        log.warning("Продавец %s: связь с аккаунтом потеряна", merchant_id)
        with contextlib.suppress(Exception):
            await self.on_lost(merchant_id)

    @staticmethod
    async def _disconnect(client: Any) -> None:
        with contextlib.suppress(Exception):
            await client.disconnect()
