"""Personal cabinet: summary, statistics, login history, and the site's boot script."""
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..apikeys import api_allowed
from ..config import get_settings
from ..db import get_db
from ..deps import current_user, optional_user
from ..models import LedgerEntry, LoginEvent, Order, User

router = APIRouter(tags=["account"])

DONE = ("completed",)
REFUND = ("refunded", "failed")


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name) if name else ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def user_public(user: User, db: Session) -> dict:
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role,
            "created_at": _utc(user.created_at).isoformat(), "api_allowed": api_allowed(db, user)}


@router.get("/api/boot.js", include_in_schema=False)
def boot_js(user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Loaded by the website before its main script: tells it that it runs live and who is logged in."""
    s = get_settings()
    data = {"live": True, "brand": s.brand_name, "user": user_public(user, db) if user else None,
            "support": {"telegram": s.support_telegram, "email": s.support_email},
            "topup": {"min": f"{s.topup_min_usd}", "max": f"{s.topup_max_usd}"}}
    body = "window.SHOP=" + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + ";"
    return Response(body, media_type="application/javascript; charset=utf-8",
                    headers={"Cache-Control": "no-store"})


@router.get("/api/account/summary")
def summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.refresh(user)
    real = [Order.user_id == user.id, Order.is_test.is_(False)]
    total = db.scalar(select(func.count()).select_from(Order).where(*real)) or 0
    done, spent = db.execute(select(func.count(), func.coalesce(func.sum(Order.price), 0))
                             .where(*real, Order.status.in_(DONE))).one()
    topped = db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0))
                       .where(LedgerEntry.user_id == user.id, LedgerEntry.reason == "topup")) or 0
    return {**user_public(user, db), "balance": f"{user.balance:.4f}", "orders_total": total,
            "orders_done": done, "spent_total": f"{spent:.4f}", "topped_up_total": f"{topped:.4f}"}


def _buckets(period: str, tz: ZoneInfo, now: datetime, first: datetime | None) -> tuple[list[datetime], str]:
    """Local bucket starts (oldest first) and the bucket unit."""
    local = now.astimezone(tz)
    if period == "24h":
        top = local.replace(minute=0, second=0, microsecond=0)
        return [top - timedelta(hours=23 - i) for i in range(24)], "hour"
    if period in ("7d", "30d"):
        n = 7 if period == "7d" else 30
        day = local.replace(hour=0, minute=0, second=0, microsecond=0)
        # build by calendar date (DST-safe), then attach the zone
        return [datetime.combine((day - timedelta(days=n - 1 - i)).date(), datetime.min.time(), tz)
                for i in range(n)], "day"
    start = (first or now).astimezone(tz)
    end_idx = local.year * 12 + local.month - 1
    start_idx = max(min(start.year * 12 + start.month - 1, end_idx - 3), end_idx - 35)  # 4..36 months
    out = [datetime(i // 12, i % 12 + 1, 1, tzinfo=tz) for i in range(start_idx, end_idx + 1)]
    return out, "month"


def _index(starts: list[datetime], t: datetime) -> int:
    lo, hi = 0, len(starts) - 1
    if t < starts[0]:
        return -1
    while lo < hi:  # last start <= t
        mid = (lo + hi + 1) // 2
        if starts[mid] <= t:
            lo = mid
        else:
            hi = mid - 1
    return lo


@router.get("/api/account/stats")
def stats(period: str = Query("7d", pattern="^(24h|7d|30d|all)$"), tz: str | None = Query(None, max_length=64),
          user: User = Depends(current_user), db: Session = Depends(get_db)):
    zone = _zone(tz)
    now = datetime.now(timezone.utc)
    first = db.scalar(select(func.min(Order.created_at)).where(Order.user_id == user.id, Order.is_test.is_(False)))
    starts, unit = _buckets(period, zone, now, _utc(first) if first else _utc(user.created_at))
    since = starts[0].astimezone(timezone.utc)
    pts = [{"start": s.isoformat(), "c": 0, "d": 0, "r": 0} for s in starts]
    types: dict[str, dict] = {}
    spent = 0
    rows = db.execute(select(Order.created_at, Order.status, Order.product_type, Order.price)
                      .where(Order.user_id == user.id, Order.is_test.is_(False), Order.created_at >= since)).all()
    for created, status, ptype, price in rows:
        i = _index(starts, _utc(created).astimezone(zone))
        if i < 0:
            continue
        t = types.setdefault(ptype, {"type": ptype, "c": 0, "d": 0, "r": 0, "sum": 0})
        pts[i]["c"] += 1
        t["c"] += 1
        if status in DONE:
            pts[i]["d"] += 1
            t["d"] += 1
            t["sum"] += price
            spent += price
        elif status in REFUND:
            pts[i]["r"] += 1
            t["r"] += 1
    topped = db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0))
                       .where(LedgerEntry.user_id == user.id, LedgerEntry.reason == "topup",
                              LedgerEntry.created_at >= since)) or 0
    tlist = sorted(types.values(), key=lambda x: -x["c"])
    for t in tlist:
        t["sum"] = f"{t['sum']:.4f}"
    return {"period": period, "unit": unit, "tz": zone.key, "points": pts,
            "created": sum(p["c"] for p in pts), "completed": sum(p["d"] for p in pts),
            "refunded": sum(p["r"] for p in pts), "spent": f"{spent:.4f}", "topped_up": f"{topped:.4f}",
            "types": tlist}


@router.get("/api/account/logins")
def logins(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(LoginEvent).where(LoginEvent.user_id == user.id)
                      .order_by(LoginEvent.id.desc()).limit(20)).all()
    return {"items": [{"kind": e.kind, "ip": e.ip, "user_agent": e.user_agent,
                       "created_at": _utc(e.created_at).isoformat()} for e in rows]}
