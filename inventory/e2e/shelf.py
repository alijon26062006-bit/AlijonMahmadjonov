"""Видео полки для проверки сканера: ценники в тенге, печатные и рукописные, камера ведётся вбок, дрожит и возвращается.

python shelf.py <выход.mjpeg> <шрифты,через,запятую> <папка MNIST> [--dark --glare --far --blur --rub --back --seed N --tags N --fast]
Рукописные цифры берутся из контрольной части MNIST: модель их при обучении не видела.
"""
import argparse
import glob
import json
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ml"))
from synth import Fonts, load_mnist  # noqa: E402

NAMES = ["Молоко Адал 3,2%", "Хлеб Бородинский", "Чай Пиала Gold", "Сахар-песок 1 кг", "Масло Шедевр", "Сметана 20%", "Рис Кызылорда", "Кефир Food Master", "Конфеты Рахат", "Печенье к чаю",
         "Сок Gracio 1 л", "Вода Tassay", "Макароны Султан", "Гречка Царь", "Кофе Jacobs", "Соль йодированная", "Мука высший сорт", "Томат паста", "Сыр Голландский", "Йогурт клубника"]
W, H = 720, 1280


def font(F, px):
    f = getattr(F, "plain", None) or "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(f, px)


def tag(rng, name, price, sign, hand, digits, bold, cond):
    """Один ценник 420x220. price: целое число."""
    w, h = 420, 220
    im = Image.new("RGB", (w, h), rng.choice([(255, 255, 255), (255, 226, 60), (255, 250, 235)]))
    d = ImageDraw.Draw(im)
    s = f"{price:,}".replace(",", " ")
    if hand:                                                              # маркер по картону, цифры живых людей
        x = 30
        a = np.asarray(im).astype(np.float32)
        for c in s:
            if c == " ":
                x += 14; continue
            g = digits[int(c)][rng.randrange(len(digits[int(c)]))]
            z = rng.randint(118, 135)
            g = cv2.resize(g, (z, z), interpolation=cv2.INTER_CUBIC).astype(np.float32)[:, :, None] / 255
            cols = np.where(g[:, :, 0].max(0) > .3)[0]; g = g[:, cols[0]:cols[-1] + 1]
            y = 42 + rng.randint(-5, 5); q = a[y:y + z, x:x + g.shape[1]]
            q[:] = q * (1 - g[:q.shape[0], :q.shape[1]]) + np.float32([25, 35, 110]) * g[:q.shape[0], :q.shape[1]]
            x += g.shape[1] + 7
        im = Image.fromarray(a.clip(0, 255).astype(np.uint8)); d = ImageDraw.Draw(im)
        d.rectangle([2, 2, w - 3, h - 3], outline=(120, 120, 120), width=2)
        return np.asarray(im)[:, :, ::-1].copy()
    d.rectangle([0, 0, w - 1, h - 1], outline=(90, 90, 90), width=2)
    d.text((14, 8), name, fill=(20, 20, 20), font=ImageFont.truetype(bold, 27))
    size = 118 if len(s) < 5 else 100 if len(s) < 6 else 84
    f = ImageFont.truetype(cond, size)
    d.text((16, 126), s, fill=(10, 10, 10) if rng.random() < .7 else (190, 20, 20), font=f, anchor="lm")
    d.text((22 + d.textlength(s, font=f), 96), sign, fill=(10, 10, 10), font=ImageFont.truetype(bold, 44), anchor="lm")
    x = 16
    for _ in range(42):
        t = rng.choice([1, 2, 3]); d.rectangle([x, 186, x + t, 210], fill=(0, 0, 0)); x += t + rng.choice([1, 2, 3])
    d.text((230, 184), f"487{rng.randrange(10**9, 10**10)}", fill=(30, 30, 30), font=ImageFont.truetype(bold, 20))
    return np.asarray(im)[:, :, ::-1].copy()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out"); p.add_argument("bold"); p.add_argument("cond"); p.add_argument("mnist")
    p.add_argument("--tags", type=int, default=8); p.add_argument("--seed", type=int, default=1); p.add_argument("--seconds", type=float, default=24)
    for f in ("dark", "glare", "far", "blur", "rub", "back", "same", "tilt"):
        p.add_argument("--" + f, action="store_true")
    a = p.parse_args()
    rng = random.Random(a.seed); np.random.seed(a.seed)
    digits = load_mnist(glob.glob(a.mnist + "/test*")[0])
    sign = "₽" if a.rub else "₸"
    n, cell = a.tags, 330
    shelf_w = n * cell + 600
    wall = np.zeros((H, shelf_w, 3), np.uint8); wall[:] = (70, 78, 84)
    truth = []
    for i in range(-1, shelf_w // 110 + 1):                               # товар на полках
        for y0, y1 in ((60, 560), (800, 1230)):
            c = [rng.randint(30, 235) for _ in range(3)]; x = i * 110 + rng.randint(-8, 8); top = y0 + rng.randint(0, 160)
            cv2.rectangle(wall, (x + 4, top), (x + 104, y1), c, -1)
            cv2.rectangle(wall, (x + 14, top + 60), (x + 94, top + 150), [min(255, v + 70) for v in c], -1)
            cv2.putText(wall, rng.choice(["MILK", "Rakhat", "Adal", "BIO", "Tea", "GOLD"]), (x + 12, top + 115), cv2.FONT_HERSHEY_SIMPLEX, .8, (20, 20, 20), 2)
    cv2.rectangle(wall, (0, 560), (shelf_w, 780), (185, 190, 195), -1)
    cv2.rectangle(wall, (0, 772), (shelf_w, 800), (60, 60, 60), -1)
    names = rng.sample(NAMES, min(n, len(NAMES))) + [f"{x} {k}" for k in range(9) for x in NAMES]
    z = .47 if a.far else .7
    for i in range(n):
        price = truth[-1] if a.same and i % 2 else rng.choice([rng.randrange(90, 1000, 5), rng.randrange(1000, 10000, 10), rng.randrange(10000, 60000, 90)])
        hand = i % 3 == 2
        t = tag(rng, names[i], price, sign, hand, digits, a.bold, a.cond)
        t = cv2.resize(t, None, fx=z, fy=z, interpolation=cv2.INTER_AREA)
        x, y = 330 + i * cell + rng.randint(-12, 12), 595 + rng.randint(-8, 8)
        ang = rng.uniform(-9, 9) if a.tilt else rng.uniform(-2, 2)
        m = cv2.getRotationMatrix2D((t.shape[1] / 2, t.shape[0] / 2), ang, 1); pad = 24
        m[:, 2] += pad
        big = (t.shape[1] + 2 * pad, t.shape[0] + 2 * pad)
        im, mask = cv2.warpAffine(t, m, big), cv2.warpAffine(np.full(t.shape[:2], 255, np.uint8), m, big)[:, :, None] / 255.
        q = wall[y - pad:y - pad + big[1], x - pad:x - pad + big[0]]
        q[:] = q * (1 - mask) + im * mask
        truth.append(price)
    fps, frames = 20, int(a.seconds * 20)
    end = shelf_w - W - 40
    path = []
    for k in range(frames):
        u = k / (frames - 1)
        u = min(1, u * 1.08)
        u = (u * 2 if u < .5 else 2 - u * 2) if a.back else u              # туда и обратно
        path.append(20 + (end - 20) * u)
    with open(a.out, "wb") as f:
        for k, x in enumerate(path):
            j = np.array([np.sin(k * .7) * 3 + np.random.randn() * 1.2, np.cos(k * .53) * 4 + np.random.randn() * 1.2])
            s = np.float32([[x + j[0], j[1]], [x + j[0] + W, j[1] + 6 * np.sin(k * .11)], [x + j[0] + W, H + j[1]], [x + j[0], H + j[1] + 5 * np.sin(k * .09)]])
            fr = cv2.warpPerspective(wall, cv2.getPerspectiveTransform(s, np.float32([[0, 0], [W, 0], [W, H], [0, H]])), (W, H), borderMode=cv2.BORDER_REFLECT)
            v = abs(path[min(k + 1, frames - 1)] - x) * .5
            if a.blur and (k // 14) % 2: v += 11                             # полсекунды смаза, полсекунды чёткости
            if v > 1.5:
                n_ = int(v) | 1; fr = cv2.blur(fr, (n_, 1))
            if a.glare:
                c = (int(W * (.5 + .4 * np.sin(k * .06))), 670); g = np.zeros((H // 4, W // 4), np.float32); cv2.circle(g, (c[0] // 4, c[1] // 4), 20, 1, -1)
                fr = np.clip(fr + cv2.resize(cv2.GaussianBlur(g, (0, 0), 9), (W, H))[:, :, None] * 260, 0, 255).astype(np.uint8)
            gain, noise = (.24, 5) if a.dark else (1.0, 3)
            fr = np.clip(cv2.GaussianBlur(fr, (0, 0), .7) * gain + np.random.randn(H, W, 1) * noise, 0, 255).astype(np.uint8)
            f.write(cv2.imencode(".jpg", fr, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
    json.dump({"prices": truth, "sum": sum(truth), "seconds": a.seconds}, open(a.out + ".json", "w"))
    print(a.out, truth)


main()
