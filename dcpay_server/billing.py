"""Оплата сервиса продавцами.

Правило: первые дни (по умолчанию 3) — бесплатно. Потом за каждый оплаченный
счёт с баланса продавца списывается комиссия (по умолчанию 0.10 TJS).
Списание делает сама база (триггер tr_invoice_billing) — при любой оплате:
по уведомлению банка, по чеку или вручную.

Баланс пополняется счётом в магазине владельца сервиса: продавец платит
владельцу на карту, уведомление банка владельца подтверждает оплату, и
триггер зачисляет деньги на баланс. Когда баланса не хватает на одну
комиссию, новые счета не создаются (уже выставленные — подтверждаются).
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from dcpay.amounts import format_amount

from . import db

log = logging.getLogger("dcpay.billing")

TOPUP_CHOICES = (1000, 2000, 5000, 10000)   # дирамы: 10, 20, 50, 100 TJS
MIN_TOPUP = 100                              # 1 TJS
LOW_PAYMENTS = 10                            # предупредить, когда хватает меньше чем на 10 оплат


def money(dirams: int) -> str:
    """Сумма со знаком: -30 → «-0.30»."""
    return ("-" if dirams < 0 else "") + format_amount(abs(dirams))


@dataclass(frozen=True)
class State:
    exempt: bool            # владелец сервиса или оплата выключена
    in_trial: bool
    trial_until: str | None
    balance: int
    fee: int

    @property
    def blocked(self) -> bool:
        """Новые счета нельзя: пробный кончился, а денег меньше одной комиссии."""
        return not self.exempt and not self.in_trial and self.balance < self.fee

    @property
    def payments_left(self) -> int | None:
        if self.exempt or self.fee <= 0:
            return None
        return max(0, self.balance // self.fee)


def state(conn: sqlite3.Connection, merchant_id: int, now: datetime | None = None) -> State:
    now = now or db.utcnow()
    m = db.get_merchant(conn, merchant_id) or {}
    fee = db.fee(conn)
    exempt = (not db.billing_on(conn) or fee <= 0 or merchant_id == db.billing_shop(conn))
    until = m.get("trial_until")
    in_trial = bool(until and until > db.iso(now))
    return State(exempt=exempt, in_trial=in_trial, trial_until=until,
                 balance=db.balance(conn, merchant_id), fee=fee)


def topup_available(conn: sqlite3.Connection) -> bool:
    shop = db.billing_shop(conn)
    return shop is not None and db.is_ready(db.get_merchant(conn, shop))


class Notifier(Protocol):
    async def billing_credit(self, merchant_id: int, row: dict, balance: int) -> None: ...
    async def billing_trial_over(self, merchant_id: int, st: State) -> None: ...
    async def billing_low(self, merchant_id: int, st: State) -> None: ...


async def tick(conn: sqlite3.Connection, notifier: Notifier, now: datetime | None = None) -> None:
    """Сообщения продавцам: пополнение пришло, пробный кончился, баланс на исходе."""
    now = now or db.utcnow()
    for row in db.unnotified_credits(conn):
        db.mark_ledger_notified(conn, row["id"])
        try:
            await notifier.billing_credit(row["merchant_id"], row, db.balance(conn, row["merchant_id"]))
        except Exception:
            log.exception("Не сообщил о пополнении %s", row["id"])

    if not db.billing_on(conn):
        return
    shop = db.billing_shop(conn)
    over = conn.execute(
        """SELECT id FROM merchants WHERE shop_name IS NOT NULL AND card_number IS NOT NULL
             AND blocked=0 AND trial_notified=0 AND trial_until IS NOT NULL AND trial_until<=?""",
        (db.iso(now),)).fetchall()
    for r in over:
        conn.execute("UPDATE merchants SET trial_notified=1 WHERE id=?", (r["id"],))
        if r["id"] == shop:
            continue
        try:
            await notifier.billing_trial_over(r["id"], state(conn, r["id"], now))
        except Exception:
            log.exception("Не сообщил о конце пробного периода %s", r["id"])

    fee = db.fee(conn)
    if fee <= 0:
        return
    low = conn.execute(
        """SELECT m.id FROM merchants m WHERE m.low_notified=0 AND m.blocked=0
             AND m.trial_notified=1 AND m.trial_until<=?
             AND (SELECT COALESCE(SUM(amount),0) FROM ledger l WHERE l.merchant_id=m.id) < ?
             AND EXISTS (SELECT 1 FROM ledger l WHERE l.merchant_id=m.id AND l.kind='fee')""",
        (db.iso(now), fee * LOW_PAYMENTS)).fetchall()
    for r in low:
        conn.execute("UPDATE merchants SET low_notified=1 WHERE id=?", (r["id"],))
        if r["id"] == shop:
            continue
        try:
            await notifier.billing_low(r["id"], state(conn, r["id"], now))
        except Exception:
            log.exception("Не предупредил о балансе %s", r["id"])
