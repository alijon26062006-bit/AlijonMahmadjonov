"""Цены от руки на листках: строка чернилами на чистой бумаге, в клетку или в линейку, отбеленная так же, как в телефоне."""
import random

import cv2
import numpy as np

from synth import glyphs


def bleach(im):
    """То же, что bleach в web/src/vision/notes.ts."""
    f = im.astype(np.float32)
    g = f.min(2) * 0.4 + (f[..., 2] * 0.3 + f[..., 1] * 0.59 + f[..., 0] * 0.11) * 0.6
    h, w = g.shape
    cell = np.zeros((3, 5), np.float32)
    for j in range(3):
        for i in range(5):
            c = g[int(j * h / 3):max(int(j * h / 3) + 1, int(np.ceil((j + 1) * h / 3))):2, int(i * w / 5):max(int(i * w / 5) + 1, int(np.ceil((i + 1) * w / 5))):2]
            cell[j, i] = np.percentile(c, 75)
    u = np.clip(np.arange(w) * 5 / w - 0.5, 0, 4); v = np.clip(np.arange(h) * 3 / h - 0.5, 0, 2)
    i = np.minimum(3, u.astype(int)); j = np.minimum(1, v.astype(int)); a = (u - i)[None]; b = (v - j)[:, None]
    J, I = j[:, None], i[None]
    paper = (cell[J, I] * (1 - a) + cell[J, I + 1] * a) * (1 - b) + (cell[J + 1, I] * (1 - a) + cell[J + 1, I + 1] * a) * b
    d = paper - g
    ink = max(30, np.sort(d.ravel())[int(d.size * 0.985)])
    return (245 - 225 * np.clip((d / ink - 0.42) / 0.4, 0, 1)).astype(np.uint8)


def number():
    n = random.choices([2, 3, 4, 5, 6], [2, 8, 8, 5, 1])[0]
    s = str(random.randint(10 ** (n - 1), 10 ** n - 1))
    r = random.random()
    return s if r < 0.4 or n < 3 else s[:-1] + random.choice("005") if r < 0.7 or n < 4 else s[:-2] + random.choice(["00", "00", "50", "90"])


def stroke(d, size):
    """Цифра 28×28 -> гладкая маска нужной высоты с толщиной ручки или маркера."""
    ys, xs = np.where(d > 60)
    d = d[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    k = size / d.shape[0]
    m = cv2.resize(d, None, fx=k * random.uniform(0.85, 1.15), fy=k, interpolation=cv2.INTER_CUBIC)
    m = cv2.GaussianBlur(m, (0, 0), k * 0.4).astype(np.float32)
    return np.clip((m - random.uniform(75, 125)) / 45, 0, 1)


def line(F, digits, words):
    """Маска строки и ответ."""
    size = random.randint(56, 84)
    if random.random() < 0.07:                                   # слово от руки: не цена
        m, _ = glyphs(random.choice(words), random.choice(F.cyr_hand), size)
        return m.astype(np.float32) / 255, "~"
    s = number()
    if random.random() < 0.68:
        src, thin, parts = random.choice(digits), random.random(), []
        for k, ch in enumerate(s):
            m = stroke(src[int(ch)][random.randrange(len(src[int(ch)]))], size * random.uniform(0.86, 1.14))
            if thin < 0.45:
                m = cv2.erode(m, np.ones((3, 3) if thin < 0.25 else (2, 2)))
            gap = random.uniform(-3, 10) + (random.uniform(8, 22) if len(s) > 3 and (len(s) - k) % 3 == 0 and k and random.random() < 0.3 else 0)
            parts.append((m, random.uniform(-5, 5) - m.shape[0], gap))
        if random.random() < 0.12:                               # «100-», «100=»
            m = np.zeros((20, random.randint(18, 40)), np.float32); m[8:11] = 1
            if random.random() < 0.4: m[16:19] = 1
            parts.append((m, -size * 0.6, random.uniform(5, 16)))
    else:
        m, _ = glyphs(s, random.choice(F.hand), size)
        parts = [(m.astype(np.float32) / 255, -m.shape[0], 0)]
    label = s
    if random.random() < 0.22:
        t = random.choice(["тг", "тг.", "т", "тенге"])
        m, _ = glyphs(t, random.choice(F.cyr_hand), int(size * random.uniform(0.6, 0.95)))
        parts.append((m.astype(np.float32) / 255, -m.shape[0] + random.uniform(-4, 12), random.uniform(8, 26))); label += "₸"
    top = min(y for _, y, _ in parts); H = int(max(y + m.shape[0] for m, y, _ in parts) - top) + 2; W = int(sum(m.shape[1] + max(g, 0) for m, _, g in parts)) + 4
    c, x = np.zeros((H, W), np.float32), 0.0
    for m, y, g in parts:
        x = max(0, x + g); yi, xi = int(y - top), int(x)
        h, w = min(m.shape[0], H - yi), min(m.shape[1], W - xi)
        c[yi:yi + h, xi:xi + w] = np.maximum(c[yi:yi + h, xi:xi + w], m[:h, :w]); x += m.shape[1]
    return c[:, :int(x) + 2], label


def photo(m):
    """Маска -> листок -> отбеленная строка 48 пикселей высотой."""
    h, w = m.shape
    p = int(h * 0.55)
    m = cv2.copyMakeBorder(m, p, p, p, p, cv2.BORDER_CONSTANT)
    H, W = m.shape
    k = random.uniform(-0.3, 0.3)                                # наклон почерка
    m = cv2.warpAffine(m, np.float32([[1, k, -k * H / 2], [0, 1, 0]]), (W, H))
    paper = np.array(random.choice([(245, 245, 245), (225, 232, 235), (205, 222, 235), (90, 220, 250), (200, 235, 200), (225, 200, 240), (250, 225, 190)]), np.float32)
    im = np.ones((H, W, 3), np.float32) * paper
    r = random.random()
    if r < 0.6:
        g, col, t = random.uniform(0.35, 1.0) * h, random.choice([(215, 170, 110), (200, 180, 150), (190, 190, 190), (180, 140, 190), (170, 120, 60)]), random.choice([1, 2, 2, 3])
        a = random.uniform(-0.1, 0.1); o = random.uniform(0, g)
        for i in range(-3, int(max(H, W) / g) + 4):
            v = i * g + o
            cv2.line(im, (0, int(v)), (W, int(v + a * W)), col, t, cv2.LINE_AA)
            if r < 0.42:
                cv2.line(im, (int(v), 0), (int(v - a * H), H), col, t, cv2.LINE_AA)
        if random.random() < 0.15:
            x = random.randint(0, W); cv2.line(im, (x, 0), (x, H), (120, 110, 220), t, cv2.LINE_AA)
    ink = np.array(random.choice([(120, 30, 40), (150, 50, 30), (20, 20, 20), (40, 40, 40), (30, 30, 170), (110, 40, 90), (70, 120, 40), (110, 110, 110)]), np.float32)
    al = m * random.uniform(0.6, 1)
    if random.random() < 0.35:                                   # ручка пишет неровно
        al *= np.clip(cv2.resize(np.random.rand(H // 4 + 1, W // 4 + 1).astype(np.float32), (W, H)) * 1.3 + 0.35, 0, 1)
    im = im * (1 - al[..., None]) + ink * al[..., None]
    im *= (np.linspace(random.uniform(0.6, 1.05), random.uniform(0.6, 1.05), W, dtype=np.float32)[None] * np.linspace(random.uniform(0.75, 1.05), random.uniform(0.75, 1.05), H, dtype=np.float32)[:, None])[..., None]
    if random.random() < 0.6:
        im = cv2.GaussianBlur(im, (0, 0), random.uniform(0.6, 2.4))
    im = np.clip(im + np.random.randn(H, W, 1) * random.uniform(0, 6), 0, 255).astype(np.uint8)
    b = bleach(im)
    # строка вырезана с неточными краями и небольшим поворотом
    j = h * 0.1
    x0, x1, y0, y1 = p - random.uniform(0.02, 0.4) * h, W - p + random.uniform(0.02, 0.4) * h, p - random.uniform(-0.02, 0.35) * h, H - p + random.uniform(-0.02, 0.35) * h
    s = abs(k) * h * 0.5; x0 -= s; x1 += s
    src = np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) + np.random.uniform(-j, j, (4, 2)).astype(np.float32)
    ow = max(16, int((x1 - x0) * 48 / (y1 - y0) * random.uniform(0.88, 1.14)))
    return cv2.warpPerspective(b, cv2.getPerspectiveTransform(src, np.float32([[0, 0], [ow, 0], [ow, 48], [0, 48]])), (ow, 48), flags=cv2.INTER_AREA, borderValue=245)


def sample(F, digits, words):
    m, l = line(F, digits, words)
    return photo(m), l
