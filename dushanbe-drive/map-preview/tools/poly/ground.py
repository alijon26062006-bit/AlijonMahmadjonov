"""Покрытия земли 1024 × 1024, повторяются: асфальт с трещинами и латками, тротуарная плитка, бетон. Газон и земля — из ez-tree (MIT).
Запуск: python ground.py <куда> <папка src/app/public из ez-tree>"""
import sys, numpy as np
from PIL import Image, ImageDraw, ImageFilter
OUT, SRC = sys.argv[1:3]; N = 1024; yy, xx = np.mgrid[:N, :N].astype('f4')
def noise(n, seed):
    g = np.random.default_rng(seed).random((n, n)).astype('f4'); u, v = xx / N * n, yy / N * n; i, j = u.astype(int), v.astype(int); f, q = u - i, v - j; f, q = f * f * (3 - 2 * f), q * q * (3 - 2 * q); a = lambda y, x: g[y % n, x % n]
    return (a(j, i) * (1 - f) + a(j, i + 1) * f) * (1 - q) + (a(j + 1, i) * (1 - f) + a(j + 1, i + 1) * f) * q
fbm = lambda n, s, o=5: sum(noise(min(N // 2, n << k), s + k) / 2 ** k for k in range(o)) / sum(1 / 2 ** k for k in range(o))
def cracks(seed, count, w):  # бесшовные ломаные трещины
    im = Image.new('L', (N * 3, N * 3), 0); d = ImageDraw.Draw(im); r = np.random.default_rng(seed)
    for _ in range(count):
        x, y, a = r.random() * N, r.random() * N, r.random() * 6.28; p = [(x, y)]
        for _ in range(r.integers(18, 60)): a += r.normal() * .42; x += np.cos(a) * 14; y += np.sin(a) * 14; p.append((x, y))
        for ox in (0, N, 2 * N):
            for oy in (0, N, 2 * N): d.line([(px + ox, py + oy) for px, py in p], fill=255, width=w)
    return np.array(im.crop((N, N, 2 * N, 2 * N)).filter(ImageFilter.GaussianBlur(.8)), 'f4') / 255
def save(name, rgb, h, rough, k):
    gx, gy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * k, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * k; n = np.dstack([-gx, gy, np.ones_like(h)]); n /= np.linalg.norm(n, axis=2, keepdims=True)
    Image.fromarray(np.clip(rgb, 0, 255).astype('u1')).save(f'{OUT}/{name}.webp', quality=84, method=6)  # нормаль в RG, шероховатость в B
    Image.fromarray(np.clip(np.dstack([n[..., 0] * 127.5 + 127.5, n[..., 1] * 127.5 + 127.5, rough * 255]), 0, 255).astype('u1')).save(f'{OUT}/{name}_n.webp', quality=84, method=6)
r = np.random.default_rng(1)
g = r.random((N, N)).astype('f4')
for ax in (0, 1): g = sum(np.roll(g, i, ax) * w for i, w in ((-2, .08), (-1, .24), (0, .36), (1, .24), (2, .08)))
g = (g - g.mean()) / g.std(); stone = np.clip(g - .7, 0, 1.6)  # щебень в асфальте
big = fbm(4, 9); c = cracks(5, 5, 2); fine = fbm(40, 30, 3); patch = np.clip((noise(3, 71) - .72) / .02, 0, 1)
a = 74 + (big - .5) * 34 + (fine - .5) * 26 + g * 4 + stone * 20 - patch * 14; a *= 1 - c * .62
save('asphalt', np.dstack([a * 1.02, a, a * .975]), g * .35 + stone * .5 - c * 2.6 + fine, np.clip(.86 - stone * .12 + c * .1, 0, 1), .5)
w, h2 = 128, 64; row = (yy // h2).astype(int); px = (xx + (row % 2) * w / 2) % w; py = yy % h2; edge = np.minimum(np.minimum(px, w - px), np.minimum(py, h2 - py)); joint = np.clip((edge - 1.5) / 3, 0, 1)  # плитка «кирпичик» 20 × 10 см
cell = (((xx + (row % 2) * w / 2) // w).astype(int) % (N // w)) * 31 + row * 17; tone = np.random.default_rng(8).random(1024)[cell % 1024]
b = (128 + (tone - .5) * 34 + (fbm(16, 50) - .5) * 40 + (big - .5) * 26 + g * 2.4) * (.42 + .58 * joint); red = (tone > .62)[..., None]
save('paving', np.where(red, np.dstack([b * 1.12, b * .86, b * .76]), np.dstack([b * 1.02, b * .985, b * .93])), joint * 3 + g * .16 + fine * .5, .74 + .12 * (1 - joint), .55)
q = 158 + (fbm(5, 90) - .5) * 60 + (fine - .5) * 24 + g * 3; pits = np.clip(fbm(90, 12, 2) - .78, 0, 1) * 6; q = q * (1 - np.clip(pits, 0, .5))
save('concrete', np.dstack([q, q * .985, q * .94]), fine * 1.6 - pits * 2 + g * .1, np.full((N, N), .86, 'f4'), .6)
for n in ('grass', 'dirt_color'): im = Image.open(f'{SRC}/{n}.jpg').convert('RGB'); print(n, im.size); im.resize((1024, 1024) if n == 'grass' else (512, 512), Image.LANCZOS).save(f"{OUT}/{'lawn' if n == 'grass' else 'dirt'}.webp", quality=80, method=6)
