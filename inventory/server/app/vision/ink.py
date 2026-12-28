"""Геометрия цифр без нейросетей: мелкие копейки («129⁹⁰») и цифры, которых модели не заметили.

Те же правила, что в web/src/vision/ink.ts.
"""

from __future__ import annotations

import re

import cv2
import numpy as np


def ink_of(crop: np.ndarray) -> tuple[float, bool]:
    """Порог «чернила / бумага» и что темнее. Чернил всегда меньше, чем бумаги."""
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    level, _ = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return level, bool((g <= level).mean() < 0.5)


def comps(im: np.ndarray, ink: tuple[float, bool]) -> list[list[int]]:
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    on = ((g <= ink[0]) == ink[1]).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(on, connectivity=8)
    return [[int(v) for v in s] for s in stats[1:]]                # x, y, w, h, n


def glyphs(crop: np.ndarray) -> list[list[int]]:
    """Знаки слева направо. Части одного знака друг над другом (₸) собираются вместе."""
    m: list[list[int]] = []
    for x, y, w, h, n in sorted(c for c in comps(crop, ink_of(crop)) if c[3] >= 9 and c[4] >= 14 and c[2] < 60):
        if m and min(m[-1][0] + m[-1][2], x + w) - max(m[-1][0], x) > 0.6 * min(m[-1][2], w):
            p = m[-1]
            x0, y0 = min(p[0], x), min(p[1], y)
            m[-1] = [x0, y0, max(p[0] + p[2], x + w) - x0, max(p[1] + p[3], y + h) - y0]
        else:
            m.append([x, y, w, h])
    return m


def small_tail(crop: np.ndarray, digits: int) -> bool:
    """Число написано цифрами разной высоты: последние две мелкие, это копейки."""
    if digits < 3:
        return False
    m = glyphs(crop)
    if len(m) < digits:
        return False                                               # цифры слиплись, судить нельзя
    hs = [c[3] for c in m[:digits]]
    top = max(hs)
    return all(h < 0.78 * top for h in hs[-2:]) and all(h > 0.85 * top for h in hs[:-2])


def unread(crop: np.ndarray, text: str) -> bool:
    """Знаков на снимке больше, чем прочитано: обе модели могли пропустить тонкую «1» или запятую."""
    digits, other = len(re.sub(r"\D", "", text)), len(re.sub(r"[\d\s.,]", "", text))
    g = [k for k in glyphs(crop) if k[3] < crop.shape[0] - 2 and k[0] > 0 and k[0] + k[2] < crop.shape[1]]
    top = max((k[3] for k in g), default=0)
    big = [k for k in g if k[3] >= 0.6 * top]
    if not digits or top < 16:
        return False
    if len(big) > digits + other:
        return True
    if re.search(r"\d\s*[.,]+\s*$", text):
        return True                                                # «39..»: после точки что-то было
    row = [k for k in g if k[3] >= 0.4 * top]
    if digits > 2 and not re.search(r"[.,]", text) and len(row) >= digits and any(k[3] < 0.72 * top for k in row[digits - 2:digits]):
        return True                                                # последние цифры мельче: это могут быть копейки
    if re.search(r"[.,]", text) or len(big) < digits:
        return False
    base, a, z = max(k[1] + k[3] for k in big), big[0], big[digits - 1]
    return any(n >= 8 and 3 <= h < 0.42 * top and w < 0.4 * top and y > base - 0.35 * top and x > a[0] + 0.6 * a[2] and x + w < z[0] + 0.4 * z[2]
               for x, y, w, h, n in comps(crop, ink_of(crop)))


def beside(im: np.ndarray, q: np.ndarray, u0: float, u1: float, v0: float, v1: float, px: int = 32) -> np.ndarray:
    """Кусок картинки в осях строки: u вдоль строки, v вниз, в долях высоты строки."""
    v = q[3] - q[0]
    h = max(float(np.linalg.norm(v)), 1.0)
    u = (q[1] - q[0]) / max(float(np.linalg.norm(q[1] - q[0])), 1.0) * h
    p = np.float32([q[0] + u * a + v * b for a, b in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))])
    w, hh = max(8, round((u1 - u0) * px)), round((v1 - v0) * px)
    return cv2.warpPerspective(im, cv2.getPerspectiveTransform(p, np.float32([[0, 0], [w, 0], [w, hh], [0, hh]])), (w, hh), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)


def left_of(im: np.ndarray, q: np.ndarray, ink, read: list[np.ndarray] = ()) -> tuple[np.ndarray, bool] | None:
    """Слева от цены стоит крупный знак вне прочитанных строк. Возвращает вырезку: модель цен решит, цифра ли это. Второе значение: знак вдвое крупнее самой цены, как «1» перед мелкими «42»."""
    wide, span, px = 3.6, 2.2, 32
    s = beside(im, q, -wide, 0.04, -span, span)
    hh, ww = s.shape[:2]
    v = q[3] - q[0]
    u = (q[1] - q[0]) / max(float(np.linalg.norm(q[1] - q[0])), 1.0) * float(np.linalg.norm(v))
    best = None
    for x, y, w, h, n in comps(s, ink):
        if not (x > 1 and y > 1 and y + h < hh - 1 and 26 <= h < 115 and 4 <= w < 1.6 * h and n > 0.12 * w * h
                and ww - x - w < max(13, 0.45 * h) and y + h > (span + 0.4) * px and y < (span + 0.7) * px):
            continue
        at = q[0] + u * ((x + w / 2) / px - wide) + v * ((y + h / 2) / px - span)
        if any(cv2.pointPolygonTest(np.float32(r), (float(at[0]), float(at[1])), False) > 0 for r in read):
            continue
        if best is None or h > best[3]:
            best = (x, y, w, h)
    if best is None:
        return None
    x, y, w, h = best
    part = s[max(0, y - 4):y + h + 4, max(0, x - 4):x + w + 4]
    return cv2.resize(part, (max(8, round(part.shape[1] * 48 / part.shape[0])), 48)), h >= 44


def right_of(im: np.ndarray, q: np.ndarray, ink) -> np.ndarray | None:
    """Справа вплотную к цене есть знаки. Возвращает вырезку для модели цен."""
    h = max(float(np.linalg.norm(q[3] - q[0])), 1.0)
    w = float(np.linalg.norm(q[1] - q[0])) / h
    s = beside(im, q, w - 0.04, w + 1.5, -0.35, 1.1)
    c = [k for k in comps(s, ink) if k[1] > 1 and k[1] + k[3] < s.shape[0] - 1 and 9 <= k[3] < 38 and 3 <= k[2] < 40 and k[4] > 0.12 * k[2] * k[3]]
    if not c or min(k[0] for k in c) > 0.6 * 32:
        return None
    y0, y1 = max(0, min(k[1] for k in c) - 4), min(s.shape[0], max(k[1] + k[3] for k in c) + 4)
    part = s[y0:y1, :min(s.shape[1], max(k[0] + k[2] for k in c) + 4)]
    return cv2.resize(part, (max(8, round(part.shape[1] * 48 / part.shape[0])), 48))
