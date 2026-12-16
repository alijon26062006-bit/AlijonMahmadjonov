"""Order flow: price check -> debit customer -> order at supplier -> track -> refund on failure.

Money safety rules:
* The customer is debited and the order row is written in ONE transaction before calling the supplier.
* The supplier is called with Idempotency-Key = our public order id (where supported), so a retry
  never charges twice.
* If the supplier clearly rejects (4xx), the customer is refunded at once.
* If the outcome is unknown (timeout/5xx), the order stays `processing` with needs_check=True:
  top-ups are retried later with the same key; Telegram (no idempotency) goes to manual review.
* A refund happens at most once: the order row is locked and its status checked first.
"""
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .refs import ORDER, TEST_ORDER, next_ref
from .ledger import InsufficientFunds, credit, debit, lock_user
from .models import LedgerEntry, Order
from .money import CENT, d, q4, sell_price
from .notify import esc, notify
from .settings_store import get_limits, markup_for, sales_enabled
from .webhooks import enqueue_order
from .supplier import SupplierError, get_supplier

log = logging.getLogger("orders")

DONE = {"completed", "complete", "success", "succeeded", "done", "delivered", "fulfilled"}
FAILED = {"refunded", "refund", "cancelled", "canceled", "failed", "error", "rejected", "declined", "expired"}
FINAL = {"completed", "refunded", "failed"}


CODE_BY_STATUS = {400: "bad_request", 402: "insufficient_balance", 404: "not_found", 409: "conflict",
                  422: "invalid_field", 429: "rate_limited", 502: "upstream_unavailable", 503: "sales_paused"}


class OrderError(Exception):
    def __init__(self, message: str, status: int = 400, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code or CODE_BY_STATUS.get(status, "error")


class DuplicateRequest(Exception):
    """An order with this client_ref already exists (two identical API requests at the same moment)."""


@dataclass
class OrderCtx:
    source: str = "web"  # web | api
    is_test: bool = False  # sandbox: no money, no supplier
    client_ref: str | None = None
    body_hash: str | None = None


WEB = OrderCtx()
TEST_FAIL_WORD = "test_fail"  # in sandbox, an order containing this value ends as «refunded»


def new_public_id(db: Session, test: bool = False) -> str:
    return next_ref(db, TEST_ORDER if test else ORDER)  # D-01, D-02 … (sandbox: T-01 …)


def extract_supplier_order(resp: dict) -> dict:
    """The supplier's order object is not documented; accept common shapes."""
    if isinstance(resp.get("order"), dict):
        return resp["order"]
    return resp


def supplier_order_id(order_obj: dict) -> str | None:
    for k in ("id", "order_id", "orderId", "public_id", "publicId"):
        v = order_obj.get(k)
        if v not in (None, ""):
            return str(v)
    return None


def map_status(order_obj: dict) -> str:
    raw = str(order_obj.get("status") or order_obj.get("state") or "").strip().lower()
    if raw in DONE:
        return "completed"
    if raw in FAILED:
        return "refunded"
    return "processing"


def extract_delivery(order_obj: dict) -> dict | None:
    """What the buyer may see: codes/keys/cards if the supplier returned any."""
    out = {k: order_obj[k] for k in ("cards", "codes", "keys", "pins", "delivery") if order_obj.get(k)}
    return out or None


# ---------------- placing orders ----------------

# product types whose supplier call carries Idempotency-Key = our order id: safe to repeat after a timeout
RETRY_SAFE = {"topup", "gift_card", "game_key", "steam_topup", "steam_gift", "manual"}


def supplier_call(order: Order):
    """The supplier request for this order, rebuilt from order.request (used to place and to safely retry)."""
    r, key, t = order.request, order.public_id, order.product_type
    s = get_supplier()
    if t == "topup":
        return lambda: s.topup_order(r["category_id"], r["offer_id"], r["fields"], key)
    if t == "gift_card":
        return lambda: s.giftcard_order(r["category_id"], r["card_id"], int(r["quantity"]), key)
    if t == "game_key":
        return lambda: s.gamekey_order(r["game_id"], r["key_id"], int(r["quantity"]), key)
    if t == "steam_topup":
        return lambda: s.steam_topup_order(r["steam_login"], r["currency"], r["amount"], key)
    if t == "steam_gift":
        return lambda: s.steam_gift_order(r["invite_url"], int(r["sub_id"]), int(r["app_id"]), r["region"], key)
    if t == "manual":
        return lambda: s.manual_order(r["manual_service_id"], r["product_id"], r.get("fields") or {}, key)
    raise ValueError(f"no supplier call for {t}")

def _check_limits(db: Session, user_id: int, price: Decimal) -> None:
    if not sales_enabled(db):
        raise OrderError("Продажи временно приостановлены. Попробуйте позже.", 503)
    lim = get_limits(db)
    if price > lim["max_order_usd"]:
        raise OrderError(f"Сумма заказа больше лимита ${lim['max_order_usd']}. Напишите в поддержку.", 400,
                         "limit_exceeded")
    since = datetime.now(timezone.utc) - timedelta(days=1)
    spent = db.scalar(select(func.coalesce(func.sum(Order.price), 0)).where(
        Order.user_id == user_id, Order.created_at >= since, Order.is_test.is_(False),
        Order.status.in_(("new", "processing", "completed"))))
    if d(spent) + price > lim["daily_user_usd"]:
        raise OrderError("Превышен дневной лимит покупок. Напишите в поддержку.", 400, "limit_exceeded")


def _create_and_debit(db: Session, user_id: int, product_type: str, title: str, request: dict,
                      cost: Decimal, price: Decimal, ctx: OrderCtx = WEB) -> Order:
    if not ctx.is_test:
        _check_limits(db, user_id, price)
    user = lock_user(db, user_id)  # first the buyer, then the counter: always in this order
    order = Order(public_id=new_public_id(db, ctx.is_test), user_id=user_id, product_type=product_type, title=title,
                  request=request, cost=q4(cost), price=q4(price), status="new", source=ctx.source,
                  is_test=ctx.is_test, client_ref=ctx.client_ref, client_body_hash=ctx.body_hash)
    db.add(order)
    if ctx.is_test:
        order.status = "processing"
    else:
        try:
            debit(db, user, price, "order", ref=order.public_id, note=title)
        except InsufficientFunds:
            db.rollback()
            raise OrderError("Недостаточно средств на балансе. Пополните баланс.", 402)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if ctx.client_ref:
            raise DuplicateRequest()
        raise
    return order


def _refund_locked(db: Session, order: Order, reason: str) -> None:
    """Caller holds the lock on `order`. Refunds once, then marks the order final."""
    if order.status in FINAL:
        return
    if not order.is_test:  # sandbox orders never took money
        user = lock_user(db, order.user_id)
        credit(db, user, order.price, "refund", ref=order.public_id, note=reason[:255])
    order.status = "refunded"
    order.error = reason[:255]
    order.needs_check = False
    enqueue_order(db, order)


def _alert_review(order: Order) -> None:
    notify(f"🔎 Заказ <b>{esc(order.public_id)}</b> требует проверки\n{esc(order.title)} · ${esc(f'{order.price:.2f}')}\n"
           f"{esc(order.error or '')}", dedupe_key=f"review_{order.public_id}", every_seconds=86400)


def _lock_order(db: Session, order_id: int) -> Order:
    return db.execute(select(Order).where(Order.id == order_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one()


def _after_supplier_call(db: Session, order_id: int, call, retry_safe: bool) -> Order:
    try:
        resp = call()
    except SupplierError as e:
        order = _lock_order(db, order_id)
        if e.outcome_unknown:
            order.status = "processing"
            order.needs_check = True
            order.needs_review = not retry_safe
            order.error = f"Ответ поставщика неизвестен: {e}"[:255]
            log.warning("order %s outcome unknown: %s", order.public_id, e)
        else:
            log.warning("order %s rejected by supplier: %s %s", order.public_id, e.status, e.code)
            _refund_locked(db, order, f"Поставщик отклонил заказ: {e}")
            if e.code in ("insufficient_balance", "insufficient_funds") or e.status == 402:
                order.needs_review = True  # our supplier balance is empty — admin must top it up
                notify("💸 У поставщика закончился баланс — заказы возвращаются покупателям. Пополните баланс.",
                       dedupe_key="supplier_empty", every_seconds=1800)
        db.commit()
        if order.needs_review and order.status not in FINAL:
            _alert_review(order)
        return order
    order = _lock_order(db, order_id)
    obj = extract_supplier_order(resp)
    order.supplier_order_id = supplier_order_id(obj)
    order.supplier_response = resp
    order.needs_check = order.supplier_order_id is None
    st = map_status(obj)
    if st == "refunded":
        _refund_locked(db, order, "Поставщик вернул заказ")
    else:
        order.status = st
        order.delivery = extract_delivery(obj)
        enqueue_order(db, order)
    db.commit()
    return order


def _fresh_offers(category_id: str) -> dict:
    try:
        return get_supplier().topup_offers(category_id)
    except SupplierError as e:
        if e.status == 404:
            raise OrderError("Товар не найден", 404)
        raise OrderError("Каталог временно недоступен, попробуйте через минуту", 502)


def place_topup(db: Session, user_id: int, category_id: str, offer_id: str, fields: dict[str, str],
                expected_price: Decimal | None = None, ctx: OrderCtx = WEB) -> Order:
    data = _fresh_offers(category_id)  # always fresh price at order time
    offer = next((o for o in data.get("offers", []) if str(o.get("offer_id")) == str(offer_id)), None)
    if offer is None:
        raise OrderError("Этот пакет больше недоступен. Обновите страницу.", 409, "offer_unavailable")
    clean: dict[str, str] = {}
    for f in data.get("fields", []):
        key = f.get("key")
        val = str(fields.get(key, "")).strip()
        if not val:
            raise OrderError(f"Заполните поле «{f.get('label') or key}»", 422)
        opts = f.get("options") or []
        if f.get("type") == "select" and opts:
            allowed = {str(o.get("value", o.get("key", o))) if isinstance(o, dict) else str(o) for o in opts}
            if val not in allowed:
                raise OrderError(f"Выберите значение из списка в поле «{f.get('label') or key}»", 422)
        clean[key] = val[:128]
    cost = d(offer["price_usd"])
    price = sell_price(cost, markup_for(db, user_id))
    if expected_price is not None and price != expected_price.quantize(CENT):
        raise OrderError(f"Цена изменилась: теперь ${price}. Проверьте и подтвердите заказ ещё раз.", 409, "price_changed")
    title = f"{data.get('name', category_id)} • {offer.get('name', offer_id)}"
    request = {"category_id": category_id, "offer_id": str(offer_id), "fields": clean}
    return _place(db, user_id, "topup", title, request, cost, price, ctx)


def _place(db: Session, user_id: int, product_type: str, title: str, request: dict, cost: Decimal,
           price: Decimal, ctx: OrderCtx) -> Order:
    order = _create_and_debit(db, user_id, product_type, title, request, cost, price, ctx)
    if ctx.is_test:
        return order
    return _after_supplier_call(db, order.id, supplier_call(order), retry_safe=True)


def _catalog(loader, what: str = "Товар"):
    try:
        return loader()
    except SupplierError as e:
        if e.status == 404:
            raise OrderError(f"{what} не найден", 404)
        raise OrderError("Каталог временно недоступен, попробуйте через минуту", 502)


def _check_price(price: Decimal, expected_price: Decimal | None) -> None:
    if expected_price is not None and price != expected_price.quantize(CENT):
        raise OrderError(f"Цена изменилась: теперь ${price}. Проверьте и подтвердите заказ ещё раз.", 409, "price_changed")


def _stock_offer(offers: list[dict], id_key: str, offer_id: str, quantity: int) -> dict:
    offer = next((o for o in offers if str(o.get(id_key)) == str(offer_id)), None)
    if offer is None or int(offer.get("stock") or 0) <= 0:
        raise OrderError("Этого товара сейчас нет в наличии. Обновите страницу.", 409, "offer_unavailable")
    lo = int(offer.get("min_order_quantity") or 1)
    hi = min(int(offer.get("max_order_quantity") or 100), int(offer.get("stock") or 0), 100)
    if not (lo <= quantity <= hi):
        raise OrderError(f"Количество: от {lo} до {hi}", 422)
    return offer


def place_giftcard(db: Session, user_id: int, category_id: str, card_id: str, quantity: int,
                   expected_price: Decimal | None = None, ctx: OrderCtx = WEB) -> Order:
    data = _catalog(lambda: get_supplier().giftcard_offers(category_id))
    offer = _stock_offer(data.get("offers", []), "card_id", card_id, quantity)
    unit_cost = d(offer["price_usd"])
    price = sell_price(unit_cost, markup_for(db, user_id)) * quantity
    _check_price(price, expected_price)
    title = f"{data.get('name', category_id)} • {offer.get('name', card_id)}" + (f" × {quantity}" if quantity > 1 else "")
    request = {"category_id": category_id, "card_id": str(card_id), "quantity": quantity}
    return _place(db, user_id, "gift_card", title, request, unit_cost * quantity, price, ctx)


def place_gamekey(db: Session, user_id: int, game_id: str, key_id: str, quantity: int,
                  expected_price: Decimal | None = None, ctx: OrderCtx = WEB) -> Order:
    data = _catalog(lambda: get_supplier().gamekey_offers(game_id), "Игра")
    offer = _stock_offer(data.get("keys", []), "key_id", key_id, quantity)
    unit_cost = d(offer["price_usd"])
    price = sell_price(unit_cost, markup_for(db, user_id)) * quantity
    _check_price(price, expected_price)
    name = data.get("GameName") or data.get("name") or game_id
    title = f"Ключ • {name} • {offer.get('name', key_id)}" + (f" × {quantity}" if quantity > 1 else "")
    request = {"game_id": game_id, "key_id": str(key_id), "quantity": quantity}
    return _place(db, user_id, "game_key", title, request, unit_cost * quantity, price, ctx)


STEAM_CURRENCIES = ("USD", "RUB", "UAH", "KZT")


def steam_nominal_usd(currency: str, amount: Decimal, rates: dict) -> Decimal:
    """USD the supplier bills for `amount` in `currency` (rounded UP to a cent, as the supplier does)."""
    if currency == "USD":
        return amount.quantize(CENT, rounding=ROUND_CEILING)
    rate = d(rates[currency])
    if rate <= 0:
        raise OrderError("Курс валюты недоступен, попробуйте позже", 502)
    return (amount / rate).quantize(CENT, rounding=ROUND_CEILING)


def place_steam_topup(db: Session, user_id: int, login: str, currency: str, amount: Decimal,
                      expected_price: Decimal | None = None, ctx: OrderCtx = WEB) -> Order:
    if currency not in STEAM_CURRENCIES:
        raise OrderError("Валюта: USD, RUB, UAH или KZT", 422)
    places = 2 if currency == "USD" else 4
    if amount <= 0 or amount != amount.quantize(Decimal(1).scaleb(-places)):
        raise OrderError(f"Сумма в {currency}: больше нуля, не больше {places} знаков после точки", 422)
    rates = _catalog(lambda: get_supplier().steam_rates()).get("rates") or {}
    nominal = steam_nominal_usd(currency, amount, rates)
    price = sell_price(nominal, markup_for(db, user_id))
    _check_price(price, expected_price)
    amount_s = f"{amount:.{places}f}"
    title = f"Steam • пополнение {amount_s} {currency} • {login}"
    request = {"steam_login": login, "currency": currency, "amount": amount_s}
    # cost = nominal USD: the supplier's plan discount can only make it lower
    return _place(db, user_id, "steam_topup", title, request, nominal, price, ctx)


def place_steam_gift(db: Session, user_id: int, app_id: int, sub_id: int, region: str, invite_url: str,
                     expected_price: Decimal | None = None, ctx: OrderCtx = WEB) -> Order:
    data = _catalog(lambda: get_supplier().steam_gift_game(app_id), "Игра")
    offer = next((o for o in data.get("offers", []) if int(o.get("sub_id", -1)) == int(sub_id)), None)
    reg = next((r for r in (offer or {}).get("regions", []) if str(r.get("region")) == region), None)
    if offer is None or reg is None:
        raise OrderError("Это издание или регион больше недоступны. Обновите страницу.", 409, "offer_unavailable")
    cost = d(reg["price"])
    price = sell_price(cost, markup_for(db, user_id))
    _check_price(price, expected_price)
    title = f"Steam гифт • {offer.get('name', sub_id)} • {region}"
    request = {"invite_url": invite_url, "sub_id": int(sub_id), "app_id": int(app_id), "region": region}
    return _place(db, user_id, "steam_gift", title, request, cost, price, ctx)


def place_manual(db: Session, user_id: int, service_id: str, product_id: str, fields: dict[str, str],
                 expected_price: Decimal | None = None, ctx: OrderCtx = WEB) -> Order:
    data = _catalog(lambda: get_supplier().manual_offers(service_id), "Услуга")
    offer = next((o for o in data.get("items", []) if str(o.get("id")) == str(product_id)), None)
    if offer is None:
        raise OrderError("Эта услуга больше недоступна. Обновите страницу.", 409, "offer_unavailable")
    clean: dict[str, str] = {}
    for f in data.get("fields") or []:
        code = f.get("code")
        val = str(fields.get(code, "")).strip()
        if not val:
            raise OrderError(f"Заполните поле «{f.get('name') or code}»", 422)
        clean[code] = val[:256]
    cost = d(offer["price_usd"])
    price = sell_price(cost, markup_for(db, user_id))
    _check_price(price, expected_price)
    cat = (data.get("category") or {}).get("name") or service_id
    title = f"{cat} • {offer.get('name', product_id)}"
    request = {"manual_service_id": service_id, "product_id": str(product_id), "fields": clean}
    return _place(db, user_id, "manual", title, request, cost, price, ctx)


def place_telegram_stars(db: Session, user_id: int, username: str, quantity: int,
                         expected_price: Decimal | None = None, ctx: OrderCtx = WEB) -> Order:
    try:
        q = get_supplier().telegram_stars()
    except SupplierError:
        raise OrderError("Цены Telegram временно недоступны, попробуйте через минуту", 502)
    if not (int(q["min_amount"]) <= quantity <= int(q["max_amount"])):
        raise OrderError(f"Количество звёзд: от {q['min_amount']} до {q['max_amount']}", 422)
    cost = (d(q["price_per_star"]) * quantity).quantize(Decimal("0.0001"), rounding=ROUND_CEILING)
    price = sell_price(cost, markup_for(db, user_id))
    if expected_price is not None and price != expected_price.quantize(CENT):
        raise OrderError(f"Цена изменилась: теперь ${price}. Подтвердите заказ ещё раз.", 409, "price_changed")
    request = {"telegram_username": username, "quantity": quantity}
    order = _create_and_debit(db, user_id, "telegram_stars", f"Telegram Stars • {quantity} зв. • @{username}",
                              request, cost, price, ctx)
    if ctx.is_test:
        return order
    return _after_supplier_call(db, order.id, lambda: get_supplier().telegram_stars_buy(username, quantity),
                                retry_safe=False)


def place_telegram_premium(db: Session, user_id: int, username: str, months: int,
                           expected_price: Decimal | None = None, ctx: OrderCtx = WEB) -> Order:
    try:
        q = get_supplier().telegram_premium()
    except SupplierError:
        raise OrderError("Цены Telegram временно недоступны, попробуйте через минуту", 502)
    plan = next((p for p in q.get("plans", []) if int(p["months"]) == months), None)
    if plan is None:
        raise OrderError("Срок Premium: 3, 6 или 12 месяцев", 422)
    cost = d(plan["price_usd"])
    price = sell_price(cost, markup_for(db, user_id))
    if expected_price is not None and price != expected_price.quantize(CENT):
        raise OrderError(f"Цена изменилась: теперь ${price}. Подтвердите заказ ещё раз.", 409, "price_changed")
    request = {"telegram_username": username, "months": months}
    order = _create_and_debit(db, user_id, "telegram_premium", f"Telegram Premium • {months} мес. • @{username}",
                              request, cost, price, ctx)
    if ctx.is_test:
        return order
    return _after_supplier_call(db, order.id, lambda: get_supplier().telegram_premium_buy(username, months),
                                retry_safe=False)


# ---------------- tracking ----------------

def sync_order(db: Session, order_id: int) -> Order:
    """Ask the supplier for the latest status. Safe to call many times."""
    order = _lock_order(db, order_id)
    if order.status in FINAL:
        db.commit()
        return order
    order.sync_attempts += 1
    order.last_sync_at = datetime.now(timezone.utc)
    if order.is_test:
        _finish_test_order(db, order)
        db.commit()
        return order
    if order.supplier_order_id is None:
        if order.product_type in RETRY_SAFE and order.needs_check:
            call = supplier_call(order)
            db.commit()  # release the lock during the network call
            return _after_supplier_call(db, order.id, call, retry_safe=True)
        order.needs_review = True  # cannot be checked automatically
        db.commit()
        _alert_review(order)
        return order
    sid = order.supplier_order_id
    db.commit()
    try:
        resp = get_supplier().get_order(sid)
    except SupplierError as e:
        log.info("sync %s failed: %s", sid, e)
        return order
    order = _lock_order(db, order_id)
    if order.status in FINAL:
        db.commit()
        return order
    obj = extract_supplier_order(resp)
    order.supplier_response = resp
    st = map_status(obj)
    if st == "refunded":
        _refund_locked(db, order, "Поставщик вернул заказ")
    else:
        order.status = st
        order.needs_check = False
        order.delivery = extract_delivery(obj) or order.delivery
        enqueue_order(db, order)
    db.commit()
    return order


def _finish_test_order(db: Session, order: Order) -> None:
    """Sandbox: a test order is «processing» for a few seconds, then completed (or refunded on test_fail)."""
    created = order.created_at if order.created_at.tzinfo else order.created_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created < timedelta(seconds=3):
        return
    values = [str(v) for v in order.request.values() if not isinstance(v, dict)]
    values += [str(v) for v in (order.request.get("fields") or {}).values()]
    if any(TEST_FAIL_WORD in v.lower() for v in values):
        order.status, order.error = "refunded", "Тестовый заказ: возврат (test_fail)"
    else:
        order.status = "completed"
        order.delivery = None
        if order.product_type in ("gift_card", "game_key"):  # sandbox: obviously fake codes
            n = int(order.request.get("quantity") or 1)
            order.delivery = {"codes": [f"TEST-{secrets.token_hex(4).upper()}-{i + 1}" for i in range(n)]}
    enqueue_order(db, order)


def sync_pending(db: Session, limit: int = 50) -> int:
    ids = db.scalars(select(Order.id).where(Order.status.in_(("new", "processing")), Order.needs_review.is_(False))
                     .order_by(Order.last_sync_at.asc().nullsfirst()).limit(limit)).all()
    for oid in ids:
        try:
            sync_order(db, oid)
        except Exception:  # one bad order must not stop the others
            db.rollback()
            log.exception("sync of order %s failed", oid)
    return len(ids)


def admin_adjust_balance(db: Session, user_id: int, amount: Decimal, note: str) -> LedgerEntry:
    user = lock_user(db, user_id)
    if amount > 0:
        e = credit(db, user, amount, "admin", note=note)
    else:
        e = debit(db, user, -amount, "admin", note=note)
    db.commit()
    return e
