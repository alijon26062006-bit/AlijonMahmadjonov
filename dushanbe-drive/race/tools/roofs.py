"""Крыши и росписи для домов: рисуются кодом, без чужих картинок. python roofs.py <online/web/img>
roof_0 — рубероид полосами с заплатами (12,8 м), roof_1 — волна шифера и профлиста (6,4 м), fac_22 — четыре росписи торцов по 6,4 x 6,4 м (выдуманные)."""
import math, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
O = Path(sys.argv[1]); N = 1024; r = np.random.default_rng(5)
def noise(f):  # бесшовный мягкий шум 0..1
    a = r.random((f, f)); a = np.concatenate([a, a[:1]]); a = np.concatenate([a, a[:, :1]], 1); u = np.arange(N) / N * f; i = u.astype(int); t = u - i; t = t * t * (3 - 2 * t); T, Y = t[None], t[:, None]
    return (a[np.ix_(i, i)] * (1 - T) + a[np.ix_(i, i + 1)] * T) * (1 - Y) + (a[np.ix_(i + 1, i)] * (1 - T) + a[np.ix_(i + 1, i + 1)] * T) * Y
def save(a, n, q=80): Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).save(O / n, quality=q, method=6)
def bitumen():
    a = np.full((N, N), .5) + (noise(4) - .5) * .16 + (noise(24) - .5) * .1 + (r.random((N, N)) - .5) * .06; st = N // 12
    for k in range(12):
        y = k * N // 12; a[y:y + st] += (r.random() - .5) * .09; a[y:y + 3] -= .13; a[y + 3:y + 6] += .05; x = int(r.integers(N)); a[y:y + st, x:x + 3] -= .12
    for _ in range(11): x, y, w, h = r.integers(N - 200), r.integers(N - 160), r.integers(50, 190), r.integers(40, 150); a[y:y + h, x:x + w] += (r.random() - .55) * .2; a[y:y + h, x:x + 3] -= .1; a[y:y + 3, x:x + w] -= .1
    s = np.clip(noise(7) - .62, 0, 1) * 1.1; return np.stack([a + s * .3, a * .985 + s * .26, a * .96 + s * .18], -1)
def corrugated():
    x = np.arange(N) / N; w = np.abs(np.sin(x * math.pi * 40)) ** .7; a = np.tile(.52 + .34 * w, (N, 1)); L = N // 4
    for k in range(4): y = k * L; a[y:y + 5] *= .55; a[y + 5:y + 26] *= np.linspace(.86, 1, 21)[:, None]
    for k in range(5): q = k * N // 5; a[:, q:q + 4] *= .72
    n = noise(6); a *= .86 + .2 * noise(18) + .08 * (r.random((4, 5)).repeat(L, 0).repeat(N // 5 + 1, 1)[:, :N]); rust = np.clip(n - .6, 0, 1) * 1.6
    return np.stack([a + rust * .02, a - rust * .07, a - rust * .12], -1)
def murals():
    im = Image.new("RGB", (N * 2, N * 2), "#e9e2d0"); g = ImageDraw.Draw(im); M = N
    def star(x, y, R, c, n=8, k=.55, a0=0): g.polygon([(x + math.cos(a0 + i * math.pi / n) * R * (1 if i % 2 == 0 else k), y + math.sin(a0 + i * math.pi / n) * R * (1 if i % 2 == 0 else k)) for i in range(2 * n)], fill=c)
    # горы и солнце
    g.rectangle((0, 0, M, M), fill="#f3c98a"); g.ellipse((M * .55, M * .16, M * .87, M * .48), fill="#e8603c")
    for y, c, s in ((.42, "#8fb6c4", 3), (.56, "#4f8797", 9), (.7, "#2c5b6d", 4)):
        q = np.random.default_rng(s); p = [(0, M)]; x = 0
        while x < M: p += [(x, M * (y + q.random() * .05)), (x + M * .09, M * (y - .06 - q.random() * .14))]; x += M * .18
        g.polygon(p + [(M, M * y), (M, M)], fill=c)
    for i in range(9): g.arc((-M * .2 + i * 20, M * (.78 + i * .024), M * 1.2, M * (1.1 + i * .02)), 180, 360, fill=("#e9e2d0", "#e8a13c")[i % 2], width=12)
    # гранаты
    x0 = M; g.rectangle((x0, 0, 2 * M, M), fill="#1f5f63")
    for x, y, R in ((.3, .62, .2), (.68, .4, .23), (.7, .8, .14)):
        X, Y, Q = x0 + x * M, y * M, R * M; g.line((X, Y, x0 + M * .5, -20), fill="#7fae5a", width=22); g.ellipse((X - Q, Y - Q, X + Q, Y + Q), fill="#c8323c"); g.ellipse((X - Q * .75, Y - Q * .8, X + Q * .1, Y + Q * .1), fill="#da5550"); star(X, Y - Q * 1.08, Q * .42, "#e8a13c", 5, .5, -math.pi / 2)
        for a in range(5): u = X + Q * .3 + math.cos(a * 1.25) * Q * .3; w = Y + Q * .25 + math.sin(a * 1.25) * Q * .3; g.ellipse((u - Q * .13, w - Q * .13, u + Q * .13, w + Q * .13), fill="#f6d9c4")
    for x, y in ((.12, .2), (.42, .28), (.9, .14), (.1, .9), (.45, .92), (.93, .6)): g.ellipse((x0 + x * M - 60, y * M - 24, x0 + x * M + 60, y * M + 24), fill="#7fae5a")
    # атлас (хан-атлас): волны
    for i in range(16):
        y = M + i * M / 16; c = ("#c8323c", "#f0b63f", "#1f7f6d", "#f4ead2", "#27408b")[i % 5]; p = [(x, y + math.sin(x / M * math.pi * 6 + i * .8) * M * .035 - (M * .03 if (x // (M // 12)) % 2 else 0)) for x in range(0, M + 1, 16)]; g.polygon(p + [(M, 2 * M), (0, 2 * M)], fill=c)
    # звёздный узор
    g.rectangle((M, M, 2 * M, 2 * M), fill="#efe3c6")
    for i in range(4):
        for j in range(4): x, y = M + (i + .5) * M / 4, M + (j + .5) * M / 4; star(x, y, M * .15, "#1b6f86"); star(x, y, M * .1, "#efe3c6"); star(x, y, M * .075, "#c8733a", 8, .55, math.pi / 8); star(x, y, M * .03, "#1b6f86")
    im = im.resize((N, N), Image.LANCZOS); a = np.asarray(im).astype(float) / 255; w = noise(9)[..., None]; a = a * (.86 + .14 * w) + (noise(40)[..., None] > .86) * .06; return a * .93
if __name__ == "__main__": save(bitumen(), "roof_0.webp", 72); save(corrugated(), "roof_1.webp", 72); save(murals(), "fac_22.webp", 80)
