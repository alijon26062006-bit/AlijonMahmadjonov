"""Уведомления сайту продавца (вебхуки): «счёт оплачен», «истёк», «отменён».

Каждое уведомление — POST с JSON и подписью:

    X-DCPay-Signature: t=1734350400,v1=<hex HMAC-SHA256(secret, "1734350400." + тело)>

Сайт отвечает любым 2xx — доставлено. Иначе повторяем по расписанию
db.RETRY_DELAYS (примерно сутки), потом сдаёмся и пишем продавцу в Telegram.

Адреса внутри сервера и локальной сети (127.0.0.1, 10.x, 192.168.x, 169.254.x…)
запрещены: иначе через вебхук можно было бы стучаться во внутренние службы.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import logging
import socket
import sqlite3
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.resolver import DefaultResolver

from . import db
from .objects import Links, event_object

log = logging.getLogger("dcpay.webhooks")

TIMEOUT = aiohttp.ClientTimeout(total=10)
USER_AGENT = "DCPay-Webhook/1.0"
POLL_SECONDS = 3
# После скольких неудачных попыток подряд сказать продавцу (раз в час, не чаще).
WARN_AFTER_ATTEMPTS = 3


class UnsafeAddress(Exception):
    """Адрес ведёт внутрь сервера или в локальную сеть."""


def sign(secret: str, timestamp: int, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return mac.hexdigest()


def signature_header(secret: str, body: bytes, timestamp: int | None = None) -> str:
    ts = int(time.time()) if timestamp is None else timestamp
    return f"t={ts},v1={sign(secret, ts, body)}"


def verify(secret: str, header: str, body: bytes, tolerance: int = 300,
           now: int | None = None) -> bool:
    """Проверка подписи — то же, что должен делать сайт. Нужна для тестов и примера."""
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        ts = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs((int(time.time()) if now is None else now) - ts) > tolerance:
        return False
    return hmac.compare_digest(parts.get("v1", ""), sign(secret, ts, body))


def _ip_allowed(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


def url_problem(url: str, allow_private: bool = False) -> str | None:
    """Что не так с адресом вебхука (по-русски) или None, если всё хорошо."""
    url = (url or "").strip()
    if len(url) > 500:
        return "Адрес слишком длинный (больше 500 символов)."
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "Адрес должен начинаться с https:// (или http://)."
    if parts.username or parts.password:
        return "Логин и пароль в адресе не нужны."
    host = parts.hostname
    try:
        ipaddress.ip_address(host)
        is_ip = True
    except ValueError:
        is_ip = False
    if allow_private:
        return None
    if is_ip and not _ip_allowed(host):
        return "Этот адрес внутри сети — сайт должен быть доступен из интернета."
    if not is_ip and (host == "localhost" or host.endswith((".localhost", ".local", ".internal"))
                      or "." not in host):
        return "Этот адрес внутри сети — сайт должен быть доступен из интернета."
    return None


class PublicOnlyResolver(AbstractResolver):
    """DNS, который не пускает во внутреннюю сеть (защита и от подмены DNS
    между проверкой адреса и самим запросом)."""

    def __init__(self) -> None:
        self._inner = DefaultResolver()

    async def resolve(self, host: str, port: int = 0,
                      family: socket.AddressFamily = socket.AF_INET) -> list[ResolveResult]:
        results = await self._inner.resolve(host, port, family)
        good = [r for r in results if _ip_allowed(r["host"])]
        if not good:
            raise UnsafeAddress(host)
        return good

    async def close(self) -> None:
        await self._inner.close()


def make_session(allow_private: bool = False) -> aiohttp.ClientSession:
    connector = aiohttp.TCPConnector(resolver=None if allow_private else PublicOnlyResolver(),
                                     limit=50, ttl_dns_cache=60)
    return aiohttp.ClientSession(connector=connector, timeout=TIMEOUT,
                                 headers={"User-Agent": USER_AGENT})


OnTrouble = Callable[[int, str, str], Awaitable[None]]   # (merchant_id, url, ошибка)


class Webhooks:
    def __init__(self, conn: sqlite3.Connection, links: Links, *,
                 allow_private: bool = False, on_trouble: OnTrouble | None = None,
                 clock: Callable[[], datetime] = db.utcnow) -> None:
        self.conn = conn
        self.links = links
        self.allow_private = allow_private
        self.on_trouble = on_trouble
        self.clock = clock
        self._session: aiohttp.ClientSession | None = None
        self._warned: dict[int, float] = {}

    def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = make_session(self.allow_private)
        return self._session

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()

    async def post(self, url: str, secret: str, event: dict[str, Any], body: bytes,
                   attempt: int = 1) -> tuple[bool, str]:
        """Одна попытка. (доставлено?, что ответил сайт)."""
        problem = url_problem(url, self.allow_private)
        if problem:
            return False, problem
        headers = {
            "Content-Type": "application/json",
            "X-DCPay-Signature": signature_header(secret, body),
            "X-DCPay-Event": event["type"],
            "X-DCPay-Event-Id": str(event["id"]),
            "X-DCPay-Attempt": str(attempt),
        }
        try:
            async with self.session().post(url, data=body, headers=headers,
                                           allow_redirects=False) as resp:
                text = (await resp.content.read(300)).decode("utf-8", "replace").strip()
                if 200 <= resp.status < 300:
                    return True, f"HTTP {resp.status}"
                return False, f"HTTP {resp.status} {text[:120]}".strip()
        except UnsafeAddress:
            return False, "Адрес ведёт во внутреннюю сеть — запрещено."
        except asyncio.TimeoutError:
            return False, "Сайт не ответил за 10 секунд."
        except aiohttp.ClientError as exc:
            return False, f"Не удалось соединиться: {exc.__class__.__name__}: {exc}"[:200]

    async def deliver(self, ev: dict) -> bool:
        url, secret = ev.get("webhook_url"), ev.get("webhook_secret")
        if not url or not secret:
            db.event_failed(self.conn, ev["id"], "Адрес уведомлений убран.", self.clock())
            return False
        payload = event_object(self.conn, ev, self.links)
        body = db.get_event(self.conn, ev["id"])["payload"].encode()
        ok, info = await self.post(url, secret, payload, body, attempt=ev["attempts"] + 1)
        if ok:
            db.event_delivered(self.conn, ev["id"], self.clock())
            return True
        status = db.event_failed(self.conn, ev["id"], info, self.clock())
        log.info("Вебхук %s продавца %s не доставлен (%s): %s",
                 ev["id"], ev["merchant_id"], status, info)
        if status == "failed" or ev["attempts"] + 1 == WARN_AFTER_ATTEMPTS:
            await self._warn(ev["merchant_id"], url, info)
        return False

    async def _warn(self, merchant_id: int, url: str, error: str) -> None:
        if self.on_trouble is None:
            return
        last = self._warned.get(merchant_id)
        if last is not None and time.monotonic() - last < 3600:
            return
        self._warned[merchant_id] = time.monotonic()
        try:
            await self.on_trouble(merchant_id, url, error)
        except Exception:
            log.exception("Не сообщил продавцу %s о сбое вебхука", merchant_id)

    async def run_once(self) -> int:
        events = db.due_events(self.conn, self.clock())
        if not events:
            return 0
        results = await asyncio.gather(*(self.deliver(ev) for ev in events),
                                       return_exceptions=True)
        for ev, res in zip(events, results):
            if isinstance(res, BaseException):
                log.error("Ошибка отправки вебхука %s: %r", ev["id"], res)
                db.event_failed(self.conn, ev["id"], "Внутренняя ошибка", self.clock())
        return len(events)

    async def run_forever(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception:
                log.exception("Ошибка в отправке вебхуков")
            await asyncio.sleep(POLL_SECONDS)

    async def ping(self, merchant_id: int) -> tuple[bool, str]:
        """Проверка из бота или API: отправить событие ping прямо сейчас."""
        merchant = db.get_merchant(self.conn, merchant_id)
        if not merchant or not merchant.get("webhook_url"):
            return False, "Адрес уведомлений не задан."
        event_id = db.add_event(self.conn, merchant_id, "ping", delivery="sending", now=self.clock())
        ev = db.get_event(self.conn, event_id)
        payload = event_object(self.conn, ev, self.links)
        body = db.get_event(self.conn, event_id)["payload"].encode()
        ok, info = await self.post(merchant["webhook_url"], merchant["webhook_secret"], payload, body)
        if ok:
            db.event_delivered(self.conn, event_id, self.clock())
        else:
            # Проверку не повторяем: продавец видит ответ сразу.
            self.conn.execute("UPDATE events SET delivery='failed', attempts=1, last_error=? WHERE id=?",
                              (info, event_id))
        return ok, info
