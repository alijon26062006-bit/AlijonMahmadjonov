from decimal import ROUND_CEILING, Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..money import d, sell_price
from ..deps import optional_user
from ..models import User
from ..settings_store import markup_for
from ..supplier import SupplierError, cache, get_supplier

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


def supplier_http_error(e: SupplierError) -> HTTPException:
    if e.status == 404:
        return HTTPException(404, "Не найдено")
    if e.status == 429:
        return HTTPException(429, "Слишком часто. Подождите немного.")
    return HTTPException(502, "Каталог временно недоступен, попробуйте через минуту")


def _ttl() -> int:
    return get_settings().catalog_cache_seconds


# ---- shared by the website and the developer API (prices always for a given markup) ----

def topup_list_data() -> dict:
    try:
        items = cache.get("topups", _ttl(), lambda: get_supplier().topup_categories())
    except SupplierError as e:
        raise supplier_http_error(e)
    return {"items": [{"id": i["category_id"], "name": i["name"], "note": i.get("note") or ""} for i in items]}


@router.get("/topups")
def topup_list():
    """Games/services for top-up. No supplier images (rights holders' artwork)."""
    return topup_list_data()


def _validate_games() -> dict[str, dict]:
    games = cache.get("validate_games", _ttl(), lambda: get_supplier().validate_id_games())
    return {g["category_id"]: g for g in games}


def topup_detail_data(category_id: str, markup: Decimal) -> dict:
    try:
        data = cache.get(f"offers:{category_id}", _ttl(), lambda: get_supplier().topup_offers(category_id))
        can_check = category_id in _validate_games()
    except SupplierError as e:
        raise supplier_http_error(e)
    offers = [{"id": str(o["offer_id"]), "name": o["name"], "price": f"{sell_price(o['price_usd'], markup):.2f}"}
              for o in data.get("offers", [])]
    fields = [{"key": f.get("key"), "label": f.get("label"), "type": f.get("type", "text"),
               "options": f.get("options") or []} for f in data.get("fields", [])]
    return {"id": data["category_id"], "name": data["name"], "note": data.get("note") or "",
            "fields": fields, "offers": offers, "can_check_id": can_check}


@router.get("/topups/{category_id}")
def topup_detail(category_id: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return topup_detail_data(category_id, markup_for(db, user.id if user else None))


class ValidateIn(BaseModel):
    fields: dict[str, str] = Field(min_length=1)


def check_id_data(category_id: str, fields: dict[str, str]) -> dict:
    try:
        if category_id not in _validate_games():
            return {"supported": False}
        r = get_supplier().validate_id(category_id, {k: v.strip() for k, v in fields.items()})
    except SupplierError as e:
        if e.status == 422:
            return {"supported": True, "valid": False,
                    "message": "Не удалось подтвердить ID. Проверьте его или напишите в поддержку."}
        raise supplier_http_error(e)
    return {"supported": True, "valid": bool(r.get("valid")), "player_name": r.get("player_name"),
            "region": r.get("region")}


@router.post("/topups/{category_id}/check-id")
def check_player_id(category_id: str, data: ValidateIn):
    return check_id_data(category_id, data.fields)


def telegram_data(markup: Decimal) -> dict:
    try:
        stars = cache.get("tg_stars", 120, lambda: get_supplier().telegram_stars())
        prem = cache.get("tg_premium", 120, lambda: get_supplier().telegram_premium())
    except SupplierError as e:
        raise supplier_http_error(e)
    per_star = (d(stars["price_per_star"]) * (1 + markup / Decimal(100))).quantize(
        Decimal("0.0000001"), rounding=ROUND_CEILING)
    return {
        "stars": {"price_per_star": f"{per_star}", "min": stars["min_amount"], "max": stars["max_amount"]},
        "premium": [{"months": p["months"], "price": f"{sell_price(p['price_usd'], markup):.2f}"}
                    for p in prem.get("plans", [])],
    }


@router.get("/telegram")
def telegram_quotes(user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return telegram_data(markup_for(db, user.id if user else None))


@router.get("/telegram/stars-quote")
def stars_quote(quantity: int, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Exact price for N stars — the same sum the order will cost (pass it back as expected_price)."""
    try:
        stars = cache.get("tg_stars", 120, lambda: get_supplier().telegram_stars())
    except SupplierError as e:
        raise supplier_http_error(e)
    lo, hi = int(stars["min_amount"]), int(stars["max_amount"])
    if not (lo <= quantity <= hi):
        raise HTTPException(422, f"Количество звёзд: от {lo} до {hi}")
    cost = (d(stars["price_per_star"]) * quantity).quantize(Decimal("0.0001"), rounding=ROUND_CEILING)
    return {"quantity": quantity, "price": f"{sell_price(cost, markup_for(db, user.id if user else None)):.2f}"}


# ---------------- gift cards, game keys, Steam, manual services ----------------
# Prices are per unit with the customer's markup. Supplier artwork (imageurl) is never passed on.

def _load(key: str, ttl: int, loader):
    try:
        return cache.get(key, ttl, loader)
    except SupplierError as e:
        raise supplier_http_error(e)


def _stock_offers(offers: list[dict], id_key: str, markup: Decimal) -> list[dict]:
    out = []
    for o in offers:
        stock = int(o.get("stock") or 0)
        if stock <= 0 or o.get(id_key) in (None, ""):
            continue
        hi = min(int(o.get("max_order_quantity") or 100), stock, 100)
        out.append({"id": str(o[id_key]), "name": o.get("name", ""), "price": f"{sell_price(o['price_usd'], markup):.2f}",
                    "stock": stock, "min": int(o.get("min_order_quantity") or 1), "max": hi})
    return out


def giftcard_list_data() -> dict:
    items = _load("giftcards", _ttl(), lambda: get_supplier().giftcard_categories())
    return {"items": [{"id": i["category_id"], "name": i["name"], "note": i.get("note") or ""} for i in items]}


def giftcard_detail_data(category_id: str, markup: Decimal) -> dict:
    data = _load(f"gc:{category_id}", 120, lambda: get_supplier().giftcard_offers(category_id))
    return {"id": data.get("category_id", category_id), "name": data.get("name", ""), "note": data.get("note") or "",
            "offers": _stock_offers(data.get("offers", []), "card_id", markup)}


def gamekey_list_data() -> dict:
    items = _load("gamekeys", _ttl(), lambda: get_supplier().gamekey_categories())
    return {"items": [{"id": i["game_id"], "name": i["name"], "region": i.get("region") or "",
                       "platform": i.get("platform") or "", "region_restriction": bool(i.get("region_restriction"))}
                      for i in items]}


def gamekey_detail_data(game_id: str, markup: Decimal) -> dict:
    data = _load(f"gk:{game_id}", 120, lambda: get_supplier().gamekey_offers(game_id))
    return {"id": data.get("game_id", game_id), "name": data.get("GameName") or data.get("name") or "",
            "region": data.get("region") or "", "platform": data.get("platform") or "",
            "region_restriction": bool(data.get("region_restriction")),
            "offers": _stock_offers(data.get("keys", []), "key_id", markup)}


def gamekey_regions_data(game_id: str) -> dict:
    data = _load(f"gkr:{game_id}", _ttl(), lambda: get_supplier().gamekey_regions(game_id))
    pick = lambda xs: [{"code": x.get("code"), "name": x.get("name")} for x in xs or []]  # noqa: E731
    return {"region_type": data.get("region_type") or "", "available": pick(data.get("available")),
            "unavailable": pick(data.get("unavailable"))}


def steam_rates_data() -> dict:
    data = _load("steam_rates", 300, lambda: get_supplier().steam_rates())
    return {"rates": {k: str(v) for k, v in (data.get("rates") or {}).items()}, "updated_at": data.get("updated_at")}


def steam_quote_data(currency: str, amount: Decimal, markup: Decimal) -> dict:
    from ..orders_service import STEAM_CURRENCIES, steam_nominal_usd
    if currency not in STEAM_CURRENCIES or amount <= 0:
        raise HTTPException(422, "Валюта: USD, RUB, UAH или KZT, сумма больше нуля")
    rates = _load("steam_rates", 300, lambda: get_supplier().steam_rates()).get("rates") or {}
    nominal = steam_nominal_usd(currency, amount, rates)
    return {"currency": currency, "amount": f"{amount}", "usd": f"{nominal:.2f}", "price": f"{sell_price(nominal, markup):.2f}"}


def steam_gift_list_data() -> dict:
    # the supplier allows 1 request / 3 min for this list: keep it for 3 hours
    games = _load("steam_gift_games", 3 * 3600, lambda: get_supplier().steam_gift_games())
    return {"items": [{"id": str(g["appid"]), "name": g.get("name", "")} for g in games if g.get("appid")]}


def steam_gift_detail_data(appid: int, markup: Decimal) -> dict:
    data = _load(f"sg:{appid}", 1800, lambda: get_supplier().steam_gift_game(appid))
    offers = []
    for o in data.get("offers", []):
        regs = [{"region": r.get("region"), "price": f"{sell_price(r['price'], markup):.2f}"}
                for r in o.get("regions", []) if r.get("region") and r.get("price") not in (None, "")]
        if regs:
            offers.append({"id": str(o.get("sub_id")), "name": o.get("name", ""), "regions": regs})
    return {"id": str(data.get("appid", appid)), "offers": offers}


def manual_list_data() -> dict:
    items = _load("manual", _ttl(), lambda: get_supplier().manual_services())
    return {"items": [{"id": str(i["id"]), "name": i.get("name", ""), "kind": i.get("kind") or "",
                       "chat": bool(i.get("chat")), "info": i.get("info") or ""} for i in items]}


def manual_detail_data(service_id: str, markup: Decimal) -> dict:
    data = _load(f"ms:{service_id}", 120, lambda: get_supplier().manual_offers(service_id))
    cat = data.get("category") or {}
    return {"id": str(data.get("manual_service_id", service_id)), "name": cat.get("name", ""),
            "chat": bool(cat.get("chat")), "info": data.get("info") or "",
            "fields": [{"key": f.get("code"), "label": f.get("name") or f.get("code")} for f in data.get("fields") or []],
            "offers": [{"id": str(o["id"]), "name": o.get("name", ""), "price": f"{sell_price(o['price_usd'], markup):.2f}",
                        "minutes": o.get("delivery_minutes"), "note": o.get("note_product") or ""}
                       for o in data.get("items", [])]}


def _mk(db: Session, user: User | None) -> Decimal:
    return markup_for(db, user.id if user else None)


@router.get("/giftcards")
def giftcards():
    return giftcard_list_data()


@router.get("/giftcards/{category_id}")
def giftcard(category_id: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return giftcard_detail_data(category_id, _mk(db, user))


@router.get("/gamekeys")
def gamekeys():
    return gamekey_list_data()


@router.get("/gamekeys/{game_id}")
def gamekey(game_id: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return gamekey_detail_data(game_id, _mk(db, user))


@router.get("/gamekeys/{game_id}/regions")
def gamekey_regions(game_id: str):
    return gamekey_regions_data(game_id)


@router.get("/steam/rates")
def steam_rates():
    return steam_rates_data()


@router.get("/steam/quote")
def steam_quote(currency: str, amount: Decimal, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return steam_quote_data(currency.upper(), amount, _mk(db, user))


class SteamLoginIn(BaseModel):
    login: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")


@router.post("/steam/check-login")
def steam_check_login(data: SteamLoginIn):
    try:
        r = get_supplier().steam_check_login(data.login)
    except SupplierError as e:
        raise supplier_http_error(e)
    return {"can_refill": bool(r.get("can_refill")), "unverified": bool(r.get("unverified"))}


@router.get("/steam-gifts")
def steam_gifts():
    return steam_gift_list_data()


@router.get("/steam-gifts/{appid}")
def steam_gift(appid: int, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return steam_gift_detail_data(appid, _mk(db, user))


@router.get("/manual")
def manual_services():
    return manual_list_data()


@router.get("/manual/{service_id}")
def manual_service(service_id: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    return manual_detail_data(service_id, _mk(db, user))
