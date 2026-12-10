"""Public API for developers / resellers: /api/v1 (own docs at /api/v1/docs).

Auth: header `X-API-Key: sk_live_…` (or `Authorization: Bearer sk_live_…`).
Test keys (`sk_test_…`) work the same way but never move money and never reach the supplier.
Errors always look like {"error": {"code": "...", "message": "..."}}.
"""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .apikeys import ApiClient, ApiError, authenticate
from .db import get_db
from .models import LedgerEntry, Order
from .orders_service import (DuplicateRequest, OrderCtx, OrderError, place_telegram_premium,
                             place_telegram_stars, place_topup, sync_order)
from .routers.catalog import check_id_data, telegram_data, topup_detail_data, topup_list_data
from .settings_store import markup_for
from .webhooks import order_public

REF_RE = re.compile(r"^[A-Za-z0-9_.:\-]{8,64}$")
TG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")
CODES = {400: "bad_request", 401: "unauthorized", 402: "insufficient_balance", 403: "forbidden", 404: "not_found",
         405: "method_not_allowed", 409: "conflict", 422: "invalid_request", 429: "rate_limited",
         502: "upstream_unavailable", 503: "sales_paused"}

DESCRIPTION = """
**Авторизация / Auth:** заголовок `X-API-Key: sk_live_…`. Ключ создаётся в личном кабинете → API.

**Тестовый режим / Sandbox:** ключ `sk_test_…` — заказы не списывают деньги и не отправляются в работу;
через несколько секунд становятся `completed`. Если в данных заказа есть слово `test_fail` — `refunded`.

**Повтор запроса / Idempotency:** `POST /orders` требует заголовок `Idempotency-Key` (8–64 символа,
ваш уникальный номер запроса). Повтор с тем же ключом вернёт тот же заказ, второй заказ не создастся.

**Ошибки / Errors:** `{"error": {"code": "insufficient_balance", "message": "..."}}`.

**Вебхуки / Webhooks:** POST на ваш https-адрес при `order.completed` и `order.refunded`. Подпись:
`X-Webhook-Signature: sha256=HMAC_SHA256(secret, "{X-Webhook-Timestamp}.{body}")`.

Цены в USD. Лимит: 60 запросов в минуту на ключ.
"""


def client(request: Request, db: Session = Depends(get_db)) -> ApiClient:
    return authenticate(request, db)


# ---------------- request models ----------------

class TopupOrder(BaseModel):
    type: Literal["topup"]
    category_id: str = Field(min_length=1, max_length=128)
    offer_id: str = Field(min_length=1, max_length=128)
    fields: dict[str, str] = Field(default_factory=dict, description="Player ID, Zone ID… (see catalog fields)")
    expected_price: Decimal | None = Field(default=None, ge=0, description="Reject if the price is different")


class TgOrder(BaseModel):
    username: str = Field(description="Telegram username without @")
    expected_price: Decimal | None = Field(default=None, ge=0)

    @field_validator("username")
    @classmethod
    def _u(cls, v: str) -> str:
        v = v.strip().lstrip("@")
        if not TG_RE.match(v):
            raise ValueError("Telegram username: 5–32 chars, latin letters, digits and _, starts with a letter")
        return v


class StarsOrder(TgOrder):
    type: Literal["telegram_stars"]
    quantity: int = Field(ge=1, le=1_000_000)


class PremiumOrder(TgOrder):
    type: Literal["telegram_premium"]
    months: int


OrderIn = Annotated[TopupOrder | StarsOrder | PremiumOrder, Field(discriminator="type")]


class CheckIdIn(BaseModel):
    fields: dict[str, str] = Field(min_length=1)


# ---------------- app ----------------

def create_dev_app() -> FastAPI:
    app = FastAPI(title="Developer API", version="1.0", description=DESCRIPTION, docs_url="/docs",
                  redoc_url="/redoc", openapi_url="/openapi.json")

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException):
        code = getattr(exc, "code", None) or CODES.get(exc.status_code, "error")
        return JSONResponse({"error": {"code": code, "message": str(exc.detail)}}, status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errs = [{"field": ".".join(str(p) for p in e.get("loc", [])[1:]), "message": e.get("msg")}
                for e in exc.errors()]
        return JSONResponse({"error": {"code": "invalid_request", "message": "Неверные данные запроса",
                                       "details": errs}}, status_code=422)

    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(StarletteHTTPException)
    async def _starlette(request: Request, exc: StarletteHTTPException):
        return JSONResponse({"error": {"code": CODES.get(exc.status_code, "error"), "message": str(exc.detail)}},
                            status_code=exc.status_code)

    @app.get("/me", tags=["account"], summary="Account and balance")
    def me(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        db.refresh(c.user)
        return {"user_id": c.user.id, "username": c.user.username, "balance": f"{c.user.balance:.2f}",
                "currency": "USD", "mode": "test" if c.is_test else "live"}

    @app.get("/catalog/topups", tags=["catalog"], summary="Games and services for top-up")
    def topups(c: ApiClient = Depends(client)):
        return topup_list_data()

    @app.get("/catalog/topups/{category_id}", tags=["catalog"], summary="Packages, prices and required fields")
    def topup(category_id: str, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        return topup_detail_data(category_id, markup_for(db, c.user.id))

    @app.post("/catalog/topups/{category_id}/check-id", tags=["catalog"], summary="Check a player ID")
    def check_id(category_id: str, data: CheckIdIn, c: ApiClient = Depends(client)):
        return check_id_data(category_id, data.fields)

    @app.get("/catalog/telegram", tags=["catalog"], summary="Telegram Stars and Premium prices")
    def telegram(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        return telegram_data(markup_for(db, c.user.id))

    def _existing(db: Session, c: ApiClient, ref: str) -> Order | None:
        return db.scalar(select(Order).where(Order.user_id == c.user.id, Order.is_test.is_(c.is_test),
                                             Order.client_ref == ref))

    def _replay(o: Order, body_hash: str, response: Response) -> dict:
        if o.client_body_hash and o.client_body_hash != body_hash:
            raise ApiError(409, "idempotency_conflict",
                           "Этот Idempotency-Key уже использован для другого заказа")
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
        return order_public(o)

    @app.post("/orders", tags=["orders"], status_code=201, summary="Create an order (pays from balance)")
    def create_order(data: OrderIn, response: Response,
                     idempotency_key: str = Header(..., alias="Idempotency-Key",
                                                   description="Your unique request id, 8–64 chars"),
                     c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        ref = idempotency_key.strip()
        if not REF_RE.match(ref):
            raise ApiError(422, "invalid_request", "Idempotency-Key: 8–64 символа: буквы, цифры, _ . : -")
        body_hash = hashlib.sha256(json.dumps(data.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
        old = _existing(db, c, ref)
        if old is not None:
            return _replay(old, body_hash, response)
        ctx = OrderCtx(source="api", is_test=c.is_test, client_ref=ref, body_hash=body_hash)
        try:
            if isinstance(data, TopupOrder):
                o = place_topup(db, c.user.id, data.category_id, data.offer_id, data.fields, data.expected_price, ctx)
            elif isinstance(data, StarsOrder):
                o = place_telegram_stars(db, c.user.id, data.username, data.quantity, data.expected_price, ctx)
            else:
                o = place_telegram_premium(db, c.user.id, data.username, data.months, data.expected_price, ctx)
        except DuplicateRequest:
            old = _existing(db, c, ref)
            return _replay(old, body_hash, response)
        except OrderError as e:
            raise ApiError(e.status, e.code, str(e))
        return order_public(o)

    @app.get("/orders", tags=["orders"], summary="Your orders (newest first)")
    def orders(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100),
               status: Literal["processing", "completed", "refunded"] | None = None,
               c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        cond = [Order.user_id == c.user.id, Order.is_test.is_(c.is_test)]
        if status == "processing":
            cond.append(Order.status.in_(("new", "processing")))
        elif status == "refunded":
            cond.append(Order.status.in_(("refunded", "failed")))
        elif status:
            cond.append(Order.status == status)
        total = db.scalar(select(func.count()).select_from(Order).where(*cond))
        rows = db.scalars(select(Order).where(*cond).order_by(Order.id.desc())
                          .offset((page - 1) * limit).limit(limit)).all()
        return {"items": [order_public(o) for o in rows], "total": total, "page": page, "limit": limit}

    def _fresh(db: Session, o: Order) -> Order:
        """Ask the supplier for news, but not more often than every 10 s per order (clients poll a lot)."""
        last = o.last_sync_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        stale = last is None or last < datetime.now(timezone.utc) - timedelta(seconds=10)
        if o.status in ("new", "processing") and not o.needs_review and stale:
            o = sync_order(db, o.id)
        return o

    @app.get("/orders/by-ref/{client_ref}", tags=["orders"], summary="Find an order by your Idempotency-Key")
    def order_by_ref(client_ref: str, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        o = _existing(db, c, client_ref)
        if o is None:
            raise ApiError(404, "not_found", "Заказ не найден")
        return order_public(_fresh(db, o))

    @app.get("/orders/{order_id}", tags=["orders"], summary="One order")
    def order(order_id: str, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        o = db.scalar(select(Order).where(Order.public_id == order_id, Order.user_id == c.user.id,
                                          Order.is_test.is_(c.is_test)))
        if o is None:
            raise ApiError(404, "not_found", "Заказ не найден")
        return order_public(_fresh(db, o))

    @app.get("/balance/transactions", tags=["account"], summary="Balance history (live money only)")
    def transactions(page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100),
                     c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        cond = [LedgerEntry.user_id == c.user.id]
        total = db.scalar(select(func.count()).select_from(LedgerEntry).where(*cond))
        rows = db.scalars(select(LedgerEntry).where(*cond).order_by(LedgerEntry.id.desc())
                          .offset((page - 1) * limit).limit(limit)).all()
        return {"items": [{"id": e.id, "type": e.kind, "reason": e.reason, "amount": f"{e.amount:.4f}",
                           "balance_after": f"{e.balance_after:.4f}", "order_id": e.ref if e.reason in
                           ("order", "refund") else None, "created_at": e.created_at.isoformat()} for e in rows],
                "total": total, "page": page, "limit": limit}

    return app
