import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..refs import matches
from ..db import get_db
from ..deps import current_user
from ..models import LedgerEntry, Order, User
from ..orders_service import (OrderError, place_gamekey, place_giftcard, place_manual, place_steam_gift,
                              place_steam_topup, place_telegram_premium, place_telegram_stars, place_topup,
                              sync_order)
from ..supplier import SupplierError, get_supplier

router = APIRouter(prefix="/api", tags=["orders"])
TG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")
INVITE_RE = re.compile(r"^(https?://)?s\.team/p/[A-Za-z0-9-]+(/[A-Za-z0-9]+)?/?$")
STATUS_RU = {"new": "processing", "processing": "processing", "completed": "completed",
             "refunded": "refunded", "failed": "refunded"}


def order_out(o: Order) -> dict:
    st = STATUS_RU.get(o.status, "processing")
    return {"id": o.public_id, "type": o.product_type, "title": o.title, "price": f"{o.price:.2f}",
            "status": st, "created_at": o.created_at.isoformat(), "delivery": o.delivery,
            "message": o.error if st == "refunded" else None}


def _http(e: OrderError) -> HTTPException:
    return HTTPException(e.status, str(e))


class TopupIn(BaseModel):
    category_id: str = Field(min_length=1, max_length=128)
    offer_id: str = Field(min_length=1, max_length=128)
    fields: dict[str, str] = Field(default_factory=dict)
    expected_price: Decimal | None = Field(default=None, ge=0)


class TgBase(BaseModel):
    username: str
    expected_price: Decimal | None = Field(default=None, ge=0)

    @field_validator("username")
    @classmethod
    def _u(cls, v: str) -> str:
        v = v.strip().lstrip("@")
        if not TG_RE.match(v):
            raise ValueError("Username Telegram: от 5 символов, латиница, цифры и _, начинается с буквы")
        return v


class StarsIn(TgBase):
    quantity: int = Field(ge=1, le=1_000_000)


class PremiumIn(TgBase):
    months: int


class QtyIn(BaseModel):
    quantity: int = Field(1, ge=1, le=100)
    expected_price: Decimal | None = Field(default=None, ge=0)


class GiftCardIn(QtyIn):
    category_id: str = Field(min_length=1, max_length=128)
    card_id: str = Field(min_length=1, max_length=128)


class GameKeyIn(QtyIn):
    game_id: str = Field(min_length=1, max_length=128)
    key_id: str = Field(min_length=1, max_length=128)


class SteamTopupIn(BaseModel):
    login: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    currency: str = Field(pattern=r"^(USD|RUB|UAH|KZT)$")
    amount: Decimal = Field(gt=0, le=10_000_000)
    expected_price: Decimal | None = Field(default=None, ge=0)


class SteamGiftIn(BaseModel):
    app_id: int = Field(gt=0)
    sub_id: int = Field(gt=0)
    region: str = Field(min_length=1, max_length=16)
    invite_url: str = Field(max_length=200)
    expected_price: Decimal | None = Field(default=None, ge=0)

    @field_validator("invite_url")
    @classmethod
    def _inv(cls, v: str) -> str:
        v = v.strip()
        if not INVITE_RE.match(v):
            raise ValueError("Ссылка-приглашение Steam вида https://s.team/p/xxxx-xxxx")
        return v if v.startswith("http") else "https://" + v


class ManualIn(BaseModel):
    service_id: str = Field(min_length=1, max_length=128)
    product_id: str = Field(min_length=1, max_length=128)
    fields: dict[str, str] = Field(default_factory=dict)
    expected_price: Decimal | None = Field(default=None, ge=0)


def _run(fn):
    try:
        return order_out(fn())
    except OrderError as e:
        raise _http(e)


@router.post("/orders/giftcard", status_code=201)
def order_giftcard(data: GiftCardIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(lambda: place_giftcard(db, user.id, data.category_id, data.card_id, data.quantity, data.expected_price))


@router.post("/orders/gamekey", status_code=201)
def order_gamekey(data: GameKeyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(lambda: place_gamekey(db, user.id, data.game_id, data.key_id, data.quantity, data.expected_price))


@router.post("/orders/steam-topup", status_code=201)
def order_steam_topup(data: SteamTopupIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(lambda: place_steam_topup(db, user.id, data.login, data.currency, data.amount, data.expected_price))


@router.post("/orders/steam-gift", status_code=201)
def order_steam_gift(data: SteamGiftIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(lambda: place_steam_gift(db, user.id, data.app_id, data.sub_id, data.region, data.invite_url,
                                         data.expected_price))


@router.post("/orders/manual", status_code=201)
def order_manual(data: ManualIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(lambda: place_manual(db, user.id, data.service_id, data.product_id, data.fields, data.expected_price))


@router.post("/orders/topup", status_code=201)
def order_topup(data: TopupIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return order_out(place_topup(db, user.id, data.category_id, data.offer_id, data.fields, data.expected_price))
    except OrderError as e:
        raise _http(e)


@router.post("/orders/telegram-stars", status_code=201)
def order_stars(data: StarsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return order_out(place_telegram_stars(db, user.id, data.username, data.quantity, data.expected_price))
    except OrderError as e:
        raise _http(e)


@router.post("/orders/telegram-premium", status_code=201)
def order_premium(data: PremiumIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return order_out(place_telegram_premium(db, user.id, data.username, data.months, data.expected_price))
    except OrderError as e:
        raise _http(e)


@router.get("/orders")
def my_orders(page: int = Query(1, ge=1), limit: int = Query(10, ge=1, le=100),
              status: str | None = None, type: str | None = None, q: str | None = Query(None, max_length=64),
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    cond = [Order.user_id == user.id, Order.is_test.is_(False)]
    if status == "processing":
        cond.append(Order.status.in_(("new", "processing")))
    elif status == "refunded":
        cond.append(Order.status.in_(("refunded", "failed")))
    elif status:
        cond.append(Order.status == status)
    if type == "telegram":
        cond.append(Order.product_type.in_(("telegram_stars", "telegram_premium")))
    elif type:
        cond.append(Order.product_type == type)
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(*[c for c in (Order.public_id.ilike(like), Order.title.ilike(like),
                                      matches(Order.public_id, q)) if c is not None]))
    total = db.scalar(select(func.count()).select_from(Order).where(*cond))
    rows = db.scalars(select(Order).where(*cond).order_by(Order.created_at.desc(), Order.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    return {"items": [order_out(o) for o in rows], "total": total, "page": page, "limit": limit}


@router.get("/orders/{public_id}")
def my_order(public_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    o = db.scalar(select(Order).where(Order.public_id == public_id, Order.user_id == user.id,
                                      Order.is_test.is_(False)))
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    stale = o.last_sync_at is None or o.last_sync_at.replace(tzinfo=o.last_sync_at.tzinfo or timezone.utc) \
        < datetime.now(timezone.utc) - timedelta(seconds=10)
    if o.status in ("new", "processing") and not o.needs_review and stale:
        o = sync_order(db, o.id)
    return order_out(o)


def _my_manual(db: Session, user: User, public_id: str) -> Order:
    o = db.scalar(select(Order).where(Order.public_id == public_id, Order.user_id == user.id,
                                      Order.is_test.is_(False)))
    if o is None or o.product_type != "manual":
        raise HTTPException(404, "Заказ не найден")
    if not o.supplier_order_id:
        raise HTTPException(409, "Чат появится, когда заказ примут в работу")
    return o


def _chat_out(r: dict) -> dict:
    msgs = []
    for m in r.get("messages", []):
        who = str(m.get("sender") or "").lower()
        body = m.get("body") or ""
        if not body and (m.get("image_url") or m.get("image_urls")):
            body = "[изображение]"  # images from the operator are not passed on (other site)
        msgs.append({"author": "user" if who in ("partner", "buyer", "client", "customer", "user", "you", "me") else "support",
                     "body": body, "created_at": m.get("created_at")})
    return {"messages": msgs, "read_only": bool(r.get("chat_read_only") or r.get("chat_frozen"))}


@router.get("/orders/{public_id}/chat")
def order_chat(public_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    o = _my_manual(db, user, public_id)
    try:
        return _chat_out(get_supplier().manual_chat(o.supplier_order_id))
    except SupplierError:
        raise HTTPException(502, "Чат временно недоступен, попробуйте через минуту")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@router.post("/orders/{public_id}/chat")
def order_chat_send(public_id: str, data: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    o = _my_manual(db, user, public_id)
    text = data.message.strip()
    if not text:
        raise HTTPException(422, "Напишите сообщение")
    try:
        get_supplier().manual_chat_send(o.supplier_order_id, text)
        return _chat_out(get_supplier().manual_chat(o.supplier_order_id))
    except SupplierError as e:
        raise HTTPException(409 if e.status in (400, 403, 409, 422) else 502,
                            "Чат закрыт для сообщений" if e.status in (400, 403, 409, 422) else "Чат временно недоступен")


@router.get("/balance")
def my_balance(page: int = Query(1, ge=1), limit: int = Query(10, ge=1, le=100),
               kind: str | None = Query(None, pattern="^(credit|debit)$"),
               reason: str | None = Query(None, pattern="^(topup|order|refund|admin)$"),
               q: str | None = Query(None, max_length=64),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    cond = [LedgerEntry.user_id == user.id]
    if kind:
        cond.append(LedgerEntry.kind == kind)
    if reason:
        cond.append(LedgerEntry.reason == reason)
    if q and q.strip():
        like = f"%{q.strip()}%"
        cond.append(or_(*[c for c in (LedgerEntry.ref.ilike(like), LedgerEntry.note.ilike(like),
                                      matches(LedgerEntry.ref, q)) if c is not None]))
    total = db.scalar(select(func.count()).select_from(LedgerEntry).where(*cond))
    rows = db.scalars(select(LedgerEntry).where(*cond)
                      .order_by(LedgerEntry.id.desc()).offset((page - 1) * limit).limit(limit)).all()
    db.refresh(user)
    return {"balance": f"{user.balance:.4f}", "total": total, "page": page, "limit": limit,
            "items": [{"id": e.id, "kind": e.kind, "reason": e.reason, "amount": f"{e.amount:.4f}",
                       "balance_after": f"{e.balance_after:.4f}", "ref": e.ref, "note": e.note,
                       "created_at": e.created_at.isoformat()} for e in rows]}
