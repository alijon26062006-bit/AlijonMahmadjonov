"""Окна дальних домов: клетка = окно, 16 × 16 клеток. python fartex.py <куда.webp>"""
import sys
import numpy as np
from PIL import Image, ImageDraw
N, K = 2048, 16; c = N // K; r = np.random.default_rng(2); im = Image.new("RGB", (N, N), (226, 224, 220)); d = ImageDraw.Draw(im)
for j in range(K):
    for i in range(K):
        x, y = i * c, j * c; a = int(r.integers(-6, 6)); d.rectangle([x, y, x + c, y + c], fill=(222 + a, 220 + a, 215 + a)); d.line([x, y, x + c, y], fill=(176, 172, 166), width=3)
        l, t, w, h = x + 32, y + 30, 64, 68
        if (i % 4 in (1, 2)): d.rectangle([x + 8, y + 26, x + c - 8, y + c - 8], fill=(150, 148, 146)); d.rectangle([x + 8, y + 82, x + c - 8, y + c - 6], fill=(204, 200, 192)); l, t, w, h = x + 14, y + 32, c - 28, 48
        g = int(r.integers(38, 92)); d.rectangle([l - 3, t - 3, l + w + 3, t + h + 3], fill=(240, 240, 238)); d.rectangle([l, t, l + w, t + h], fill=(g, int(g * 1.08), int(g * 1.18)))
        if r.random() < .4: d.rectangle([l, t, l + w * r.uniform(.2, .5), t + h], fill=(168, 160, 146))
        d.line([l + w / 2, t, l + w / 2, t + h], fill=(236, 236, 234), width=4)
        if r.random() < .22: d.rectangle([x + 100, y + 74, x + 124, y + 92], fill=(236, 236, 234))
im.save(sys.argv[1], quality=88)
