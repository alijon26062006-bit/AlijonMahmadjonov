"""Client for the supplier API (read-only part for step 1).

The API key is read from settings (.env) and is never logged or returned to clients.
"""
import logging
import re
import time
from typing import Any

import httpx

from .config import get_settings

log = logging.getLogger("supplier")


_SEG_RE = re.compile(r"[A-Za-z0-9_.:@-]{1,128}")


class SupplierError(Exception):
    """Supplier answered with an error or is unreachable."""

    def __init__(self, message: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code

    @property
    def outcome_unknown(self) -> bool:
        """True when we can't know whether the supplier accepted (and charged) the request:
        timeout / connection error / 5xx / unreadable success. 4xx means it was rejected."""
        if self.code in ("unreachable",):
            return True
        if self.code == "no_key":
            return False
        return self.status is None or self.status >= 500 or (self.code == "bad_json" and self.status < 400)


class SupplierClient:
    def __init__(self, base_url: str, api_key: str, timeout: float = 20.0, transport=None):
        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/api/v2",
            headers={"X-API-Key": api_key, "Accept": "application/json"},
            timeout=timeout,
            transport=transport,
        )
        self._has_key = bool(api_key)

    def close(self):
        self._client.close()

    def _req(self, method: str, path: str, **kw) -> dict[str, Any]:
        if not self._has_key:
            raise SupplierError("Ключ поставщика не задан (SUPPLIER_API_KEY в .env)", code="no_key")
        t0 = time.monotonic()
        try:
            r = self._client.request(method, path, **kw)
        except httpx.HTTPError as e:
            log.warning("supplier %s %s failed: %s", method, path, type(e).__name__)
            raise SupplierError("Поставщик недоступен, попробуйте позже", code="unreachable") from e
        ms = int((time.monotonic() - t0) * 1000)
        log.info("supplier %s %s -> %s in %sms", method, path, r.status_code, ms)
        try:
            data = r.json()
        except ValueError:
            raise SupplierError("Поставщик вернул неверный ответ", status=r.status_code, code="bad_json")
        if r.status_code >= 400 or not data.get("ok", False):
            raise SupplierError(str(data.get("error") or "Ошибка поставщика"), status=r.status_code,
                                code=data.get("code"))
        return data

    # ---- covers (product images from the supplier) ----
    def fetch_media(self, url: str, max_bytes: int = 3_000_000) -> tuple[bytes, str]:
        """Download a cover image. Only from the supplier's own host (the URL comes from its catalog)."""
        base = httpx.URL(str(self._client.base_url))
        u = base.join(url) if not url.startswith(("http://", "https://")) else httpx.URL(url)
        # covers live under /api/v2/media/… and the API host serves the same path: always fetch from it,
        # so the key and the request never go to any other host
        if u.scheme not in ("https", "http") or not u.path.startswith("/api/v2/media/") or ".." in u.path:
            raise SupplierError("Картинка не с сервера поставщика", code="bad_media")
        u = base.copy_with(path=u.path, query=None)
        try:
            with self._client.stream("GET", u, headers={"Accept": "image/*"}) as r:
                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                if r.status_code != 200 or not ctype.startswith("image/") or ctype == "image/svg+xml":
                    raise SupplierError("Картинка недоступна", status=r.status_code, code="bad_media")
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > max_bytes:
                        raise SupplierError("Картинка слишком большая", code="bad_media")
        except httpx.HTTPError as e:
            raise SupplierError("Поставщик недоступен", code="unreachable") from e
        return bytes(buf), ctype

    # ---- account ----
    def me(self) -> dict:
        return self._req("GET", "/me")

    def balance(self) -> dict:
        return self._req("GET", "/balance")

    # ---- top-ups ----
    def topup_categories(self) -> list[dict]:
        items, cursor = [], None
        for _ in range(50):  # safety cap on pages
            params = {"limit": "500", "include_ui": "1"}  # include_ui → cover imageurl
            if cursor:
                params["cursor"] = cursor
            data = self._req("GET", "/topups", params=params)
            items.extend(data.get("items", []))
            meta = data.get("meta") or {}
            cursor = meta.get("next_cursor")
            if not meta.get("has_more") or not cursor:
                break
        return items

    def topup_offers(self, category_id: str) -> dict:
        return self._req("GET", "/topups/offers", params={"category_id": category_id})

    def validate_id_games(self) -> list[dict]:
        return self._req("GET", "/topups/validate-id").get("items", [])

    def validate_id(self, category_id: str, fields: dict[str, str]) -> dict:
        return self._req("POST", "/topups/validate-id", json={"category_id": category_id, "fields": fields})

    def topup_order(self, category_id: str, offer_id: str, fields: dict[str, str], idempotency_key: str) -> dict:
        return self._req("POST", "/topups/order", headers={"Idempotency-Key": idempotency_key},
                         json={"category_id": category_id, "offer_id": offer_id, "fields": fields})

    def _paged(self, path: str, extra: dict | None = None) -> list[dict]:
        items, cursor = [], None
        for _ in range(50):  # safety cap on pages
            params = {"limit": "500", **(extra or {})}
            if cursor:
                params["cursor"] = cursor
            data = self._req("GET", path, params=params)
            items.extend(data.get("items", []))
            meta = data.get("meta") or {}
            cursor = meta.get("next_cursor")
            if not meta.get("has_more") or not cursor:
                break
        return items

    # ---- gift cards ----
    def giftcard_categories(self) -> list[dict]:
        return self._paged("/giftcards", {"include_ui": "1"})

    def giftcard_offers(self, category_id: str) -> dict:
        return self._req("GET", "/giftcards/cards", params={"category_id": category_id})

    def giftcard_order(self, category_id: str, card_id: str, quantity: int, idempotency_key: str) -> dict:
        return self._req("POST", "/giftcards/order", headers={"Idempotency-Key": idempotency_key},
                         json={"category_id": category_id, "card_id": card_id, "quantity": quantity})

    # ---- game keys ----
    def gamekey_categories(self) -> list[dict]:
        return self._paged("/gamekeys", {"include_ui": "1"})

    def gamekey_offers(self, game_id: str) -> dict:
        return self._req("GET", "/gamekeys/keys", params={"game_id": game_id})

    def gamekey_regions(self, game_id: str) -> dict:
        return self._req("GET", "/gamekeys/region-restriction", params={"game_id": game_id})

    def gamekey_order(self, game_id: str, key_id: str, quantity: int, idempotency_key: str) -> dict:
        return self._req("POST", "/gamekeys/order", headers={"Idempotency-Key": idempotency_key},
                         json={"game_id": game_id, "key_id": key_id, "quantity": quantity})

    # ---- Steam wallet top-up ----
    def steam_rates(self) -> dict:
        return self._req("GET", "/steam-topup/rates")

    def steam_check_login(self, login: str) -> dict:
        return self._req("POST", "/steam-topup/check-login", json={"steamLogin": login})

    def steam_topup_order(self, login: str, currency: str, amount: str, idempotency_key: str) -> dict:
        return self._req("POST", "/steam-topup/order", headers={"Idempotency-Key": idempotency_key},
                         json={"steamLogin": login, "currency": currency, "amount": amount})

    # ---- Steam gifts (games list: max 1 request / 3 min — always cached) ----
    def steam_gift_games(self) -> list[dict]:
        return self._req("GET", "/steam-gifts/games").get("games", [])

    def steam_gift_game(self, appid: int) -> dict:
        return self._req("GET", f"/steam-gifts/games/{int(appid)}")

    def steam_gift_order(self, invite_url: str, sub_id: int, app_id: int, region: str, idempotency_key: str) -> dict:
        return self._req("POST", "/steam-gifts/order", headers={"Idempotency-Key": idempotency_key},
                         json={"invite_url": invite_url, "sub_id": sub_id, "app_id": app_id, "region": region})

    # ---- manual services ----
    def manual_services(self) -> list[dict]:
        return self._req("GET", "/manual-services", params={"include_ui": "1"}).get("items", [])

    def manual_offers(self, service_id: str) -> dict:
        return self._req("GET", f"/manual-services/{_seg(service_id)}/offers")

    def manual_order(self, service_id: str, product_id: str, fields: dict[str, str], idempotency_key: str) -> dict:
        return self._req("POST", "/manual-services/order", headers={"Idempotency-Key": idempotency_key},
                         json={"manual_service_id": service_id, "product_id": product_id, "fields": fields})

    def manual_chat(self, supplier_order_id: str) -> dict:
        return self._req("GET", f"/manual-services/orders/{_seg(supplier_order_id)}/chat")

    def manual_chat_send(self, supplier_order_id: str, body: str) -> dict:
        # multipart/form-data (text only; (None, value) makes httpx send a plain form field)
        return self._req("POST", f"/manual-services/orders/{_seg(supplier_order_id)}/chat", files={"body": (None, body)})

    # ---- telegram ----
    def telegram_stars(self) -> dict:
        return self._req("GET", "/telegram/stars")

    def telegram_premium(self) -> dict:
        return self._req("GET", "/telegram/premium")

    def telegram_stars_buy(self, username: str, quantity: int) -> dict:
        # NB: the supplier documents no Idempotency-Key for Telegram — never auto-retry this call
        return self._req("POST", "/telegram/stars/buy", json={"telegram_username": username, "quantity": quantity})

    def telegram_premium_buy(self, username: str, months: int) -> dict:
        return self._req("POST", "/telegram/premium/buy", json={"telegram_username": username, "months": months})

    # ---- orders ----
    def get_order(self, supplier_order_id: str) -> dict:
        return self._req("GET", f"/orders/{_seg(supplier_order_id)}")


def _seg(value) -> str:
    """One safe URL path segment (ids come from users / the supplier: no slashes, no dots-only)."""
    v = str(value)
    if not _SEG_RE.fullmatch(v) or set(v) <= {"."}:
        raise SupplierError("Не найдено", status=404, code="not_found")
    return v


class TTLCache:
    def __init__(self):
        self._data: dict[str, tuple[float, Any]] = {}

    def get(self, key: str, ttl: int, loader):
        hit = self._data.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        value = loader()
        self._data[key] = (time.monotonic(), value)
        return value

    def clear(self):
        self._data.clear()


cache = TTLCache()
_client: SupplierClient | None = None


def get_supplier() -> SupplierClient:
    global _client
    if _client is None:
        s = get_settings()
        _client = SupplierClient(s.supplier_api_url, s.supplier_api_key, s.supplier_timeout_seconds)
    return _client


def set_supplier(client: SupplierClient | None) -> None:
    """Used by tests to inject a client."""
    global _client
    _client = client
    cache.clear()
