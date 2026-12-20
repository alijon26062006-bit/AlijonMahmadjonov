"""Dollar → somoni for bank transfers.

The rate comes from the National Bank of Tajikistan (nbt.tj publishes the official rate every day, also on
weekends). It is fetched once an hour and kept in the database, so a restart or a short outage of nbt.tj changes
nothing: the last known rate is used. The owner can add a markup (banks sell dollars dearer than the official
rate) or type a rate by hand — both in the admin panel.

The client sees «$100 → 926.83 сомони»; the invoice keeps the rate it was made with, so the amount to transfer
never changes after the invoice is created.
"""
import logging
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation

import httpx
from sqlalchemy.orm import Session

from .config import get_settings
from .notify import esc, notify
from .settings_store import _get, _set

log = logging.getLogger("shop.fx")

NBT_KEY = "fx_nbt_usd"  # "9.2683|2026-12-20|2026-12-20T05:00:00+00:00" — rate | rate's date | when we fetched it
MARKUP_KEY = "fx_markup_percent"
MANUAL_KEY = "fx_manual_rate"  # empty = automatic (official rate + markup)
RATE_Q, TJS_Q = Decimal("0.0001"), Decimal("0.01")
SANE = (Decimal("1"), Decimal("100"))  # a dollar never costs 1 or 100 somoni: anything else is a broken answer
STALE_DAYS = 3
DUSHANBE = timezone(timedelta(hours=5))  # Tajikistan: UTC+5 all year, the bank's day starts there

_lock = threading.Lock()
_last_try = 0.0


class FxError(Exception):
    pass


def parse_nbt(xml: bytes, code: str = "USD") -> tuple[Decimal, str]:
    """(somoni for 1 unit, date of the rate) from the bank's XML."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise FxError(f"не XML: {e}") from None
    for v in root.iter("Valute"):
        if (v.findtext("CharCode") or "").strip().upper() == code:
            try:
                value = Decimal((v.findtext("Value") or "").strip().replace(",", "."))
                nominal = Decimal((v.findtext("Nominal") or "1").strip() or "1")
            except InvalidOperation:
                raise FxError("курс не число") from None
            rate = (value / nominal).quantize(RATE_Q)
            if code == "USD" and not SANE[0] < rate < SANE[1]:
                raise FxError(f"странный курс {rate}")
            return rate, (root.get("Date") or "")[:10]
    raise FxError(f"нет {code} в ответе")


def fetch_nbt(day: date | None = None) -> tuple[Decimal, str]:
    day = day or datetime.now(DUSHANBE).date()
    try:
        r = httpx.get(get_settings().nbt_rates_url, params={"date": day.isoformat(), "export": "xmlout"},
                      timeout=10, follow_redirects=True)
    except httpx.HTTPError as e:
        raise FxError(f"нет связи с nbt.tj: {e.__class__.__name__}") from None
    if r.status_code != 200:
        raise FxError(f"nbt.tj ответил {r.status_code}")
    return parse_nbt(r.content[:2_000_000])


def stored(db: Session) -> dict | None:
    raw = _get(db, NBT_KEY)
    if not raw:
        return None
    try:
        rate, day, at = raw.split("|")
        return {"rate": Decimal(rate), "date": day, "fetched_at": at}
    except (ValueError, InvalidOperation):
        return None


def refresh(db: Session) -> dict | None:
    """Fetch today's official rate and keep it. On failure the old one stays (and the owner hears about it
    if it gets old)."""
    global _last_try
    with _lock:
        _last_try = time.monotonic()
        try:
            rate, day = fetch_nbt()
        except FxError as e:
            log.warning("NBT rate: %s", e)
            old = stored(db)
            if old is None or (datetime.now(DUSHANBE).date() - date.fromisoformat(old["date"] or "2000-01-01")).days >= STALE_DAYS:
                notify(f"💱 Не получается взять курс сомони у Нацбанка ({esc(str(e))}). "
                       "Счета в сомони считаются по последнему известному курсу. Курс можно задать вручную: "
                       "админка → Настройки → Курс сомони.", dedupe_key="fx_down", every_seconds=12 * 3600)
            return old
        _set(db, NBT_KEY, f"{rate}|{day}|{datetime.now(timezone.utc).isoformat(timespec='seconds')}")
        return stored(db)


def get_markup(db: Session) -> Decimal:
    try:
        return Decimal(_get(db, MARKUP_KEY) or "0")
    except InvalidOperation:
        return Decimal("0")


def get_manual(db: Session) -> Decimal | None:
    try:
        v = Decimal(_get(db, MANUAL_KEY) or "")
    except InvalidOperation:
        return None
    return v if v > 0 else None


def set_rate_settings(db: Session, markup: Decimal, manual: Decimal | None) -> None:
    _set(db, MARKUP_KEY, str(markup))
    _set(db, MANUAL_KEY, str(manual) if manual else "")


def quote(db: Session) -> dict | None:
    """The rate clients pay by now, or None if there is none yet (never fetched and not set by hand)."""
    nbt = stored(db)
    if nbt is None and time.monotonic() - _last_try > 60:  # first start: try once, not on every request
        nbt = refresh(db)
    manual, markup = get_manual(db), get_markup(db)
    if manual:
        rate = manual
    elif nbt:
        rate = (nbt["rate"] * (1 + markup / 100)).quantize(RATE_Q, ROUND_HALF_UP)
    else:
        return None
    return {"rate": rate, "source": "manual" if manual else "nbt", "markup": markup,
            "nbt": nbt["rate"] if nbt else None, "nbt_date": nbt["date"] if nbt else None,
            "fetched_at": nbt["fetched_at"] if nbt else None}


def to_tjs(usd: Decimal, rate: Decimal) -> Decimal:
    """Somoni to transfer for this many dollars — rounded up to a diram, so the shop never gets less."""
    return (Decimal(usd) * rate).quantize(TJS_Q, ROUND_CEILING)


def public(q: dict | None) -> dict | None:
    """What the site shows: the rate and where it comes from (the markup itself stays private)."""
    if q is None:
        return None
    return {"usd_tjs": f"{q['rate']:.4f}", "source": q["source"], "date": q["nbt_date"]}
