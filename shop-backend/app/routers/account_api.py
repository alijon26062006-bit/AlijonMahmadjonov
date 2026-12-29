"""Personal cabinet → API: keys, webhook address and secret, test webhook."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from ..audit import user_event
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..apikeys import api_allowed, generate, parse_allowlist
from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..models import ApiKey, User, WebhookDelivery
from ..settings_store import api_access_mode
from ..webhooks import check_url, deliver, new_secret

router = APIRouter(prefix="/api/account/api", tags=["developer api settings"])


def _iso(dt):
    return (dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat() if dt else None


def key_out(k: ApiKey) -> dict:
    return {"id": k.id, "name": k.name, "prefix": k.prefix, "mode": "test" if k.is_test else "live",
            "ip_allowlist": k.ip_allowlist, "last_used_at": _iso(k.last_used_at), "last_ip": k.last_ip,
            "created_at": _iso(k.created_at)}


def _require_access(db: Session, user: User) -> None:
    if not api_allowed(db, user):
        raise HTTPException(403, "API для вашего аккаунта отключён. Напишите в поддержку.")


@router.get("")
def overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    allowed = api_allowed(db, user)
    keys = db.scalars(select(ApiKey).where(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None))
                      .order_by(ApiKey.id.desc())).all() if allowed else []
    last = db.scalars(select(WebhookDelivery).where(WebhookDelivery.user_id == user.id)
                      .order_by(WebhookDelivery.id.desc()).limit(10)).all() if allowed else []
    return {"allowed": allowed, "access_mode": api_access_mode(db),
            "base_url": get_settings().public_base_url.rstrip("/") + "/api/v2",
            "docs_url": get_settings().public_base_url.rstrip("/") + "/docs",
            "swagger_url": get_settings().public_base_url.rstrip("/") + "/api/v2/docs",
            "keys": [key_out(k) for k in keys],
            "webhook": {"url": user.webhook_url, "secret": user.webhook_secret if allowed else None},
            "deliveries": [{"id": d.id, "event": d.event, "status": d.status, "attempts": d.attempts,
                            "last_error": d.last_error, "created_at": _iso(d.created_at)} for d in last]}


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    test: bool = False
    ip_allowlist: str | None = Field(default=None, max_length=500)

    @field_validator("ip_allowlist")
    @classmethod
    def _ips(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        try:
            nets = parse_allowlist(v)
        except ValueError:
            raise ValueError("IP-адреса через запятую, например 203.0.113.5, 198.51.100.0/24")
        return ", ".join(str(n) if n.num_addresses > 1 else str(n.network_address) for n in nets)


@router.post("/keys", status_code=201)
def create_key(data: KeyIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The full key is returned ONLY in this answer — store it safely."""
    _require_access(db, user)
    n = db.scalar(select(func.count()).select_from(ApiKey).where(ApiKey.user_id == user.id,
                                                                 ApiKey.revoked_at.is_(None)))
    if n >= get_settings().max_api_keys_per_user:
        raise HTTPException(409, "Слишком много ключей. Удалите ненужные.")
    full, prefix, h = generate(data.test)
    k = ApiKey(user_id=user.id, name=data.name.strip(), prefix=prefix, key_hash=h, is_test=data.test,
               ip_allowlist=data.ip_allowlist)
    db.add(k)
    user_event(db, request, user.id, "api_key_created", name=k.name, prefix=k.prefix, test=k.is_test)
    db.commit()
    return {**key_out(k), "key": full}


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(key_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    k = db.get(ApiKey, key_id)
    if k is None or k.user_id != user.id or k.revoked_at is not None:
        raise HTTPException(404, "Ключ не найден")
    k.revoked_at = datetime.now(timezone.utc)
    user_event(db, request, user.id, "api_key_revoked", name=k.name, prefix=k.prefix)
    db.commit()


class WebhookIn(BaseModel):
    url: str | None = Field(default=None, max_length=500)


@router.put("/webhook")
def set_webhook(data: WebhookIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_access(db, user)
    url = (data.url or "").strip() or None
    if url:
        err = check_url(url)
        if err:
            raise HTTPException(422, err)
    user.webhook_url = url
    if url and not user.webhook_secret:
        user.webhook_secret = new_secret()
    user_event(db, request, user.id, "webhook_changed", url=url)
    db.commit()
    return {"url": user.webhook_url, "secret": user.webhook_secret}


@router.post("/webhook/secret")
def rotate_secret(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_access(db, user)
    user.webhook_secret = new_secret()
    db.commit()
    return {"url": user.webhook_url, "secret": user.webhook_secret}


@router.post("/webhook/test")
def test_webhook(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Sends a `ping` event right now and tells whether your server answered 2xx."""
    _require_access(db, user)
    if not user.webhook_url:
        raise HTTPException(422, "Сначала укажите адрес вебхука")
    d = WebhookDelivery(user_id=user.id, event="ping", payload={"event": "ping", "data": {"message": "test"}})
    db.add(d)
    db.commit()
    ok = deliver(db, d)
    return {"ok": ok, "error": d.last_error}
