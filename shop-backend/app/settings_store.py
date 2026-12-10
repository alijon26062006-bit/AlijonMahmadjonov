from decimal import Decimal, InvalidOperation

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Setting

MARKUP_KEY = "markup_percent"
SALES_KEY = "sales_enabled"
MAX_ORDER_KEY = "max_order_usd"
DAILY_KEY = "daily_user_usd"


def _get(db: Session, key: str) -> str | None:
    row = db.get(Setting, key)
    return row.value if row is not None else None


def _set(db: Session, key: str, value: str) -> None:
    for _ in range(2):  # two writers may create the same key at once: the loser updates instead
        row = db.get(Setting, key, populate_existing=True)
        if row is None:
            db.add(Setting(key=key, value=value))
        else:
            row.value = value
        try:
            db.commit()
            return
        except IntegrityError:
            db.rollback()
    raise RuntimeError(f"could not save setting {key}")


def _dec(db: Session, key: str, default: Decimal) -> Decimal:
    raw = _get(db, key)
    try:
        return Decimal(raw) if raw is not None else default
    except InvalidOperation:
        return default


def get_markup(db: Session) -> Decimal:
    return _dec(db, MARKUP_KEY, get_settings().default_markup_percent)


def set_markup(db: Session, value: Decimal) -> None:
    _set(db, MARKUP_KEY, str(value))


def sales_enabled(db: Session) -> bool:
    return _get(db, SALES_KEY) != "0"


def set_sales_enabled(db: Session, on: bool) -> None:
    _set(db, SALES_KEY, "1" if on else "0")


def get_limits(db: Session) -> dict[str, Decimal]:
    s = get_settings()
    return {"max_order_usd": _dec(db, MAX_ORDER_KEY, s.default_max_order_usd),
            "daily_user_usd": _dec(db, DAILY_KEY, s.default_daily_user_usd)}


def set_limits(db: Session, max_order_usd: Decimal, daily_user_usd: Decimal) -> None:
    _set(db, MAX_ORDER_KEY, str(max_order_usd))
    _set(db, DAILY_KEY, str(daily_user_usd))


API_MODE_KEY = "api_access_mode"


def api_access_mode(db: Session) -> str:
    """'all' (default) — every registered client; 'approval' — only clients the admin switched on."""
    return "approval" if _get(db, API_MODE_KEY) == "approval" else "all"


def set_api_access_mode(db: Session, mode: str) -> None:
    _set(db, API_MODE_KEY, "all" if mode == "all" else "approval")


def markup_for(db: Session, user_id: int | None) -> Decimal:
    """The client's personal markup if the admin set one, otherwise the shop's markup."""
    if user_id is not None:
        from .models import User
        u = db.get(User, user_id)
        if u is not None and u.markup_percent is not None:
            return Decimal(u.markup_percent)
    return get_markup(db)
