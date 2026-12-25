"""Снимки фасадов -> слои: fac_N.webp (цвет), glass_N.webp (маска стекла). python facpack.py <папка exr> <куда>"""
import sys, numpy as np, OpenEXR
from pathlib import Path
from PIL import Image
S, O = Path(sys.argv[1]), Path(sys.argv[2]); O.mkdir(parents=True, exist_ok=True)
for f in sorted(S.glob("f*.exr")):
    def rd(p): ch = OpenEXR.File(str(p), separate_channels=True).channels(); return np.stack([next(v.pixels for q, v in ch.items() if q.endswith("Combined." + k)) for k in "RGB"], -1).astype(float)
    c = np.clip(rd(f), 0, 1); c = np.where(c < .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055); q = np.clip(rd(S / f"n{f.stem[1:]}.exr"), 0, 1); i = f.stem[1:]
    Image.fromarray((c * 255).astype(np.uint8)).save(O / f"fac_{i}.webp", quality=82, method=6); Image.fromarray((q[..., 2] * 255).astype(np.uint8)).save(O / f"glass_{i}.webp", quality=75, method=6)
