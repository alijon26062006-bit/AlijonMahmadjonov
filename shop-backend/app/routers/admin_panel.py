"""Admin panel, part 2: who am I + two-factor setup, client activity, bank requisites and receipts,
analytics, CSV export, the staff action log."""
import csv
import io
from typing import Literal
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import totp, uploads
from ..analytics import build as build_analytics
from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import admin_user, staff_no_2fa, staff_user
from ..models import (ApiKey, AuditLog, BankAccount, LedgerEntry, LoginEvent, Order, Payment, Ticket, User,
                      UserEvent)
from ..payments_service import PaymentError, approve_bank_payment, aware, bank_icon_url, reject_bank_payment
from .admin import admin_payment_out, iso, usernames
from .auth import _set_cookie

me_router = APIRouter(prefix="/api/admin", tags=["admin"])
staff = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(staff_user)])
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_user)])
public = APIRouter(tags=["files"])


# =====================================================================================
# who am I, two-factor login setup (works before 2FA is on)
# =====================================================================================

@me_router.get("/me")
def admin_me(me: User = Depends(staff_no_2fa)):
    s = get_settings()
    return {"id": me.id, "username": me.username, "email": me.email, "role": me.role,
            "totp_enabled": me.totp_enabled, "totp_required": s.staff_2fa_required, "brand": s.brand_name}


@me_router.post("/2fa/setup")
def totp_setup(me: User = Depends(staff_no_2fa), db: Session = Depends(get_db)):
    """New secret for the authenticator app (QR code). Becomes active after /2fa/enable with a code."""
    if me.totp_enabled:
        raise HTTPException(409, "Двухфакторный вход уже включён")
    me.totp_pending = totp.new_secret()
    db.commit()
    return {"secret": me.totp_pending, "uri": totp.otpauth_uri(me.totp_pending, me.email, get_settings().brand_name)}


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)


@me_router.post("/2fa/enable")
def totp_enable(data: CodeIn, request: Request, response: Response, me: User = Depends(staff_no_2fa),
                db: Session = Depends(get_db)):
    if me.totp_enabled:
        raise HTTPException(409, "Двухфакторный вход уже включён")
    if not me.totp_pending:
        raise HTTPException(409, "Сначала получите QR-код")
    step = totp.verify(me.totp_pending, data.code)
    if step is None:
        raise HTTPException(400, "Код не подошёл. Проверьте, что время на телефоне точное, и введите новый код.")
    me.totp_secret, me.totp_pending, me.totp_last_step = me.totp_pending, None, step
    me.session_version = (me.session_version or 0) + 1  # other sessions (without 2FA) are logged out
    audit(db, request, me, "2fa_enabled", target_user_id=me.id)
    db.commit()
    _set_cookie(response, me)
    return {"ok": True}


class ProveIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=6, max_length=8)


def _prove(db: Session, me: User, data: ProveIn) -> None:
    """Password + a code from the app that is on now: only the owner of the account changes its 2FA."""
    import time as _t
    from .auth import _FAILS, _too_many
    from ..security import verify_password
    if not me.totp_enabled:
        raise HTTPException(409, "Двухфакторный вход сейчас выключен")
    key = f"2fa|{me.id}"
    if _too_many(key):
        raise HTTPException(429, "Слишком много попыток. Подождите 10 минут.")
    if not verify_password(me.password_hash, data.password):
        _FAILS[key].append(_t.monotonic())
        raise HTTPException(400, "Пароль неверный")
    step = totp.verify(me.totp_secret, data.code, me.totp_last_step)
    if step is None:
        _FAILS[key].append(_t.monotonic())
        raise HTTPException(400, "Код из приложения не подошёл. Введите новый код (он меняется каждые 30 секунд).")
    _FAILS.pop(key, None)
    me.totp_last_step = step


@me_router.post("/2fa/move/start")
def totp_move_start(data: ProveIn, me: User = Depends(staff_user), db: Session = Depends(get_db)):
    """New phone: after password + current code, a new QR code. The old app keeps working until the new one
    is confirmed with /2fa/move/finish."""
    _prove(db, me, data)
    me.totp_pending = totp.new_secret()
    db.commit()
    return {"secret": me.totp_pending, "uri": totp.otpauth_uri(me.totp_pending, me.email, get_settings().brand_name)}


@me_router.post("/2fa/move/finish")
def totp_move_finish(data: CodeIn, request: Request, response: Response, me: User = Depends(staff_user),
                     db: Session = Depends(get_db)):
    if not me.totp_enabled or not me.totp_pending:
        raise HTTPException(409, "Сначала получите новый QR-код")
    step = totp.verify(me.totp_pending, data.code)
    if step is None:
        raise HTTPException(400, "Код из нового приложения не подошёл. Проверьте время на телефоне и введите новый код.")
    me.totp_secret, me.totp_pending, me.totp_last_step = me.totp_pending, None, step
    me.session_version = (me.session_version or 0) + 1  # other devices log in again, with the new phone
    audit(db, request, me, "2fa_moved", target_user_id=me.id)
    db.commit()
    _set_cookie(response, me)
    return {"ok": True}


@me_router.post("/2fa/disable")
def totp_disable(data: ProveIn, request: Request, response: Response, me: User = Depends(staff_user),
                 db: Session = Depends(get_db)):
    """Switch two-factor login off (password + current code). If the shop requires it for staff, the panel asks
    to connect an app again right away."""
    _prove(db, me, data)
    me.totp_secret = me.totp_pending = None
    me.totp_last_step = None
    me.session_version = (me.session_version or 0) + 1
    audit(db, request, me, "2fa_disabled", target_user_id=me.id)
    db.commit()
    _set_cookie(response, me)
    return {"ok": True, "setup_required": get_settings().staff_2fa_required}


# =====================================================================================
# everything a client did — one timeline
# =====================================================================================

def _parse_before(before: str | None) -> datetime:
    if not before:
        return datetime.now(timezone.utc) + timedelta(seconds=1)
    try:
        return aware(datetime.fromisoformat(before))
    except ValueError:
        raise HTTPException(422, "before: дата в формате ISO")


@staff.get("/users/{user_id}/activity")
def user_activity(user_id: int, before: str | None = Query(None, max_length=40), limit: int = Query(50, ge=1, le=100),
                  db: Session = Depends(get_db)):
    """Logins, purchases, top-ups, balance changes, API keys, tickets, what staff did with the account.

    Newest first. For the next page pass `before` = the `next` value."""
    if db.get(User, user_id) is None:
        raise HTTPException(404, "Пользователь не найден")
    b = _parse_before(before)
    items: list[dict] = []
    for e in db.scalars(select(LoginEvent).where(LoginEvent.user_id == user_id, LoginEvent.created_at < b)
                        .order_by(LoginEvent.created_at.desc()).limit(limit)):
        items.append({"at": e.created_at, "type": "login", "kind": e.kind, "ip": e.ip, "user_agent": e.user_agent})
    for e in db.scalars(select(UserEvent).where(UserEvent.user_id == user_id, UserEvent.created_at < b)
                        .order_by(UserEvent.created_at.desc()).limit(limit)):
        items.append({"at": e.created_at, "type": "event", "kind": e.kind, "ip": e.ip, "details": e.details})
    for o in db.scalars(select(Order).where(Order.user_id == user_id, Order.is_test.is_(False), Order.created_at < b)
                        .order_by(Order.created_at.desc()).limit(limit)):
        items.append({"at": o.created_at, "type": "order", "kind": o.status, "ref": o.public_id, "title": o.title,
                      "amount": f"{o.price:.2f}", "source": o.source})
    for e in db.scalars(select(LedgerEntry).where(LedgerEntry.user_id == user_id, LedgerEntry.created_at < b,
                                                  LedgerEntry.reason != "order")
                        .order_by(LedgerEntry.created_at.desc()).limit(limit)):
        items.append({"at": e.created_at, "type": "balance", "kind": f"{e.reason}_{e.kind}", "ref": e.ref,
                      "amount": f"{e.amount:.2f}", "balance_after": f"{e.balance_after:.2f}", "note": e.note})
    for p in db.scalars(select(Payment).where(Payment.user_id == user_id, Payment.created_at < b)
                        .order_by(Payment.created_at.desc()).limit(limit)):
        items.append({"at": p.created_at, "type": "payment", "kind": p.status, "ref": p.public_id, "method": p.method,
                      "amount": f"{p.amount:.2f}"})
    for t in db.scalars(select(Ticket).where(Ticket.user_id == user_id, Ticket.created_at < b)
                        .order_by(Ticket.created_at.desc()).limit(limit)):
        items.append({"at": t.created_at, "type": "ticket", "kind": t.status, "ref": t.public_id, "title": t.topic})
    for k in db.scalars(select(ApiKey).where(ApiKey.user_id == user_id, ApiKey.last_used_at.is_not(None),
                                             ApiKey.last_used_at < b)
                        .order_by(ApiKey.last_used_at.desc()).limit(5)):
        items.append({"at": k.last_used_at, "type": "event", "kind": "api_key_used", "ip": k.last_ip,
                      "details": {"name": k.name, "prefix": k.prefix}})
    staff_names = {}
    for a in db.scalars(select(AuditLog).where(AuditLog.target_user_id == user_id, AuditLog.created_at < b)
                        .order_by(AuditLog.created_at.desc()).limit(limit)):
        staff_names.setdefault(a.actor_id, None)
        items.append({"at": a.created_at, "type": "staff", "kind": a.action, "actor_id": a.actor_id, "ref": a.target,
                      "details": a.details, "ip": a.ip})
    names = usernames(db, staff_names.keys())
    for it in items:
        it["at"] = aware(it["at"])
        if it["type"] == "staff":
            it["actor"] = names.get(it["actor_id"])
    items.sort(key=lambda x: x["at"], reverse=True)
    items = items[:limit]
    for it in items:
        it["at"] = it["at"].isoformat()
    return {"items": items, "next": items[-1]["at"] if len(items) == limit else None}


# =====================================================================================
# bank requisites (Tajik banks, USD) and receipt review
# =====================================================================================

def bank_admin_out(b: BankAccount) -> dict:
    return {"id": b.id, "bank_name": b.bank_name, "holder": b.holder, "number": b.number, "details": b.details or "",
            "icon_url": bank_icon_url(b.icon), "min": f"{b.min_usd:.2f}", "max": f"{b.max_usd:.2f}",
            "currency": b.currency or "TJS",
            "active": b.active, "sort": b.sort, "created_at": iso(b.created_at)}


class BankIn(BaseModel):
    bank_name: str = Field(min_length=2, max_length=64)
    holder: str = Field(min_length=2, max_length=120)
    number: str = Field(min_length=4, max_length=64)
    details: str | None = Field(default=None, max_length=1000)
    currency: Literal["TJS", "USD"] = "TJS"  # what the client sends to this card / account
    min_usd: Decimal = Field(default=Decimal("1"), gt=0, le=100000, decimal_places=2)
    max_usd: Decimal = Field(default=Decimal("5000"), gt=0, le=1000000, decimal_places=2)
    active: bool = True
    sort: int = Field(default=0, ge=-1000, le=1000)
    icon: str | None = Field(default=None, max_length=3_000_000, description="data:image/png;base64,… — новая иконка")
    remove_icon: bool = False

    @field_validator("bank_name", "holder", "number", "details")
    @classmethod
    def clean_text(cls, v):
        return v.strip() if isinstance(v, str) else v


def _save_icon(data: str) -> str:
    try:
        raw = uploads.decode_data_url(data, 2_000_000)
        return uploads.save_image("banks", raw, 256, "png")[0]
    except uploads.UploadError as e:
        raise HTTPException(422, str(e))


@router.get("/banks")
def banks(db: Session = Depends(get_db)):
    rows = db.scalars(select(BankAccount).order_by(BankAccount.sort, BankAccount.id)).all()
    used = dict(db.execute(select(Payment.bank_account_id, func.count()).where(Payment.bank_account_id.is_not(None))
                           .group_by(Payment.bank_account_id)).all())
    return {"items": [{**bank_admin_out(b), "payments": used.get(b.id, 0)} for b in rows]}


@router.post("/banks", status_code=201)
def bank_create(data: BankIn, request: Request, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    if data.min_usd > data.max_usd:
        raise HTTPException(422, "Минимум больше максимума")
    b = BankAccount(bank_name=data.bank_name, holder=data.holder, number=data.number, details=data.details or None,
                    currency=data.currency,
                    min_usd=data.min_usd, max_usd=data.max_usd, active=data.active, sort=data.sort,
                    icon=_save_icon(data.icon) if data.icon else None)
    db.add(b)
    db.flush()
    audit(db, request, me, "bank_create", target=str(b.id), bank=b.bank_name, number=b.number, holder=b.holder)
    db.commit()
    return bank_admin_out(b)


@router.put("/banks/{bank_id}")
def bank_update(bank_id: int, data: BankIn, request: Request, me: User = Depends(admin_user),
                db: Session = Depends(get_db)):
    b = db.get(BankAccount, bank_id)
    if b is None:
        raise HTTPException(404, "Реквизиты не найдены")
    if data.min_usd > data.max_usd:
        raise HTTPException(422, "Минимум больше максимума")
    before = bank_admin_out(b)
    old_icon = b.icon
    if data.icon:
        b.icon = _save_icon(data.icon)
    elif data.remove_icon:
        b.icon = None
    b.bank_name, b.holder, b.number, b.details = data.bank_name, data.holder, data.number, data.details or None
    b.min_usd, b.max_usd, b.active, b.sort = data.min_usd, data.max_usd, data.active, data.sort
    b.currency = data.currency
    after = bank_admin_out(b)
    changed = {k: {"old": before[k], "new": after[k]} for k in ("bank_name", "holder", "number", "details", "min",
                                                                  "max", "active", "sort", "currency") if before[k] != after[k]}
    if old_icon != b.icon:
        changed["icon"] = "changed"
    audit(db, request, me, "bank_update", target=str(b.id), bank=b.bank_name, changes=changed)
    db.commit()
    if old_icon and old_icon != b.icon:
        uploads.remove("banks", old_icon)
    return bank_admin_out(b)


@router.delete("/banks/{bank_id}", status_code=204)
def bank_delete(bank_id: int, request: Request, me: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Removes requisites that were never used; used ones are only switched off (history stays)."""
    b = db.get(BankAccount, bank_id)
    if b is None:
        raise HTTPException(404, "Реквизиты не найдены")
    used = db.scalar(select(func.count()).select_from(Payment).where(Payment.bank_account_id == b.id))
    audit(db, request, me, "bank_delete" if not used else "bank_disable", target=str(b.id), bank=b.bank_name,
          number=b.number)
    icon = b.icon
    if used:
        b.active = False
    else:
        db.delete(b)
    db.commit()
    if not used:
        uploads.remove("banks", icon)


@public.get("/api/files/banks/{name}")
def bank_icon(name: str):
    p = uploads.path_of("banks", name)
    if p is None:
        raise HTTPException(404, "Нет файла")
    return FileResponse(p, media_type=uploads.media_type(name),
                        headers={"Cache-Control": "public, max-age=604800, immutable",
                                 "Content-Security-Policy": "default-src 'none'; sandbox"})


def _get_payment(db: Session, public_id: str) -> Payment:
    p = db.scalar(select(Payment).where(Payment.public_id == public_id))
    if p is None:
        raise HTTPException(404, "Счёт не найден")
    return p


@router.get("/payments/{public_id}/receipt")
def payment_receipt(public_id: str, db: Session = Depends(get_db)):
    p = _get_payment(db, public_id)
    f = uploads.path_of("receipts", p.receipt)
    if f is None:
        raise HTTPException(404, "Чек не приложен")
    return FileResponse(f, media_type=uploads.media_type(p.receipt),
                        headers={"Cache-Control": "private, no-store",
                                 "Content-Security-Policy": "default-src 'none'; sandbox"})


class ApproveIn(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0, le=1_000_000, decimal_places=2,
                                   description="если пришло не столько, сколько в счёте")
    note: str | None = Field(default=None, max_length=200)


@router.post("/payments/{public_id}/approve")
def payment_approve(public_id: str, data: ApproveIn, request: Request, me: User = Depends(admin_user),
                    db: Session = Depends(get_db)):
    """The money is in the bank account: credit the client's balance (once)."""
    p = _get_payment(db, public_id)
    audit(db, request, me, "payment_approve", target_user_id=p.user_id, target=p.public_id,
          amount=data.amount or p.amount, invoice=p.amount, note=data.note)
    try:
        p = approve_bank_payment(db, p.id, me.id, data.amount, data.note)
    except PaymentError as e:
        raise HTTPException(e.status, str(e))
    return admin_payment_out(p, db, usernames(db, [p.user_id]))


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200, description="клиент увидит эту причину")


@router.post("/payments/{public_id}/reject")
def payment_reject(public_id: str, data: RejectIn, request: Request, me: User = Depends(admin_user),
                   db: Session = Depends(get_db)):
    p = _get_payment(db, public_id)
    audit(db, request, me, "payment_reject", target_user_id=p.user_id, target=p.public_id, amount=p.amount,
          reason=data.reason)
    try:
        p = reject_bank_payment(db, p.id, me.id, data.reason)
    except PaymentError as e:
        raise HTTPException(e.status, str(e))
    return admin_payment_out(p, db, usernames(db, [p.user_id]))


# =====================================================================================
# analytics
# =====================================================================================

def _zone(tz: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Неизвестный часовой пояс")


@router.get("/analytics")
def analytics(period: str = Query("30d", pattern="^(7d|30d|90d|12m)$"),
              tz: str = Query("Asia/Dushanbe", max_length=64), db: Session = Depends(get_db)):
    """Sales by day (or month), by product type, top products and clients, new clients, top-ups."""
    return build_analytics(db, period, _zone(tz))


# =====================================================================================
# CSV export (opens in Excel)
# =====================================================================================

DANGER = ("=", "+", "-", "@", "\t", "\r")


def _cell(v) -> str:
    """Text that starts like a formula is prefixed with ' so Excel never runs it."""
    if v is None:
        return ""
    if isinstance(v, datetime):
        return aware(v).strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, (Decimal, int, float)):
        return str(v)
    s = str(v)
    return "'" + s if s.startswith(DANGER) else s


def _range(start: date | None, end: date | None, zone: ZoneInfo) -> tuple[datetime, datetime]:
    end = end or datetime.now(zone).date()
    start = start or end - timedelta(days=30)
    if start > end:
        raise HTTPException(422, "Дата «с» позже даты «по»")
    if (end - start).days > 3700:
        raise HTTPException(422, "Слишком большой период")
    return (datetime.combine(start, time.min, zone).astimezone(timezone.utc),
            datetime.combine(end + timedelta(days=1), time.min, zone).astimezone(timezone.utc))


EXPORTS = {
    "orders": "Заказы", "transactions": "Транзакции", "payments": "Пополнения", "clients": "Клиенты",
}


@router.get("/export/{kind}.csv")
def export_csv(kind: str, request: Request, start: date | None = Query(None, alias="from"),
               end: date | None = Query(None, alias="to"), tz: str = Query("Asia/Dushanbe", max_length=64),
               me: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Orders / transactions / top-ups / clients for a period, as a CSV file for Excel (separator «;»)."""
    if kind not in EXPORTS:
        raise HTTPException(404, "Нет такой выгрузки")
    zone = _zone(tz)
    a, b = _range(start, end, zone)
    loc = lambda dt: aware(dt).astimezone(zone) if dt else None  # noqa: E731
    if kind == "orders":
        head = ["Номер", "Дата", "Клиент", "ID клиента", "Тип", "Товар", "Статус", "Цена $", "Себестоимость $",
                "Прибыль $", "Источник", "Заказ поставщика"]
        rows = db.scalars(select(Order).where(Order.is_test.is_(False), Order.created_at >= a, Order.created_at < b)
                          .order_by(Order.id)).all()
        names = usernames(db, [o.user_id for o in rows])
        data = [[o.public_id, loc(o.created_at), names.get(o.user_id), o.user_id, o.product_type, o.title, o.status,
                 f"{o.price:.2f}", f"{o.cost:.4f}", f"{o.price - o.cost:.4f}" if o.status == "completed" else "0",
                 o.source, o.supplier_order_id] for o in rows]
    elif kind == "transactions":
        head = ["№", "Дата", "Клиент", "ID клиента", "Операция", "Причина", "Сумма $", "Баланс после $", "Ссылка",
                "Комментарий"]
        rows = db.scalars(select(LedgerEntry).where(LedgerEntry.created_at >= a, LedgerEntry.created_at < b)
                          .order_by(LedgerEntry.id)).all()
        names = usernames(db, [e.user_id for e in rows])
        data = [[e.id, loc(e.created_at), names.get(e.user_id), e.user_id,
                 "Зачисление" if e.kind == "credit" else "Списание", e.reason, f"{e.amount:.4f}",
                 f"{e.balance_after:.4f}", e.ref, e.note] for e in rows]
    elif kind == "payments":
        head = ["Счёт", "Создан", "Оплачен", "Клиент", "ID клиента", "Способ", "Сумма $", "Зачислено $", "Статус",
                "Tx", "Комментарий"]
        rows = db.scalars(select(Payment).where(Payment.created_at >= a, Payment.created_at < b)
                          .order_by(Payment.id)).all()
        names = usernames(db, [p.user_id for p in rows])
        data = [[p.public_id, loc(p.created_at), loc(p.completed_at), names.get(p.user_id), p.user_id, p.method,
                 f"{p.amount:.2f}", f"{p.credited:.4f}" if p.credited is not None else "", p.status, p.tx_id,
                 p.note or p.review_note] for p in rows]
    else:
        head = ["ID", "Имя", "Почта", "Роль", "Регистрация", "Баланс $", "Заблокирован", "Наценка %", "Потратил $",
                "Заказов"]
        spent = dict((uid, (s, n)) for uid, s, n in db.execute(
            select(Order.user_id, func.sum(Order.price), func.count()).where(Order.status == "completed",
                                                                           Order.is_test.is_(False))
            .group_by(Order.user_id)).all())
        rows = db.scalars(select(User).where(User.created_at >= a, User.created_at < b).order_by(User.id)).all()
        data = [[u.id, u.username, u.email, u.role, loc(u.created_at), f"{u.balance:.4f}", "да" if u.is_blocked else "нет",
                 str(u.markup_percent) if u.markup_percent is not None else "", f"{Decimal(spent.get(u.id, (0, 0))[0] or 0):.2f}",
                 spent.get(u.id, (0, 0))[1]] for u in rows]
    audit(db, request, me, "export", target=kind, rows=len(data), period=f"{a.date()}..{b.date()}")
    db.commit()
    buf = io.StringIO()
    buf.write("﻿")  # BOM: Excel then shows Cyrillic correctly
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(head)
    for r in data:
        w.writerow([_cell(v) for v in r])
    fname = f"{kind}-{(start or (b - timedelta(days=1)).date())}-{end or (b - timedelta(days=1)).date()}.csv"
    return StreamingResponse(iter([buf.getvalue().encode("utf-8")]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{fname}"'})


# =====================================================================================
# staff action log
# =====================================================================================

@router.get("/audit")
def audit_log(page: int = Query(1, ge=1), limit: int = Query(30, ge=1, le=100), actor_id: int | None = None,
              target_user_id: int | None = None, action: str | None = Query(None, max_length=40),
              db: Session = Depends(get_db)):
    cond = []
    if actor_id:
        cond.append(AuditLog.actor_id == actor_id)
    if target_user_id:
        cond.append(AuditLog.target_user_id == target_user_id)
    if action:
        cond.append(AuditLog.action.like(f"{action}%"))
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*cond))
    rows = db.scalars(select(AuditLog).where(*cond).order_by(AuditLog.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    names = usernames(db, [r.actor_id for r in rows] + [r.target_user_id for r in rows])
    return {"items": [{"id": r.id, "at": iso(r.created_at), "actor_id": r.actor_id, "actor": names.get(r.actor_id),
                       "action": r.action, "target_user_id": r.target_user_id,
                       "target_user": names.get(r.target_user_id), "target": r.target, "details": r.details,
                       "ip": r.ip} for r in rows], "total": total, "page": page, "limit": limit}


@staff.get("/staff")
def staff_list(db: Session = Depends(get_db)):
    """Admins and operators (for the log filter)."""
    rows = db.scalars(select(User).where(User.role.in_(("admin", "operator"))).order_by(User.id)).all()
    return {"items": [{"id": u.id, "username": u.username, "role": u.role, "totp_enabled": u.totp_enabled}
                      for u in rows]}
