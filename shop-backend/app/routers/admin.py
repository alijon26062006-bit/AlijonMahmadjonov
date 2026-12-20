"""Admin panel API.

Two levels of access:
* `staff` (admin or operator): sees clients, orders, payments; answers tickets (see support.py);
* `router` (admin only): money, settings, refunds, requisites, analytics, exports, staff roles.
Every change made here is written to the audit log in the same transaction.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..refs import find_ref, matches
from ..audit import audit
from ..db import get_db
from ..deps import admin_user, staff_user
from ..ledger import InsufficientFunds
from ..models import ApiKey, IncomingTransfer, LedgerEntry, LoginEvent, Order, Payment, Ticket, User
from ..orders_service import FINAL, _lock_order, _refund_locked, admin_adjust_balance, sync_order
from ..payments_service import (PaymentError, assign_transfer, aware, get_watchers, ignore_transfer,
                                watch_status)
from ..routers.payments import payment_out
from .. import fx
from ..settings_store import (api_access_mode, get_limits, get_markup, sales_enabled, set_api_access_mode,
                              set_limits, set_markup, set_sales_enabled)
from ..supplier import SupplierError, cache, get_supplier

staff = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(staff_user)])
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_user)])


def iso(dt) -> str | None:
    return aware(dt).isoformat() if dt else None


# =====================================================================================
# settings (admin)
# =====================================================================================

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
def put_markup(data: MarkupIn, request: Request, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    old = get_markup(db)
    set_markup(db, data.percent)
    audit(db, request, me, "setting_markup", target="markup", old=old, new=data.percent)
    db.commit()
    return {"percent": str(get_markup(db))}


class FxIn(BaseModel):
    markup_percent: Decimal = Field(default=Decimal("0"), ge=-10, le=30, decimal_places=2)
    manual_rate: Decimal | None = Field(default=None, gt=1, lt=100, decimal_places=4,
                                        description="свой курс; пусто — курс Нацбанка + наценка")


def _fx_out(db: Session) -> dict:
    q = fx.quote(db)
    return {"markup_percent": str(fx.get_markup(db)), "manual_rate": str(fx.get_manual(db) or "") or None,
            "rate": f"{q['rate']:.4f}" if q else None, "source": q["source"] if q else None,
            "nbt_rate": f"{q['nbt']:.4f}" if q and q["nbt"] else None, "nbt_date": q["nbt_date"] if q else None,
            "fetched_at": q["fetched_at"] if q else None,
            "example_100": f"{fx.to_tjs(Decimal(100), q['rate']):.2f}" if q else None}


@router.get("/settings/fx")
def get_fx(db: Session = Depends(get_db)):
    """Somoni rate for bank transfers: official (National Bank) + markup, or a rate typed by hand."""
    return _fx_out(db)


@router.put("/settings/fx")
def put_fx(data: FxIn, request: Request, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    old = _fx_out(db)
    fx.set_rate_settings(db, data.markup_percent, data.manual_rate)
    audit(db, request, me, "setting_fx", target="fx", old_rate=old["rate"], markup=data.markup_percent,
          manual=data.manual_rate)
    db.commit()
    return _fx_out(db)


@router.post("/settings/fx/refresh")
def refresh_fx(db: Session = Depends(get_db)):
    """Ask the National Bank right now (it is also done by itself every hour)."""
    before = fx.stored(db)
    after = fx.refresh(db)
    out = _fx_out(db)
    out["refreshed"] = bool(after and (before is None or after["fetched_at"] != before["fetched_at"]))
    return out


class SalesIn(BaseModel):
    enabled: bool


@router.get("/settings/sales")
def get_sales(db: Session = Depends(get_db)):
    return {"enabled": sales_enabled(db)}


@router.put("/settings/sales")
def put_sales(data: SalesIn, request: Request, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    """The «stop sales» switch."""
    set_sales_enabled(db, data.enabled)
    audit(db, request, me, "setting_sales", target="sales", enabled=data.enabled)
    db.commit()
    return {"enabled": sales_enabled(db)}


class LimitsIn(BaseModel):
    max_order_usd: Decimal = Field(gt=0, le=100000)
    daily_user_usd: Decimal = Field(gt=0, le=1000000)


@router.get("/settings/limits")
def get_limits_route(db: Session = Depends(get_db)):
    return {k: str(v) for k, v in get_limits(db).items()}


@router.put("/settings/limits")
def put_limits(data: LimitsIn, request: Request, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    old = get_limits(db)
    set_limits(db, data.max_order_usd, data.daily_user_usd)
    audit(db, request, me, "setting_limits", target="limits", old=old,
          new={"max_order_usd": data.max_order_usd, "daily_user_usd": data.daily_user_usd})
    db.commit()
    return {k: str(v) for k, v in get_limits(db).items()}


class ApiModeIn(BaseModel):
    mode: str = Field(pattern="^(approval|all)$")


@router.get("/settings/api")
def get_api_mode(db: Session = Depends(get_db)):
    return {"mode": api_access_mode(db)}


@router.put("/settings/api")
def put_api_mode(data: ApiModeIn, request: Request, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    """all — for every registered client (default); approval — only for clients you switched on."""
    set_api_access_mode(db, data.mode)
    audit(db, request, me, "setting_api_mode", target="api_mode", mode=data.mode)
    db.commit()
    return {"mode": api_access_mode(db)}


@router.post("/cache/clear", status_code=204)
def clear_cache():
    cache.clear()


# =====================================================================================
# orders
# =====================================================================================

def admin_order_out(o: Order, names: dict | None = None) -> dict:
    return {"id": o.public_id, "user_id": o.user_id, "username": (names or {}).get(o.user_id),
            "type": o.product_type, "title": o.title,
            "status": o.status, "cost": f"{o.cost:.4f}", "price": f"{o.price:.4f}",
            "profit": f"{(o.price - o.cost):.4f}", "supplier_order_id": o.supplier_order_id,
            "needs_check": o.needs_check, "needs_review": o.needs_review, "error": o.error,
            "request": o.request, "supplier_response": o.supplier_response, "delivery": o.delivery,
            "sync_attempts": o.sync_attempts, "source": o.source, "is_test": o.is_test,
            "client_ref": o.client_ref, "created_at": iso(o.created_at)}


def usernames(db: Session, ids) -> dict:
    ids = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.username).where(User.id.in_(ids))).all()) if ids else {}


def _get_order(db: Session, public_id: str) -> Order:
    o = db.scalar(select(Order).where(Order.public_id == public_id))
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    return o


@staff.get("/orders")
def admin_orders(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), status: str | None = None,
                 needs_review: bool | None = None, user_id: int | None = None, test: bool = False,
                 type: str | None = Query(None, max_length=24), source: str | None = Query(None, max_length=8),
                 q: str | None = Query(None, max_length=64), db: Session = Depends(get_db)):
    cond = [Order.is_test.is_(test)]
    if user_id:
        cond.append(Order.user_id == user_id)
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(*[c for c in (Order.public_id.ilike(like), Order.title.ilike(like),
                                      Order.supplier_order_id.ilike(like), matches(Order.public_id, q)) if c is not None]))
    if status:
        cond.append(Order.status == status)
    if type:
        cond.append(Order.product_type == type)
    if source:
        cond.append(Order.source == source)
    if needs_review is not None:
        cond.append(Order.needs_review.is_(needs_review))
    total = db.scalar(select(func.count()).select_from(Order).where(*cond))
    rows = db.scalars(select(Order).where(*cond).order_by(Order.id.desc()).offset((page - 1) * limit).limit(limit)).all()
    names = usernames(db, [o.user_id for o in rows])
    return {"items": [admin_order_out(o, names) for o in rows], "total": total, "page": page, "limit": limit}


@staff.get("/orders/{public_id}")
def admin_order(public_id: str, db: Session = Depends(get_db)):
    o = _get_order(db, public_id)
    return admin_order_out(o, usernames(db, [o.user_id]))


@staff.post("/orders/{public_id}/sync")
def admin_sync(public_id: str, db: Session = Depends(get_db)):
    """Ask the supplier for the order status right now (changes nothing by itself)."""
    o = sync_order(db, _get_order(db, public_id).id)
    return admin_order_out(o, usernames(db, [o.user_id]))


class NoteIn(BaseModel):
    note: str = Field(min_length=3, max_length=200)


@router.post("/orders/{public_id}/refund")
def admin_refund(public_id: str, data: NoteIn, request: Request, me: User = Depends(admin_user),
                 db: Session = Depends(get_db)):
    """Manual refund after checking with the supplier that the order really failed."""
    o = _lock_order(db, _get_order(db, public_id).id)
    if o.status in FINAL:
        db.rollback()
        raise HTTPException(409, f"Заказ уже в статусе {o.status}")
    _refund_locked(db, o, f"Возврат администратором: {data.note}")
    o.needs_review = False
    audit(db, request, me, "order_refund", target_user_id=o.user_id, target=o.public_id,
          amount=o.price, note=data.note)
    db.commit()
    return admin_order_out(o)


@router.post("/orders/{public_id}/complete")
def admin_complete(public_id: str, data: NoteIn, request: Request, me: User = Depends(admin_user),
                   db: Session = Depends(get_db)):
    """Mark as delivered after checking with the supplier."""
    o = _lock_order(db, _get_order(db, public_id).id)
    if o.status in FINAL:
        db.rollback()
        raise HTTPException(409, f"Заказ уже в статусе {o.status}")
    o.status, o.needs_review, o.needs_check, o.error = "completed", False, False, data.note
    audit(db, request, me, "order_complete", target_user_id=o.user_id, target=o.public_id, note=data.note)
    db.commit()
    return admin_order_out(o)


# =====================================================================================
# clients
# =====================================================================================

def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "username": u.username, "role": u.role,
            "balance": f"{u.balance:.4f}", "is_blocked": u.is_blocked, "api_enabled": u.api_enabled,
            "markup_percent": str(u.markup_percent) if u.markup_percent is not None else None,
            "webhook_url": u.webhook_url, "totp_enabled": u.totp_enabled, "created_at": iso(u.created_at)}


def _spent_q():
    return (select(Order.user_id.label("uid"), func.coalesce(func.sum(Order.price), 0).label("spent"),
                   func.count().label("n"))
            .where(Order.status == "completed", Order.is_test.is_(False)).group_by(Order.user_id).subquery())


def _seen_q():
    return (select(LoginEvent.user_id.label("uid"), func.max(LoginEvent.created_at).label("seen"))
            .group_by(LoginEvent.user_id).subquery())


@staff.get("/users")
def users(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), q: str | None = Query(None, max_length=64),
          status: str | None = Query(None, pattern="^(active|blocked|api_off|staff|with_balance)$"),
          sort: str = Query("new", pattern="^(new|balance|spent|seen)$"), db: Session = Depends(get_db)):
    """Clients with account status, balance, total spent, last login."""
    sp, se = _spent_q(), _seen_q()
    cond = []
    if q:
        like = f"%{q.strip()}%"
        c = or_(User.email.ilike(like), User.username.ilike(like))
        if q.strip().isdigit():
            c = or_(c, User.id == int(q.strip()))
        cond.append(c)
    if status == "active":
        cond.append(User.is_blocked.is_(False))
    elif status == "blocked":
        cond.append(User.is_blocked.is_(True))
    elif status == "api_off":
        cond.append(User.api_enabled.is_(False))
    elif status == "staff":
        cond.append(User.role.in_(("admin", "operator")))
    elif status == "with_balance":
        cond.append(User.balance > 0)
    base = (select(User, func.coalesce(sp.c.spent, 0), func.coalesce(sp.c.n, 0), se.c.seen)
            .outerjoin(sp, sp.c.uid == User.id).outerjoin(se, se.c.uid == User.id).where(*cond))
    order = {"new": [User.id.desc()], "balance": [User.balance.desc(), User.id.desc()],
             "spent": [func.coalesce(sp.c.spent, 0).desc(), User.id.desc()],
             "seen": [se.c.seen.desc().nulls_last(), User.id.desc()]}[sort]
    total = db.scalar(select(func.count()).select_from(User).where(*cond))
    rows = db.execute(base.order_by(*order).offset((page - 1) * limit).limit(limit)).all()
    return {"items": [{**user_out(u), "spent": f"{Decimal(s):.2f}", "orders": n, "last_seen": iso(seen)}
                      for u, s, n, seen in rows], "total": total, "page": page, "limit": limit}


def _get_user(db: Session, user_id: int) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "Пользователь не найден")
    return u


@staff.get("/users/{user_id}")
def user_detail(user_id: int, db: Session = Depends(get_db)):
    """Client card: account, money, orders summary, last login, latest operations."""
    u = _get_user(db, user_id)
    by_status = dict(db.execute(select(Order.status, func.count()).where(Order.user_id == user_id, Order.is_test.is_(False))
                                .group_by(Order.status)).all())
    spent, profit = db.execute(select(func.coalesce(func.sum(Order.price), 0), func.coalesce(func.sum(Order.price - Order.cost), 0))
                               .where(Order.user_id == user_id, Order.status == "completed", Order.is_test.is_(False))).one()
    top_n, top_sum = db.execute(select(func.count(), func.coalesce(func.sum(Payment.credited), 0))
                                .where(Payment.user_id == user_id, Payment.status == "completed")).one()
    last = db.scalar(select(LoginEvent).where(LoginEvent.user_id == user_id).order_by(LoginEvent.id.desc()).limit(1))
    first_o, last_o = db.execute(select(func.min(Order.created_at), func.max(Order.created_at))
                                 .where(Order.user_id == user_id, Order.is_test.is_(False))).one()
    ledger = db.scalars(select(LedgerEntry).where(LedgerEntry.user_id == user_id)
                        .order_by(LedgerEntry.id.desc()).limit(10)).all()
    orders = db.scalars(select(Order).where(Order.user_id == user_id).order_by(Order.id.desc()).limit(10)).all()
    pays = db.scalars(select(Payment).where(Payment.user_id == user_id).order_by(Payment.id.desc()).limit(10)).all()
    return {**user_out(u),
            "stats": {"spent": f"{Decimal(spent):.2f}", "profit": f"{Decimal(profit):.2f}",
                      "orders": sum(by_status.values()), "orders_by_status": by_status,
                      "topups_count": top_n, "topups_total": f"{Decimal(top_sum):.2f}",
                      "first_order_at": iso(first_o), "last_order_at": iso(last_o),
                      "api_keys": db.scalar(select(func.count()).select_from(ApiKey).where(
                          ApiKey.user_id == user_id, ApiKey.revoked_at.is_(None))),
                      "tickets_open": db.scalar(select(func.count()).select_from(Ticket).where(
                          Ticket.user_id == user_id, Ticket.status != "closed"))},
            "last_login": {"at": iso(last.created_at), "ip": last.ip, "user_agent": last.user_agent} if last else None,
            "ledger": [ledger_out(e) for e in ledger],
            "orders": [admin_order_out(o) for o in orders],
            "payments": [payment_out(p, db) for p in pays]}


def ledger_out(e: LedgerEntry) -> dict:
    return {"id": e.id, "kind": e.kind, "reason": e.reason, "amount": f"{e.amount:.4f}",
            "balance_after": f"{e.balance_after:.4f}", "ref": e.ref, "note": e.note, "created_at": iso(e.created_at)}


@staff.get("/users/{user_id}/ledger")
def user_ledger(user_id: int, page: int = Query(1, ge=1), limit: int = Query(30, ge=1, le=100),
                db: Session = Depends(get_db)):
    """Every balance change of the client (top-ups, purchases, refunds, manual changes)."""
    _get_user(db, user_id)
    total = db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.user_id == user_id))
    rows = db.scalars(select(LedgerEntry).where(LedgerEntry.user_id == user_id).order_by(LedgerEntry.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    return {"items": [ledger_out(e) for e in rows], "total": total, "page": page, "limit": limit}


class BalanceIn(BaseModel):
    amount: Decimal = Field(ge=-100000, le=100000, decimal_places=4)
    note: str = Field(min_length=3, max_length=200)

    @field_validator("amount")
    @classmethod
    def not_zero(cls, v: Decimal) -> Decimal:
        if v == 0:
            raise ValueError("Сумма не может быть 0")
        return v


@router.post("/users/{user_id}/balance")
def adjust_balance(user_id: int, data: BalanceIn, request: Request, me: User = Depends(admin_user),
                   db: Session = Depends(get_db)):
    """Add (amount > 0) or take (amount < 0) money by hand. The comment is required and kept."""
    _get_user(db, user_id)
    audit(db, request, me, "balance_credit" if data.amount > 0 else "balance_debit", target_user_id=user_id,
          amount=data.amount, note=data.note)
    try:
        e = admin_adjust_balance(db, user_id, data.amount, f"{data.note} ({me.username})")
    except InsufficientFunds:
        db.rollback()
        raise HTTPException(409, "На балансе меньше, чем вы списываете")
    return {"balance": f"{e.balance_after:.4f}"}


class BlockIn(BaseModel):
    blocked: bool
    note: str | None = Field(default=None, max_length=200)


@router.post("/users/{user_id}/block")
def block_user(user_id: int, data: BlockIn, request: Request, me: User = Depends(admin_user),
               db: Session = Depends(get_db)):
    u = _get_user(db, user_id)
    if u.id == me.id:
        raise HTTPException(400, "Нельзя заблокировать самого себя")
    if u.role == "admin":
        raise HTTPException(400, "Администратора нельзя заблокировать из панели")
    u.is_blocked = data.blocked
    if data.blocked:
        u.session_version = (u.session_version or 0) + 1  # logs the client out everywhere right now
    audit(db, request, me, "user_block" if data.blocked else "user_unblock", target_user_id=u.id, note=data.note)
    db.commit()
    return user_out(u)


class UserApiIn(BaseModel):
    api_enabled: bool | None = Field(default=None, description="true/false — включить/выключить клиенту; null — как в общем режиме")
    markup_percent: Decimal | None = Field(default=None, ge=0, le=500, description="null = общая наценка магазина")


@router.put("/users/{user_id}/api")
def user_api(user_id: int, data: UserApiIn, request: Request, me: User = Depends(admin_user),
             db: Session = Depends(get_db)):
    """Developer API on/off for a client and a personal markup (e.g. wholesale). Only the fields sent change."""
    u = _get_user(db, user_id)
    sent = data.model_fields_set
    if "api_enabled" in sent:
        u.api_enabled = data.api_enabled
    if "markup_percent" in sent:
        u.markup_percent = data.markup_percent
    audit(db, request, me, "user_api", target_user_id=u.id,
          **{k: getattr(data, k) for k in sorted(sent)})
    db.commit()
    return user_out(u)


class RoleIn(BaseModel):
    role: str = Field(pattern="^(user|operator)$")


@router.put("/users/{user_id}/role")
def user_role(user_id: int, data: RoleIn, request: Request, me: User = Depends(admin_user),
              db: Session = Depends(get_db)):
    """Make a client an operator (answers tickets, sees orders, cannot touch money or settings) or back.

    Administrators are set only in the server settings (ADMIN_EMAILS)."""
    u = _get_user(db, user_id)
    if u.role == "admin":
        raise HTTPException(400, "Роль администратора меняется только в настройках сервера")
    if u.role != data.role:
        old = u.role
        u.role = data.role
        u.session_version = (u.session_version or 0) + 1  # new rights from the next login
        audit(db, request, me, "user_role", target_user_id=u.id, old=old, new=data.role)
        db.commit()
    return user_out(u)


@router.post("/users/{user_id}/2fa/reset")
def user_2fa_reset(user_id: int, request: Request, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    """An operator lost the phone: switch off their two-factor login (they set it up again on next login)."""
    u = _get_user(db, user_id)
    if u.id == me.id:
        raise HTTPException(400, "Свой двухфакторный вход сбросить нельзя — только через сервер")
    u.totp_secret = u.totp_pending = None
    u.totp_last_step = None
    u.session_version = (u.session_version or 0) + 1
    audit(db, request, me, "user_2fa_reset", target_user_id=u.id)
    db.commit()
    return user_out(u)


# =====================================================================================
# payments
# =====================================================================================

def admin_payment_out(p: Payment, db: Session, names: dict | None = None, dups: dict | None = None) -> dict:
    return {**payment_out(p, db), "user_id": p.user_id, "username": (names or {}).get(p.user_id), "tx_id": p.tx_id,
            "source": p.source, "note": p.note, "review_note": p.review_note, "reviewed_by": p.reviewed_by,
            "duplicate_receipt": (dups or {}).get(p.id, [])}


def _dups(db: Session, rows) -> dict:
    """Same receipt attached to other invoices — a sign of cheating."""
    hashes = {p.receipt_hash for p in rows if p.receipt_hash}
    if not hashes:
        return {}
    other = db.execute(select(Payment.id, Payment.public_id, Payment.receipt_hash)
                       .where(Payment.receipt_hash.in_(hashes))).all()
    out = {}
    for p in rows:
        if p.receipt_hash:
            out[p.id] = [pid for i, pid, h in other if h == p.receipt_hash and i != p.id]
    return out


@staff.get("/payments")
def admin_payments(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), status: str | None = None,
                   method: str | None = None, user_id: int | None = None, q: str | None = Query(None, max_length=64),
                   db: Session = Depends(get_db)):
    cond = []
    if status:
        cond.append(Payment.status == status)
    if method:
        cond.append(Payment.method == method)
    if user_id:
        cond.append(Payment.user_id == user_id)
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(*[c for c in (Payment.public_id.ilike(like), Payment.tx_id.ilike(like),
                                      matches(Payment.public_id, q)) if c is not None]))
    total = db.scalar(select(func.count()).select_from(Payment).where(*cond))
    rows = db.scalars(select(Payment).where(*cond).order_by(Payment.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    names, dups = usernames(db, [p.user_id for p in rows]), _dups(db, rows)
    return {"items": [admin_payment_out(p, db, names, dups) for p in rows], "total": total, "page": page, "limit": limit}


def transfer_out(t: IncomingTransfer) -> dict:
    return {"id": t.id, "method": t.method, "tx_id": t.tx_id, "amount": f"{t.amount:.4f}",
            "from_address": t.from_address, "happened_at": iso(t.happened_at), "status": t.status,
            "payment_id": t.payment_id, "note": t.note, "created_at": iso(t.created_at)}


@router.get("/transfers")
def transfers(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100), status: str | None = "unmatched",
              db: Session = Depends(get_db)):
    """Incoming crypto transfers seen on the wallet / Bybit. Default: the ones that need a decision."""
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
def transfer_assign(transfer_id: int, data: AssignIn, request: Request, me: User = Depends(admin_user),
                    db: Session = Depends(get_db)):
    """Credit an unmatched transfer to a customer (after checking who sent it)."""
    tr = db.get(IncomingTransfer, transfer_id)
    if tr is None:
        raise HTTPException(404, "Перевод не найден")
    if not data.user_id and not data.payment_id:
        raise HTTPException(422, "Укажите клиента или номер счёта")
    target_uid = data.user_id
    if data.payment_id:  # «p7», «п-07» → P-07
        data.payment_id = find_ref(db, Payment, data.payment_id) or data.payment_id.strip()
        target_uid = db.scalar(select(Payment.user_id).where(Payment.public_id == data.payment_id))
    audit(db, request, me, "transfer_assign", target_user_id=target_uid if target_uid and db.get(User, target_uid) else None,
          target=tr.tx_id, amount=tr.amount, payment=data.payment_id, note=data.note)
    try:
        return transfer_out(assign_transfer(db, transfer_id, data.note, data.user_id, data.payment_id))
    except PaymentError as e:
        raise HTTPException(e.status, str(e))


@router.post("/transfers/{transfer_id}/ignore")
def transfer_ignore(transfer_id: int, data: NoteIn, request: Request, me: User = Depends(admin_user),
                    db: Session = Depends(get_db)):
    tr = db.get(IncomingTransfer, transfer_id)
    if tr is None:
        raise HTTPException(404, "Перевод не найден")
    audit(db, request, me, "transfer_ignore", target=tr.tx_id, amount=tr.amount, note=data.note)
    try:
        return transfer_out(ignore_transfer(db, transfer_id, data.note))
    except PaymentError as e:
        raise HTTPException(e.status, str(e))


@router.get("/payments/status")
def payments_status():
    """Which crypto payment methods are configured and whether the last check worked."""
    return {"methods": [{"method": m, **watch_status.get(m, {"ok": None, "error": None, "at": None})}
                        for m in get_watchers()]}


# =====================================================================================
# dashboard numbers
# =====================================================================================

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
            "payments_review": db.scalar(select(func.count()).select_from(Payment).where(Payment.status == "review")) or 0,
            "orders_processing": db.scalar(select(func.count()).select_from(Order).where(
                Order.status.in_(("new", "processing")), Order.is_test.is_(False))) or 0,
            "tickets_open": db.scalar(select(func.count()).select_from(Ticket).where(Ticket.status == "open")) or 0}
