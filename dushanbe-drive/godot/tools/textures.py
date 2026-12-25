"""Покрытия и отделка 2048 × 2048, бесшовные, нарисованы расчётом. python textures.py <куда> [имена]"""
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
OUT, WHAT = sys.argv[1], sys.argv[2:]; N = 2048; yy, xx = np.mgrid[:N, :N].astype("f4")
def noise(n, seed, m=None):
    m = m or n; g = np.random.default_rng(seed).random((m, n)).astype("f4"); u, v = xx / N * n, yy / N * m; i, j = u.astype(int), v.astype(int); f, q = u - i, v - j; f, q = f * f * (3 - 2 * f), q * q * (3 - 2 * q); a = lambda y, x: g[y % m, x % n]
    return (a(j, i) * (1 - f) + a(j, i + 1) * f) * (1 - q) + (a(j + 1, i) * (1 - f) + a(j + 1, i + 1) * f) * q
fbm = lambda n, s, o=5, m=None: sum(noise(min(N // 2, n << k), s + k, min(N // 2, (m or n) << k)) / 2 ** k for k in range(o)) / sum(1 / 2 ** k for k in range(o))
def blur(g, w):
    for ax in (0, 1): g = sum(np.roll(g, i - len(w) // 2, ax) * k for i, k in enumerate(w))
    return g
def grain(seed, w=(.08, .24, .36, .24, .08)): g = blur(np.random.default_rng(seed).random((N, N)).astype("f4"), w); return (g - g.mean()) / g.std()
def cracks(seed, count, w):
    im = Image.new("L", (N * 3, N * 3), 0); d = ImageDraw.Draw(im); r = np.random.default_rng(seed)
    for _ in range(count):
        x, y, a = r.random() * N, r.random() * N, r.random() * 6.28; p = [(x, y)]
        for _ in range(r.integers(30, 90)): a += r.normal() * .42; x += np.cos(a) * 16; y += np.sin(a) * 16; p.append((x, y))
        for ox in (0, N, 2 * N):
            for oy in (0, N, 2 * N): d.line([(px + ox, py + oy) for px, py in p], fill=255, width=w)
    return np.array(im.crop((N, N, 2 * N, 2 * N)).filter(ImageFilter.GaussianBlur(1)), "f4") / 255
def save(name, rgb, h, k, q=88):
    gx, gy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k; n = np.dstack([-gx, gy, np.ones_like(h)]); n /= np.linalg.norm(n, axis=2, keepdims=True); to = lambda a: Image.fromarray(np.clip(a, 0, 255).astype("u1"))
    if rgb.ndim == 2: rgb = np.dstack([rgb] * 3)
    to(rgb).save(f"{OUT}/{name}.webp", quality=q, method=4); to(n * 127.5 + 127.5).save(f"{OUT}/{name}_n.webp", quality=q, method=4)
def tiles(w, h, shift=.5, seed=8, gap=3., soft=3.):  # ряды плит: шов, случайный тон каждой
    row = (yy // h).astype(int); px = (xx + row * shift * w) % N; col = (px // w).astype(int); px = px % w; py = yy % h; e = np.minimum(np.minimum(px, w - px), np.minimum(py, h - py)); return np.clip((e - gap) / soft, 0, 1), np.random.default_rng(seed).random(65536)[(row * 131 + col) % 65536], e
big, fine, g = fbm(4, 9), fbm(64, 30, 3), grain(1)
def asphalt():  # 6 м: щебень, потёртость, заплаты, трещины
    st = np.clip(g - .55, 0, 1.8); s2 = np.clip(grain(2, (.06, .1, .14, .2, .2, .14, .1, .06)) - .8, 0, 1.5); c = cracks(5, 5, 3); worn = noise(3, 40, 1); a = 66 + (big - .5) * 26 + (fine - .5) * 16 + g * 4 + st * 17 + s2 * 13 + worn * 9; a *= 1 - c * .55; tint = noise(256, 77)[..., None] * .05
    save("asphalt", np.dstack([a * 1.015, a, a * .97]) * (1 + tint * [1, 0, -1]), g * .5 + st * .9 + s2 * 1.4 - c * 4, .55)
def paving():  # 3 м: гранитные плиты 60 × 30 см, светлые и тёмные, с красными рядами
    j, t, e = tiles(N / 5, N / 10, .5); a = 150 + (t - .5) * 34 + (fbm(24, 50) - .5) * 26 + (big - .5) * 22 + g * 5 + (grain(3) > 1.4) * 14 - (grain(4) > 1.5) * 26; a *= .5 + .5 * j; a -= np.clip(1 - e / 26, 0, 1) * 9 * fbm(9, 60); red = (t > .8)[..., None]
    save("paving", np.where(red, np.dstack([a * 1.0, a * .8, a * .72]), np.dstack([a * 1.0, a * .985, a * .95])), j * 5 + g * .18 + (t - .5) * .4, .6)
def tile():  # 1,6 м: тротуарная плитка «кирпичик»
    j, t, e = tiles(N / 8, N / 16, .5, 21, 4, 5); a = 132 + (t - .5) * 40 + (fbm(40, 50) - .5) * 26 + (big - .5) * 26 + g * 7; a *= .4 + .6 * j; red = (t > .66)[..., None]; save("tile", np.where(red, np.dstack([a * 1.12, a * .84, a * .74]), np.dstack([a, a * .98, a * .93])), j * 7 + g * .4, .55)
def plaster():  # 4 м: штукатурка под покраску
    s = fbm(10, 200, 5, 3); a = 226 + (big - .5) * 16 + (fine - .5) * 10 + g * 2.2 - np.clip(s - .56, 0, 1) * 60; save("plaster", np.dstack([a, a * .993, a * .98]), fbm(150, 33, 3) * 2.6 + g * .25, .7)
def stone():  # 4 м: облицовка плитами 100 × 50 см
    j, t, e = tiles(N / 4, N / 8, .5, 31, 2, 2); v = fbm(3, 300, 6, 30); a = 214 + (t - .5) * 26 + (v - .5) * 46 + (fine - .5) * 12 + g * 2; pits = np.clip(fbm(70, 12, 3, 200) - .66, 0, 1) * 4; a = a * (1 - np.clip(pits, 0, .28)) * (.72 + .28 * j); save("stone", np.dstack([a, a * .965, a * .9]), j * 3 - pits * 5 + g * .12, .5)
def granite():  # 1 м: полированный гранит бордюров, ступеней и цоколей
    a = 126 + grain(11, (.04, .1, .16, .2, .2, .16, .1, .04)) * 17 + g * 9 + (big - .5) * 14; a -= np.clip(grain(12) - 1.1, 0, 2) * 44; save("granite", np.dstack([a * 1.02, a, a * .985]), g * .3, .4)
def concrete():  # 4 м
    p = np.clip(fbm(180, 12, 2) - .76, 0, 1) * 7; a = 160 + (fbm(5, 90) - .5) * 46 + (fine - .5) * 20 + g * 4; a *= 1 - np.clip(p, 0, .5); save("concrete", np.dstack([a, a * .985, a * .945]), fine * 2 - p * 4 + g * .3, .6)
def marking():  # краска разметки: потёртая, в альфе
    w = np.clip((fbm(12, 400) * .6 + fbm(90, 410, 3) * .4 + g * .035 - .4) * 9, 0, 1); a = 222 + g * 7 - (big - .5) * 20; Image.fromarray(np.dstack([np.clip(np.dstack([a, a, a * .975]), 0, 255), w * 255]).astype("u1")).resize((1024, 1024), Image.LANCZOS).save(f"{OUT}/marking.webp", quality=88)
def lawn():  # 2 м: трава сверху
    im = Image.new("RGB", (N * 2, N * 2), (52, 66, 30)); d = ImageDraw.Draw(im); r = np.random.default_rng(6); n = 90000; x, y, a, l, t = r.random(n) * N, r.random(n) * N, r.random(n) * 6.28, 16 + r.random(n) * 34, np.sort(r.random(n) * .55 + r.random(n) * .45); dry = r.random(n) < .1
    for i in range(n):
        c = (96 + 74 * t[i], 104 + 52 * t[i], 48 + 34 * t[i]) if dry[i] else (38 + 62 * t[i], 60 + 78 * t[i], 22 + 26 * t[i]); q = (x[i], y[i], x[i] + np.cos(a[i]) * l[i], y[i] + np.sin(a[i]) * l[i])
        for ox in ((0, N) if q[0] < 60 or q[2] < 60 else (0,)):
            for oy in ((0, N) if q[1] < 60 or q[3] < 60 else (0,)): d.line((q[0] + ox, q[1] + oy, q[2] + ox, q[3] + oy), fill=tuple(int(v) for v in c), width=3)
    b = np.array(im, "f4"); b = np.concatenate([np.concatenate([b[N:N + 60, :N], b[60:N, :N]], 0)[:, :]], 0); b[:, :60] = np.where(b[:, :60].sum(2, keepdims=True) > 160, b[:, :60], np.array(im, "f4")[:N, N:N + 60]); b *= (.86 + .28 * big)[..., None]; save("lawn", b, b[..., 1] * .05, .5, 82)
ALL = [asphalt, paving, tile, plaster, stone, granite, concrete, marking, lawn]
for f in ALL:
    if not WHAT or f.__name__ in WHAT: f(); print(f.__name__)
