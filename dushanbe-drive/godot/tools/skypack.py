"""Небо для телефона: sky.exr → sky.webp, значение = (свет/1,5)^(1/2); раскодирует shaders/sky.gdshader. python skypack.py <sky.exr> <sky.webp>"""
import sys, bpy, numpy as np
from PIL import Image
im = bpy.data.images.load(sys.argv[1]); im.colorspace_settings.name = "Non-Color"; W, H = im.size; a = np.empty(W * H * 4, "f4"); im.pixels.foreach_get(a); a = a.reshape(H, W, 4)[::-1, :, :3]
print("свет: середина, 99 %, 99,9 %, предел", np.percentile(a, [50, 99, 99.9]).round(2), a.max().round(2), "ярче 1,5:", round(float((a.max(2) > 1.5).mean() * 100), 3), "%")
r = np.random.default_rng(1); c = np.clip(a / 1.5, 0, 1) ** .5 * 255 + r.random((H, W, 1)) - .5; Image.fromarray(np.clip(c + .5, 0, 255).astype("u1")).save(sys.argv[2], quality=97, method=6)
