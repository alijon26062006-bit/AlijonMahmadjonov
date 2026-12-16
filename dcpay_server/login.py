"""Вход в Telegram продавца прямо из чата с ботом.

Шаги: номер телефона → код (нажатием кнопок-цифр) → облачный пароль, если он
есть → поиск чата с ботом банка.

Код набирается кнопками, а не сообщением: если отправить код в чат текстом,
Telegram считает его «переданным другому» и отменяет вход.

Пока продавец набирает код, клиент Telegram держится в памяти. Через
LOGIN_TTL незаконченный вход закрывается сам.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger("dcpay.login")

LOGIN_TTL = 10 * 60          # секунд на весь вход
MAX_CODE = 6

# Результаты шагов — бот по ним выбирает, что показать.
OK = "ok"
NEED_PASSWORD = "password"
WRONG = "wrong"
EXPIRED = "expired"
FLOOD = "flood"
FAILED = "failed"
NO_LOGIN = "no_login"        # входа нет: истёк или не начат


def normalize_phone(raw: str) -> str | None:
    """«+992 93 123 45 67», «93 123 4567», «992931234567» → «+992931234567».

    Девять цифр без кода страны считаем таджикским номером.
    """
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 9:
        digits = "992" + digits
    if not 10 <= len(digits) <= 15:
        return None
    return "+" + digits


def mask_phone(phone: str) -> str:
    """«+992931234567» → «+992 *** ** 67» — показывать в настройках."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 6:
        return phone
    return f"+{digits[:3]} *** ** {digits[-2:]}"


@dataclass
class Pending:
    client: Any
    phone: str
    phone_code_hash: str
    code_length: int | None
    digits: str = ""
    stage: str = "code"             # code | password
    started: float = field(default_factory=time.monotonic)

    def mask(self) -> str:
        n = self.code_length or max(5, len(self.digits))
        shown = ["●"] * len(self.digits) + ["○"] * max(0, n - len(self.digits))
        return " ".join(shown)


@dataclass
class Result:
    status: str
    session: str | None = None      # строка сессии, когда status == OK
    client: Any = None              # вошедший клиент (бот проверит чат банка и закроет)
    phone: str | None = None
    wait_seconds: int = 0           # для FLOOD


class LoginManager:
    """Незаконченные входы, по одному на продавца."""

    def __init__(self, client_factory: Callable[[], Any]) -> None:
        self._factory = client_factory
        self._pending: dict[int, Pending] = {}

    def get(self, user_id: int) -> Pending | None:
        p = self._pending.get(user_id)
        if p and time.monotonic() - p.started > LOGIN_TTL:
            self._drop(user_id)
            return None
        return p

    async def start(self, user_id: int, phone: str) -> Result:
        """Попросить Telegram прислать код на этот номер."""
        from telethon import errors

        await self.cancel(user_id)
        client = self._factory()
        try:
            await client.connect()
            sent = await client.send_code_request(phone)
        except errors.FloodWaitError as exc:
            await _disconnect(client)
            return Result(FLOOD, wait_seconds=int(getattr(exc, "seconds", 60)))
        except (errors.PhoneNumberInvalidError, errors.PhoneNumberBannedError,
                errors.PhoneNumberUnoccupiedError):
            await _disconnect(client)
            return Result(WRONG)
        except Exception:
            log.exception("Не удалось запросить код")
            await _disconnect(client)
            return Result(FAILED)
        length = getattr(getattr(sent, "type", None), "length", None)
        self._pending[user_id] = Pending(
            client=client, phone=phone, phone_code_hash=sent.phone_code_hash,
            code_length=length if isinstance(length, int) and 4 <= length <= MAX_CODE else None,
        )
        return Result(OK)

    def press(self, user_id: int, key: str) -> Pending | None:
        """Нажата кнопка клавиатуры: цифра или «стереть»."""
        p = self.get(user_id)
        if p is None or p.stage != "code":
            return p
        if key == "del":
            p.digits = p.digits[:-1]
        elif key.isdigit() and len(p.digits) < MAX_CODE:
            p.digits += key
        return p

    def code_complete(self, user_id: int) -> bool:
        p = self.get(user_id)
        return bool(p and p.code_length and len(p.digits) >= p.code_length)

    async def submit_code(self, user_id: int) -> Result:
        from telethon import errors

        p = self.get(user_id)
        if p is None:
            return Result(NO_LOGIN)
        code, p.digits = p.digits, ""
        if len(code) < 4:
            return Result(WRONG)
        try:
            await p.client.sign_in(phone=p.phone, code=code, phone_code_hash=p.phone_code_hash)
        except errors.SessionPasswordNeededError:
            p.stage = "password"
            return Result(NEED_PASSWORD)
        except (errors.PhoneCodeInvalidError, errors.PhoneCodeEmptyError):
            return Result(WRONG)
        except errors.PhoneCodeExpiredError:
            return Result(EXPIRED)
        except errors.FloodWaitError as exc:
            await self.cancel(user_id)
            return Result(FLOOD, wait_seconds=int(getattr(exc, "seconds", 60)))
        except Exception:
            log.exception("Ошибка при вводе кода")
            await self.cancel(user_id)
            return Result(FAILED)
        return self._finish(user_id)

    async def submit_password(self, user_id: int, password: str) -> Result:
        from telethon import errors

        p = self.get(user_id)
        if p is None or p.stage != "password":
            return Result(NO_LOGIN)
        try:
            await p.client.sign_in(password=password)
        except errors.PasswordHashInvalidError:
            return Result(WRONG)
        except errors.FloodWaitError as exc:
            await self.cancel(user_id)
            return Result(FLOOD, wait_seconds=int(getattr(exc, "seconds", 60)))
        except Exception:
            log.exception("Ошибка при вводе пароля")
            await self.cancel(user_id)
            return Result(FAILED)
        return self._finish(user_id)

    async def resend(self, user_id: int) -> Result:
        p = self.get(user_id)
        if p is None:
            return Result(NO_LOGIN)
        return await self.start(user_id, p.phone)

    async def cancel(self, user_id: int) -> None:
        p = self._pending.pop(user_id, None)
        if p is not None:
            await _disconnect(p.client)

    def _finish(self, user_id: int) -> Result:
        p = self._pending.pop(user_id)
        return Result(OK, session=p.client.session.save(), client=p.client, phone=p.phone)

    def _drop(self, user_id: int) -> None:
        p = self._pending.pop(user_id, None)
        if p is not None:
            with contextlib.suppress(RuntimeError):
                asyncio.get_running_loop().create_task(_disconnect(p.client))


async def _disconnect(client: Any) -> None:
    with contextlib.suppress(Exception):
        await client.disconnect()


async def find_bank_chat(client: Any, bank_bot: str) -> tuple[int, int] | None:
    """Найти бота банка в аккаунте. (id бота, id последнего сообщения) или None.

    Последнее сообщение запоминаем, чтобы старые уведомления не приняли за
    новые оплаты: читать начинаем только то, что придёт после подключения.
    """
    try:
        entity = await client.get_entity(bank_bot)
    except Exception:
        return None
    if not getattr(entity, "bot", False):
        return None
    messages = await client.get_messages(entity, limit=1)
    if not messages:
        return None
    return int(entity.id), int(messages[0].id)
