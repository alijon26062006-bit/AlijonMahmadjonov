from datetime import datetime

import pytest

from dcpay import amounts, parser
from dcpay.amounts import NoFreeAmount, format_amount, pick_amount

# Настоящее уведомление @dc_next_bot; номер карты, код и остаток заменены.
CREDIT_TEXT = """Zachislenie
Summa 500.00 TJS
Komis 0.00 TJS
Zachislenie 500.00 TJS
Data 19:32 07.12.26
Otpravitel 9921022***8383
Kod 11111111111
Karta 4713380000001234
Balans 681.41 TJS"""

# Начало настоящего уведомления об ошибке списания (видно в превью).
FAILED_TEXT = """Oshibka spisanya
Summa 10.00 USD
Data 20:30 27.10.26"""


def test_credit_is_parsed():
    ev = parser.parse(CREDIT_TEXT)
    assert ev.kind == parser.CREDIT
    assert ev.amount == 50000
    assert ev.fee == 0
    assert ev.credited == 50000
    assert ev.currency == "TJS"
    assert ev.happened_at == datetime(2026, 12, 7, 19, 32, tzinfo=parser.DUSHANBE_TZ)
    assert ev.sender == "9921022***8383"
    assert ev.code == "11111111111"
    assert ev.card_last4 == "1234"
    assert parser.auto_accept_check(ev) is None


def test_full_card_number_is_not_kept():
    ev = parser.parse(CREDIT_TEXT)
    assert "4713380000001234" not in repr(ev)


def test_failed_debit_is_not_a_payment():
    ev = parser.parse(FAILED_TEXT)
    assert ev.kind == parser.FAILED_DEBIT
    assert ev.amount == 1000 and ev.currency == "USD"
    assert parser.auto_accept_check(ev) == "не зачисление"


def test_kopecks_are_exact():
    ev = parser.parse(CREDIT_TEXT.replace("500.00", "5.01"))
    assert ev.credited == 501
    assert parser.auto_accept_check(ev) is None


def test_fee_sends_payment_to_manual_check():
    text = CREDIT_TEXT.replace("Komis 0.00", "Komis 1.50").replace(
        "Zachislenie 500.00", "Zachislenie 498.50")
    ev = parser.parse(text)
    assert ev.credited == 49850
    assert parser.auto_accept_check(ev) == "удержана комиссия"


def test_other_currency_is_not_auto_accepted():
    ev = parser.parse(CREDIT_TEXT.replace("TJS", "USD"))
    assert parser.auto_accept_check(ev).startswith("валюта USD")


@pytest.mark.parametrize("text", ["", "Новая акция! Кешбэк 5%", "Vash kod 1234"])
def test_unknown_messages_are_ignored(text):
    ev = parser.parse(text)
    assert ev.kind == parser.OTHER
    assert parser.auto_accept_check(ev) == "не зачисление"


def test_extra_spaces_are_tolerated():
    ev = parser.parse("  Zachislenie  \n Summa   5.01 TJS \nZachislenie 5.01 TJS\n")
    assert ev.kind == parser.CREDIT and ev.credited == 501


@pytest.mark.parametrize("raw, expected", [
    ("500.00 TJS", (50000, "TJS")),
    ("5.01 TJS", (501, "TJS")),
    ("1000.00 TJS", (100000, "TJS")),
    ("1 000.00 TJS", (100000, "TJS")),
    ("1 000.50 TJS", (100050, "TJS")),
    ("1,000.00 TJS", (100000, "TJS")),
    ("500,00 TJS", (50000, "TJS")),
    ("12 TJS", (1200, "TJS")),
    ("0.5 tjs", (50, "TJS")),
])
def test_parse_money(raw, expected):
    assert parser.parse_money(raw) == expected


@pytest.mark.parametrize("raw", ["", "TJS", "abc TJS", "1.2.3 TJS", "1.234 TJS", "500.00"])
def test_parse_money_rejects_garbage(raw):
    assert parser.parse_money(raw) is None


def test_parse_date_variants():
    assert parser.parse_date("9:05 1.2.2027") == datetime(2027, 2, 1, 9, 5, tzinfo=parser.DUSHANBE_TZ)
    assert parser.parse_date("19:32:07 07.12.26").second == 7
    assert parser.parse_date("25:00 07.12.26") is None
    assert parser.parse_date("вчера") is None


# --- уникальные суммы -------------------------------------------------------

def test_first_buyer_gets_round_price():
    assert pick_amount(500, set()) == 500


def test_next_buyers_get_next_kopeck():
    assert pick_amount(500, {500}) == 501
    assert pick_amount(500, {500, 501}) == 502


def test_freed_amount_is_reused_first():
    assert pick_amount(500, {501, 502}) == 500


def test_other_prices_do_not_interfere():
    assert pick_amount(1000, {500, 501}) == 1000


def test_no_round_amounts_mode():
    assert pick_amount(500, set(), allow_round=False) == 501
    assert pick_amount(500, {501}, allow_round=False) == 502


def test_all_tails_taken():
    taken = {500 + t for t in range(amounts.MAX_TAIL + 1)}
    with pytest.raises(NoFreeAmount):
        pick_amount(500, taken)


def test_bad_price():
    with pytest.raises(ValueError):
        pick_amount(0, set())


def test_format_amount():
    assert format_amount(501) == "5.01"
    assert format_amount(50000) == "500.00"
