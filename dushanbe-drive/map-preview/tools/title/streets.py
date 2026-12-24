"""Список улиц для выбора дома при регистрации: название → точки вдоль улицы (data/streets.json) и карта поменьше (data/title/map.webp)."""
import base64, json, struct
from pathlib import Path
import numpy as np
from PIL import Image
D = Path(__file__).resolve().parents[2] / 'data'; R = json.load(open(D / 'index.json'))['rect']; T = {'uint8': 'u1', 'int16': '<i2', 'uint16': '<u2', 'uint32': '<u4'}; out = {}
for f in sorted((D / 'packs').glob('*.json')):
    for key, b in json.load(open(f)).items():
        i, j = map(int, key.split('_')); b = base64.b64decode(b); n = struct.unpack('<I', b[:4])[0]; h = json.loads(b[4:4 + n]); names = h.get('names') or []
        if 'r_nm' not in h['a']: continue
        a = {k: np.frombuffer(b, T[t], c, 4 + n + o) for k, (t, o, c) in h['a'].items() if k[0] == 'r'}
        for k, nm in enumerate(a['r_nm']):
            if not nm or a['r_code'][k] > 5: continue
            s = out.setdefault(names[nm - 1], set())
            for v in a['r_xyz'].reshape(-1, 3)[a['r_off'][k]:a['r_off'][k + 1]]: s.add((round((R['x0'] + i * 1000 + v[0] * .1) / 120) * 120, round((R['z0'] + j * 1000 + v[1] * .1) / 120) * 120))
json.dump([[k, sum((list(p) for p in sorted(v)), [])] for k, v in sorted(out.items())], open(D / 'streets.json', 'w'), ensure_ascii=False, separators=(',', ':'))
im = Image.open(D / 'overview.jpg'); (D / 'title').mkdir(exist_ok=True); im.resize((1800, round(1800 * im.height / im.width)), Image.LANCZOS).save(D / 'title/map.webp', quality=74, method=6)
print(len(out), 'улиц', (D / 'streets.json').stat().st_size >> 10, 'КБ, карта', (D / 'title/map.webp').stat().st_size >> 10, 'КБ', list(out)[:12])
