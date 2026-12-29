"""Two journals: what staff did (AuditLog) and client actions without their own table (UserEvent).

Rows are added to the caller's transaction, so they are saved together with the change itself."""
from decimal import Decimal

from fastapi import Request
from sqlalchemy.orm import Session

from .models import AuditLog, User, UserEvent


def client_ip(request: Request | None) -> str | None:
    return request.client.host if request is not None and request.client else None


def _clean(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    return v


def audit(db: Session, request: Request | None, actor: User, action: str, target_user_id: int | None = None,
          target: str | None = None, **details) -> None:
    db.add(AuditLog(actor_id=actor.id, action=action, target_user_id=target_user_id,
                    target=(str(target)[:64] if target is not None else None),
                    details=_clean(details) or None, ip=client_ip(request)))


def user_event(db: Session, request: Request | None, user_id: int, kind: str, **details) -> None:
    db.add(UserEvent(user_id=user_id, kind=kind, details=_clean(details) or None, ip=client_ip(request)))
