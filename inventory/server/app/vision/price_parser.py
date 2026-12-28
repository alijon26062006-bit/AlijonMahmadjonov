"""Какое из чисел на ценнике является текущей ценой.

Вход: строки, найденные OCR ({text, score, x, y, w, h}, координаты в пикселях
выровненного ценника). Выход: цена, уверенность и причины сомнения.

Правила те же, что в web/src/vision/priceParser.ts. Обе реализации проверяются
одним набором примеров: shared/price_cases.json. Меняешь здесь, меняй и там.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

MAX_PRICE = Decimal("99999999.99")

KZT = re.compile(r"₸|\bтг\b|\bтнг\b|тенге|теңге|\bkzt\b|(?<=\d)\s*тг", re.I)
RUB = re.compile(r"₽|\bруб\b|руб\.|рублей|\brub\b|(?<=\d)\s*руб|(?<=\d)\s*[рp]\.?(?![a-zа-яё]|\.?\s*-\s*[рp])", re.I)

NEW = re.compile(r"нов(ая|ой)|акци|(со|с уч[её]том) скидк|по карте|с картой|спец\s*цена|sale|жаңа|итог", re.I)
OLD = re.compile(r"стар(ая|ой)|\bбыло\b|без скидки|без карты|обычная|регулярная|ескі|до скидки|прежн", re.I)
PRICE_WORD = re.compile(r"цена|баға|стоимость|price", re.I)
NOT_PRICE = re.compile(r"\bарт\b|артикул|\bкод\b|штрих|№|\bsku\b|\bid\b|\bтел\b|\bдата\b|\bгост\b|\bразмер\b|\bр-р\b|\bsize\b|since|\best\b|"
                       r"\bинн\b|\bбин\b|скидка\s*\d+\s*%|\bкол-?во\b|количество|\bостаток\b|\bсрок\b|годен", re.I)
# «Скидка 500 ₸»: это размер скидки, а не цена
SAVING = re.compile(r"(скидка|экономия|выгода|экономите|жеңілдік)[^\d%]{0,12}$", re.I)
SAVING_WORD = re.compile(r"(?<!со )(?<!учетом )(?<!учётом )(скидк|экономи|выгод)", re.I)
UNTIL = re.compile(r"(?<![^\W\d_])(до|с|по|срок|годен|действ\w*)\s*(\d{1,2}[./-]|$)", re.I | re.M)
DAY = re.compile(r"(0?[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])")
PER_UNIT = re.compile(r"(\bза\b|/)\s*(1|100|1000|10)?\s*(кг|kg|г|гр|g|л|l|мл|ml|м|шт)\b", re.I)
# после числа стоит единица измерения: это вес, объём, размер или процент
UNIT_AFTER = re.compile(r"^\s*(кг|kg|гр|г|g|мл|ml|л|l|см|cm|мм|mm|м|m|шт|pcs|уп|%|°|вт|w|xl|мес|дн|сут|лет|в|v|гб|gb|тб|tb|мб|mb|мач|mah|гц|hz|квт|kw|дюйм|[рp]\.?\s*-\s*[рp]|размер)(?![a-zа-яёәғқңөұүһі])", re.I)
DATE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-](\d{4}|\d{2})\b|\b\d{1,2}:\d{2}(:\d{2})?\b")
NUMBER = re.compile(r"\d[\d  ]*(?:[.,]\d+)*")
O_IN_NUMBER = re.compile(r"(?<=\d)[oоOОQ](?=[\doоOОQ.,\s]|$)")


def _fix_o(text: str) -> str:
    """Буква «О» внутри числа это ноль: «35ОО» -> «3500»."""
    while (fixed := O_IN_NUMBER.sub("0", text)) != text:
        text = fixed
    return text


@dataclass
class Candidate:
    value: Decimal
    raw: str
    score: float           # уверенность OCR в строке
    h: float
    weight: float = 0.0    # насколько похоже на текущую цену
    line: int = 0
    old: bool = False
    new: bool = False
    per_unit: bool = False
    sign: bool = False     # рядом с числом знак валюты
    reasons: list[str] = field(default_factory=list)


@dataclass
class ParseResult:
    value: Decimal | None = None
    raw: str = ""
    score: float = 0.0
    currency: str | None = None      # KZT, RUB или не видно
    ambiguous: bool = False
    alternatives: list[Decimal] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    ids: list[int] = field(default_factory=list)     # номера исходных строк, из которых взята цена


def detect_currency(text: str) -> str | None:
    k, r = bool(KZT.search(text)), bool(RUB.search(text))
    return "KZT" if k and not r else "RUB" if r and not k else None


def parse_number(raw: str) -> Decimal | None:
    """«1 250», «125,50», «1.250,00», «2500.75» -> Decimal. Непонятное -> None."""
    s = re.sub(r"[  ]+", " ", raw).strip(" .,")
    if not s:
        return None
    s = re.sub(r"\s*([.,])\s*", r"\1", s)
    seps = [c for c in s if c in ".,"]
    frac = ""
    if seps:
        head, _, tail = s.rpartition(seps[-1])
        if len(tail) in (1, 2) and tail.isdigit():
            s, frac = head, tail
        elif not (len(tail) == 3 and tail.isdigit()):
            return None
    groups = re.split(r"[ .,]", s)
    if any(not g.isdigit() for g in groups):
        return None
    if len(groups) > 1 and (len(groups[0]) > 3 or any(len(g) != 3 for g in groups[1:])):
        return None                        # «12 50» это не одно число
    digits = "".join(groups)
    if len(digits) > 8 or (len(digits) > 1 and digits[0] == "0"):
        return None                        # штрихкод или артикул
    value = Decimal(f"{digits}.{frac or '0'}").quantize(Decimal("0.01"))
    return value if 0 < value <= MAX_PRICE else None


def _merge_kopecks(lines: list[dict]) -> list[dict]:
    """Крупное «129» и мелкое «90» справа вверху: это 129.90."""
    used, out = set(), []
    for i, a in enumerate(lines):
        ta = a["text"].strip()
        if not re.fullmatch(r"\d{1,3}(?:[  ]\d{3})*|\d{1,6}", ta):
            continue
        for j, b in enumerate(lines):
            if i == j or j in used:
                continue
            m = re.fullmatch(r"[.,]?(\d{2})\s*(₽|₸|р\.?|руб\.?|тг\.?|коп\.?|к\.?)?", b["text"].strip(), re.I)
            if not m:
                continue
            gap = b["x"] - (a["x"] + a["w"])
            if (0.25 * a["h"] < b["h"] < 0.75 * a["h"] and -0.35 * a["h"] < gap < 0.6 * a["h"]
                    and a["y"] - 0.35 * a["h"] < b["y"] + b["h"] / 2 < a["y"] + a["h"] * 0.75):
                used |= {i, j}
                out.append({**a, "ids": [i, j], "text": f"{ta}.{m[1]} {m[2] or ''}".strip(), "score": min(a["score"], b["score"]),
                            "w": b["x"] + b["w"] - a["x"]})
                break
    return [{**ln, "ids": [k]} for k, ln in enumerate(lines) if k not in used] + out


def parse_price(lines: list[dict]) -> ParseResult:
    lines = _merge_kopecks(lines)
    all_text = "\n".join(ln["text"] for ln in lines)
    res = ParseResult(currency=detect_currency(all_text))
    dated = bool(UNTIL.search(all_text))
    cands: list[Candidate] = []
    for idx, ln in enumerate(lines):
        text = _fix_o(ln["text"])
        text = DATE.sub(" ", text)
        # «250-00», «250=00», «3000=», «3000-»: старая запись рублей и копеек
        text = re.sub(r"(?<=\d)\s*[=\-–—]\s*(\d{2})(?!\d)", r".\1", text)
        for m in NUMBER.finditer(text):
            raw = m.group().strip()
            before, after = text[max(0, m.start() - 24):m.start()], text[m.end():]
            if before[-1:].isalpha() and before[-1:] not in "₸₽" and not re.search(r"(цена|баға|price|руб|тг|тенге)$", before, re.I):
                continue                   # «A4», «E220»
            value = parse_number(raw)
            if value is None:
                # «120 150»: два отдельных числа в одной строке
                for part in re.split(r"[  ]+", raw):
                    v = parse_number(part)
                    if v is not None and len(part) >= 2:
                        cands.append(Candidate(v, part, ln["score"], ln["h"], line=idx, weight=-0.35, reasons=["разделено"]))
                continue
            if UNIT_AFTER.match(after):
                continue
            c = Candidate(value, raw, ln["score"], ln["h"], line=idx)
            if NOT_PRICE.search(before) or (NOT_PRICE.search(ln["text"]) and not PRICE_WORD.search(ln["text"])):
                c.weight -= 1.0
            if SAVING.search(before) and not re.match(r"\s*%", after):
                c.weight -= 1.5
            if dated and DAY.fullmatch(raw):
                c.weight -= 2.0                    # «акция до 31.12»
            if re.search(r"[₸₽]|тг|тнг|тенге|теңге|руб|kzt|rub", (before[-4:] + after[:8]), re.I) or re.match(r"\s*[рp]\.?(\s|$)", after, re.I):
                c.weight += 0.35
                c.sign = True
            if PRICE_WORD.search(before):
                c.weight += 0.35
            tail = after[:14]
            c.per_unit = bool(PER_UNIT.search(before[-14:] + "|" + tail)) or bool(re.search(r"^\s*(₸|₽|тг|руб\.?)?\s*/", tail))
            c.new, c.old = bool(NEW.search(ln["text"])), bool(OLD.search(ln["text"]))
            digits = re.sub(r"\D", "", raw)
            if len(digits) == 1:
                c.weight -= 0.5
            if len(digits) >= 7 and " " not in raw and "." not in raw and "," not in raw:
                c.weight -= 0.6            # похоже на код
            cands.append(c)
    if not cands:
        res.reasons.append("цена не найдена")
        return res

    # слова «старая цена» и «новая цена» могут стоять отдельной строкой над или слева от числа
    for i, ln in enumerate(lines):
        kind = "new" if NEW.search(ln["text"]) else "old" if OLD.search(ln["text"]) else "price" if PRICE_WORD.search(ln["text"]) else "code" if NOT_PRICE.search(ln["text"]) else ""
        if not kind or re.search(r"\d", re.sub(r"\d+\s*%", "", ln["text"])):
            continue
        best, bd = None, 1e9
        for c in cands:
            o = lines[c.line]
            dx = max(0.0, o["x"] - (ln["x"] + ln["w"]), ln["x"] - (o["x"] + o["w"]))
            dy = (o["y"] + o["h"] / 2) - (ln["y"] + ln["h"] / 2)
            if dy < -0.6 * max(ln["h"], o["h"]):
                continue
            d = dx + abs(dy) - o["h"] / 2
            if d < bd:
                best, bd = c, d
        if best is not None and bd < 3.5 * max(ln["h"], lines[best.line]["h"]):
            for c in cands:
                if c.line == best.line:
                    if kind == "price":
                        c.weight += 0.3
                    elif kind == "code":
                        c.weight -= 0 if c.sign else 1.0       # «Артикул» отдельной строкой, число под ним
                    else:
                        setattr(c, kind, True)

    top_h = max(c.h for c in cands if c.weight > -0.8) if any(c.weight > -0.8 for c in cands) else max(c.h for c in cands)
    for c in cands:
        c.weight += 1.2 * min(1.0, c.h / max(top_h, 1))
        if c.new and not c.old:
            c.weight += 0.9
        if c.old:
            c.weight -= 1.1
        if c.per_unit:
            c.weight -= 0.6
    cands.sort(key=lambda c: (-c.weight, -c.h))
    best = cands[0]
    if best.weight < 0.45 and not (best.old and best.weight > -0.3):
        res.reasons.append("похоже на код, вес или дату, а не на цену")
        res.alternatives = list(dict.fromkeys(c.value for c in cands[:3]))
        return res
    others = [c for c in cands[1:] if c.value != best.value and c.weight > 0.3]
    res.value, res.raw, res.score, res.ids = best.value, best.raw, best.score, lines[best.line]["ids"]
    res.alternatives = list(dict.fromkeys(c.value for c in others))[:3]
    if others and best.weight - others[0].weight < 0.35:
        res.ambiguous = True
        res.reasons.append("на ценнике несколько похожих цен")
    if SAVING_WORD.search(re.sub(r"скидк[аи]\s*[-–]?\s*\d+\s*%|\d+\s*%\s*скидк[аи]", "", all_text, flags=re.I)):
        res.ambiguous = True
        res.reasons.append("на ценнике указана скидка, проверьте, что это цена")
    if best.per_unit:
        res.ambiguous = True
        res.reasons.append("это цена за вес или объём")
    if best.old:
        res.ambiguous = True
        res.reasons.append("видна только старая цена")
    if "разделено" in best.reasons:
        res.ambiguous = True
        res.reasons.append("непонятно, где кончается число")
    return res
