"""Sales analytics for the admin panel. Days are counted in the admin's time zone."""
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Order, Payment, User
from .payments_service import aware

Z = Decimal("0")


def _money(v) -> str:
    return f"{Decimal(v or 0):.2f}"


def _product(title: str) -> str:
    """«PUBG Mobile (Global) • 60 UC» → «PUBG Mobile (Global)» — the game / card / service."""
    return (title or "—").split(" • ")[0].strip()[:80]


def build(db: Session, period: str, zone: ZoneInfo) -> dict:
    now_local = datetime.now(zone)
    monthly = period == "12m"
    if monthly:
        y, m = now_local.year, now_local.month - 11
        while m <= 0:
            y, m = y - 1, m + 12
        start_local = datetime(y, m, 1, tzinfo=zone)
    else:
        days = int(period[:-1])
        start_local = datetime.combine(now_local.date() - timedelta(days=days - 1), time.min, zone)
    start = start_local.astimezone(timezone.utc)
    length = now_local - start_local
    prev_start = (start_local - length).astimezone(timezone.utc)

    def key(dt) -> str:
        loc = aware(dt).astimezone(zone)
        return f"{loc.year}-{loc.month:02d}" if monthly else loc.date().isoformat()

    buckets: list[str] = []
    cur = start_local
    while cur <= now_local:
        k = key(cur)
        if not buckets or buckets[-1] != k:
            buckets.append(k)
        cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1) if monthly else cur + timedelta(days=1)
    series = {k: {"revenue": Z, "cost": Z, "orders": 0, "refunded": 0, "topups": Z, "new_users": 0} for k in buckets}

    orders = db.execute(select(Order.created_at, Order.status, Order.price, Order.cost, Order.product_type,
                               Order.user_id, Order.title, Order.source)
                        .where(Order.is_test.is_(False), Order.created_at >= start)).all()
    by_type: dict = defaultdict(lambda: {"orders": 0, "revenue": Z, "profit": Z})
    by_product: dict = defaultdict(lambda: {"orders": 0, "revenue": Z, "profit": Z, "type": ""})
    by_client: dict = defaultdict(lambda: {"orders": 0, "revenue": Z, "profit": Z})
    by_source: dict = defaultdict(lambda: {"orders": 0, "revenue": Z})
    buyers = set()
    refunded_n, refunded_sum, created_n = 0, Z, 0
    for at, status, price, cost, ptype, uid, title, source in orders:
        b = series.get(key(at))
        created_n += 1
        if status == "refunded":
            refunded_n += 1
            refunded_sum += price
            if b:
                b["refunded"] += 1
        if status != "completed":
            continue
        profit = price - cost
        if b:
            b["revenue"] += price
            b["cost"] += cost
            b["orders"] += 1
        for agg in (by_type[ptype], by_client[uid], by_source[source]):
            agg["orders"] += 1
            agg["revenue"] += price
        by_type[ptype]["profit"] += profit
        by_client[uid]["profit"] += profit
        p = by_product[_product(title)]
        p["orders"] += 1
        p["revenue"] += price
        p["profit"] += profit
        p["type"] = ptype
        buyers.add(uid)

    for at, credited in db.execute(select(Payment.completed_at, Payment.credited)
                                   .where(Payment.status == "completed", Payment.completed_at >= start)).all():
        b = series.get(key(at))
        if b:
            b["topups"] += credited or Z
    topup_methods = [{"method": m, "count": n, "total": _money(s)} for m, n, s in db.execute(
        select(Payment.method, func.count(), func.coalesce(func.sum(Payment.credited), 0))
        .where(Payment.status == "completed", Payment.completed_at >= start).group_by(Payment.method)).all()]

    new_users = db.execute(select(User.id, User.created_at).where(User.created_at >= start)).all()
    for _, at in new_users:
        b = series.get(key(at))
        if b:
            b["new_users"] += 1
    # first purchase ever happened in this period = a new buyer
    first = dict(db.execute(select(Order.user_id, func.min(Order.created_at))
                            .where(Order.status == "completed", Order.is_test.is_(False))
                            .group_by(Order.user_id)).all())
    new_buyers = sum(1 for uid in buyers if first.get(uid) is not None and aware(first[uid]) >= start)
    new_user_ids = {i for i, _ in new_users}
    converted = sum(1 for i in new_user_ids if i in buyers)

    revenue = sum((v["revenue"] for v in series.values()), Z)
    cost = sum((v["cost"] for v in series.values()), Z)
    completed = sum(v["orders"] for v in series.values())
    prev_rev, prev_cost, prev_n = db.execute(select(func.coalesce(func.sum(Order.price), 0), func.coalesce(func.sum(Order.cost), 0),
                                                    func.count())
                                             .where(Order.is_test.is_(False), Order.status == "completed",
                                                    Order.created_at >= prev_start, Order.created_at < start)).one()

    names = dict(db.execute(select(User.id, User.username).where(User.id.in_(list(by_client)))).all()) if by_client else {}
    top_clients = sorted(by_client.items(), key=lambda x: x[1]["revenue"], reverse=True)[:10]
    top_products = sorted(by_product.items(), key=lambda x: x[1]["revenue"], reverse=True)[:10]

    def pct(a: Decimal, b: Decimal):
        return None if not b else f"{(Decimal(a) - Decimal(b)) / Decimal(b) * 100:.1f}"

    return {
        "period": period, "unit": "month" if monthly else "day", "from": start.isoformat(),
        "totals": {
            "revenue": _money(revenue), "cost": _money(cost), "profit": _money(revenue - cost),
            "margin": f"{((revenue - cost) / revenue * 100):.1f}" if revenue else "0.0",
            "orders": completed, "orders_created": created_n, "refunded": refunded_n,
            "refunded_sum": _money(refunded_sum),
            "avg_check": _money(revenue / completed) if completed else "0.00",
            "buyers": len(buyers), "new_buyers": new_buyers, "repeat_buyers": len(buyers) - new_buyers,
            "new_users": len(new_users), "new_users_bought": converted,
            "conversion": f"{converted / len(new_users) * 100:.1f}" if new_users else "0.0",
            "topups": _money(sum((v["topups"] for v in series.values()), Z)),
        },
        "previous": {"revenue": _money(prev_rev), "profit": _money(Decimal(prev_rev) - Decimal(prev_cost)), "orders": prev_n,
                     "revenue_change": pct(revenue, prev_rev),
                     "profit_change": pct(revenue - cost, Decimal(prev_rev) - Decimal(prev_cost)),
                     "orders_change": pct(Decimal(completed), Decimal(prev_n))},
        "series": [{"date": k, "revenue": _money(v["revenue"]), "profit": _money(v["revenue"] - v["cost"]),
                    "orders": v["orders"], "refunded": v["refunded"], "topups": _money(v["topups"]),
                    "new_users": v["new_users"]} for k, v in series.items()],
        "by_type": sorted([{"type": t, "orders": v["orders"], "revenue": _money(v["revenue"]), "profit": _money(v["profit"])}
                           for t, v in by_type.items()], key=lambda x: Decimal(x["revenue"]), reverse=True),
        "by_source": [{"source": s, "orders": v["orders"], "revenue": _money(v["revenue"])} for s, v in by_source.items()],
        "top_products": [{"name": n, "type": v["type"], "orders": v["orders"], "revenue": _money(v["revenue"]),
                          "profit": _money(v["profit"])} for n, v in top_products],
        "top_clients": [{"user_id": uid, "username": names.get(uid), "orders": v["orders"], "revenue": _money(v["revenue"]),
                         "profit": _money(v["profit"])} for uid, v in top_clients],
        "topup_methods": topup_methods,
    }
