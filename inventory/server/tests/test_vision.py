import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.vision.cloud import combine, parse
from app.vision.price_parser import parse_number, parse_price
from app.vision.reader import Reading, apply_price_reader, judge, reader_value

CASES = json.loads((Path(__file__).resolve().parents[2] / "shared" / "price_cases.json").read_text())


def L(t, x=0, y=0, w=60, h=30, s=0.97):
    return dict(text=t, score=s, x=x, y=y, w=w, h=h)


@pytest.mark.parametrize("c", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(c):
    r = parse_price([L(*ln) for ln in c["lines"]])
    if "value" in c:
        assert (str(r.value) if r.value is not None else None) == c["value"]
    if "ambiguous" in c:
        assert r.ambiguous == c["ambiguous"]
    if "currency" in c:
        assert r.currency == c["currency"]


@pytest.mark.parametrize("raw,want", [("1 250", "1250.00"), ("12 50", None), ("007", None), ("1,250", "1250.00"), ("1,25", "1.25"), ("12345678901", None), ("0", None), ("99.9", "99.90")])
def test_numbers(raw, want):
    v = parse_number(raw)
    assert (str(v) if v is not None else None) == want


def test_small_kopecks_are_restored():
    """OCR видит 12990, модель цен 129.90. Без этой проверки была бы ошибка в сто раз."""
    ln = L("12990")
    apply_price_reader(ln, "129.90₽", 0.97)
    r = judge(parse_price([ln]), [ln])
    assert r.value == Decimal("129.90") and r.level == "high" and r.currency == "RUB"


def test_disagreement_is_never_automatic():
    ln = L("1250")
    apply_price_reader(ln, "1280", 0.98)
    r = judge(parse_price([ln]), [ln])
    assert r.level == "medium" and Decimal("1280.00") in r.alternatives
    ln = L("1250")                                       # вторая модель промолчала
    apply_price_reader(ln, "~", 0.99)
    assert judge(parse_price([ln]), [ln]).level != "high"


def test_ambiguous_is_never_automatic():
    a, b = L("150"), L("120", 0, 40)
    for ln, t in ((a, "150"), (b, "120")):
        apply_price_reader(ln, t, 0.99)
    assert judge(parse_price([a, b]), [a, b]).level == "medium"


def test_reader_value():
    assert reader_value("~1250₸") == 1250 and reader_value("12~50") is None and reader_value("") is None and reader_value("2.99") == Decimal("2.99")


def test_cloud():
    loc = Reading(Decimal("120.00"), "medium", 0.5)
    yes = parse('{"price":"120","currency":"KZT","sure":true}')
    assert combine(loc, yes).level == "high" and combine(loc, None) is loc
    assert combine(loc, parse('{"price":"120","currency":null,"sure":false}')).level == "medium"
    other = combine(loc, parse('{"price":"150","currency":null,"sure":true}'))
    assert other.level == "medium" and other.value == 150 and Decimal("120.00") in other.alternatives
    assert parse("не JSON") is None and parse('{"price":"-5","currency":null,"sure":true}') is None
    assert combine(Reading(), yes).level == "medium"           # один Claude без подтверждения не проходит автоматически


def _ln(text, x, w, h, reader=None, conf=0.99, y=0):
    return {"text": text, "score": 0.98, "x": x, "y": y, "w": w, "h": h, "reader": Decimal(reader) if reader else None, "reader_conf": conf}


@pytest.mark.parametrize("lines, level", [
    ([_ln("1 250 ₸", 0, 200, 60, "1250.00")], "high"),
    ([_ln("12", 0, 70, 60, "12.00"), _ln("990", 84, 110, 60, "990.00")], "medium"),      # число разорвано на части
    ([_ln("", 0, 50, 120, conf=0.3), _ln("18", 55, 70, 60, "18.00", y=5)], "medium"),    # крупная цифра потеряна
    ([_ln("5200", 0, 200, 80, "5200.00"), _ln("", 210, 40, 40)], "high"),                # знак валюты, это не цифра
])
def test_stray_digits_never_auto(lines, level):
    assert judge(parse_price(lines), lines).level == level


def test_reader_only_digit_is_not_auto():
    ln = _ln("", 0, 50, 120)
    apply_price_reader(ln, "7", 0.99)
    assert judge(parse_price([ln]), [ln]).level != "high"
