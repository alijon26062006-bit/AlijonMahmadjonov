"""Геометрия цифр: рисуем ценник и проверяем, что мелкие копейки и потерянные цифры замечены."""
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.vision.ink import ink_of, left_of, right_of, small_tail

FONT = str(Path(__file__).resolve().parent.parent / "app/fonts/DejaVuSans-Bold.ttf")


def draw(parts, dark=True):
    """parts: (текст, размер, сдвиг вверх). Возвращает картинку и рамки частей."""
    im = Image.new("RGB", (900, 320), "white" if dark else "#b01010")
    d, x, boxes = ImageDraw.Draw(im), 260, []
    for t, size, up in parts:
        f = ImageFont.truetype(FONT, size)
        x0, y0, x1, y1 = d.textbbox((x, 220 - up), t, font=f, anchor="ls")
        d.text((x, 220 - up), t, "black" if dark else "white", font=f, anchor="ls")
        boxes.append((x0, y0, x1, y1)); x = x1 + 8
    return np.asarray(im)[:, :, ::-1].copy(), boxes


def quad(b, pad=0.12):
    p = (b[3] - b[1]) * pad
    return np.float32([[b[0] - p, b[1] - p], [b[2] + p, b[1] - p], [b[2] + p, b[3] + p], [b[0] - p, b[3] + p]])


def line(im, a, b):
    q = quad((a[0], min(a[1], b[1]), b[2], max(a[3], b[3])))
    c = im[int(q[0][1]):int(q[2][1]), int(q[0][0]):int(q[2][0])]
    return cv2.resize(c, (round(c.shape[1] * 48 / c.shape[0]), 48), interpolation=cv2.INTER_AREA)


@pytest.mark.parametrize("dark", [True, False])
@pytest.mark.parametrize("parts, digits, want", [
    ([("129", 130, 0), ("90", 62, 48)], 5, True),
    ([("12990", 110, 0), ("₸", 60, 40)], 5, False),
    ([("1250", 120, 0), ("₽", 120, 0)], 4, False),
    ([("45", 130, 0), ("00", 66, 46)], 4, True),
])
def test_small_kopecks(parts, digits, want, dark):
    im, b = draw(parts, dark)
    assert small_tail(line(im, b[0], b[-1]), digits) is want


@pytest.mark.parametrize("dark", [True, False])
@pytest.mark.parametrize("big, small, up", [(150, 80, 50), (200, 68, 0)])
def test_lost_big_digit(big, small, up, dark):
    im, b = draw([("4", big, 0), ("45", small, up)], dark)
    q, one = quad(b[1]), line(im, b[1], b[1])
    assert left_of(im, q, ink_of(one)) is not None
    assert left_of(im, q, ink_of(one), [quad(b[0])]) is None          # эту строку уже прочитали
    im, b = draw([("45", 80, 50)], dark)
    assert left_of(im, quad(b[0]), ink_of(line(im, b[0], b[0]))) is None


def test_something_on_the_right():
    im, b = draw([("88", 130, 0), ("90", 62, 48)])
    assert right_of(im, quad(b[0]), ink_of(line(im, b[0], b[0]))) is not None
    im, b = draw([("88", 130, 0)])
    assert right_of(im, quad(b[0]), ink_of(line(im, b[0], b[0]))) is None
