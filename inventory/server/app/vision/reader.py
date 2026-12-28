"""Чтение ценника целиком: строки, цена, вторая модель, уверенность.

Две независимые модели читают одну и ту же строку: общий OCR и своя модель цен,
обученная на рукописных цифрах, мелких копейках и знаках ₸ ₽. Автоматически
принимается только цена, в которой они сошлись.
"""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np

from .image_guard import jpeg_ok
from .ink import ink_of, left_of, right_of, small_tail, unread
from .ocr import TextDetector, TextReader, crop_quad, ctc_decode, lines_of, order_quad, session
from .price_parser import parse_number, parse_price

log = logging.getLogger("sia.vision")
PRICE_CHARS = [""] + list("0123456789.₸₽~")
MAX_W = 384


class PriceReader:
    def __init__(self, path, threads=0):
        self.s = session(path, threads)

    def __call__(self, crop: np.ndarray) -> tuple[str, float]:
        g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        if g.shape[1] > MAX_W:
            g = cv2.resize(g, (MAX_W, 48))
        g = g.astype(np.float32)
        lo, hi = np.percentile(g, 2), np.percentile(g, 98)
        g = np.clip((g - lo) / max(hi - lo, 20), 0, 1) * 2 - 1
        g = np.pad(g, ((0, 0), (0, -g.shape[1] % 16)))
        p = self.s.run(None, {"x": g[None, None].astype(np.float32)})[0][0]
        idx, val = p.argmax(1), p.max(1)
        text, _ = ctc_decode(p, PRICE_CHARS)
        keep = idx != 0
        return text, float(val[keep].min()) if keep.any() else 0.0


@dataclass
class Reading:
    value: Decimal | None = None
    level: str = "low"                 # high, medium, low
    confidence: float = 0.0
    currency: str | None = None
    alternatives: list[Decimal] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    text: str = ""
    source: str = "server"


def reader_value(s: str) -> Decimal | None:
    """«~1250₸» -> 1250. Посторонний текст по краям допустим, в середине нет."""
    s = s.strip("~₸₽.")
    return parse_number(s) if re.fullmatch(r"\d+(\.\d{1,2})?", s) else None


def apply_price_reader(ln: dict, text: str, conf: float) -> None:
    """Дополняет строку OCR тем, что умеет только модель цен: копейки и знак валюты."""
    ln["reader"], ln["reader_conf"] = reader_value(text), conf
    ln["reader_text"] = text
    if conf < 0.8:
        return
    if not re.search(r"[^\W_]|[₸₽]", ln["text"]):                 # общий OCR не увидел ничего: одиночная цифра или знак валюты
        t = text.strip("~")
        if t:
            ln["text"], ln["score"], ln["alone"] = t, min(conf, 0.9), bool(re.search(r"\d", t))
        return
    if re.fullmatch(r"~*[₸₽]~*", text) and len(ln["text"].strip()) <= 2:      # отдельный знак ₸ OCR читает как «1» или «т»
        ln["text"] = text.strip("~")
        return
    od, rd = re.sub(r"\D", "", ln["text"]), re.sub(r"\D", "", text)
    letters = len(re.findall(r"[^\W\d_]", ln["text"]))
    if od and od == rd and "." in text and not re.search(r"\d\s*[.,=\-–]\s*\d", ln["text"]) and letters <= 4 and "%" not in ln["text"]:
        ln["text"] = text.strip("~")
    elif "₸" in text and "₸" not in ln["text"] and letters <= 2:
        ln["text"] += " ₸"
    elif "₽" in text and "₽" not in ln["text"] and letters <= 2:
        ln["text"] += " ₽"


def wants_reader(text: str) -> bool:
    """Нужно ли читать строку моделью цен: есть цифры или OCR не разобрал ничего."""
    return bool(re.search(r"\d", text)) or not re.search(r"[^\W\d_]", text)


def stray_digits(ids: list[int], lines: list[dict]) -> bool:
    """Вплотную к цене стоят цифры, которые в неё не вошли: «12» и «990» по отдельности или потерянная «1»."""
    for a in (lines[i] for i in ids):
        for j, b in enumerate(lines):
            if j in ids or b["h"] < 0.33 * a["h"]:
                continue
            t = b["text"].strip()
            # модель цен уверена, что это не число (знак ₸, мусор); крупным кускам не верим
            if b.get("reader") is None and b.get("reader_conf", 0) >= 0.6 and b["h"] < 0.8 * a["h"]:
                continue
            if t and not re.fullmatch(r"[\d\s.,]+", t) and not (b["h"] >= 0.8 * a["h"] and re.fullmatch(r"[оОoOзЗбБlI|!]{1,2}", t)):      # крупная «о» вплотную это скорее 0 или 9
                continue
            gap, big, my = max(b["x"] - a["x"] - a["w"], a["x"] - b["x"] - b["w"]), max(a["h"], b["h"]), b["y"] + b["h"] / 2
            if -0.6 * big < gap < 0.45 * big and a["y"] - 0.2 * a["h"] < my < a["y"] + 1.05 * a["h"]:
                return True
    return False


def judge(parsed, lines: list[dict], union_reader=None, kopecks: bool = False, lost: bool = False) -> Reading:
    """Итоговая уверенность. union_reader читает склеенную строку «129» + «90»."""
    r = Reading(parsed.value, currency=parsed.currency, alternatives=parsed.alternatives, reasons=list(parsed.reasons),
                text=" | ".join(ln["text"] for ln in lines)[:300])
    if parsed.value is None:
        return r
    if len(parsed.ids) == 1:
        ln = lines[parsed.ids[0]]
        second, sc = ln.get("reader"), ln.get("reader_conf", 0.0)
    else:
        second, sc = union_reader(parsed.ids) if union_reader else (None, 0.0)
    agree = second is not None and second == parsed.value
    r.confidence = round(min(parsed.score, sc) if agree else min(parsed.score, 0.6) * (0.8 if second is None else 0.6), 3)
    stray, alone = stray_digits(parsed.ids, lines), any(lines[i].get("alone") for i in parsed.ids)
    if kopecks:                                              # обе модели слили «129⁹⁰» в 12990
        r.alternatives = [r.value, *r.alternatives][:3]
        r.value, r.level, r.confidence = (r.value / 100).quantize(Decimal("0.01")), "medium", min(r.confidence, 0.6)
        r.reasons.append("последние цифры мелкие, похоже на копейки")
        return r
    stray = stray or lost
    if stray:
        r.reasons.append("рядом с ценой есть ещё цифры")
    # цена обычно самая крупная надпись. Мелкое число без знака валюты похоже на код, а сама цена могла не прочитаться
    top = max((ln["h"] for i, ln in enumerate(lines) if i not in parsed.ids and re.search(r"[^\W\d_]{2}", ln["text"])), default=0)
    minor = max(lines[i]["h"] for i in parsed.ids) < 1.1 * top and not any(re.search(r"[₸₽]|тг|тенге|руб", lines[i]["text"], re.I) for i in parsed.ids)
    if minor:
        r.reasons.append("это не самая крупная надпись на ценнике")
    tiny = parsed.value < 10                                      # «8»: скорее обрывок числа, чем цена
    if alone:
        r.reasons.append("цифры увидела только одна проверка")
    if tiny:
        r.reasons.append("слишком маленькая цена")
    if agree and not stray and not alone and not minor and not tiny and not parsed.ambiguous and parsed.score >= 0.85 and sc >= 0.85:
        r.level = "high"
    elif agree or parsed.score >= 0.75:
        r.level = "medium"
        if second is not None and not agree:
            r.reasons.append("две проверки прочитали по-разному")
            if second not in r.alternatives:
                r.alternatives.insert(0, second)
    return r


class ServerVision:
    """Более тяжёлые модели, чем в телефоне. Потокобезопасно: один ценник за раз."""

    def __init__(self, models: Path, threads: int = 2):
        m = Path(models)
        self.det = TextDetector(m / "server_det.onnx", threads=threads)
        self.rec = TextReader(m / "server_rec.onnx", m / "server_rec.yml", threads=threads)
        self.price = PriceReader(m / "client" / "price_reader.onnx", threads=1)
        self.lock = threading.Lock()

    def read(self, jpeg: bytes) -> Reading:
        if not jpeg_ok(jpeg):
            return Reading(reasons=["не удалось открыть фото"])
        with self.lock:
            img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return Reading(reasons=["не удалось открыть фото"])
            return self.read_image(img)

    def read_image(self, img: np.ndarray) -> Reading:
        quads = self.det(img)
        crops = [crop_quad(img, q) for q in quads]
        lines = lines_of(quads, self.rec(crops))
        for ln, crop in zip(lines, crops):
            if wants_reader(ln["text"]):
                apply_price_reader(ln, *self.price(crop))

        def union(ids):
            pts = np.concatenate([lines[i]["quad"] for i in ids])
            q = order_quad(cv2.boxPoints(cv2.minAreaRect(pts)))
            t, c = self.price(crop_quad(img, q))
            return reader_value(t), c
        parsed = parse_price(lines)
        kopecks, lost = False, len(parsed.ids) == 1 and unread(crops[parsed.ids[0]], lines[parsed.ids[0]]["text"])
        if parsed.value is not None and parsed.value == int(parsed.value):          # целое число: проверяем, не потеряно ли что-то вокруг
            crop, q = crops[parsed.ids[0]], quads[parsed.ids[0]]
            ink = ink_of(crop)
            near, xy = 0.3 * lines[parsed.ids[0]]["h"], np.concatenate([quads[i] for i in parsed.ids])      # цена у самого края: дальше могли быть ещё цифры
            lost = lost or bool(xy[:, 0].min() < near or xy[:, 0].max() > img.shape[1] - near or xy[:, 1].min() < 1 or xy[:, 1].max() > img.shape[0] - 1)
            kopecks = len(parsed.ids) == 1 and small_tail(crop, len(str(int(parsed.value))))
            read = [quads[i] for i, ln in enumerate(lines) if re.search(r"[^\W_]", ln["text"])]
            before = None if kopecks else left_of(img, q, ink, read)
            lost = lost or bool(before and before[1])
            for part in () if kopecks else (before and before[0], right_of(img, quads[parsed.ids[-1]], ink)):
                if part is not None and not lost:
                    t, c = self.price(part)
                    lost = bool(re.search(r"\d", t)) and c >= 0.5
        return judge(parsed, lines, union, kopecks, lost)
