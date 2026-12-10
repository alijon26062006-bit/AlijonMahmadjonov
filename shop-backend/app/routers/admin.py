from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import admin_user
from ..models import IncomingTransfer, LedgerEntry, Order, Payment, Ticket, User
from ..payments_service import (PaymentError, assign_transfer, aware, get_watchers, ignore_transfer,
                                watch_status)
from ..routers.payments import payment_out
from ..orders_service import FINAL, _lock_order, _refund_locked, admin_adjust_balance, sync_order
from ..settings_store import (api_access_mode, get_limits, get_markup, sales_enabled, set_api_access_mode,
                              set_limits, set_markup,
                              set_sales_enabled)
from ..supplier import SupplierError, cache, get_supplier

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_user)])


@router.get("/supplier/status")
def supplier_status():
    """Is the supplier key working, is the subscription active, how much balance is left."""
    try:
        me = get_supplier().me()
        bal = get_supplier().balance()
    except SupplierError as e:
        return {"ok": False, "error": str(e), "code": e.code}
    return {"ok": True, "plan": me.get("plan"), "subscription_active": me.get("subscriptionActive"),
            "plan_expires_at": me.get("planExpiresAt"), "auto_renew": me.get("planAutoRenew"),
            "balance": bal.get("balance"), "currency": bal.get("currency")}


class MarkupIn(BaseModel):
    percent: Decimal = Field(ge=0, le=500)


@router.get("/settings/markup")
def get_markup_route(db: Session = Depends(get_db)):
    return {"percent": str(get_markup(db))}


@router.put("/settings/markup")
def put_markup(data: MarkupIn, db: Session = Depends(get_db)):
    set_markup(db, data.percent)
    return {"percent": str(get_markup(db))}


class SalesIn(BaseModel):
    enabled: bool


@router.get("/settings/sales")
def get_sales(db: Session = Depends(get_db)):
    return {"enabled": sales_enabled(db)}


@router.put("/settings/sales")
def put_sales(data: SalesIn, db: Session = Depends(get_db)):
    """The «stop sales» switch."""
    set_sales_enabled(db, data.enabled)
    return {"enabled": sales_enabled(db)}


class LimitsIn(BaseModel):
    max_order_usd: Decimal = Field(gt=0, le=100000)
    daily_user_usd: Decimal = Field(gt=0, le=1000000)


@router.get("/settings/limits")
def get_limits_route(db: Session = Depends(get_db)):
    return {k: str(v) for k, v in get_limits(db).items()}


@router.put("/settings/limits")
def put_limits(data: LimitsIn, db: Session = Depends(get_db)):
    set_limits(db, data.max_order_usd, data.daily_user_usd)
    return {k: str(v) for k, v in get_limits(db).items()}


@router.post("/cache/clear", status_code=204)
def clear_cache():
    cache.clear()


# ---------- orders ----------

def admin_order_out(o: Order) -> dict:
    return {"id": o.public_id, "user_id": o.user_id, "type": o.product_type, "title": o.title,
            "status": o.status, "cost": f"{o.cost:.4f}", "price": f"{o.price:.4f}",
            "profit": f"{(o.price - o.cost):.4f}", "supplier_order_id": o.supplier_order_id,
            "needs_check": o.needs_check, "needs_review": o.needs_review, "error": o.error,
            "request": o.request, "supplier_response": o.supplier_response, "delivery": o.delivery,
            "sync_attempts": o.sync_attempts, "source": o.source, "is_test": o.is_test,
            "client_ref": o.client_ref, "created_at": aware(o.created_at).isoformat()}


def _get_order(db: Session, public_id: str) -> Order:
    o = db.scalar(select(Order).where(Order.public_id == public_id))
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    return o


@router.get("/orders")
def admin_orders(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), status: str | None = None,
                 needs_review: bool | None = None, user_id: int | None = None, test: bool = False,
                 q: str | None = Query(None, max_length=64), db: Session = Depends(get_db)):
    cond = [Order.is_test.is_(test)]
    if user_id:
        cond.append(Order.user_id == user_id)
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(Order.public_id.ilike(like), Order.title.ilike(like), Order.supplier_order_id.ilike(like)))
    if status:
        cond.append(Order.status == status)
    if needs_review is not None:
        cond.append(Order.needs_review.is_(needs_review))
    total = db.scalar(select(func.count()).select_from(Order).where(*cond))
    rows = db.scalars(select(Order).where(*cond).order_by(Order.id.desc()).offset((page - 1) * limit).limit(limit)).all()
    return {"items": [admin_order_out(o) for o in rows], "total": total, "page": page, "limit": limit}


@router.post("/orders/{public_id}/sync")
def admin_sync(public_id: str, db: Session = Depends(get_db)):
    return admin_order_out(sync_order(db, _get_order(db, public_id).id))


class NoteIn(BaseModel):
    note: str = Field(min_length=3, max_length=200)


@router.post("/orders/{public_id}/refund")
def admin_refund(public_id: str, data: NoteIn, db: Session = Depends(get_db)):
    """Manual refund after checking with the supplier that the order really failed."""
    o = _lock_order(db, _get_order(db, public_id).id)
    if o.status in FINAL:
        db.rollback()
        raise HTTPException(409, f"Заказ уже в статусе {o.status}")
    _refund_locked(db, o, f"Возврат администратором: {data.note}")
    o.needs_review = False
    db.commit()
    return admin_order_out(o)


@router.post("/orders/{public_id}/complete")
def admin_complete(public_id: str, data: NoteIn, db: Session = Depends(get_db)):
    """Mark as delivered after checking with the supplier."""
    o = _lock_order(db, _get_order(db, public_id).id)
    if o.status in FINAL:
        db.rollback()
        raise HTTPException(409, f"Заказ уже в статусе {o.status}")
    o.status, o.needs_review, o.needs_check, o.error = "completed", False, False, data.note
    db.commit()
    return admin_order_out(o)


# ---------- users & money ----------

class BalanceIn(BaseModel):
    amount: Decimal = Field(ge=-100000, le=100000, decimal_places=4)
    note: str = Field(min_length=3, max_length=200)

    @field_validator("amount")
    @classmethod
    def _not_zero(cls, v: Decimal) -> Decimal:
        if v == 0:
            raise ValueError("Сумма не может быть 0")
        return v


@router.post("/users/{user_id}/balance")
def adjust_balance(user_id: int, data: BalanceIn, db: Session = Depends(get_db)):
    if db.get(User, user_id) is None:
        raise HTTPException(404, "Пользователь не найден")
    try:
        e = admin_adjust_balance(db, user_id, data.amount, data.note)
    except Exception as ex:
        db.rollback()
        if ex.__class__.__name__ == "InsufficientFunds":
            raise HTTPException(409, "На балансе меньше, чем вы списываете")
        raise
    return {"balance": f"{e.balance_after:.4f}"}


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "username": u.username, "role": u.role,
            "balance": f"{u.balance:.4f}", "is_blocked": u.is_blocked, "api_enabled": u.api_enabled,
            "markup_percent": str(u.markup_percent) if u.markup_percent is not None else None,
            "webhook_url": u.webhook_url, "created_at": aware(u.created_at).isoformat()}


@router.get("/users")
def users(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), q: str | None = Query(None, max_length=64),
          db: Session = Depends(get_db)):
    cond = []
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(User.email.ilike(like), User.username.ilike(like)))
        if q.strip().isdigit():
            cond[-1] = or_(cond[-1], User.id == int(q.strip()))
    total = db.scalar(select(func.count()).select_from(User).where(*cond))
    rows = db.scalars(select(User).where(*cond).order_by(User.id.desc()).offset((page - 1) * limit).limit(limit)).all()
    ids = [u.id for u in rows]
    counts = dict(db.execute(select(Order.user_id, func.count()).where(Order.user_id.in_(ids))
                             .group_by(Order.user_id)).all()) if ids else {}
    return {"items": [{**user_out(u), "orders": counts.get(u.id, 0)} for u in rows],
            "total": total, "page": page, "limit": limit}


@router.get("/users/{user_id}")
def user_detail(user_id: int, db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "Пользователь не найден")
    ledger = db.scalars(select(LedgerEntry).where(LedgerEntry.user_id == user_id)
                        .order_by(LedgerEntry.id.desc()).limit(50)).all()
    orders = db.scalars(select(Order).where(Order.user_id == user_id).order_by(Order.id.desc()).limit(50)).all()
    pays = db.scalars(select(Payment).where(Payment.user_id == user_id).order_by(Payment.id.desc()).limit(50)).all()
    return {**user_out(u),
            "ledger": [{"id": e.id, "kind": e.kind, "reason": e.reason, "amount": f"{e.amount:.4f}",
                        "balance_after": f"{e.balance_after:.4f}", "ref": e.ref, "note": e.note,
                        "created_at": aware(e.created_at).isoformat()} for e in ledger],
            "orders": [admin_order_out(o) for o in orders],
            "payments": [payment_out(p) for p in pays]}


class BlockIn(BaseModel):
    blocked: bool


@router.post("/users/{user_id}/block")
def block_user(user_id: int, data: BlockIn, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "Пользователь не найден")
    if u.id == me.id:
        raise HTTPException(400, "Нельзя заблокировать самого себя")
    u.is_blocked = data.blocked
    db.commit()
    return user_out(u)


class UserApiIn(BaseModel):
    api_enabled: bool | None = Field(description="true/false — включить/выключить клиенту; null — как в общем режиме")
    markup_percent: Decimal | None = Field(default=None, ge=0, le=500, description="null = общая наценка магазина")


@router.put("/users/{user_id}/api")
def user_api(user_id: int, data: UserApiIn, db: Session = Depends(get_db)):
    """Switch the developer API on/off for a client and set a personal markup (e.g. wholesale)."""
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "Пользователь не найден")
    u.api_enabled = data.api_enabled
    u.markup_percent = data.markup_percent
    db.commit()
    return user_out(u)


class ApiModeIn(BaseModel):
    mode: str = Field(pattern="^(approval|all)$")


@router.get("/settings/api")
def get_api_mode(db: Session = Depends(get_db)):
    return {"mode": api_access_mode(db)}


@router.put("/settings/api")
def put_api_mode(data: ApiModeIn, db: Session = Depends(get_db)):
    """all — for every registered client (default); approval — only for clients you switched on."""
    set_api_access_mode(db, data.mode)
    return {"mode": api_access_mode(db)}


# ---------- payments ----------

@router.get("/payments")
def admin_payments(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), status: str | None = None,
                   method: str | None = None, db: Session = Depends(get_db)):
    cond = []
    if status:
        cond.append(Payment.status == status)
    if method:
        cond.append(Payment.method == method)
    total = db.scalar(select(func.count()).select_from(Payment).where(*cond))
    rows = db.scalars(select(Payment).where(*cond).order_by(Payment.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    return {"items": [{**payment_out(p), "user_id": p.user_id, "tx_id": p.tx_id, "source": p.source,
                       "note": p.note} for p in rows], "total": total, "page": page, "limit": limit}


def transfer_out(t: IncomingTransfer) -> dict:
    return {"id": t.id, "method": t.method, "tx_id": t.tx_id, "amount": f"{t.amount:.4f}",
            "from_address": t.from_address, "happened_at": aware(t.happened_at).isoformat(), "status": t.status,
            "payment_id": t.payment_id, "note": t.note, "created_at": aware(t.created_at).isoformat()}


@router.get("/transfers")
def transfers(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), status: str | None = "unmatched",
              db: Session = Depends(get_db)):
    """Incoming transfers seen on the wallet / Bybit. Default: the ones that need a decision."""
    cond = [IncomingTransfer.status == status] if status else []
    total = db.scalar(select(func.count()).select_from(IncomingTransfer).where(*cond))
    rows = db.scalars(select(IncomingTransfer).where(*cond).order_by(IncomingTransfer.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    return {"items": [transfer_out(t) for t in rows], "total": total, "page": page, "limit": limit}


class AssignIn(BaseModel):
    user_id: int | None = None
    payment_id: str | None = Field(default=None, max_length=32)
    note: str = Field(min_length=3, max_length=200)


@router.post("/transfers/{transfer_id}/assign")
def transfer_assign(transfer_id: int, data: AssignIn, db: Session = Depends(get_db)):
    """Credit an unmatched transfer to a customer (after checking who sent it)."""
    if db.get(IncomingTransfer, transfer_id) is None:
        raise HTTPException(404, "Перевод не найден")
    if not data.user_id and not data.payment_id:
        raise HTTPException(422, "Укажите клиента или номер счёта")
    try:
        return transfer_out(assign_transfer(db, transfer_id, data.note, data.user_id, data.payment_id))
    except PaymentError as e:
        raise HTTPException(e.status, str(e))


@router.post("/transfers/{transfer_id}/ignore")
def transfer_ignore(transfer_id: int, data: NoteIn, db: Session = Depends(get_db)):
    if db.get(IncomingTransfer, transfer_id) is None:
        raise HTTPException(404, "Перевод не найден")
    try:
        return transfer_out(ignore_transfer(db, transfer_id, data.note))
    except PaymentError as e:
        raise HTTPException(e.status, str(e))


@router.get("/payments/status")
def payments_status():
    """Which payment methods are configured and whether the last check worked."""
    return {"methods": [{"method": m, **watch_status.get(m, {"ok": None, "error": None, "at": None})}
                        for m in get_watchers()]}


@router.get("/stats")
def stats(days: int | None = Query(None, ge=1, le=3650), db: Session = Depends(get_db)):
    """Revenue / cost / profit of completed orders, top-ups, and what we owe customers.

    days=None — all time; days=1 — last 24 hours, etc."""
    since = datetime.now(timezone.utc) - timedelta(days=days) if days else None
    oc = [Order.status == "completed", Order.is_test.is_(False)] + ([Order.created_at >= since] if since else [])
    n, revenue, cost = db.execute(select(func.count(), func.coalesce(func.sum(Order.price), 0),
                                         func.coalesce(func.sum(Order.cost), 0)).where(*oc)).one()
    pc = [Payment.status == "completed"] + ([Payment.completed_at >= since] if since else [])
    pn, ptotal = db.execute(select(func.count(), func.coalesce(func.sum(Payment.credited), 0)).where(*pc)).one()
    review = db.scalar(select(func.count()).select_from(Order).where(Order.needs_review.is_(True), Order.is_test.is_(False),
                                                                      Order.status.in_(("new", "processing"))))
    unmatched = db.scalar(select(func.count()).select_from(IncomingTransfer)
                          .where(IncomingTransfer.status == "unmatched"))
    owed = db.scalar(select(func.coalesce(func.sum(User.balance), 0)))
    new_users = db.scalar(select(func.count()).select_from(User).where(*([User.created_at >= since] if since else [])))
    by_type = [{"type": t, "orders": c, "revenue": f"{Decimal(r):.4f}", "profit": f"{Decimal(r) - Decimal(k):.4f}"}
               for t, c, r, k in db.execute(select(Order.product_type, func.count(), func.coalesce(func.sum(Order.price), 0),
                                                   func.coalesce(func.sum(Order.cost), 0)).where(*oc)
                                            .group_by(Order.product_type)).all()]
    return {"days": days, "completed_orders": n, "revenue": f"{Decimal(revenue):.4f}", "cost": f"{Decimal(cost):.4f}",
            "profit": f"{Decimal(revenue) - Decimal(cost):.4f}", "by_type": by_type,
            "topups_count": pn, "topups_total": f"{Decimal(ptotal):.4f}",
            "customer_balances": f"{Decimal(owed):.4f}", "new_users": new_users,
            "orders_need_review": review, "unmatched_transfers": unmatched,
            "tickets_open": db.scalar(select(func.count()).select_from(Ticket).where(Ticket.status == "open")) or 0}
