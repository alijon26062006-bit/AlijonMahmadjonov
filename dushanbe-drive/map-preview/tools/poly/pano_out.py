"""Панорама из EXR в картинку: линейные цвета × K, без киношной кривой — её накладывает игра. python pano_out.py <pano.exr> <куда.webp> [K]"""
import sys, numpy as np, OpenEXR
from PIL import Image
a = OpenEXR.File(sys.argv[1]).channels(); a = next(iter(a.values())).pixels[..., :3] if len(a) == 1 else np.dstack([a[k].pixels for k in 'RGB']); K = float(sys.argv[3]) if len(sys.argv) > 3 else .55
h, w, _ = a.shape; a = np.nan_to_num(a.astype('f4')); n = int(h * .598); a[n:] = a[n - 3:n - 1].mean((0, 1)); print('небо', a[h // 5].mean(0).round(3), 'горизонт', a[int(h * .48)].mean(0).round(3), 'макс', a.max().round(2), 'низ', a[n].mean(0).round(3))
c = np.clip(a * K, 0, 1); c = np.where(c < .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055); Image.fromarray((c * 255 + np.random.default_rng(1).random(c.shape) * .9).astype('u1')).save(sys.argv[2], quality=88, method=6)
