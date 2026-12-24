"""Картинки главного экрана: python textures.py hero <папка Male_Adult_07/Textures> | bake <папка с *.npy и env.exr>

Яркость шире, чем умещает обычная картинка, поэтому: запечённый свет и город — sRGB, поделённый на масштаб
(масштабы в data/title/scales.json), отражения — логарифм (см. title.js, unpackEnv).
"""
import glob, json, sys
from pathlib import Path
import numpy as np
from PIL import Image
OUT = Path(__file__).resolve().parents[2] / 'data/title'; OUT.mkdir(exist_ok=True); W = sys.argv[2]
srgb = lambda x: np.where(x < .0031308, x * 12.92, 1.055 * np.clip(x, 0, None) ** (1 / 2.4) - .055); rng = np.random.default_rng(1)
if sys.argv[1] == 'hero':  # тот же атлас, что в tools/build_people.py, но подробнее
    S = 1536; H = S + S // 2; place = {'body': (0, 0, S), 'head': (S, 0, S), 'opacity': (0, S, S // 2)}; tex = lambda p, k: next(iter(glob.glob(f'{W}/*_{p}_{k}.tga')), None)
    a, n = Image.new('RGBA', (2 * S, H), (90, 70, 60, 255)), Image.new('RGB', (2 * S, H), (128, 128, 255))
    for p, (x, y, s) in place.items():
        im = Image.open(tex(p, 'color')); im = im.convert('RGBA') if p == 'opacity' else im.convert('RGB').convert('RGBA'); a.paste(im.resize((s, s), Image.LANCZOS), (x, y))
        if p != 'opacity': n.paste(Image.open(tex(p, 'normal')).convert('RGB').resize((s, s), Image.LANCZOS), (x, y))
    a.save(OUT / 'hero.webp', quality=84, method=6); n.save(OUT / 'hero_n.webp', quality=80, method=6)
else:
    import OpenEXR
    scales = {}
    def ldr(name, a, scale, q, size=None):
        v = srgb(np.clip(a / scale, 0, 1)) * 255 + rng.random(a.shape) - .5; im = Image.fromarray(np.clip(np.round(v), 0, 255).astype('u1')); im = im.resize(size, Image.LANCZOS) if size else im
        im.save(OUT / f'{name}.webp', quality=q, method=6); scales[name] = scale
    import oidn  # pip install oidn tbb; путь к libtbb.so.12 — в LD_LIBRARY_PATH
    def denoise(a):
        a = np.ascontiguousarray(a, 'f4'); out = np.zeros_like(a); h, w = a.shape[:2]; d = oidn.NewDevice(); oidn.CommitDevice(d); f = oidn.NewFilter(d, 'RTLightmap')
        oidn.SetSharedFilterImage(f, 'color', a, oidn.FORMAT_FLOAT3, w, h); oidn.SetSharedFilterImage(f, 'output', out, oidn.FORMAT_FLOAT3, w, h); oidn.CommitFilter(f); oidn.ExecuteFilter(f); print('шум', oidn.GetDeviceError(d)); oidn.ReleaseFilter(f); oidn.ReleaseDevice(d); return out
    for k, s in (('floor', .6), ('room', 1.6), ('panel', 1.2)):
        a = denoise(np.load(f'{W}/bake_{k}.npy')); print(k, 'медиана', np.median(a).round(4), '99%', np.percentile(a, 99).round(3)); ldr(k, a, s, 88)
    ldr('city', np.load(f'{W}/city.npy'), 2.0, 86)
    e = next(iter(OpenEXR.File(f'{W}/env.exr').channels().values())).pixels[..., :3].astype('f4'); print('env', e.shape, e.max()); v = np.log2(1 + np.clip(e, 0, 30) * 64) / np.log2(1 + 30 * 64) * 255
    Image.fromarray(np.clip(np.round(v + rng.random(v.shape) - .5), 0, 255).astype('u1')).save(OUT / 'env.webp', quality=94, method=6)
    json.dump(scales, open(OUT / 'scales.json', 'w'))
print({p.name: p.stat().st_size >> 10 for p in OUT.iterdir()})
