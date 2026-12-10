import threading
import time
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import Payment, User
from ..payments_service import (METHOD_INFO, PaymentError, aware, available_methods, check_method,
                                create_payment, get_watchers, is_overdue)

router = APIRouter(prefix="/api/payments", tags=["payments"])

_check_lock = threading.Lock()
_last_manual_check: dict[str, float] = {}
MANUAL_CHECK_EVERY = 15  # seconds, for all customers together


def payment_out(p: Payment) -> dict:
    status = "expired" if is_overdue(p) else p.status
    info = METHOD_INFO.get(p.method, {})
    return {"id": p.public_id, "method": p.method, "method_title": info.get("title", p.method),
            "network": info.get("network"), "asset": info.get("asset", "USDT"),
            "amount": f"{p.amount:.2f}", "pay_amount": f"{p.expected_amount:.4f}", "pay_to": p.pay_to,
            "status": status, "credited": f"{p.credited:.4f}" if p.credited is not None else None,
            "expires_at": aware(p.expires_at).isoformat(), "created_at": aware(p.created_at).isoformat(),
            "completed_at": aware(p.completed_at).isoformat() if p.completed_at else None}


@router.get("/methods")
def methods():
    return {"items": available_methods()}


class PaymentIn(BaseModel):
    method: str = Field(min_length=2, max_length=16)
    amount: Decimal = Field(gt=0, le=1_000_000)


@router.post("", status_code=201)
def create(data: PaymentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return payment_out(create_payment(db, user.id, data.method, data.amount))
    except PaymentError as e:
        raise HTTPException(e.status, str(e))


@router.get("")
def my_payments(page: int = Query(1, ge=1), limit: int = Query(10, ge=1, le=100),
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Payment).where(Payment.user_id == user.id))
    rows = db.scalars(select(Payment).where(Payment.user_id == user.id).order_by(Payment.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    return {"items": [payment_out(p) for p in rows], "total": total, "page": page, "limit": limit}


def _mine(db: Session, user: User, public_id: str) -> Payment:
    p = db.scalar(select(Payment).where(Payment.public_id == public_id, Payment.user_id == user.id))
    if p is None:
        raise HTTPException(404, "Счёт не найден")
    return p


@router.get("/{public_id}")
def one(public_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return payment_out(_mine(db, user, public_id))


@router.post("/{public_id}/check")
def check_now(public_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«Я оплатил» — look for the transfer right now (shared rate limit, the background job runs anyway)."""
    p = _mine(db, user, public_id)
    w = get_watchers().get(p.method)
    if p.status == "pending" and w is not None:
        now = time.monotonic()
        with _check_lock:
            due = now - _last_manual_check.get(p.method, -1e9) >= MANUAL_CHECK_EVERY
            if due:
                _last_manual_check[p.method] = now
        if due:
            check_method(db, p.method, w)
        db.refresh(p)
    return payment_out(p)
