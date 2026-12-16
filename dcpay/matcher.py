"""Сверка пришедшего платежа со счётом.

Счёт выдал покупателю сумму с уникальными дирамами (см. ``amounts``).
Когда приходит уведомление банка, ищем счёт с ровно такой же суммой и
валютой, который был открыт к моменту платежа.

Логика здесь чистая: работает со словарями-счетами, без базы. База лишь
находит счета-кандидаты по сумме и передаёт их сюда.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .parser import BankEvent

# Платёж принимаем, даже если пришёл чуть раньше или чуть позже срока счёта:
# у банка и у телефона время расходится, человек жмёт «оплатить» не мгновенно.
EARLY_SLACK = timedelta(minutes=2)   # платёж на пару минут раньше создания счёта
LATE_SLACK = timedelta(minutes=5)    # и на пять минут позже его окончания


def is_match(event: BankEvent, invoice: dict) -> bool:
    """Подходит ли платёж ``event`` к живому счёту ``invoice``.

    ``invoice`` — словарь с полями status, amount, currency, created_at,
    expires_at (время строкой ISO или datetime).
    """
    if not event.is_credit or event.credited is None:
        return False
    # expired — время вышло, но сумма ещё держится за счётом: опоздавшую
    # на пару минут оплату всё равно засчитываем.
    if invoice.get("status") not in ("open", "expired"):
        return False
    if event.credited != invoice["amount"]:
        return False
    if event.currency != invoice["currency"]:
        return False

    when = event.happened_at
    if when is None:
        # Нет времени в уведомлении — по сумме и валюте уже совпало, доверяем.
        return True

    created = _dt(invoice.get("created_at"))
    if created is not None and when < created - EARLY_SLACK:
        return False     # платёж раньше, чем появился счёт — это чужая оплата

    expires = _dt(invoice.get("expires_at"))
    if expires is not None and when > expires + LATE_SLACK:
        return False     # платёж слишком поздно — счёт давно закрыт

    return True


def choose_invoice(event: BankEvent, candidates: list[dict]) -> dict | None:
    """Из счетов с совпавшей суммой выбрать один — самый старый подходящий.

    Если живых счетов на эту сумму несколько (так быть не должно, но
    подстрахуемся), берём созданный раньше: он ждёт оплату дольше.
    """
    fitting = [inv for inv in candidates if is_match(event, inv)]
    if not fitting:
        return None
    fitting.sort(key=lambda inv: inv.get("created_at") or "")
    return fitting[0]


def _dt(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None
