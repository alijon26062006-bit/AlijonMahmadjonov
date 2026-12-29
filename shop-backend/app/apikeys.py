"""Developer API keys: creation, lookup, IP allowlist, rate limit.

Keys look like sk_live_… / sk_test_…; only their SHA-256 is stored, so a database leak does not leak keys.
"""
import hashlib
import ipaddress
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import ApiKey, User
from .settings_store import api_access_mode


class ApiError(HTTPException):
    """HTTP error with a stable machine-readable code for API clients."""

    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(status, message, headers)
        self.code = code


@dataclass
class ApiClient:
    user: User
    key: ApiKey

    @property
    def is_test(self) -> bool:
        return bool(self.key.is_test)


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def generate(is_test: bool) -> tuple[str, str, str]:
    """Returns (full key — show once, display prefix, hash to store)."""
    full = ("sk_test_" if is_test else "sk_live_") + secrets.token_urlsafe(32)
    return full, full[:12], hash_key(full)


def api_allowed(db: Session, user: User) -> bool:
    # per-client switch wins (True/False); None = follow the shop-wide mode (open to all by default)
    if user.role == "admin":
        return True
    if user.api_enabled is not None:
        return bool(user.api_enabled)
    return api_access_mode(db) == "all"


def parse_allowlist(text: str | None) -> list[ipaddress._BaseNetwork]:
    nets = []
    for part in (text or "").replace("\n", ",").split(","):
        part = part.strip()
        if part:
            nets.append(ipaddress.ip_network(part, strict=False))  # ValueError on garbage
    return nets


# ---- rate limit (one server process; in-memory is enough) ----
_rl_lock = threading.Lock()
_hits: dict[int, deque] = {}


def _rate_limit(key_id: int) -> None:
    per_min = get_settings().api_rate_per_minute
    now = time.monotonic()
    with _rl_lock:
        q = _hits.setdefault(key_id, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= per_min:
            retry = max(1, int(60 - (now - q[0])) + 1)
            raise ApiError(429, "rate_limited", f"Слишком много запросов: не больше {per_min} в минуту",
                           {"Retry-After": str(retry)})
        q.append(now)


def reset_rate_limits() -> None:
    with _rl_lock:
        _hits.clear()


def authenticate(request: Request, db: Session) -> ApiClient:
    raw = request.headers.get("X-API-Key", "").strip()
    if not raw:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            raw = auth[7:].strip()
    if not raw:
        raise ApiError(401, "unauthorized", "Нужен ключ API в заголовке X-API-Key")
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(raw), ApiKey.revoked_at.is_(None)))
    if key is None:
        raise ApiError(401, "unauthorized", "Ключ API неверный или удалён")
    user = db.get(User, key.user_id)
    if user is None or user.is_blocked:
        raise ApiError(403, "forbidden", "Аккаунт заблокирован. Напишите в поддержку.")
    if not api_allowed(db, user):
        raise ApiError(403, "api_disabled", "API для этого аккаунта отключён. Напишите в поддержку.")
    ip = request.client.host if request.client else ""
    nets = parse_allowlist(key.ip_allowlist)
    if nets:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            addr = None
        if addr is None or not any(addr in n for n in nets):
            raise ApiError(403, "ip_not_allowed", f"Запрос с IP {ip} не разрешён для этого ключа")
    _rate_limit(key.id)
    now = datetime.now(timezone.utc)
    last = key.last_used_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    if last is None or now - last > timedelta(minutes=1) or key.last_ip != ip:
        key.last_used_at, key.last_ip = now, ip[:64]
        db.commit()
    return ApiClient(user=user, key=key)
