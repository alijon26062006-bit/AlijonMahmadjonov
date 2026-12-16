"""Шифрование сессий Telegram.

Сессия даёт полный доступ к аккаунту продавца, поэтому в базе она лежит
только зашифрованной. Ключ хранится отдельно — в .env.dcpay, не в базе:
утечка одной базы не раскрывает сессии.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


class SessionBox:
    def __init__(self, key: str) -> None:
        self._fernet = Fernet(key.encode() if isinstance(key, str) else key)

    @staticmethod
    def new_key() -> str:
        return Fernet.generate_key().decode()

    def seal(self, session: str) -> bytes:
        return self._fernet.encrypt(session.encode())

    def open(self, blob: bytes) -> str | None:
        """Расшифровать. None — если ключ сменили и сессия больше не читается."""
        try:
            return self._fernet.decrypt(bytes(blob)).decode()
        except InvalidToken:
            return None
