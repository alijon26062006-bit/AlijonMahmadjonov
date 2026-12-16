"""Что делать с уведомлением банка и со счетами, у которых вышло время.

Здесь нет Telegram: сообщения отправляет ``notifier`` (в боте — настоящий,
в тестах — подделка). Поэтому всю логику можно проверить тестами.
"""

from __future__ import annotations

import dataclasses
import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Protocol

from dcpay import parser
from dcpay.matcher import choose_invoice

from . import db

log = logging.getLogger("dcpay.service")

# Исходы — для логов и тестов.
IGNORED = "ignored"        # не зачисление (списание, реклама…)
DUPLICATE = "duplicate"    # это уведомление уже учтено
MATCHED = "matched"        # нашли счёт и засчитали
UNMATCHED = "unmatched"    # деньги пришли, счёта с такой суммой нет
MANUAL = "manual"          # пришли, но сами не засчитываем (комиссия, валюта)


class Notifier(Protocol):
    async def paid(self, invoice: dict, payment: dict) -> None: ...
    async def unmatched(self, merchant_id: int, payment: dict) -> None: ...
    async def manual(self, merchant_id: int, payment: dict, reason_key: str) -> None: ...
    async def expired(self, invoice: dict) -> None: ...


def _reason_key(reason: str) -> str:
    if "комисси" in reason:
        return "reason_fee"
    if "валют" in reason:
        return "reason_currency"
    return "reason_other"


class Service:
    def __init__(self, conn: sqlite3.Connection, notifier: Notifier,
                 clock: Callable[[], datetime] = db.utcnow) -> None:
        self.conn = conn
        self.notifier = notifier
        self.clock = clock

    async def on_bank_message(self, merchant_id: int, message_id: int, text: str,
                              sent_at: datetime | None) -> str:
        """Новое сообщение от бота банка в аккаунте продавца."""
        event = parser.parse(text)
        if not event.is_credit:
            return IGNORED

        # Для сверки берём время, когда Telegram доставил сообщение: оно точное
        # (до секунды) и по тем же часам, что и время создания счёта.
        when = sent_at or event.happened_at or self.clock()
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        event_at = dataclasses.replace(event, happened_at=when)

        reason = parser.auto_accept_check(event_at)
        status = MANUAL if reason else UNMATCHED
        payment_id = db.add_payment(
            self.conn, merchant_id, tg_message_id=message_id, bank_code=event.code,
            amount=event.credited if event.credited is not None else event.amount,
            currency=event.currency, sender=event.sender, happened_at=when,
            status=status, reason=reason, now=self.clock(),
        )
        if payment_id is None:
            return DUPLICATE
        payment = db.get_payment(self.conn, payment_id)

        if reason:
            await self.notifier.manual(merchant_id, payment, _reason_key(reason))
            return MANUAL

        candidates = db.live_candidates(self.conn, merchant_id, event.credited, event.currency)
        invoice = choose_invoice(event_at, candidates)
        if invoice is None:
            await self.notifier.unmatched(merchant_id, payment)
            return UNMATCHED

        if not db.mark_paid(self.conn, invoice["id"], by="auto", payment_id=payment_id,
                            now=self.clock()):
            # Счёт успели закрыть вручную между поиском и отметкой.
            await self.notifier.unmatched(merchant_id, payment)
            return UNMATCHED
        db.link_payment(self.conn, payment_id, invoice["id"])
        await self.notifier.paid(db.get_invoice(self.conn, invoice["id"]),
                                 db.get_payment(self.conn, payment_id))
        return MATCHED

    async def tick(self) -> int:
        """Закрыть счета, у которых вышло время, и сказать об этом покупателям."""
        expired = db.expire_due(self.conn, self.clock())
        for inv in expired:
            if inv.get("buyer_id"):
                try:
                    await self.notifier.expired(inv)
                except Exception:
                    log.exception("Не удалось сообщить об окончании счёта %s", inv["id"])
        return len(expired)
