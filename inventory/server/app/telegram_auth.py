"""Проверка подписи Telegram (initData). ID пользователя берётся только отсюда."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode


class AuthError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class TgUser:
    id: int
    first_name: str
    last_name: str
    username: str | None
    start_param: str
    auth_date: int


def _digest(pairs: dict[str, str], token: str) -> str:
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()


def verify(init_data: str, token: str, max_age: int, now: float | None = None) -> TgUser:
    if not init_data or len(init_data) > 8192:
        raise AuthError("no_init_data")
    try:
        items = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise AuthError("bad_init_data") from None
    pairs = dict(items)
    if len(pairs) != len(items):
        raise AuthError("bad_init_data")
    theirs = pairs.pop("hash", "")
    if not hmac.compare_digest(_digest(pairs, token).encode(), theirs.encode()):
        raise AuthError("bad_signature")
    try:
        auth_date = int(pairs["auth_date"])
        user = json.loads(pairs["user"])
        uid = int(user["id"])
    except (KeyError, ValueError, TypeError):
        raise AuthError("bad_init_data") from None
    age = (time.time() if now is None else now) - auth_date
    if age > max_age or age < -300:
        raise AuthError("expired")
    if user.get("is_bot"):
        raise AuthError("bad_init_data")
    return TgUser(uid, str(user.get("first_name") or "")[:64], str(user.get("last_name") or "")[:64],
                  user.get("username"), pairs.get("start_param", ""), auth_date)


def sign(fields: dict[str, str], token: str) -> str:
    """Подписывает данные запуска. Нужно тестам и проверочному режиму."""
    return urlencode({**fields, "hash": _digest(fields, token)})
