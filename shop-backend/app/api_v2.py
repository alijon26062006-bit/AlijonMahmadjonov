"""Public API v2 for partner shops: /api/v2 (Swagger at /api/v2/docs).

The paths, field names and the `{ "ok": true, … }` / `{ "ok": false, "error", "code" }` envelope follow the
common format of reseller APIs for game top-ups, so a shop that already works with that format only changes the
base URL and the key. Prices are ours (with the customer's markup). Supplier names and artwork never appear.

Auth: `X-API-Key: sk_live_…` or `Authorization: Bearer sk_live_…` (keys are created in the cabinet → API).
Test keys (`sk_test_…`) never move money and never reach the supplier.
"""
import base64
import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import ROUND_CEILING, Decimal
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from .apikeys import ApiClient, ApiError, authenticate
from .audit import user_event
from .config import get_settings
from .db import get_db
from .dev_api import REF_RE, TG_RE
from .models import LedgerEntry, Order, Payment, WebhookDelivery
from .money import d, sell_price
from .orders_service import (DuplicateRequest, OrderCtx, OrderError, place_gamekey, place_giftcard, place_manual,
                             place_steam_gift, place_steam_topup, place_telegram_premium, place_telegram_stars,
                             place_topup, sync_order)
from .payments_service import METHOD_INFO, PaymentError, available_methods, create_payment, is_overdue
from .routers import catalog as C
from .routers.orders import INVITE_RE
from .settings_store import markup_for
from .supplier import SupplierError, get_supplier
from .webhooks import check_url, deliver, new_secret, order_public

CODES = {400: "bad_request", 401: "unauthorized", 402: "insufficient_balance", 403: "forbidden", 404: "not_found",
         405: "method_not_allowed", 409: "conflict", 422: "invalid_request", 429: "rate_limited",
         502: "upstream_unavailable", 503: "sales_paused"}

DESCRIPTION = """
JSON API для магазинов-партнёров. Все адреса начинаются с **`/api/v2`**.

**Ключ.** Создайте ключ в личном кабинете → API и передавайте его в заголовке **`X-API-Key: sk_live_…`**
(или `Authorization: Bearer sk_live_…`). Ключ `sk_test_…` — песочница: заказы не списывают деньги.

**Ответы.** Успех — `{"ok": true, …}`. Ошибка — `{"ok": false, "error": "текст", "code": "машинный_код"}`.

**Повтор без двойной покупки.** В запросах на покупку можно передать заголовок `Idempotency-Key`
(любая уникальная строка до 255 символов, например UUID). Повтор с тем же ключом вернёт тот же заказ.

**Цены** — в долларах США, уже с вашей наценкой. Лимит: 60 запросов в минуту на ключ.

Чтобы отправлять запросы прямо отсюда, нажмите **Authorize** и вставьте ключ.
Подробное руководство с примерами на cURL, PHP, Python и JavaScript — на странице [/docs](/docs).
"""

TAGS = [
    {"name": "Account", "description": "Аккаунт, баланс, история операций, вебхук"},
    {"name": "Orders", "description": "Ваши заказы"},
    {"name": "Payment", "description": "Пополнение баланса"},
    {"name": "Top-up", "description": "Пополнение игр по ID игрока"},
    {"name": "Telegram", "description": "Telegram Stars и Premium"},
    {"name": "Gift cards", "description": "Подарочные карты (коды)"},
    {"name": "Game keys", "description": "Ключи игр"},
    {"name": "Steam Top-up", "description": "Пополнение кошелька Steam"},
    {"name": "Steam Gifts", "description": "Игры Steam подарком"},
    {"name": "Manual services", "description": "Ручные услуги с чатом исполнителя"},
]


class V2Error(HTTPException):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(status, message, headers)
        self.code = code


def ok(**kw) -> dict:
    return {"ok": True, **kw}


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


def _cat(fn, *a):
    """Catalog helpers raise HTTPException with Russian texts; keep them, add a code."""
    try:
        return fn(*a)
    except SupplierError as e:
        raise C.supplier_http_error(e)


# ---------------- cursor pagination for catalog lists ----------------

def _enc(n: int) -> str:
    return base64.urlsafe_b64encode(f"o:{n}".encode()).decode().rstrip("=")


def _dec(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        n = int(raw.split(":", 1)[1])
        if raw.startswith("o:") and n >= 0:
            return n
    except (ValueError, IndexError, UnicodeDecodeError):
        pass
    raise V2Error(400, "invalid_cursor", "Неверный cursor — возьмите его из meta.next_cursor")


def _page(items: list, limit: int, cursor: str | None) -> tuple[list, dict]:
    start = _dec(cursor)
    chunk = items[start:start + limit]
    nxt = start + limit if start + limit < len(items) else None
    return chunk, {"total": len(items), "limit": limit, "next_cursor": _enc(nxt) if nxt is not None else None,
                   "has_more": nxt is not None}


def _ui(include_ui: str | None) -> bool:
    return str(include_ui or "").lower() in ("1", "true", "yes")


LIMIT = Query(200, ge=1, le=500, description="Сколько записей вернуть (по умолчанию 200, максимум 500)")
CURSOR = Query(None, max_length=64, description="Следующая страница: значение `meta.next_cursor`")
INCLUDE_UI = Query(None, description="`1` — добавить поле `imageurl` (ссылка на обложку на нашем сервере или `null`)")


def _abs(path: str | None) -> str | None:
    return get_settings().public_base_url.rstrip("/") + path if path else None


def _imgs(include_ui: str | None, load_list, item_id: str, **extra) -> dict:
    """`imageurl` of one catalogue entry (looked up in the cached list) when include_ui is on."""
    if not _ui(include_ui):
        return {}
    try:
        img = next((i.get("image") for i in load_list()["items"] if i["id"] == item_id), None)
    except Exception:  # the list is only needed for the picture: never fail the request over it
        img = None
    return {**extra, "imageurl": _abs(img)}
IDEM = Header(None, alias="Idempotency-Key", max_length=255,
              description="Необязательно. Уникальная строка на одну покупку (например UUID). Повтор с тем же ключом вернёт тот же заказ, а не создаст второй.")


# ---------------- request bodies (field names as in the common format) ----------------

class TopupOrderIn(BaseModel):
    category_id: str = Field(min_length=1, max_length=128, description="`category_id` из GET /topups")
    offer_id: str = Field(min_length=1, max_length=128, description="`offer_id` из GET /topups/offers")
    fields: dict[str, str] = Field(default_factory=dict, description="Данные игрока: ключи из `fields[].key`")
    expected_price: Decimal | None = Field(default=None, ge=0, description="Необязательно: отказ, если цена изменилась")


class ValidateIn(BaseModel):
    category_id: str = Field(min_length=1, max_length=128)
    fields: dict[str, str] = Field(min_length=1)


class StarsBuyIn(BaseModel):
    telegram_username: str = Field(min_length=1, max_length=40, description="Имя в Telegram, можно с @")
    quantity: int = Field(ge=1, le=1_000_000)
    expected_price: Decimal | None = Field(default=None, ge=0)


class PremiumBuyIn(BaseModel):
    telegram_username: str = Field(min_length=1, max_length=40)
    months: Literal[3, 6, 12]
    expected_price: Decimal | None = Field(default=None, ge=0)


class GiftCardOrderIn(BaseModel):
    category_id: str = Field(min_length=1, max_length=128)
    card_id: str = Field(min_length=1, max_length=128)
    quantity: int = Field(1, ge=1, le=100)
    expected_price: Decimal | None = Field(default=None, ge=0, description="За все коды вместе")


class GameKeyOrderIn(BaseModel):
    game_id: str = Field(min_length=1, max_length=128)
    key_id: str = Field(min_length=1, max_length=128)
    quantity: int = Field(1, ge=1, le=100)
    expected_price: Decimal | None = Field(default=None, ge=0, description="За все ключи вместе")


class SteamLoginIn(BaseModel):
    steamLogin: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")


class SteamOrderIn(BaseModel):
    steamLogin: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    currency: Literal["USD", "RUB", "UAH", "KZT"]
    amount: Decimal = Field(gt=0, le=10_000_000, description="USD — до 2 знаков после точки, остальные — до 4")
    expected_price: Decimal | None = Field(default=None, ge=0)


class SteamGiftOrderIn(BaseModel):
    invite_url: str = Field(max_length=200, description="Ссылка-приглашение в друзья https://s.team/p/…")
    sub_id: int = Field(gt=0)
    app_id: int = Field(gt=0)
    region: str = Field(min_length=1, max_length=16)
    expected_price: Decimal | None = Field(default=None, ge=0)


class ManualOrderIn(BaseModel):
    manual_service_id: str = Field(min_length=1, max_length=128)
    product_id: str = Field(min_length=1, max_length=128)
    fields: dict[str, str] = Field(default_factory=dict)
    expected_price: Decimal | None = Field(default=None, ge=0)


class WebhookIn(BaseModel):
    url: str = Field(max_length=500, description="https-адрес вашего сервера")
    enabled: bool = True


class PaymentIn(BaseModel):
    method: str = Field(max_length=16, description="Код из GET /payments/methods: `usdt` (= `trc20`) или `bybit_uid`")
    amount: Decimal = Field(gt=0, description="Сумма в долларах, до 2 знаков после точки")


class DirectPaymentIn(BaseModel):
    network: str = Field(max_length=16, description="Код из GET /payments/direct/networks")
    amount: Decimal = Field(gt=0)


# ---------------- app ----------------

def create_v2_app() -> FastAPI:
    app = FastAPI(title="Partner API", version="2.0", description=DESCRIPTION, openapi_tags=TAGS,
                  docs_url="/docs", redoc_url=None, openapi_url="/openapi.json",
                  swagger_ui_parameters={"docExpansion": "none", "filter": True, "persistAuthorization": True,
                                         "defaultModelsExpandDepth": -1})

    def _err(status: int, message: str, code: str | None, headers=None, **extra):
        body = {"ok": False, "error": message, "code": code or CODES.get(status, "error"), **extra}
        if status == 403:
            body.setdefault("blockReason", None)
        return JSONResponse(body, status_code=status, headers=headers)

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException):
        return _err(exc.status_code, str(exc.detail), getattr(exc, "code", None), getattr(exc, "headers", None))

    @app.exception_handler(StarletteHTTPException)
    async def _starlette(request: Request, exc: StarletteHTTPException):
        return _err(exc.status_code, str(exc.detail), None)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errs = [{"field": ".".join(str(p) for p in e.get("loc", [])[1:]),
                 "message": str(e.get("msg", "")).replace("Value error, ", "")} for e in exc.errors()]
        first = errs[0] if errs else {"field": "", "message": ""}
        msg = f"Неверное поле {first['field']}: {first['message']}" if first["field"] else "Неверные данные запроса"
        return _err(400, msg, "invalid_request", details=errs)

    def client(request: Request, db: Session = Depends(get_db)) -> ApiClient:
        return authenticate(request, db)

    def mk(c: ApiClient, db: Session) -> Decimal:
        return markup_for(db, c.user.id)

    # ---------- idempotent order placing ----------

    def _ref(key: str | None) -> str | None:
        if key is None or not key.strip():
            return None
        key = key.strip()
        return key if REF_RE.match(key) else "h_" + hashlib.sha256(key.encode()).hexdigest()[:62]

    def _existing(db: Session, c: ApiClient, ref: str) -> Order | None:
        return db.scalar(select(Order).where(Order.user_id == c.user.id, Order.is_test.is_(c.is_test),
                                             Order.client_ref == ref))

    def _replay(o: Order, body_hash: str, response: Response, status: int) -> Order:
        if o.client_body_hash and o.client_body_hash != body_hash:
            raise V2Error(409, "idempotency_conflict", "Этот Idempotency-Key уже использован для другой покупки")
        response.status_code = status
        response.headers["Idempotent-Replayed"] = "true"
        return o

    def place(db: Session, c: ApiClient, key: str | None, data: BaseModel, kind: str, response: Response,
              status: int, fn) -> Order:
        ref = _ref(key)
        body_hash = hashlib.sha256(json.dumps({"kind": kind, **data.model_dump(mode="json")},
                                              sort_keys=True).encode()).hexdigest()
        if ref:
            old = _existing(db, c, ref)
            if old is not None:
                return _replay(old, body_hash, response, 200)
        ctx = OrderCtx(source="api", is_test=c.is_test, client_ref=ref, body_hash=body_hash if ref else None)
        try:
            o = fn(ctx)
        except DuplicateRequest:
            return _replay(_existing(db, c, ref), body_hash, response, 200)
        except OrderError as e:
            raise V2Error(e.status, e.code, str(e))
        response.status_code = status
        return o

    def order_v2(o: Order) -> dict:
        return {**order_public(o), "price_usd": f"{o.price:.2f}"}

    # ================= Account =================

    @app.get("/me", tags=["Account"], summary="Профиль аккаунта")
    def me(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Аккаунт, к которому привязан ключ, и итоги по выполненным заказам."""
        u = c.user
        db.refresh(u)
        spent, n = db.execute(select(func.coalesce(func.sum(Order.price), 0), func.count())
                              .where(Order.user_id == u.id, Order.is_test.is_(False),
                                     Order.status == "completed")).one()
        return ok(login=u.username, email=u.email, plan="standard", planExpiresAt=None, planAutoRenew=False,
                  subscriptionActive=True, summary={"totalSpent": f"{d(spent):.4f}", "totalOrders": int(n)},
                  balance=f"{u.balance:.4f}", currency="USD", mode="test" if c.is_test else "live",
                  createdAt=_iso(u.created_at), lastActiveAt=_iso(c.key.last_used_at))

    @app.get("/balance", tags=["Account"], summary="Баланс")
    def balance(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Баланс в долларах, 4 знака после точки. С тестовым ключом — тот же настоящий баланс (он не меняется)."""
        db.refresh(c.user)
        return ok(balance=f"{c.user.balance:.4f}", currency="USD")

    def tx_out(e: LedgerEntry) -> dict:
        amt = d(e.amount)
        before = d(e.balance_after) - amt if e.kind == "credit" else d(e.balance_after) + amt
        return {"id": str(e.id), "type": e.kind, "status": "completed", "amount": f"{amt:.4f}",
                "balanceBefore": f"{before:.4f}", "balanceAfter": f"{d(e.balance_after):.4f}", "note": e.note,
                "reason": e.reason, "order_id": e.ref if e.reason in ("order", "refund") else None,
                "createdAt": _iso(e.created_at)}

    @app.get("/transactions", tags=["Account"], summary="История баланса")
    def transactions(page: int = Query(1, ge=1), limit: int = Query(50, ge=1, le=100),
                     c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Все движения денег: пополнения (`credit`), покупки (`debit`), возвраты. Новые сверху."""
        cond = [LedgerEntry.user_id == c.user.id]
        total = db.scalar(select(func.count()).select_from(LedgerEntry).where(*cond))
        rows = db.scalars(select(LedgerEntry).where(*cond).order_by(LedgerEntry.id.desc())
                          .offset((page - 1) * limit).limit(limit)).all()
        return ok(items=[tx_out(e) for e in rows], total=total, page=page, limit=limit)

    @app.get("/transactions/{transactionId}", tags=["Account"], summary="Одна операция")
    def transaction(transactionId: str, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        if not transactionId.isdigit():
            raise V2Error(400, "bad_request", "transactionId — число из поля id")
        e = db.get(LedgerEntry, int(transactionId))
        if e is None or e.user_id != c.user.id:
            raise V2Error(404, "not_found", "Операция не найдена")
        return ok(transaction=tx_out(e))

    # ---------- webhook ----------

    def wh_out(c: ApiClient, db: Session) -> dict | None:
        u = c.user
        if not u.webhook_url:
            return None
        rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.user_id == u.id, WebhookDelivery.event != "ping")
                          .order_by(WebhookDelivery.id.desc()).limit(20)).all()
        fails = 0
        for r in rows:
            if r.status == "sent":
                break
            if r.status == "failed" or r.last_error:
                fails += 1
        last_ok = next((r for r in rows if r.status == "sent"), None)
        last_bad = next((r for r in rows if r.last_error), None)
        return {"url": u.webhook_url, "secret": u.webhook_secret, "enabled": True, "consecutive_failures": fails,
                "last_success_at": _iso(last_ok.created_at) if last_ok else None,
                "last_failure_at": _iso(last_bad.created_at) if last_bad else None,
                "last_failure_reason": last_bad.last_error if last_bad else None,
                "events": ["order.completed", "order.refunded"]}

    @app.get("/account/webhook", tags=["Account"], summary="Настройки вебхука")
    def webhook_get(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """`webhook: null` — адрес не задан."""
        return ok(webhook=wh_out(c, db))

    @app.put("/account/webhook", tags=["Account"], summary="Задать адрес вебхука")
    def webhook_put(data: WebhookIn, request: Request, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """При первом сохранении создаётся секрет для подписи. `enabled: false` — то же, что удалить адрес."""
        u = c.user
        url = data.url.strip() if data.enabled else ""
        if url:
            err = check_url(url)
            if err:
                raise V2Error(400, "invalid_url", err)
        u.webhook_url = url or None
        if url and not u.webhook_secret:
            u.webhook_secret = new_secret()
        user_event(db, request, u.id, "webhook_changed", url=u.webhook_url, via="api")
        db.commit()
        return ok(webhook=wh_out(c, db))

    @app.delete("/account/webhook", tags=["Account"], summary="Удалить вебхук")
    def webhook_delete(request: Request, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        c.user.webhook_url = None
        user_event(db, request, c.user.id, "webhook_changed", url=None, via="api")
        db.commit()
        return ok()

    @app.post("/account/webhook/secret/regenerate", tags=["Account"], summary="Новый секрет подписи")
    def webhook_secret(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Старый секрет перестаёт работать сразу."""
        if not c.user.webhook_url:
            raise V2Error(404, "not_found", "Сначала задайте адрес вебхука")
        c.user.webhook_secret = new_secret()
        db.commit()
        return ok(secret=c.user.webhook_secret)

    @app.post("/account/webhook/test", tags=["Account"], summary="Отправить тестовое событие")
    def webhook_test(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Одно событие `ping` сразу, без повторов. Ответ: дошло ли (ваш сервер ответил 2xx)."""
        if not c.user.webhook_url:
            raise V2Error(400, "not_configured", "Сначала задайте адрес вебхука")
        dl = WebhookDelivery(user_id=c.user.id, event="ping", payload={"event": "ping", "data": {"message": "test"}})
        db.add(dl)
        db.commit()
        good = deliver(db, dl)
        m = re.search(r"HTTP (\d{3})", dl.last_error or "")
        return {"ok": good, "status": 200 if good else (int(m.group(1)) if m else None), "error": dl.last_error}

    @app.get("/account/webhook/deliveries", tags=["Account"], summary="Последние 50 отправок")
    def webhook_deliveries(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.user_id == c.user.id)
                          .order_by(WebhookDelivery.id.desc()).limit(50)).all()
        out = []
        for r in rows:
            m = re.search(r"HTTP (\d{3})", r.last_error or "")
            out.append({"id": str(r.id), "event": r.event, "event_id": f"evt_{r.id}", "attempt": r.attempts,
                        "status": r.status, "response_status": int(m.group(1)) if m else (200 if r.status == "sent" else None),
                        "error": r.last_error, "created_at": _iso(r.created_at),
                        "next_retry_at": _iso(r.next_try_at) if r.status == "pending" else None})
        return ok(deliveries=out)

    # ================= Orders =================

    def _fresh(db: Session, o: Order) -> Order:
        last = o.last_sync_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if o.status in ("new", "processing") and not o.needs_review and (
                last is None or (datetime.now(timezone.utc) - last).total_seconds() > 10):
            o = sync_order(db, o.id)
        return o

    @app.get("/orders", tags=["Orders"], summary="Список заказов")
    def orders(page: int = Query(1, ge=1), limit: int = Query(50, ge=1, le=100),
               status: Literal["processing", "completed", "refunded"] | None = Query(None),
               c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Новые сверху. Заказы тестового ключа видны только с тестовым ключом."""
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
        return ok(items=[order_v2(o) for o in rows], total=total, page=page, limit=limit)

    @app.get("/orders/by-key/{idempotencyKey}", tags=["Orders"], summary="Найти заказ по Idempotency-Key")
    def order_by_key(idempotencyKey: str, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Если ответ на покупку не дошёл (обрыв связи) — найдите заказ по своему ключу и не покупайте второй раз."""
        ref = _ref(idempotencyKey)
        o = _existing(db, c, ref) if ref else None
        if o is None:
            raise V2Error(404, "not_found", "Заказ не найден")
        return ok(order=order_v2(_fresh(db, o)))

    @app.get("/orders/{orderId}", tags=["Orders"], summary="Один заказ")
    def order(orderId: str, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Статус: `processing` → `completed` или `refunded` (деньги вернулись на баланс). Коды карт и ключей — в `delivery`."""
        if len(orderId) > 32:
            raise V2Error(400, "bad_request", "Неверный номер заказа")
        o = db.scalar(select(Order).where(Order.public_id == orderId, Order.user_id == c.user.id,
                                          Order.is_test.is_(c.is_test)))
        if o is None:
            raise V2Error(404, "not_found", "Заказ не найден")
        return ok(order=order_v2(_fresh(db, o)))

    # ================= Payment =================

    def _codes() -> dict[str, str]:
        have = {m["method"] for m in available_methods()}
        out = {}
        if "trc20" in have:
            out["usdt"] = out["trc20"] = "trc20"
        if "bybit_uid" in have:
            out["bybit_uid"] = "bybit_uid"
        return out

    def pay_out(p: Payment) -> dict:
        base = get_settings().public_base_url.rstrip("/")
        status = "expired" if is_overdue(p) else p.status
        info = METHOD_INFO.get(p.method, {})
        return {"id": p.public_id, "network": p.method, "amount": f"{p.amount:.2f}",
                "uniqueAmount": f"{p.expected_amount:.4f}", "address": p.pay_to, "memo": None, "binanceId": None,
                "displayName": info.get("title", p.method), "status": status, "verifyAttempts": 0,
                "paymentUrl": f"{base}/#pay/{p.public_id}", "credited": f"{p.credited:.4f}" if p.credited is not None else None,
                "expiresAt": _iso(p.expires_at), "completedAt": _iso(p.completed_at),
                "cancelledAt": _iso(p.expires_at) if status == "expired" else None, "createdAt": _iso(p.created_at)}

    def _live_only(c: ApiClient):
        if c.is_test:
            raise V2Error(403, "test_key", "Тестовым ключом пополнять баланс нельзя — используйте рабочий ключ")

    def _create(db: Session, c: ApiClient, code: str, amount: Decimal) -> dict:
        _live_only(c)
        method = _codes().get(code.strip().lower())
        if method is None:
            raise V2Error(400, "method_unavailable", "Такого способа нет или он выключен. Смотрите GET /payments/methods")
        try:
            p = create_payment(db, c.user.id, method, amount)
        except PaymentError as e:
            st = 409 if e.status == 429 else 400 if e.status == 422 else e.status
            raise V2Error(st, "too_many_open_payments" if e.status == 429 else "invalid_amount" if e.status == 422
                          else "payment_error", str(e))
        return ok(payment=pay_out(p))

    def _methods() -> list[dict]:
        s = get_settings()
        out = []
        for m in available_methods():
            code = "usdt" if m["method"] == "trc20" else m["method"]
            out.append({"code": code, "label": m["title"], "network": m["network"], "minAmountUsd": float(s.topup_min_usd),
                        "maxAmountUsd": float(s.topup_max_usd), "expiresInMinutes": s.payment_ttl_minutes,
                        "memoRequired": False})
        return out

    @app.get("/payments/methods", tags=["Payment"], summary="Способы пополнения")
    def pay_methods(c: ApiClient = Depends(client)):
        """`usdt` — USDT в сети TRON (TRC20), `bybit_uid` — внутренний перевод Bybit. Пустой список — пополнение выключено."""
        return ok(items=_methods())

    @app.post("/payments/create", tags=["Payment"], status_code=201, summary="Создать счёт на пополнение")
    def pay_create(data: PaymentIn, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """В ответе — `address` и `uniqueAmount`: переведите **ровно** эту сумму (последние цифры — номер счёта),
        тогда баланс пополнится сам. `paymentUrl` — та же оплата на нашем сайте. Только рабочий ключ."""
        return _create(db, c, data.method, data.amount)

    @app.get("/payments/direct/networks", tags=["Payment"], summary="Сети для перевода (то же, что methods)")
    def pay_networks(c: ApiClient = Depends(client)):
        items = [{**m, "code": "trc20" if m["code"] == "usdt" else m["code"]} for m in _methods()]
        return ok(items=items)

    @app.post("/payments/direct", tags=["Payment"], status_code=201, summary="Создать счёт (адрес и точная сумма)")
    def pay_direct(data: DirectPaymentIn, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """То же, что `/payments/create`, отдельного разрешения не нужно."""
        return _create(db, c, data.network, data.amount)

    @app.get("/payments/{paymentId}", tags=["Payment"], summary="Статус счёта")
    def pay_get(paymentId: str, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """`pending` — ждём перевод, `completed` — зачислено, `expired` — время вышло."""
        p = db.scalar(select(Payment).where(Payment.public_id == paymentId[:32], Payment.user_id == c.user.id))
        if p is None:
            raise V2Error(404, "not_found", "Счёт не найден")
        return ok(payment=pay_out(p))

    # ================= Top-up =================

    @app.get("/topups", tags=["Top-up"], summary="Игры и сервисы для пополнения")
    def topups(limit: int = LIMIT, cursor: str | None = CURSOR, include_ui: str | None = INCLUDE_UI,
               c: ApiClient = Depends(client)):
        items = [{"category_id": i["id"], "name": i["name"], **({"note": i["note"]} if i["note"] else {}),
                  **({"imageurl": _abs(i.get("image"))} if _ui(include_ui) else {})} for i in C.topup_list_data()["items"]]
        chunk, meta = _page(items, limit, cursor)
        return ok(kind="topup", items=chunk, meta=meta)

    @app.get("/topups/offers", tags=["Top-up"], summary="Пакеты, цены и поля игрока")
    def topup_offers(category_id: str = Query(..., max_length=128), include_ui: str | None = INCLUDE_UI,
                     c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """`fields` — что спросить у покупателя (Player ID, Zone ID…). Для `type: select` берите значения из `options`."""
        t = C.topup_detail_data(category_id, mk(c, db))
        return ok(kind="topup", category_id=t["id"], name=t["name"], **({"note": t["note"]} if t["note"] else {}),
                  **_imgs(include_ui, C.topup_list_data, category_id),
                  offers=[{"offer_id": o["id"], "name": o["name"], "price_usd": o["price"]} for o in t["offers"]],
                  fields=t["fields"], can_validate_id=t["can_check_id"])

    @app.post("/topups/order", tags=["Top-up"], summary="Купить пополнение")
    def topup_order(data: TopupOrderIn, response: Response, idempotency_key: str | None = IDEM,
                    c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Деньги списываются сразу, заказ `processing`, затем `completed` или `refunded` (с возвратом денег)."""
        o = place(db, c, idempotency_key, data, "topup", response, 200, lambda ctx: place_topup(
            db, c.user.id, data.category_id, data.offer_id, data.fields, data.expected_price, ctx))
        return ok(order=order_v2(o))

    @app.get("/topups/validate-id", tags=["Top-up"], summary="Игры с проверкой ID игрока")
    def validate_games(c: ApiClient = Depends(client)):
        try:
            games = C._validate_games()
        except SupplierError as e:
            raise C.supplier_http_error(e)
        items = [{"category_id": k, "name": g.get("name", ""),
                  "fields": [{"key": f.get("key"), "label": f.get("label"), "type": f.get("type", "text"),
                              "options": f.get("options") or []} for f in g.get("fields") or []]}
                 for k, g in games.items()]
        return ok(kind="topup", items=items)

    @app.post("/topups/validate-id", tags=["Top-up"], summary="Проверить ID игрока до покупки")
    def validate_id(data: ValidateIn, c: ApiClient = Depends(client)):
        """Ответ 422 — ID не удалось подтвердить. 502/503 — проверка временно недоступна (ID при этом может быть верным)."""
        r = C.check_id_data(data.category_id, data.fields)
        if not r.get("supported"):
            raise V2Error(404, "not_supported", "Для этой игры проверка ID недоступна — смотрите GET /topups/validate-id")
        if r.get("message"):
            raise V2Error(422, "id_not_confirmed", r["message"])
        pid = next(iter(data.fields.values()), None)
        return ok(category_id=data.category_id, valid=bool(r.get("valid")), player_name=r.get("player_name"),
                  player_id=pid, region=r.get("region"))

    # ================= Telegram =================

    def _tg_user(v: str) -> str:
        v = v.strip().lstrip("@")
        if not TG_RE.match(v):
            raise V2Error(400, "invalid_username", "Имя в Telegram: 5–32 символа, латиница, цифры и _, начинается с буквы")
        return v

    @app.get("/telegram/stars", tags=["Telegram"], summary="Цена звёзд")
    def tg_stars(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Цена одной звезды в долларах (7 знаков). Итог заказа = цена × количество, округление вверх до цента."""
        raw = C._load("tg_stars", 120, lambda: get_supplier().telegram_stars())
        per = (d(raw["price_per_star"]) * (1 + mk(c, db) / Decimal(100))).quantize(Decimal("0.0000001"), rounding=ROUND_CEILING)
        return ok(kind="telegram_stars", price_per_star=f"{per}", min_amount=int(raw["min_amount"]),
                  max_amount=int(raw["max_amount"]), rates_updated_at=raw.get("rates_updated_at"))

    @app.get("/telegram/premium", tags=["Telegram"], summary="Цены Premium")
    def tg_premium(c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        raw = C._load("tg_premium", 120, lambda: get_supplier().telegram_premium())
        m = mk(c, db)
        return ok(kind="telegram_premium", rates_updated_at=raw.get("rates_updated_at"),
                  plans=[{"months": p["months"], "price_usd": f"{sell_price(p['price_usd'], m):.2f}"} for p in raw.get("plans", [])])

    @app.post("/telegram/stars/buy", tags=["Telegram"], status_code=201, summary="Купить звёзды")
    def tg_stars_buy(data: StarsBuyIn, response: Response, idempotency_key: str | None = IDEM,
                     c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        u = _tg_user(data.telegram_username)
        o = place(db, c, idempotency_key, data, "telegram_stars", response, 201, lambda ctx: place_telegram_stars(
            db, c.user.id, u, data.quantity, data.expected_price, ctx))
        return ok(order=order_v2(o))

    @app.post("/telegram/premium/buy", tags=["Telegram"], status_code=201, summary="Купить Premium")
    def tg_premium_buy(data: PremiumBuyIn, response: Response, idempotency_key: str | None = IDEM,
                       c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        u = _tg_user(data.telegram_username)
        o = place(db, c, idempotency_key, data, "telegram_premium", response, 201, lambda ctx: place_telegram_premium(
            db, c.user.id, u, data.months, data.expected_price, ctx))
        return ok(order=order_v2(o))

    # ================= Gift cards =================

    def _stock(offers: list[dict], id_key: str) -> list[dict]:
        return [{id_key: o["id"], "name": o["name"], "price_usd": o["price"], "stock": o["stock"],
                 "min_order_quantity": o["min"], "max_order_quantity": o["max"]} for o in offers]

    @app.get("/giftcards", tags=["Gift cards"], summary="Бренды подарочных карт")
    def giftcards(limit: int = LIMIT, cursor: str | None = CURSOR, include_ui: str | None = INCLUDE_UI,
                  c: ApiClient = Depends(client)):
        items = [{"category_id": i["id"], "name": i["name"], **({"note": i["note"]} if i["note"] else {}),
                  **({"imageurl": _abs(i.get("image"))} if _ui(include_ui) else {})} for i in C.giftcard_list_data()["items"]]
        chunk, meta = _page(items, limit, cursor)
        return ok(kind="gift_card", items=chunk, meta=meta)

    @app.get("/giftcards/cards", tags=["Gift cards"], summary="Номиналы, цена за код, наличие")
    def giftcard_cards(category_id: str | None = Query(None, max_length=128),
                       card_id: str | None = Query(None, max_length=128, description="Старое имя параметра category_id"),
                       include_ui: str | None = INCLUDE_UI, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        cid = category_id or card_id
        if not cid:
            raise V2Error(400, "bad_request", "Укажите category_id")
        g = C.giftcard_detail_data(cid, mk(c, db))
        return ok(kind="gift_card", category_id=g["id"], name=g["name"], **({"note": g["note"]} if g["note"] else {}),
                  **_imgs(include_ui, C.giftcard_list_data, cid), offers=_stock(g["offers"], "card_id"))

    @app.post("/giftcards/order", tags=["Gift cards"], summary="Купить коды карт")
    def giftcard_order(data: GiftCardOrderIn, response: Response, idempotency_key: str | None = IDEM,
                       c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Коды приходят в `order.delivery`, когда заказ станет `completed` (обычно сразу)."""
        o = place(db, c, idempotency_key, data, "gift_card", response, 200, lambda ctx: place_giftcard(
            db, c.user.id, data.category_id, data.card_id, data.quantity, data.expected_price, ctx))
        return ok(order=order_v2(o))

    # ================= Game keys =================

    @app.get("/gamekeys", tags=["Game keys"], summary="Игры с ключами")
    def gamekeys(limit: int = LIMIT, cursor: str | None = CURSOR, include_ui: str | None = INCLUDE_UI,
                 c: ApiClient = Depends(client)):
        items = [{"name": i["name"], "game_id": i["id"], "region": i["region"], "platform": i["platform"],
                  "region_restriction": i["region_restriction"],
                  **({"appid": None, "imageurl": _abs(i.get("image"))} if _ui(include_ui) else {})} for i in C.gamekey_list_data()["items"]]
        chunk, meta = _page(items, limit, cursor)
        return ok(kind="game_key", items=chunk, meta=meta)

    @app.get("/gamekeys/keys", tags=["Game keys"], summary="Варианты ключей, цена, наличие")
    def gamekey_keys(game_id: str = Query(..., max_length=128), include_ui: str | None = INCLUDE_UI,
                     c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        g = C.gamekey_detail_data(game_id, mk(c, db))
        return ok(kind="game_key", game_id=g["id"], GameName=g["name"], region=g["region"], platform=g["platform"],
                  region_restriction=g["region_restriction"], **_imgs(include_ui, C.gamekey_list_data, game_id, appid=None),
                  keys=_stock(g["offers"], "key_id"))

    @app.get("/gamekeys/region-restriction", tags=["Game keys"], summary="В каких странах работает ключ")
    def gamekey_regions(game_id: str = Query(..., max_length=128), c: ApiClient = Depends(client)):
        r = C.gamekey_regions_data(game_id)
        return ok(kind="game_key", game_id=game_id, region_type=r["region_type"], has_availability=bool(r["available"]),
                  available=r["available"], unavailable=r["unavailable"])

    @app.post("/gamekeys/order", tags=["Game keys"], summary="Купить ключи")
    def gamekey_order(data: GameKeyOrderIn, response: Response, idempotency_key: str | None = IDEM,
                      c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        o = place(db, c, idempotency_key, data, "game_key", response, 200, lambda ctx: place_gamekey(
            db, c.user.id, data.game_id, data.key_id, data.quantity, data.expected_price, ctx))
        return ok(order=order_v2(o))

    # ================= Steam Top-up =================

    @app.get("/steam-topup/rates", tags=["Steam Top-up"], summary="Курсы валют")
    def steam_rates(c: ApiClient = Depends(client)):
        """Сколько рублей, гривен и тенге в одном долларе. Цену конкретной суммы считает GET /steam-topup/quote."""
        r = C.steam_rates_data()
        return ok(base="USD", rates={k: float(v) for k, v in r["rates"].items()}, updated_at=r["updated_at"])

    @app.get("/steam-topup/quote", tags=["Steam Top-up"], summary="Сколько стоит пополнение")
    def steam_quote(currency: Literal["USD", "RUB", "UAH", "KZT"], amount: Decimal = Query(..., gt=0),
                    c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """`price_usd` — сколько спишется с баланса за пополнение на `amount` в валюте `currency`."""
        q = C.steam_quote_data(currency, amount, mk(c, db))
        return ok(currency=q["currency"], amount=q["amount"], nominal_usd=q["usd"], price_usd=q["price"])

    @app.post("/steam-topup/check-login", tags=["Steam Top-up"], summary="Проверить логин Steam")
    def steam_check(data: SteamLoginIn, c: ApiClient = Depends(client)):
        """`unverified: true` — сервис проверки не ответил; заказ можно оформить, неверный логин вернёт деньги."""
        try:
            r = get_supplier().steam_check_login(data.steamLogin)
        except SupplierError as e:
            raise C.supplier_http_error(e)
        return ok(can_refill=bool(r.get("can_refill")), unverified=bool(r.get("unverified")))

    @app.post("/steam-topup/order", tags=["Steam Top-up"], status_code=201, summary="Пополнить кошелёк Steam")
    def steam_order(data: SteamOrderIn, response: Response, idempotency_key: str | None = IDEM,
                    c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        o = place(db, c, idempotency_key, data, "steam_topup", response, 201, lambda ctx: place_steam_topup(
            db, c.user.id, data.steamLogin, data.currency, data.amount, data.expected_price, ctx))
        return ok(order=order_v2(o))

    # ================= Steam Gifts =================

    @app.get("/steam-gifts/games", tags=["Steam Gifts"], summary="Игры Steam для подарка")
    def steam_gift_games(limit: int | None = Query(None, ge=1, description="Ограничить количество"),
                         c: ApiClient = Depends(client)):
        games = [{"name": g["name"], "appid": int(g["id"])} for g in C.steam_gift_list_data()["items"]]
        out = games[:limit] if limit else games
        return ok(games=out, meta={"total": len(games), "returned": len(out), "truncated": len(out) < len(games)})

    @app.get("/steam-gifts/games/{appid}", tags=["Steam Gifts"], summary="Издания и цены по регионам")
    def steam_gift_game(appid: int, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        if appid <= 0:
            raise V2Error(400, "bad_request", "appid — положительное число")
        g = C.steam_gift_detail_data(appid, mk(c, db))
        return ok(appid=appid, offers=[{"sub_id": int(o["id"]), "name": o["name"], "regions": o["regions"]} for o in g["offers"]])

    @app.post("/steam-gifts/order", tags=["Steam Gifts"], status_code=201, summary="Отправить игру подарком")
    def steam_gift_order(data: SteamGiftOrderIn, response: Response, idempotency_key: str | None = IDEM,
                         c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """Покупатель должен прислать ссылку-приглашение в друзья Steam (Друзья → Добавить друга → ссылка)."""
        inv = data.invite_url.strip()
        if not INVITE_RE.match(inv):
            raise V2Error(400, "invalid_invite_url", "Ссылка-приглашение вида https://s.team/p/xxxx-xxxx")
        inv = inv if inv.startswith("http") else "https://" + inv
        o = place(db, c, idempotency_key, data, "steam_gift", response, 201, lambda ctx: place_steam_gift(
            db, c.user.id, data.app_id, data.sub_id, data.region, inv, data.expected_price, ctx))
        return ok(order=order_v2(o))

    # ================= Manual services =================

    @app.get("/manual-services", tags=["Manual services"], summary="Ручные услуги")
    def manual(include_ui: str | None = INCLUDE_UI, c: ApiClient = Depends(client)):
        return ok(items=[{**{k: v for k, v in i.items() if k != "image"},
                          **({"imageurl": _abs(i.get("image"))} if _ui(include_ui) else {})} for i in C.manual_list_data()["items"]])

    @app.get("/manual-services/{manualServiceId}/offers", tags=["Manual services"], summary="Варианты услуги и цены")
    def manual_offers(manualServiceId: str, include_ui: str | None = INCLUDE_UI,
                      c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        m = C.manual_detail_data(manualServiceId[:128], mk(c, db))
        mlist = C.manual_list_data()["items"]
        kind = next((i["kind"] for i in mlist if i["id"] == m["id"]), "")
        items = [{"id": o["id"], "name": o["name"], "price_usd": o["price"], "delivery_minutes": o["minutes"],
                  **({"note_product": o["note"]} if o["note"] else {})} for o in m["offers"]]
        return ok(manual_service_id=m["id"], category={"id": m["id"], "name": m["name"], "kind": kind, "chat": m["chat"]},
                  items=items, **_imgs(include_ui, lambda: {"items": mlist}, m["id"]), info=m["info"],
                  **({"fields": [{"code": f["key"], "name": f["label"]} for f in m["fields"]]} if m["fields"] else {}))

    @app.post("/manual-services/order", tags=["Manual services"], summary="Заказать ручную услугу")
    def manual_order(data: ManualOrderIn, response: Response, idempotency_key: str | None = IDEM,
                     c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        o = place(db, c, idempotency_key, data, "manual", response, 200, lambda ctx: place_manual(
            db, c.user.id, data.manual_service_id, data.product_id, data.fields, data.expected_price, ctx))
        svc = next((i for i in C.manual_list_data()["items"] if i["id"] == str(data.manual_service_id)), {})
        chat = bool(svc.get("chat"))
        cat_name, _, prod_name = (o.title or "").partition(" • ")
        return ok(order_id=o.public_id, status="created" if o.status in ("new", "processing") else order_public(o)["status"],
                  category_id=data.manual_service_id, category_name=svc.get("name") or cat_name,
                  product_id=data.product_id, product_name=prod_name or o.title, price_usd=f"{o.price:.2f}", deadline_at=None,
                  chat_required=chat, chat_status="not_opened" if chat else "not_required", order=order_v2(o))

    def _manual(db: Session, c: ApiClient, order_id: str) -> Order:
        o = db.scalar(select(Order).where(Order.public_id == order_id[:32], Order.user_id == c.user.id,
                                          Order.is_test.is_(c.is_test)))
        if o is None or o.product_type != "manual":
            raise V2Error(404, "not_found", "Заказ не найден")
        if c.is_test or not o.supplier_order_id:
            raise V2Error(409, "chat_not_ready", "Чат появится, когда заказ примут в работу")
        return o

    def chat_msg(m: dict) -> dict:
        who = str(m.get("sender") or "").lower()
        mine = who in ("partner", "buyer", "client", "customer", "user", "you", "me")
        body = m.get("body") or ("[изображение]" if (m.get("image_url") or m.get("image_urls")) else "")
        return {"sender": "partner" if mine else "support", "body": body, "image_url": None, "image_urls": [],
                "created_at": m.get("created_at")}

    @app.get("/manual-services/orders/{orderId}/chat", tags=["Manual services"], summary="Чат с исполнителем")
    def manual_chat(orderId: str, c: ApiClient = Depends(client), db: Session = Depends(get_db)):
        """`sender`: `partner` — ваши сообщения, `support` — исполнитель."""
        o = _manual(db, c, orderId)
        try:
            r = get_supplier().manual_chat(o.supplier_order_id)
        except SupplierError:
            raise V2Error(502, "upstream_unavailable", "Чат временно недоступен, попробуйте через минуту")
        return ok(chat_frozen=bool(r.get("chat_frozen")), chat_opened=bool(r.get("chat_opened", True)),
                  chat_read_only=bool(r.get("chat_read_only") or r.get("chat_frozen")),
                  messages=[chat_msg(m) for m in r.get("messages", [])])

    @app.post("/manual-services/orders/{orderId}/chat", tags=["Manual services"], summary="Написать исполнителю")
    async def manual_chat_send(orderId: str, request: Request, c: ApiClient = Depends(client),
                               db: Session = Depends(get_db)):
        """Тело: JSON `{"body": "текст"}` или form-data с полем `body`. Картинки не принимаются. До 2000 символов."""
        ctype = request.headers.get("content-type", "")
        raw = await request.body()
        text = ""
        if len(raw) > 64_000:
            raise V2Error(400, "bad_request", "Слишком большое сообщение")
        if "json" in ctype:
            try:
                j = json.loads(raw or b"{}")
                text = str(j.get("body") or j.get("message") or "")
            except (ValueError, AttributeError):
                raise V2Error(400, "bad_request", "Неверный JSON")
        elif "multipart/form-data" in ctype or "urlencoded" in ctype:
            s = raw.decode("utf-8", "replace")
            if "urlencoded" in ctype:
                from urllib.parse import parse_qs
                text = (parse_qs(s).get("body") or [""])[0]
            elif 'name="body"' in s:
                text = s.split('name="body"', 1)[1].split("\r\n\r\n", 1)[-1].split("\r\n--", 1)[0]
        text = text.strip()
        if not text or len(text) > 2000:
            raise V2Error(400, "bad_request", "Сообщение: от 1 до 2000 символов в поле body")
        o = _manual(db, c, orderId)
        try:
            get_supplier().manual_chat_send(o.supplier_order_id, text)
        except SupplierError as e:
            closed = e.status in (400, 403, 409, 422)
            raise V2Error(409 if closed else 502, "chat_closed" if closed else "upstream_unavailable",
                          "Чат закрыт для сообщений" if closed else "Чат временно недоступен")
        return ok(message={"sender": "partner", "body": text, "image_url": None, "image_urls": [],
                           "created_at": datetime.now(timezone.utc).isoformat()})

    def openapi_schema():
        """Swagger: an «Authorize» button for X-API-Key and our real error shape instead of FastAPI's 422."""
        if app.openapi_schema:
            return app.openapi_schema
        from fastapi.openapi.utils import get_openapi
        spec = get_openapi(title=app.title, version=app.version, description=app.description,
                           routes=app.routes, tags=TAGS, servers=app.servers or [{"url": "/api/v2"}])
        comps = spec.setdefault("components", {})
        comps.setdefault("securitySchemes", {})["ApiKey"] = {
            "type": "apiKey", "in": "header", "name": "X-API-Key",
            "description": "Ключ из личного кабинета: sk_live_… или sk_test_…"}
        comps.setdefault("schemas", {})["Error"] = {
            "type": "object", "required": ["ok", "error", "code"],
            "properties": {"ok": {"type": "boolean", "example": False},
                           "error": {"type": "string", "example": "Недостаточно средств на балансе. Пополните баланс."},
                           "code": {"type": "string", "example": "insufficient_balance"}}}
        for name in ("HTTPValidationError", "ValidationError"):
            comps["schemas"].pop(name, None)
        err = {"description": "Ошибка: смотрите поле code",
               "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}}
        for ops in spec.get("paths", {}).values():
            for op in ops.values():
                op["security"] = [{"ApiKey": []}]
                rs = op.setdefault("responses", {})
                rs.pop("422", None)
                rs.setdefault("400", err)
                rs.setdefault("401", {"description": "Нет ключа или ключ неверный", **{k: v for k, v in err.items() if k == "content"}})
        app.openapi_schema = spec
        return spec

    app.openapi = openapi_schema
    return app
