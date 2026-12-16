"""Выдача сумм с уникальными дирамами.

Пока счёт открыт, его сумма закреплена за ним на этой карте. Следующий
покупатель с той же ценой получает +0.01, затем +0.02 … до +0.99.
Занятость считают по карте, куда приходят деньги, а не по магазину:
два магазина на одной карте делят одни и те же суммы.

Цена 5.00: свободно всё → 5.00; занято 5.00 → 5.01; занято 5.00 и 5.01 → 5.02.
С ``allow_round=False`` ровная сумма не выдаётся никогда: 5.01, 5.02 …
(надёжнее: по привычке переводят ровно 5, и оплата уйдёт чужому счёту).
"""

from __future__ import annotations

import re
from collections.abc import Collection

MAX_TAIL = 99  # не больше +0.99 к цене


class NoFreeAmount(Exception):
    """Все суммы от цены до цены + 0.99 заняты открытыми счетами."""


def pick_amount(price: int, taken: Collection[int], *, allow_round: bool = True) -> int:
    """Первая свободная сумма для цены ``price`` (в дирамах).

    ``taken`` — суммы открытых счетов на этой карте, а также недавно
    закрытых, пока не прошёл запас на опоздавшую оплату.
    """
    if price <= 0:
        raise ValueError("цена должна быть больше нуля")
    start = 0 if allow_round else 1
    for tail in range(start, MAX_TAIL + 1):
        amount = price + tail
        if amount not in taken:
            return amount
    raise NoFreeAmount(price)


def format_amount(amount: int) -> str:
    """50001 → «500.01»."""
    return f"{amount // 100}.{amount % 100:02d}"


_PRICE_RE = re.compile(
    r"^\s*(\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[.,](\d{1,2}))?(?=\s|$)\s*(.*)$", re.S)


def parse_price(text: str) -> tuple[int, str] | None:
    """Разобрать то, что продавец написал боту: «50», «120.50 сумка», «1 000,5».

    Возвращает (цена в дирамах, описание) или None, если суммы нет.
    """
    m = _PRICE_RE.match(text or "")
    if not m:
        return None
    whole = re.sub(r"\D", "", m.group(1))
    frac = (m.group(2) or "0").ljust(2, "0")
    price = int(whole) * 100 + int(frac)
    if price <= 0:
        return None
    note = " ".join(m.group(3).split()).strip(" -—:")
    return price, note[:100]
