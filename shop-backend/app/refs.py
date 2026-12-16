"""Short numbers people can read and dictate: a letter and a counter from the start.

    D-01, D-02 … D-100 …   order (донат)
    P-01 …                 top-up of the balance (пополнение)
    S-01 …                 support request (поддержка)
    T-01 …                 sandbox order made with a test API key (no money moves)

Each kind counts on its own, with no gaps, from 01. Older numbers (GM-…, PAY-…) stay valid and searchable.
Search forgives what a person does: small letters, spaces, a missing dash, missing leading zeros, the Russian
keyboard layout (д-1, п 7, с-03) — «d1», «Д-01» and «D-001» all find D-01.
"""
import re

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Counter

ORDER, TOPUP, TICKET, TEST_ORDER = "D", "P", "S", "T"
KIND = {ORDER: "order", TEST_ORDER: "order", TOPUP: "topup", TICKET: "ticket", "GM": "order", "PAY": "topup"}

# the letter a person may type instead, on a Russian layout or by sound
_PREFIX_RU = {"Д": "D", "П": "P", "Р": "P", "С": "S", "Т": "T"}
# Cyrillic letters that look exactly like Latin ones (for the older GM-/PAY- numbers)
_LOOKALIKE = str.maketrans("АВЕКМНОРСТХУЗавекмнорстхуз", "ABEKMHOPCTXY3ABEKMHOPCTXY3")
_SHORT_RE = re.compile(r"^([DPST])(\d{1,9})$")
_OLD_RE = re.compile(r"^(GM|PAY)([A-Z0-9]{4,})$")


def fmt(prefix: str, n: int) -> str:
    return f"{prefix}-{n:02d}"


def next_ref(db: Session, prefix: str) -> str:
    """The next number of this kind. Part of the caller's transaction: if it rolls back, the number is not used,
    so there are no gaps. On PostgreSQL the counter row stays locked until commit — two buyers never get the same."""
    for _ in range(3):
        n = db.execute(update(Counter).where(Counter.name == prefix).values(value=Counter.value + 1)
                       .returning(Counter.value)).scalar()
        if n is not None:
            return fmt(prefix, n)
        try:  # first number of this kind ever
            with db.begin_nested():
                db.execute(insert(Counter).values(name=prefix, value=1))
            return fmt(prefix, 1)
        except IntegrityError:
            continue  # someone else created it at the same moment: count again
    raise RuntimeError("counter busy")


def squash(q: str | None) -> str:
    """«d 01», «Д-1» → «D1»; «gm 7k4m» → «GM7K4M»: letters and digits only, Latin, upper case."""
    s = re.sub(r"[\s\-_.#№/]", "", (q or "").strip()).upper()
    if s[:1] in _PREFIX_RU:
        s = _PREFIX_RU[s[0]] + s[1:]
    return re.sub(r"[^A-Z0-9]", "", s.translate(_LOOKALIKE))


def canonical(q: str | None) -> str | None:
    """The exact stored form when the text is one of our numbers: «d1» → «D-01»; old numbers squashed."""
    s = squash(q)
    m = _SHORT_RE.match(s)
    if m:
        return fmt(m.group(1), int(m.group(2)))
    return s if _OLD_RE.match(s) else None


def kind_of(q: str | None) -> str | None:
    """'order' / 'topup' / 'ticket' when the text looks like one of our numbers, else None."""
    s = squash(q)
    m = _SHORT_RE.match(s) or _OLD_RE.match(s)
    return KIND[m.group(1)] if m else None


def same_number(column, q: str | None):
    """SQL condition: this row has exactly the number typed (in any of the forgiving spellings)."""
    c = canonical(q)
    if c is None:
        return None
    if _SHORT_RE.match(squash(q)):
        return column == c
    return func.upper(func.replace(column, "-", "")) == c


def matches(column, q: str | None):
    """SQL condition for a search box: the exact number when one is typed, otherwise «contains»."""
    exact = same_number(column, q)
    if exact is not None:
        return exact
    s = squash(q)
    if len(s) < 2:
        return None
    return func.upper(func.replace(column, "-", "")).like(f"%{s}%")


def find_ref(db: Session, model, q: str | None, **where):
    """The stored number of a row of `model` with this number (optionally only the given owner's), or None."""
    cond = same_number(model.public_id, q)
    if cond is None:
        return None
    stmt = select(model.public_id).where(cond)
    for k, v in where.items():
        stmt = stmt.where(getattr(model, k) == v)
    return db.scalar(stmt.limit(1))
