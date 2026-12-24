"""Кора деревьев: 512 × 1024, повторяется. Чинара — пятнистая (рисуется здесь), остальные — из ez-tree (исходники CC0: Poly Haven, TextureCan).
Запуск: python bark.py <куда> <папка bark из ez-tree>"""
import sys, numpy as np
from PIL import Image
OUT, SRC = sys.argv[1:3]; W, H = 512, 1024; r = np.random.default_rng(3)
yy, xx = np.mgrid[:H, :W].astype('f4')
def noise(nx, ny, seed):  # гладкий шум, бесшовный по краям
    g = np.random.default_rng(seed).random((ny, nx)).astype('f4'); u, v = xx / W * nx, yy / H * ny; i, j = u.astype(int), v.astype(int); f, q = u - i, v - j; f, q = f * f * (3 - 2 * f), q * q * (3 - 2 * q)
    a = lambda y, x: g[y % ny, x % nx]; return (a(j, i) * (1 - f) + a(j, i + 1) * f) * (1 - q) + (a(j + 1, i) * (1 - f) + a(j + 1, i + 1) * f) * q
fbm = lambda x, y, s: sum(noise(x << k, y << k, s + k) / 2 ** k for k in range(5)) / 1.94
layers = [((158, 153, 134), .0), ((176, 171, 151), .03), ((140, 137, 117), .055), ((126, 117, 102), .085), ((190, 185, 166), .02)]  # молодая кора светлая, старые чешуи темнее и выше
col = np.empty((H, W, 3), 'f4'); col[:] = layers[0][0]; h = np.zeros((H, W), 'f4')
for n, (c, up) in enumerate(layers[1:]):
    f = fbm(6 + n, 9 + n, 10 * n + 5); edge = np.clip((f - (.52 + .025 * n)) / .035, 0, 1); shade = 1 - .22 * np.clip(1 - np.abs(f - (.52 + .025 * n)) / .012, 0, 1)
    col = col * (1 - edge[..., None]) + np.array(c, 'f4') * edge[..., None]; col *= shade[..., None]; h = h * (1 - edge) + up * edge
fine = fbm(24, 30, 77); col *= (.82 + .36 * fine)[..., None]; h += fine * .03
def save(name, rgb, hh, k):
    gx, gy = (np.roll(hh, -1, 1) - np.roll(hh, 1, 1)) * k, (np.roll(hh, -1, 0) - np.roll(hh, 1, 0)) * k; n = np.dstack([-gx, gy, np.ones_like(hh)]); n /= np.linalg.norm(n, axis=2, keepdims=True)
    Image.fromarray(np.clip(rgb, 0, 255).astype('u1')).save(f'{OUT}/bark_{name}.webp', quality=82, method=6); Image.fromarray((n * 127.5 + 127.5).astype('u1')).save(f'{OUT}/bark_{name}_n.webp', quality=80, method=6)
save('chinar', col, h, 26)
for a, b in (('oak', 'ash'), ('willow', 'poplar'), ('pine', 'pine')):
    for k, e in (('color', ''), ('normal', '_n')): im = Image.open(f'{SRC}/{a}_{k}_1k.jpg').convert('RGB'); print(b, im.size); im.resize((512, 1024 if im.size[1] > im.size[0] else 512), Image.LANCZOS).save(f'{OUT}/bark_{b}{e}.webp', quality=82, method=6)
