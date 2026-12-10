"""Webhooks for developer API clients: «your order is completed / refunded».

Outbox pattern: the delivery row is written in the SAME transaction as the order change, so an event is
never lost; a background job sends it. Every request is signed:

    X-Webhook-Signature: sha256=HMAC_SHA256(secret, "{X-Webhook-Timestamp}.{raw body}")

Retries with growing pauses if the client's server does not answer 2xx.
"""
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import socket
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Order, User, WebhookDelivery

log = logging.getLogger("webhooks")

FINAL = {"completed", "refunded", "failed"}
BACKOFF = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2),
           timedelta(hours=6), timedelta(hours=12), timedelta(hours=24)]
PUBLIC_STATUS = {"new": "processing", "processing": "processing", "completed": "completed",
                 "refunded": "refunded", "failed": "refunded"}

# replaceable in tests
transport = None
resolver = socket.getaddrinfo


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


def order_public(o: Order) -> dict:
    """The order as API clients see it (no supplier details, no cost)."""
    st = PUBLIC_STATUS.get(o.status, "processing")
    return {"id": o.public_id, "client_ref": o.client_ref, "type": o.product_type, "title": o.title,
            "status": st, "price": f"{o.price:.2f}", "currency": "USD", "test": bool(o.is_test),
            "request": {k: v for k, v in (o.request or {}).items()},
            "delivery": o.delivery, "message": o.error if st == "refunded" else None,
            "created_at": _iso(o.created_at), "updated_at": _iso(o.updated_at)}


def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(24)


def check_url(url: str) -> str | None:
    """Returns an error text, or None if the URL is acceptable (https, public internet address only)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "Неверный адрес"
    if parts.scheme != "https" or not parts.hostname:
        return "Адрес должен начинаться с https://"
    if parts.username or parts.password:
        return "Адрес не должен содержать логин и пароль"
    try:
        infos = resolver(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return "Не удалось найти этот домен"
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return "Адрес ведёт во внутреннюю сеть — так нельзя"
    return None


def enqueue_order(db: Session, order: Order) -> None:
    """Call inside the transaction that changed the order. Adds one event per final status, once."""
    if order.source != "api" or order.status not in FINAL:
        return
    user = db.get(User, order.user_id)
    if user is None or not user.webhook_url:
        return
    event = "order.completed" if order.status == "completed" else "order.refunded"
    if db.scalar(select(WebhookDelivery.id).where(WebhookDelivery.order_id == order.id,
                                                  WebhookDelivery.event == event)) is not None:
        return
    db.add(WebhookDelivery(user_id=order.user_id, order_id=order.id, event=event,
                           payload={"event": event, "data": order_public(order)}, next_try_at=utcnow()))


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def deliver(db: Session, d: WebhookDelivery) -> bool:
    """Send one delivery now, record the result. Returns True on 2xx."""
    user = db.get(User, d.user_id)
    url = user.webhook_url if user else None
    d.attempts += 1
    error = None
    if not url or not user.webhook_secret:
        error = "Адрес вебхука не задан"
    else:
        error = check_url(url)
    if error is None:
        body = json.dumps({**d.payload, "id": f"evt_{d.id}", "sent_at": utcnow().isoformat()},
                          ensure_ascii=False, separators=(",", ":")).encode()
        ts = str(int(time.time()))
        headers = {"Content-Type": "application/json", "User-Agent": "ShopWebhooks/1.0",
                   "X-Webhook-Event": d.event, "X-Webhook-Id": f"evt_{d.id}", "X-Webhook-Timestamp": ts,
                   "X-Webhook-Signature": sign(user.webhook_secret, ts, body)}
        try:
            with httpx.Client(timeout=10, follow_redirects=False, transport=transport) as c:
                r = c.post(url, content=body, headers=headers)
            if 200 <= r.status_code < 300:
                d.status, d.last_error = "sent", None
                db.commit()
                return True
            error = f"Ответ сервера: HTTP {r.status_code}"
        except httpx.HTTPError as e:
            error = f"Не удалось подключиться: {type(e).__name__}"
    d.last_error = error[:255]
    if d.attempts > len(BACKOFF) or d.event == "ping":
        d.status = "failed"
    else:
        d.next_try_at = utcnow() + BACKOFF[d.attempts - 1]
    db.commit()
    return False


def send_due(db: Session, limit: int = 20) -> int:
    rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.status == "pending",
                                                    WebhookDelivery.next_try_at <= utcnow())
                      .order_by(WebhookDelivery.id).limit(limit)).all()
    for d in rows:
        try:
            deliver(db, d)
        except Exception:
            db.rollback()
            log.exception("webhook %s failed", d.id)
    return len(rows)
