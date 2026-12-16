"""HTTP API для сайтов и ботов магазинов, страница оплаты и документация.

    /api/v1/...      — API по ключу продавца (Authorization: Bearer dcp_…)
    /pay/<token>     — веб-страница оплаты для покупателя
    /docs            — документация, /openapi.json — описание для программ

Всё на aiohttp (он уже стоит вместе с aiogram). Работает в том же процессе,
что и бот, и пишет в ту же базу.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from html import escape
from pathlib import Path
from typing import Any

from aiohttp import web

from dcpay.amounts import NoFreeAmount, format_amount

from . import billing, db
from .objects import (Links, event_object, invoice_object, merchant_object, payment_object,
                      receipt_object)
from .webhooks import Webhooks, url_problem

WEB_DIR = Path(__file__).resolve().parent / "web"
API_VERSION = "1.0"

RATE_PER_SECOND = 20
RATE_BURST = 60
MAX_BODY = 32 * 1024
MAX_RECEIPT = 5 * 1024 * 1024    # чек: фото или PDF до 5 МБ
MAX_PENDING_RECEIPTS = 3         # непроверенных чеков на один счёт
MAX_METADATA = 4000          # байт JSON
LIFETIME_RANGE = (5, 1440)   # минут
STATUSES = ("open", "paid", "expired", "cancelled")
ORDER_RE = re.compile(r"^[\w\-.:/#@ ]{1,64}$")


@dataclass
class Deps:
    conn: sqlite3.Connection
    links: Links
    webhooks: Webhooks | None = None
    max_amount: int = 50_000_00
    allow_private_webhooks: bool = False
    clock: Callable[[], datetime] = db.utcnow
    buckets: dict[int, tuple[float, float]] = field(default_factory=dict)


DEPS = web.AppKey("deps", Deps)
# Сказать покупателю в Telegram, что счёт отменили (задаёт бот).
ON_CANCEL = web.AppKey("on_cancel", Callable)
# Отправить чек продавцу в бот с кнопками «принять / отклонить» (задаёт бот).
# async (invoice, data, filename, is_pdf) -> id чека или None, если не дошёл.
ON_RECEIPT = web.AppKey("on_receipt", Callable)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def error_response(status: int, code: str, message: str, **extra: Any) -> web.Response:
    body = {"error": {"code": code, "message": message, **extra}}
    headers = {"Retry-After": str(extra["retry_after"])} if "retry_after" in extra else None
    return web.json_response(body, status=status, headers=headers, dumps=_dumps)


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def ok(data: Any, status: int = 200) -> web.Response:
    return web.json_response(data, status=status, dumps=_dumps)


@web.middleware
async def api_errors(request: web.Request, handler: Callable) -> web.StreamResponse:
    try:
        resp = await handler(request)
    except ApiError as exc:
        return error_response(exc.status, exc.code, exc.message, **exc.extra)
    except web.HTTPException as exc:
        if not request.path.startswith("/api/"):
            raise
        codes = {404: ("not_found", "Нет такого адреса API. Список — в документации: /docs"),
                 405: ("method_not_allowed", "Этот метод здесь не поддерживается."),
                 413: ("body_too_large", "Слишком большой запрос.")}
        code, msg = codes.get(exc.status, ("http_error", exc.reason))
        return error_response(exc.status, code, msg)
    if request.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
        resp.headers["X-DCPay-Api-Version"] = API_VERSION
    return resp


# ── доступ ──────────────────────────────────────────────────────────────────

def _key_from(request: web.Request) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth[:7].lower() == "bearer ":
        return auth[7:].strip()
    return request.headers.get("X-Api-Key", "").strip() or None


def _rate_limit(deps: Deps, merchant_id: int) -> None:
    now = time.monotonic()
    tokens, last = deps.buckets.get(merchant_id, (float(RATE_BURST), now))
    tokens = min(RATE_BURST, tokens + (now - last) * RATE_PER_SECOND)
    if tokens < 1:
        raise ApiError(429, "rate_limited", "Слишком много запросов. Подождите секунду.", retry_after=1)
    deps.buckets[merchant_id] = (tokens - 1, now)


def shop(request: web.Request) -> dict:
    """Продавец по ключу из запроса или ошибка 401/403."""
    deps = request.app[DEPS]
    key = _key_from(request)
    if not key:
        raise ApiError(401, "unauthorized",
                       "Нужен ключ API: заголовок «Authorization: Bearer dcp_…». "
                       "Ключ выдаёт бот: ⚙️ Настройки → 🔑 API.")
    merchant = db.key_owner(deps.conn, key, deps.clock())
    if merchant is None:
        raise ApiError(401, "invalid_api_key", "Ключ API неверный или отключён. Создайте новый в боте.")
    if merchant["blocked"]:
        raise ApiError(403, "shop_blocked", "Магазин заблокирован. Напишите в поддержку.")
    _rate_limit(deps, merchant["id"])
    return merchant


# ── разбор входных данных ───────────────────────────────────────────────────

async def body_of(request: web.Request) -> dict[str, Any]:
    if not request.body_exists:
        return {}
    if (request.content_length or 0) > MAX_BODY:
        raise ApiError(413, "body_too_large", "Слишком большой запрос.")
    ctype = request.content_type
    if ctype in ("application/x-www-form-urlencoded", "multipart/form-data"):
        return dict(await request.post())
    try:
        data = await request.json(loads=json.loads)
    except (ValueError, UnicodeDecodeError):
        raise ApiError(400, "invalid_json", "Тело запроса — не JSON.") from None
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_json", "Нужен JSON-объект: {\"amount\": \"50\"}.")
    return data


def parse_amount(data: dict[str, Any], max_amount: int) -> int:
    if data.get("amount_dirams") not in (None, ""):
        raw = data["amount_dirams"]
        if isinstance(raw, bool) or not str(raw).isdigit():
            raise ApiError(400, "invalid_amount", "amount_dirams — целое число дирамов: 5000 = 50.00 TJS.",
                           param="amount_dirams")
        dirams = int(raw)
    else:
        raw = data.get("amount")
        if raw is None or raw == "" or isinstance(raw, bool):
            raise ApiError(400, "amount_required", "Укажите сумму: \"amount\": \"50.00\".", param="amount")
        try:
            value = Decimal(str(raw).strip().replace(",", ".").replace(" ", ""))
        except InvalidOperation:
            raise ApiError(400, "invalid_amount", "Сумма — число, например \"50\" или \"49.90\".",
                           param="amount") from None
        if not value.is_finite() or (value * 100) != (value * 100).to_integral_value():
            raise ApiError(400, "invalid_amount", "В сумме не больше двух знаков после точки.",
                           param="amount")
        dirams = int(value * 100)
    if dirams <= 0:
        raise ApiError(400, "invalid_amount", "Сумма должна быть больше нуля.", param="amount")
    if dirams > max_amount:
        raise ApiError(400, "amount_too_large", f"Максимум — {format_amount(max_amount)} TJS.",
                       param="amount", max=format_amount(max_amount))
    return dirams


def _text(data: dict, name: str, limit: int) -> str | None:
    value = data.get(name)
    if value is None or value == "":
        return None
    if isinstance(value, (dict, list, bool)):
        raise ApiError(400, f"invalid_{name}", f"{name} — строка.", param=name)
    value = " ".join(str(value).split())
    if len(value) > limit:
        raise ApiError(400, f"invalid_{name}", f"{name}: не длиннее {limit} символов.", param=name)
    return value


def parse_order_id(data: dict) -> str | None:
    value = _text(data, "order_id", 64)
    if value is not None and not ORDER_RE.match(value):
        raise ApiError(400, "invalid_order_id",
                       "order_id: до 64 символов — буквы, цифры, пробел и - _ . : / # @", param="order_id")
    return value


def parse_metadata(data: dict) -> dict | None:
    meta = data.get("metadata")
    if meta in (None, ""):
        return None
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except ValueError:
            raise ApiError(400, "invalid_metadata", "metadata — JSON-объект.", param="metadata") from None
    if not isinstance(meta, dict):
        raise ApiError(400, "invalid_metadata", "metadata — JSON-объект {\"ключ\": \"значение\"}.",
                       param="metadata")
    if len(json.dumps(meta, ensure_ascii=False).encode()) > MAX_METADATA:
        raise ApiError(400, "invalid_metadata", f"metadata: не больше {MAX_METADATA} байт.", param="metadata")
    return meta


def parse_lifetime(data: dict) -> int | None:
    raw = data.get("lifetime_minutes")
    if raw in (None, ""):
        return None
    if isinstance(raw, bool) or not str(raw).isdigit() or not (
            LIFETIME_RANGE[0] <= int(raw) <= LIFETIME_RANGE[1]):
        raise ApiError(400, "invalid_lifetime",
                       f"lifetime_minutes — целое от {LIFETIME_RANGE[0]} до {LIFETIME_RANGE[1]}.",
                       param="lifetime_minutes")
    return int(raw)


def parse_return_url(data: dict) -> str | None:
    url = _text(data, "return_url", 500)
    if url and not re.match(r"^https?://[^\s/]+", url):
        raise ApiError(400, "invalid_return_url", "return_url начинается с https://", param="return_url")
    return url


def _limit(request: web.Request, default: int = 20, top: int = 100) -> int:
    raw = request.query.get("limit", str(default))
    if not raw.isdigit() or not 1 <= int(raw) <= top:
        raise ApiError(400, "invalid_limit", f"limit — от 1 до {top}.", param="limit")
    return int(raw)


def _int_param(request: web.Request, name: str) -> int | None:
    raw = request.query.get(name)
    if raw in (None, ""):
        return None
    if not raw.isdigit():
        raise ApiError(400, f"invalid_{name}", f"{name} — число.", param=name)
    return int(raw)


def _own_invoice(request: web.Request, merchant: dict) -> dict:
    raw = request.match_info["invoice_id"]
    inv = db.get_invoice(request.app[DEPS].conn, int(raw)) if raw.isdigit() else None
    if inv is None or inv["merchant_id"] != merchant["id"]:
        raise ApiError(404, "invoice_not_found", "Счёт не найден.")
    return inv


# ── API ─────────────────────────────────────────────────────────────────────

async def health(request: web.Request) -> web.Response:
    return ok({"ok": True, "version": API_VERSION, "time": db.iso(request.app[DEPS].clock())})


async def me(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    obj = merchant_object(deps.conn, merchant, deps.links)
    obj["billing"] = billing_object(deps.conn, merchant["id"], deps.clock())
    return ok(obj)


def billing_object(conn: sqlite3.Connection, merchant_id: int, now: datetime) -> dict[str, Any]:
    st = billing.state(conn, merchant_id, now)
    return {
        "balance": billing.money(st.balance),
        "balance_dirams": st.balance,
        "fee": format_amount(st.fee),
        "fee_dirams": st.fee,
        "exempt": st.exempt,
        "trial": st.in_trial,
        "trial_until": st.trial_until,
        "payments_left": st.payments_left,
        "can_create_invoices": not st.blocked,
    }


async def create_invoice(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    data = await body_of(request)
    if not db.is_ready(merchant):
        raise ApiError(409, "shop_not_ready", "Магазин ещё не настроен: в боте нет названия или карты.")
    price = parse_amount(data, deps.max_amount)
    order_id = parse_order_id(data)
    description = _text(data, "description", 200) or ""
    metadata = parse_metadata(data)
    lifetime = parse_lifetime(data)
    return_url = parse_return_url(data)

    if order_id:
        # Повтор того же заказа (сайт переспросил, покупатель обновил страницу) —
        # отдаём тот же счёт, пока он ждёт оплату или уже оплачен.
        old = db.invoice_by_order(deps.conn, merchant["id"], order_id)
        if old and old["status"] in ("open", "paid"):
            if old["price"] != price:
                raise ApiError(409, "order_id_conflict",
                               f"Счёт для заказа «{order_id}» уже есть с другой суммой "
                               f"({format_amount(old['price'])}). Отмените его или возьмите другой order_id.",
                               invoice_id=old["id"])
            return ok(invoice_object(deps.conn, old, deps.links, merchant), 200)

    st = billing.state(deps.conn, merchant["id"], deps.clock())
    if st.blocked:
        raise ApiError(402, "balance_low",
                       f"На балансе сервиса {billing.money(st.balance)} TJS, а комиссия за одну оплату — "
                       f"{format_amount(st.fee)} TJS. Пополните баланс в боте: «💰 Баланс».",
                       balance=billing.money(st.balance), fee=format_amount(st.fee))
    try:
        inv = db.create_invoice(deps.conn, merchant["id"], price, note=description, source="api",
                                order_id=order_id, metadata=metadata, return_url=return_url,
                                lifetime_min=lifetime, now=deps.clock())
    except NoFreeAmount:
        raise ApiError(409, "no_free_amount",
                       f"Все 100 сумм от {format_amount(price)} до {format_amount(price + 99)} "
                       "заняты неоплаченными счетами. Подождите или отмените старые.") from None
    return ok(invoice_object(deps.conn, inv, deps.links, merchant), 201)


async def list_invoices(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    limit = _limit(request)
    status = request.query.get("status") or None
    if status and status not in STATUSES:
        raise ApiError(400, "invalid_status", "status: " + " | ".join(STATUSES), param="status")
    rows = db.page_invoices(deps.conn, merchant["id"], limit=limit + 1,
                            before_id=_int_param(request, "before"), status=status,
                            order_id=request.query.get("order_id") or None)
    more = len(rows) > limit
    rows = rows[:limit]
    return ok({"object": "list", "data": [invoice_object(deps.conn, r, deps.links, merchant) for r in rows],
               "has_more": more, "next_before": rows[-1]["id"] if more else None})


async def get_invoice(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    return ok(invoice_object(deps.conn, _own_invoice(request, merchant), deps.links, merchant))


async def cancel_invoice(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    inv = _own_invoice(request, merchant)
    if not db.cancel_invoice(deps.conn, inv["id"]):
        inv = db.get_invoice(deps.conn, inv["id"])
        if inv["status"] != "cancelled":
            raise ApiError(409, "invoice_not_cancellable", "Счёт уже оплачен — отменить нельзя.",
                           invoice_status=inv["status"])
    inv = db.get_invoice(deps.conn, inv["id"])
    await _tell_buyer_cancelled(request.app, inv)
    return ok(invoice_object(deps.conn, inv, deps.links, merchant))


# ── чеки ────────────────────────────────────────────────────────────────────

def sniff(data: bytes) -> tuple[str, bool] | None:
    """Что за файл: (расширение, это PDF). Смотрим на содержимое, а не на имя."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg", False
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png", False
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", False
    if data[:5] == b"%PDF-":
        return "pdf", True
    return None


async def read_receipt(request: web.Request) -> tuple[bytes, str, bool]:
    """Файл чека: из формы (поле file) или прямо телом запроса (image/jpeg, application/pdf…)."""
    if (request.content_length or 0) > MAX_RECEIPT + 64 * 1024:
        raise ApiError(413, "file_too_large", "Чек — не больше 5 МБ.")
    data = b""
    if request.content_type == "multipart/form-data":
        reader = await request.multipart()
        async for part in reader:
            if getattr(part, "filename", None) or part.name == "file":
                data = await part.read(decode=False)
                break
    elif request.body_exists:
        data = await request.read()
    if not data:
        raise ApiError(400, "file_required", "Пришлите фото или PDF чека: поле file в multipart/form-data.",
                       param="file")
    if len(data) > MAX_RECEIPT:
        raise ApiError(413, "file_too_large", "Чек — не больше 5 МБ.")
    kind = sniff(data)
    if kind is None:
        raise ApiError(400, "invalid_file", "Чек — фото (JPG, PNG, WEBP) или PDF.", param="file")
    return data, f"receipt.{kind[0]}", kind[1]


async def accept_receipt(app: web.Application, inv: dict, data: bytes, filename: str,
                         is_pdf: bool) -> dict:
    deps = app[DEPS]
    if inv["status"] == "paid":
        raise ApiError(409, "invoice_already_paid", "Счёт уже оплачен — чек не нужен.")
    if inv["status"] == "cancelled":
        raise ApiError(409, "invoice_cancelled", "Счёт отменён.")
    if db.pending_receipts(deps.conn, inv["id"]) >= MAX_PENDING_RECEIPTS:
        raise ApiError(429, "too_many_receipts",
                       "По этому счёту уже ждут проверки несколько чеков. Дождитесь ответа продавца.")
    send = app.get(ON_RECEIPT)
    if send is None:
        raise ApiError(503, "unavailable", "Приём чеков сейчас выключен.")
    receipt_id = await send(inv, data, filename, is_pdf)
    if receipt_id is None:
        raise ApiError(503, "receipt_not_delivered",
                       "Не получилось передать чек продавцу. Попробуйте ещё раз через минуту.")
    return receipt_object(db.get_receipt(deps.conn, receipt_id))


async def upload_receipt(request: web.Request) -> web.Response:
    """Сайт или бот продавца передаёт чек покупателя: продавец проверит его в нашем боте."""
    merchant = shop(request)
    inv = _own_invoice(request, merchant)
    data, filename, is_pdf = await read_receipt(request)
    return ok(await accept_receipt(request.app, inv, data, filename, is_pdf), 201)


async def pay_receipt(request: web.Request) -> web.Response:
    """Чек со страницы оплаты."""
    found = _pay_state(request.app[DEPS], request.match_info["token"])
    if found is None:
        raise ApiError(404, "invoice_not_found", "Счёт не найден.")
    data, filename, is_pdf = await read_receipt(request)
    return ok(await accept_receipt(request.app, found[0], data, filename, is_pdf), 201)


async def _tell_buyer_cancelled(app: web.Application, inv: dict) -> None:
    hook = app.get(ON_CANCEL)
    if hook and inv.get("buyer_id"):
        await hook(inv)


async def list_payments(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    limit = _limit(request)
    rows = db.page_payments(deps.conn, merchant["id"], limit=limit + 1,
                            before_id=_int_param(request, "before"))
    more = len(rows) > limit
    rows = rows[:limit]
    return ok({"object": "list", "data": [payment_object(r) for r in rows],
               "has_more": more, "next_before": rows[-1]["id"] if more else None})


async def list_events(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    limit = _limit(request, 50, 100)
    after = _int_param(request, "after") or 0
    rows = db.page_events(deps.conn, merchant["id"], after_id=after, limit=limit + 1)
    more = len(rows) > limit
    rows = rows[:limit]
    data = []
    for r in rows:
        item = event_object(deps.conn, r, deps.links)
        item["delivery"] = {"status": r["delivery"], "attempts": r["attempts"],
                            "last_error": r["last_error"], "delivered_at": r["delivered_at"]}
        data.append(item)
    return ok({"object": "list", "data": data, "has_more": more,
               "next_after": rows[-1]["id"] if rows else after})


async def resend_event(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    raw = request.match_info["event_id"]
    ev = db.get_event(deps.conn, int(raw)) if raw.isdigit() else None
    if ev is None or ev["merchant_id"] != merchant["id"] or ev["type"] == "ping":
        raise ApiError(404, "event_not_found", "Событие не найдено.")
    if not merchant.get("webhook_url"):
        raise ApiError(409, "webhook_not_set", "Сначала задайте адрес уведомлений: PUT /api/v1/webhook.")
    db.retry_event(deps.conn, ev["id"], deps.clock())
    return ok({"ok": True, "event_id": ev["id"], "delivery": "pending"})


def _webhook_view(merchant: dict, health_: dict | None = None) -> dict[str, Any]:
    out = {"object": "webhook", "url": merchant.get("webhook_url"),
           "secret": merchant.get("webhook_secret") if merchant.get("webhook_url") else None,
           "events": ["invoice.paid", "invoice.expired", "invoice.cancelled"]}
    if health_ is not None:
        out["delivery"] = health_
    return out


async def get_webhook(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    return ok(_webhook_view(merchant, db.webhook_health(deps.conn, merchant["id"])))


async def put_webhook(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    data = await body_of(request)
    url = str(data.get("url") or "").strip()
    problem = url_problem(url, deps.allow_private_webhooks)
    if problem:
        raise ApiError(400, "invalid_url", problem, param="url")
    merchant = db.set_webhook(deps.conn, merchant["id"], url)
    if str(data.get("rotate_secret", "")).lower() in ("1", "true"):
        db.update_merchant(deps.conn, merchant["id"], webhook_secret=db.new_webhook_secret())
        merchant = db.get_merchant(deps.conn, merchant["id"])
    return ok(_webhook_view(merchant))


async def delete_webhook(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    merchant = db.set_webhook(deps.conn, merchant["id"], None)
    return ok(_webhook_view(merchant))


async def test_webhook(request: web.Request) -> web.Response:
    merchant = shop(request)
    deps = request.app[DEPS]
    if not merchant.get("webhook_url"):
        raise ApiError(409, "webhook_not_set", "Сначала задайте адрес уведомлений: PUT /api/v1/webhook.")
    if deps.webhooks is None:
        raise ApiError(503, "unavailable", "Отправка уведомлений сейчас выключена.")
    delivered, info = await deps.webhooks.ping(merchant["id"])
    return ok({"delivered": delivered, "response": info, "url": merchant["webhook_url"]})


# ── страница оплаты для покупателя ──────────────────────────────────────────

def _pay_state(deps: Deps, token: str) -> tuple[dict, dict] | None:
    if not re.fullmatch(r"[\w-]{4,40}", token):
        return None
    inv = db.get_invoice_by_token(deps.conn, token)
    if inv is None:
        return None
    return inv, db.get_merchant(deps.conn, inv["merchant_id"]) or {}


def pay_status(deps: Deps, inv: dict, merchant: dict) -> dict[str, Any]:
    now = deps.clock()
    left = int((datetime.fromisoformat(inv["expires_at"]) - now).total_seconds())
    status = "open" if inv["status"] == "open" else invoice_object(deps.conn, inv, deps.links,
                                                                   merchant)["status"]
    return {
        "status": status,
        "amount": format_amount(inv["amount"]),
        "currency": inv["currency"],
        "card_number": " ".join(merchant.get("card_number", "")[i:i + 4]
                                for i in range(0, len(merchant.get("card_number") or ""), 4)),
        "shop_name": merchant.get("shop_name") or "",
        "description": inv.get("note") or "",
        "seconds_left": max(0, left) if inv["status"] == "open" else 0,
        "return_url": inv.get("return_url") if inv["status"] == "paid" else None,
        "receipt_status": (db.last_receipt(deps.conn, inv["id"]) or {}).get("status"),
    }


async def pay_status_json(request: web.Request) -> web.Response:
    deps = request.app[DEPS]
    found = _pay_state(deps, request.match_info["token"])
    if found is None:
        return web.json_response({"status": "not_found"}, status=404,
                                 headers={"Cache-Control": "no-store"})
    return web.json_response(pay_status(deps, *found), dumps=_dumps,
                             headers={"Cache-Control": "no-store"})


async def pay_page(request: web.Request) -> web.Response:
    deps = request.app[DEPS]
    found = _pay_state(deps, request.match_info["token"])
    lang = "tg" if request.query.get("lang") == "tg" else "ru"
    if found is None:
        html = (WEB_DIR / "pay.html").read_text("utf-8").replace("__STATE__", "null")
        html = html.replace("__LANG__", lang).replace("__TITLE__", "Счёт не найден")
        return web.Response(text=html, content_type="text/html", status=404)
    state = pay_status(deps, *found)
    # JSON внутри <script>: экранируем «<», чтобы название магазина не закрыло тег.
    state_js = _dumps(state).replace("<", "\\u003c")
    html = (WEB_DIR / "pay.html").read_text("utf-8")
    html = html.replace("__STATE__", state_js).replace("__LANG__", lang)
    html = html.replace("__TITLE__", escape(f"{state['amount']} TJS — {state['shop_name']}"))
    return web.Response(text=html, content_type="text/html",
                        headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY",
                                 "Referrer-Policy": "no-referrer"})


# ── документация ────────────────────────────────────────────────────────────

def base_url(request: web.Request) -> str:
    deps = request.app[DEPS]
    if deps.links.public_url:
        return deps.links.public_url
    return f"{request.scheme}://{request.host}"


async def docs(request: web.Request) -> web.Response:
    html = (WEB_DIR / "docs.html").read_text("utf-8")
    html = html.replace("__BASE__", escape(base_url(request)))
    html = html.replace("__BOT__", escape(request.app[DEPS].links.bot_username))
    return web.Response(text=html, content_type="text/html")


async def openapi(request: web.Request) -> web.Response:
    from .openapi import spec
    return web.json_response(spec(base_url(request)), dumps=_dumps)


async def root(request: web.Request) -> web.Response:
    raise web.HTTPFound("/docs")


def make_app(deps: Deps, on_cancel: Callable | None = None,
             on_receipt: Callable | None = None) -> web.Application:
    # Общий предел — под файл чека; для JSON-запросов свой, 32 КБ (body_of).
    app = web.Application(middlewares=[api_errors], client_max_size=MAX_RECEIPT + 64 * 1024)
    app[DEPS] = deps
    if on_cancel is not None:
        app[ON_CANCEL] = on_cancel
    if on_receipt is not None:
        app[ON_RECEIPT] = on_receipt
    r = app.router
    r.add_get("/", root)
    r.add_get("/docs", docs)
    r.add_get("/openapi.json", openapi)
    r.add_get("/pay/{token}", pay_page)
    r.add_get("/pay/{token}/status", pay_status_json)
    r.add_post("/pay/{token}/receipt", pay_receipt)
    r.add_get("/api/v1/health", health)
    r.add_get("/api/v1/me", me)
    r.add_post("/api/v1/invoices", create_invoice)
    r.add_get("/api/v1/invoices", list_invoices)
    r.add_get("/api/v1/invoices/{invoice_id}", get_invoice)
    r.add_post("/api/v1/invoices/{invoice_id}/cancel", cancel_invoice)
    r.add_post("/api/v1/invoices/{invoice_id}/receipt", upload_receipt)
    r.add_get("/api/v1/payments", list_payments)
    r.add_get("/api/v1/events", list_events)
    r.add_post("/api/v1/events/{event_id}/resend", resend_event)
    r.add_get("/api/v1/webhook", get_webhook)
    r.add_put("/api/v1/webhook", put_webhook)
    r.add_delete("/api/v1/webhook", delete_webhook)
    r.add_post("/api/v1/webhook/test", test_webhook)
    return app


async def serve(app: web.Application, host: str, port: int) -> web.AppRunner:
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    return runner
