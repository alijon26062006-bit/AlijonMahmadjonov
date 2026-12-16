"""Что делать с уведомлением банка и со счетами, у которых вышло время.

Здесь нет Telegram: сообщения отправляет ``notifier`` (в боте — настоящий,
в тестах — подделка). Поэтому всю логику можно проверить тестами.
"""

from __future__ import annotations

import dataclasses
import logging
import re
import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Protocol

from dcpay import parser
from dcpay.amounts import format_amount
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


_MONEY_HINT = re.compile(r"\d[\d\s]*[.,]\d{2}\s*(TJS|сомон|somon)", re.IGNORECASE)


def ignored_reason(event: parser.BankEvent, text: str) -> str:
    """Почему сообщение банка не считается зачислением — для диагностики."""
    if event.kind == parser.DEBIT:
        return "списание с карты"
    if event.kind == parser.FAILED_DEBIT:
        return "ошибка списания"
    if _MONEY_HINT.search(text or ""):
        return "есть сумма, но формат не распознан — первая строка не «Zachislenie»"
    return "не уведомление о деньгах"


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
        outcome, reason, invoice_id = await self._process(merchant_id, message_id, event, sent_at)
        # Журнал для диагностики (/doctor): что стало с каждым сообщением банка.
        db.log_bank_message(
            self.conn, merchant_id, message_id, outcome=outcome, sent_at=sent_at,
            title=event.title, credited=event.credited, fee=event.fee, currency=event.currency,
            code=event.code, reason=reason or (ignored_reason(event, text) if outcome == IGNORED else None),
            invoice_id=invoice_id, now=self.clock())
        return outcome

    async def _process(self, merchant_id: int, message_id: int, event: parser.BankEvent,
                       sent_at: datetime | None) -> tuple[str, str | None, int | None]:
        if not event.is_credit:
            return IGNORED, None, None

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
            return DUPLICATE, self._duplicate_reason(merchant_id, message_id, event), None
        payment = db.get_payment(self.conn, payment_id)

        if reason:
            await self.notifier.manual(merchant_id, payment, _reason_key(reason))
            return MANUAL, reason, None

        candidates = db.live_candidates(self.conn, merchant_id, event.credited, event.currency)
        invoice = choose_invoice(event_at, candidates)
        if invoice is None:
            await self.notifier.unmatched(merchant_id, payment)
            return UNMATCHED, None, None

        if not db.mark_paid(self.conn, invoice["id"], by="auto", payment_id=payment_id,
                            now=self.clock()):
            # Счёт успели закрыть вручную между поиском и отметкой.
            await self.notifier.unmatched(merchant_id, payment)
            return UNMATCHED, "счёт закрыли вручную в ту же секунду", invoice["id"]
        db.link_payment(self.conn, payment_id, invoice["id"])
        await self.notifier.paid(db.get_invoice(self.conn, invoice["id"]),
                                 db.get_payment(self.conn, payment_id))
        return MATCHED, None, invoice["id"]

    def _duplicate_reason(self, merchant_id: int, message_id: int, event: parser.BankEvent) -> str:
        same = db.payment_by_message(self.conn, merchant_id, message_id)
        if same:
            return "это сообщение уже учтено"
        old = db.payment_by_code(self.conn, merchant_id, event.code) if event.code else None
        if old:
            return (f"Kod совпал с платежом #{old['id']} (сообщение {old['tg_message_id']}, "
                    f"{format_amount(old['amount'] or 0)} {old['currency'] or ''})")
        return "уже учтено"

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
