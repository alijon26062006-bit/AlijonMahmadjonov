import threading
import time
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import fx
from ..db import get_db
from ..deps import current_user
from ..config import get_settings
from ..models import BankAccount, Payment, User
from ..payments_service import (METHOD_INFO, PaymentError, attach_receipt, available_methods, aware, bank_icon_url,
                                bank_methods, check_method, create_bank_payment, create_payment, get_watchers,
                                is_overdue)
from ..uploads import UploadError, decode_data_url

router = APIRouter(prefix="/api/payments", tags=["payments"])

_check_lock = threading.Lock()
_last_manual_check: dict[str, float] = {}
MANUAL_CHECK_EVERY = 15  # seconds, for all customers together


def bank_out(b: BankAccount | None) -> dict | None:
    if b is None:
        return None
    return {"id": b.id, "bank_name": b.bank_name, "holder": b.holder, "number": b.number, "details": b.details or "",
            "icon_url": bank_icon_url(b.icon), "currency": b.currency or "TJS"}


def payment_out(p: Payment, db: Session | None = None) -> dict:
    status = "expired" if is_overdue(p) else p.status
    info = METHOD_INFO.get(p.method, {})
    extra = {}
    if p.method == "bank":
        b = db.get(BankAccount, p.bank_account_id) if db is not None and p.bank_account_id else None
        extra = {"bank": bank_out(b), "has_receipt": bool(p.receipt),
                 # somoni to transfer (None for a dollar account) and the rate it was counted by
                 "amount_tjs": f"{p.amount_tjs:.2f}" if p.amount_tjs is not None else None,
                 "rate_tjs": f"{p.rate_tjs:.4f}" if p.rate_tjs is not None else None,
                 "reject_reason": p.review_note if p.status == "rejected" else None,
                 "receipt_at": aware(p.receipt_at).isoformat() if p.receipt_at else None}
    return {**extra, "id": p.public_id, "method": p.method, "method_title": info.get("title", p.method),
            "network": info.get("network"), "asset": info.get("asset", "USDT"),
            "amount": f"{p.amount:.2f}", "pay_amount": f"{p.expected_amount:.4f}", "pay_to": p.pay_to,
            "status": status, "credited": f"{p.credited:.4f}" if p.credited is not None else None,
            "expires_at": aware(p.expires_at).isoformat(), "created_at": aware(p.created_at).isoformat(),
            "completed_at": aware(p.completed_at).isoformat() if p.completed_at else None}


@router.get("/methods")
def methods(db: Session = Depends(get_db)):
    items = available_methods()
    banks = bank_methods(db)
    if banks:
        rate = fx.public(fx.quote(db)) if any(x["currency"] == "TJS" for x in banks) else None
        items.append({"method": "bank", **METHOD_INFO["bank"], "banks": banks, "rate": rate,
                      "ttl_minutes": get_settings().bank_payment_ttl_hours * 60})
    return {"items": items}


@router.get("/rate")
def rate(db: Session = Depends(get_db)):
    """Today's dollar in somoni (the rate bank transfers are counted by). {"usd_tjs": "9.2683", ...} or 503."""
    q = fx.public(fx.quote(db))
    if q is None:
        raise HTTPException(503, "Курс сомони сейчас недоступен")
    return q


class PaymentIn(BaseModel):
    method: str = Field(min_length=2, max_length=16)
    amount: Decimal = Field(gt=0, le=1_000_000)
    bank_id: int | None = None


@router.post("", status_code=201)
def create(data: PaymentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        if data.method == "bank":
            if not data.bank_id:
                raise PaymentError("Выберите банк", 422)
            return payment_out(create_bank_payment(db, user.id, data.bank_id, data.amount), db)
        return payment_out(create_payment(db, user.id, data.method, data.amount))
    except PaymentError as e:
        raise HTTPException(e.status, str(e))


@router.get("")
def my_payments(page: int = Query(1, ge=1), limit: int = Query(10, ge=1, le=100),
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Payment).where(Payment.user_id == user.id))
    rows = db.scalars(select(Payment).where(Payment.user_id == user.id).order_by(Payment.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    return {"items": [payment_out(p, db) for p in rows], "total": total, "page": page, "limit": limit}


def _mine(db: Session, user: User, public_id: str) -> Payment:
    p = db.scalar(select(Payment).where(Payment.public_id == public_id, Payment.user_id == user.id))
    if p is None:
        raise HTTPException(404, "Счёт не найден")
    return p


@router.get("/{public_id}")
def one(public_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return payment_out(_mine(db, user, public_id), db)


class ReceiptIn(BaseModel):
    image: str = Field(min_length=20, max_length=12_000_000, description="data:image/jpeg;base64,…")


@router.post("/{public_id}/receipt")
def receipt(public_id: str, data: ReceiptIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Bank transfer: photo or screenshot of the receipt. The admin checks it and credits the balance."""
    p = _mine(db, user, public_id)
    try:
        raw = decode_data_url(data.image, get_settings().receipt_max_mb * 1_000_000)
        return payment_out(attach_receipt(db, p, raw), db)
    except UploadError as e:
        raise HTTPException(422, str(e))
    except PaymentError as e:
        raise HTTPException(e.status, str(e))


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
    return payment_out(p, db)
