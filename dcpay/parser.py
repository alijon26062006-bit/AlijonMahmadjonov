"""Разбор уведомлений бота «Душанбе Сити» (@dc_next_bot).

Бот пишет латиницей, по строке на поле. Пример зачисления:

    Zachislenie
    Summa 500.00 TJS
    Komis 0.00 TJS
    Zachislenie 500.00 TJS
    Data 19:32 07.12.26
    Otpravitel 9921022***8383
    Kod 21251945248
    Karta 4713380012345678
    Balans 681.41 TJS

Первая строка — вид операции, дальше «Поле значение». Суммы храним в дирамах
(целое число, 500.00 TJS = 50000), чтобы не было ошибок округления.

Номер карты целиком и остаток не сохраняем: для сверки оплаты они не нужны.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# Душанбе: UTC+5, перехода на летнее время нет.
DUSHANBE_TZ = timezone(timedelta(hours=5), "Asia/Dushanbe")

CREDIT = "credit"              # Zachislenie — деньги пришли
DEBIT = "debit"                # Spisanie — деньги ушли
FAILED_DEBIT = "failed_debit"  # Oshibka spisanya — списание не прошло
OTHER = "other"                # реклама, новости, неизвестный вид

_KINDS = {
    "zachislenie": CREDIT,
    "spisanie": DEBIT,
    "spisaniye": DEBIT,
    "oshibka spisanya": FAILED_DEBIT,
    "oshibka spisaniya": FAILED_DEBIT,
    "oshibka spisanie": FAILED_DEBIT,
}

_MONEY_RE = re.compile(r"^\s*([0-9][0-9\s .,]*)\s*([A-Za-z]{3})\s*$")
_DATE_RE = re.compile(r"^\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s+(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})\s*$")
_LINE_RE = re.compile(r"^\s*([A-Za-z]+)\s+(.+?)\s*$")


@dataclass(frozen=True)
class BankEvent:
    kind: str
    title: str
    amount: int | None = None      # Summa — сколько отправили, в дирамах
    fee: int | None = None         # Komis
    credited: int | None = None    # Zachislenie — сколько дошло на карту
    currency: str | None = None
    happened_at: datetime | None = None
    sender: str | None = None      # маскированный номер отправителя
    code: str | None = None        # Kod — номер операции в банке
    card_last4: str | None = None

    @property
    def is_credit(self) -> bool:
        return self.kind == CREDIT


def parse_money(text: str) -> tuple[int, str] | None:
    """«500.00 TJS» → (50000, "TJS"). Понимает 1 000.00, 1,000.00 и 500,00."""
    m = _MONEY_RE.match(text)
    if not m:
        return None
    number = m.group(1).replace(" ", "").replace(" ", "")
    currency = m.group(2).upper()
    if "," in number and "." in number:
        number = number.replace(",", "")           # 1,000.00
    elif "," in number:
        whole, _, frac = number.rpartition(",")
        if len(frac) <= 2 and "," not in whole:
            number = f"{whole}.{frac}"             # 500,00
        else:
            number = number.replace(",", "")       # 1,000
    if number.count(".") > 1:
        return None
    whole, _, frac = number.partition(".")
    if not whole.isdigit() or (frac and not frac.isdigit()) or len(frac) > 2:
        return None
    return int(whole) * 100 + int(frac.ljust(2, "0") or 0), currency


def parse_date(text: str) -> datetime | None:
    """«19:32 07.12.26» → 2026-12-07 19:32 по Душанбе."""
    m = _DATE_RE.match(text)
    if not m:
        return None
    hour, minute, second, day, month, year = m.groups()
    year_num = int(year) + (2000 if len(year) == 2 else 0)
    try:
        return datetime(year_num, int(month), int(day), int(hour), int(minute),
                        int(second or 0), tzinfo=DUSHANBE_TZ)
    except ValueError:
        return None


def parse(text: str) -> BankEvent:
    """Разобрать одно уведомление. Непонятный текст — ``kind == OTHER``."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return BankEvent(kind=OTHER, title="")
    title = lines[0]
    kind = _KINDS.get(" ".join(title.lower().split()), OTHER)

    fields: dict[str, str] = {}
    for line in lines[1:]:
        m = _LINE_RE.match(line)
        if m:
            fields.setdefault(m.group(1).lower(), m.group(2))

    summa = parse_money(fields.get("summa", ""))
    fee = parse_money(fields.get("komis", ""))
    credited = parse_money(fields.get("zachislenie", ""))
    card = re.sub(r"\D", "", fields.get("karta", ""))
    currency = (summa or credited or (None, None))[1]

    return BankEvent(
        kind=kind,
        title=title,
        amount=summa[0] if summa else None,
        fee=fee[0] if fee else None,
        credited=credited[0] if credited else None,
        currency=currency,
        happened_at=parse_date(fields.get("data", "")),
        sender=fields.get("otpravitel"),
        code=fields.get("kod"),
        card_last4=card[-4:] if len(card) >= 4 else None,
    )


def auto_accept_check(event: BankEvent, currency: str = "TJS") -> str | None:
    """Можно ли сверять это уведомление со счетами автоматически.

    Возвращает ``None``, если можно, иначе — причину (тогда платёж идёт
    на ручную проверку по чеку или вообще не считается оплатой).
    """
    if not event.is_credit:
        return "не зачисление"
    if event.currency != currency:
        return f"валюта {event.currency}, а нужна {currency}"
    if event.credited is None:
        return "нет суммы зачисления"
    if event.fee:
        return "удержана комиссия"
    if event.amount is not None and event.amount != event.credited:
        return "сумма перевода и зачисления различаются"
    return None
