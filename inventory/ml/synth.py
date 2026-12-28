"""Синтетические строки цен: печатные шрифты, почерк (MNIST и рукописные шрифты), ₸ и ₽."""
import glob
import io
import random
from functools import lru_cache

import cv2
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

CHARS = "0123456789.₸₽~"       # «~» это любой посторонний текст
HAND = ("caveat", "kalam", "patrick", "indie", "shadows", "gloria", "permanent", "covered", "rock-salt", "reenie", "marck",
        "bad-script", "neucha", "amatic", "gochi", "architects", "homemade", "nothing-you", "handlee", "pangolin", "just-another",
        "schoolbell", "crafty", "coming-soon")
WORDS = ("Цена Баға цена Арт. Код кг шт Хлеб Молоко размер Состав cotton SALE ESTB Made in RUS KAZ скидка акция ТОО ООО ИП Сок "
         "Сыр Чай женская обувь куртка Size XL хлопок Алматы Astana брюки").split()
SEG = "dseg"


class Fonts:
    def __init__(self, folders):
        self.cover = {}
        for d in folders:
            for f in glob.glob(d + "/**/*.ttf", recursive=True):
                try:
                    self.cover[f] = set(TTFont(f, lazy=True).getBestCmap() or {})
                except Exception:
                    continue
        need = lambda f, s: all(ord(c) in self.cover[f] for c in s)
        self.digit = [f for f in self.cover if need(f, "0123456789.,")]
        self.hand = [f for f in self.digit if any(h in f for h in HAND)]
        self.seg = [f for f in self.digit if SEG in f.lower()]
        self.print = [f for f in self.digit if f not in self.hand and f not in self.seg]
        self.kzt = [f for f in self.cover if need(f, "₸")]
        self.rub = [f for f in self.cover if need(f, "₽")]
        self.cyr = [f for f in self.cover if need(f, "тгрубЦена")]
        self.cyr_hand = [f for f in self.cyr if any(h in f for h in HAND)]
        print(f"шрифты: печатных {len(self.print)}, рукописных {len(self.hand)}, ₸ {len(self.kzt)}, ₽ {len(self.rub)}, кириллица {len(self.cyr)}")


@lru_cache(2000)
def font(path, size):
    return ImageFont.truetype(path, size)


def glyphs(text, path, size):
    f = font(path, size)
    x0, y0, x1, y1 = f.getbbox(text)
    im = Image.new("L", (max(1, x1 - x0 + 4), max(1, y1 - y0 + 4)), 0)
    ImageDraw.Draw(im).text((2 - x0, 2 - y0), text, 255, font=f)
    return np.array(im), y0          # y0: отступ от верхней линии шрифта


def rand_amount():
    kind = random.random()
    if kind < 0.55:                  # целые, как в тенге
        n = random.choices([2, 3, 4, 5, 6, 7], [1, 4, 6, 6, 2, 1])[0]
        v = random.randint(10 ** (n - 1), 10 ** n - 1)
        if n >= 3 and random.random() < 0.55:
            v = v // 10 * 10 + random.choice([0, 0, 5, 9])
        if n >= 4 and random.random() < 0.35:
            v = v // 100 * 100
        return str(v), ""
    n = random.choices([1, 2, 3, 4], [2, 4, 5, 2])[0]
    return str(random.randint(10 ** (n - 1), 10 ** n - 1)), random.choice(["00", "90", "99", "50", "95", f"{random.randint(0, 99):02d}"])


def group(s):
    return f"{int(s):,}".replace(",", " ") if len(s) > 3 and random.random() < 0.55 else s


def suffix(F, hand):
    """Валюта после цены -> (текст, шрифт, метка)."""
    r = random.random()
    if r < 0.42:
        return None
    cyr = F.cyr_hand if hand and F.cyr_hand else F.cyr
    if r < 0.60:
        return "₸", random.choice(F.kzt), "₸"
    if r < 0.70:
        return random.choice(["тг", "тг.", "ТГ", "тенге", "тнг"]), random.choice(cyr), "₸"
    if r < 0.80:
        return "₽", random.choice(F.rub), "₽"
    if r < 0.90:
        return random.choice(["руб", "руб.", "р", "р.", "РУБ"]), random.choice(cyr), "₽"
    return random.choice(["/кг", "/шт", "$", "сом", "за шт", "%", "г", "кг"]), random.choice(cyr), "~"


def compose(F, mnist):
    """Маска строки (0..255) и ответ."""
    if random.random() < 0.10:       # совсем не цена
        w = " ".join(random.sample(WORDS, random.randint(1, 2)))
        m, _ = glyphs(w, random.choice(F.cyr), random.randint(40, 60))
        return m, "~", False
    size = 64
    a, b = rand_amount()
    style = random.random()
    parts = []                       # (маска, верх, множитель зазора)
    hand = False
    label = a + ("." + b if b else "")
    if style < 0.33:                 # настоящие рукописные цифры MNIST
        hand = True
        text = a + (random.choice(".,") + b if b else "")
        scale_all = random.uniform(1.8, 2.4)
        sup = b and random.random() < 0.3
        for i, ch in enumerate(text):
            if ch in ".,":
                if sup:
                    continue
                r = random.randint(3, 5)
                m = np.zeros((r * 3 + 4, r * 2 + 4), np.uint8)
                cv2.circle(m, (r + 2, r + 2), r, 255, -1)
                if ch == ",":
                    cv2.line(m, (r + 2, r + 2), (2, r * 3), 255, max(2, r - 1))
                parts.append((m, size - 10, random.uniform(-2, 5)))
                continue
            d = mnist[int(ch)][random.randrange(len(mnist[int(ch)]))]
            ys, xs = np.where(d > 60)
            d = d[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            k = scale_all * random.uniform(0.88, 1.12)
            y0 = size - d.shape[0] * k + random.uniform(-3, 3)
            if sup and i > len(a):
                k *= random.uniform(0.5, 0.65)
                y0 = random.uniform(0, 6)
            m = cv2.resize(d, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
            if random.random() < 0.5:   # толщина ручки и маркера
                kr = np.ones((2, 2) if random.random() < 0.6 else (3, 3), np.uint8)
                m = cv2.dilate(m, kr) if random.random() < 0.5 else cv2.erode(m, kr)
            gap = random.uniform(-1, 7)
            if not b and len(a) > 3 and (len(a) - i) % 3 == 0 and i and random.random() < 0.3:
                gap += 14
            parts.append((m, y0, gap))
    else:
        hand = style < 0.52
        path = random.choice(F.hand if hand else F.seg if style > 0.97 and F.seg else F.print)
        ga = group(a)
        if b and random.random() < 0.5:     # мелкие копейки сверху
            m, y = glyphs(ga, path, size)
            parts.append((m, y, 0))
            if random.random() < 0.25:
                mm, yy = glyphs(random.choice(".,"), path, size)
                parts.append((mm, yy, 1))
            m2, y2 = glyphs(b, path, int(size * random.uniform(0.4, 0.68)))
            parts.append((m2, y + random.uniform(-4, 8), random.uniform(1, 8)))
            if random.random() < 0.3:       # черта под копейками
                parts[-1] = (np.pad(m2, ((0, 8), (0, 0))), parts[-1][1], parts[-1][2])
                parts[-1][0][-3:] = 255
        else:
            t = ga + (random.choice([".", ",", ",", "-", "="]) + b if b else random.choice(["", "", "", "", "=", "-", ".-", ",-"]))
            m, y = glyphs(t, path, size)
            parts.append((m, y, 0))
    if random.random() < 0.08:              # слово перед ценой
        w, y = glyphs(random.choice(["Цена", "цена:", "Баға", "Арт.", "от", "EUR", "S"]), random.choice(F.cyr), random.randint(30, 60))
        parts.insert(0, (w, y, 0))
        parts[1] = (parts[1][0], parts[1][1], random.uniform(8, 25))
        label = "~" + label
    s = suffix(F, hand)
    if s:
        fs = int(size * random.uniform(0.45, 1.0))
        m, y = glyphs(s[0], s[1], fs)
        base = random.choice([y, size - fs + y])
        parts.append((m, base, random.uniform(3, 26)))
        label += s[2]
    lo = min(y for _, y, _ in parts)
    hi = max(y + m.shape[0] for m, y, _ in parts)
    width = sum(m.shape[1] + max(0, g) for m, _, g in parts) + 10
    canvas = np.zeros((int(hi - lo) + 2, int(width) + 2), np.uint8)
    x = 0.0
    for m, y, g in parts:
        x = max(0, x + g)
        yi, xi = int(y - lo), int(x)
        h, w = min(m.shape[0], canvas.shape[0] - yi), min(m.shape[1], canvas.shape[1] - xi)
        canvas[yi:yi + h, xi:xi + w] = np.maximum(canvas[yi:yi + h, xi:xi + w], m[:h, :w])
        x += m.shape[1]
    return canvas[:, :int(x) + 2], label, hand


def distort(mask, hand):
    """Маска -> цветная строка высотой 48, как её вырезает OCR с фото."""
    h, w = mask.shape
    pad = int(h * random.uniform(0.04, 0.35))
    m = cv2.copyMakeBorder(mask, pad, pad, pad + random.randint(0, 12), pad + random.randint(0, 12), cv2.BORDER_CONSTANT)
    if hand and random.random() < 0.8 or random.random() < 0.15:  # наклон почерка
        k = random.uniform(-0.35, 0.35)
        ext = int(abs(k) * m.shape[0])
        m = cv2.warpAffine(m, np.float32([[1, k, ext if k < 0 else 0], [0, 1, 0]]), (m.shape[1] + ext, m.shape[0]))
    H, W = m.shape
    j = H * 0.09
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    dst = src + np.random.uniform(-j, j, (4, 2)).astype(np.float32)
    m = cv2.warpPerspective(m, cv2.getPerspectiveTransform(src, dst), (W, H))
    paper = random.choice([(250, 250, 250), (235, 235, 235), (240, 235, 210), (60, 220, 250), (60, 230, 245), (40, 40, 210), (120, 200, 90), (250, 220, 180), (30, 30, 30)])
    dark = sum(paper) < 350
    ink = random.choice([(250, 250, 250), (60, 230, 250)]) if dark else random.choice([(20, 20, 20), (20, 20, 20), (40, 40, 40), (120, 50, 25), (150, 70, 30), (40, 30, 200), (90, 90, 90)])
    bg = np.ones((H, W, 3), np.float32) * np.array(paper, np.float32)
    noise = cv2.resize(np.random.randn(max(2, H // 8), max(2, W // 8), 1).astype(np.float32), (W, H))
    bg += noise[..., None] * random.uniform(0, 14)
    if random.random() < 0.18:       # линейка, рамка, клетка
        for _ in range(random.randint(1, 3)):
            if random.random() < 0.6:
                y = random.choice([random.randint(0, max(1, H // 8)), random.randint(H - max(2, H // 8), H - 1)])
                cv2.line(bg, (0, y), (W, y + random.randint(-2, 2)), (90, 90, 90), random.randint(1, 2))
            else:
                x = random.choice([1, W - 2])
                cv2.line(bg, (x, 0), (x, H), (90, 90, 90), random.randint(1, 3))
    al = m.astype(np.float32)[..., None] / 255 * random.uniform(0.7, 1.0)
    if random.random() < 0.15:       # плохая печать
        holes = cv2.resize((np.random.rand(H // 3 + 1, W // 3 + 1) > random.uniform(0.05, 0.2)).astype(np.float32), (W, H))
        al *= holes[..., None]
    img = bg * (1 - al) + np.array(ink, np.float32) * al
    grad = np.linspace(random.uniform(0.6, 1.1), random.uniform(0.6, 1.1), W, dtype=np.float32)[None, :, None]
    img = img * grad * random.uniform(0.55, 1.1)
    low = random.uniform(9, 48)      # мелкий текст издалека
    if random.random() < 0.5:
        k = low / H
        img = cv2.resize(cv2.resize(img, (max(4, int(W * k)), max(4, int(H * k))), interpolation=cv2.INTER_AREA), (W, H), interpolation=cv2.INTER_CUBIC)
    if random.random() < 0.35:
        img = cv2.GaussianBlur(img, (0, 0), random.uniform(0.6, 2.2))
    if random.random() < 0.2:
        n = random.randint(3, 9)
        ker = np.zeros((n, n), np.float32)
        cv2.line(ker, (0, n // 2 + random.randint(-1, 1)), (n - 1, n // 2), 1)
        img = cv2.filter2D(img, -1, ker / ker.sum())
    out_w = max(8, round(W * 48 / H * random.uniform(0.85, 1.2)))
    img = cv2.resize(img, (out_w, 48), interpolation=cv2.INTER_AREA)
    img += np.random.randn(*img.shape).astype(np.float32) * random.uniform(0, 9)
    return np.clip(img, 0, 255).astype(np.uint8)


def load_mnist(path):
    import pyarrow.parquet as pq
    out = [[] for _ in range(10)]
    for r in pq.read_table(path).to_pylist():
        out[r["label"]].append(np.array(Image.open(io.BytesIO(r["image"]["bytes"]))))
    return out


def sample(F, mnist):
    m, label, hand = compose(F, mnist)
    return distort(m, hand), label
