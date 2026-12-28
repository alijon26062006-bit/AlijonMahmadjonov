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
    od, rd = re.sub(r"\D", "", ln["text"]), re.sub(r"\D", "", text)
    letters = len(re.findall(r"[^\W\d_]", ln["text"]))
    if od and od == rd and "." in text and not re.search(r"\d\s*[.,=\-–]\s*\d", ln["text"]) and letters <= 4 and "%" not in ln["text"]:
        ln["text"] = text.strip("~")
    elif "₸" in text and "₸" not in ln["text"] and letters <= 2:
        ln["text"] += " ₸"
    elif "₽" in text and "₽" not in ln["text"] and letters <= 2:
        ln["text"] += " ₽"


def judge(parsed, lines: list[dict], union_reader=None) -> Reading:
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
    if agree and not parsed.ambiguous and parsed.score >= 0.85 and sc >= 0.85:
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
        self.price = PriceReader(m / "price_reader.onnx", threads=1)
        self.lock = threading.Lock()

    def read(self, jpeg: bytes) -> Reading:
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if img is None or min(img.shape[:2]) < 16 or max(img.shape[:2]) > 4000:
            return Reading(reasons=["не удалось открыть фото"])
        with self.lock:
            return self.read_image(img)

    def read_image(self, img: np.ndarray) -> Reading:
        quads = self.det(img)
        crops = [crop_quad(img, q) for q in quads]
        lines = lines_of(quads, self.rec(crops))
        for ln, crop in zip(lines, crops):
            if re.search(r"\d", ln["text"]):
                apply_price_reader(ln, *self.price(crop))

        def union(ids):
            pts = np.concatenate([lines[i]["quad"] for i in ids])
            q = order_quad(cv2.boxPoints(cv2.minAreaRect(pts)))
            t, c = self.price(crop_quad(img, q))
            return reader_value(t), c
        return judge(parse_price(lines), lines, union)
