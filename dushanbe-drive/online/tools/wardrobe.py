"""Гардероб: одежда с фигур Microsoft Rocketbox (MIT), разобранная на верх, низ, обувь и руки — одно надевается на другого.
Вход — папка с <имя>.json и <имя>_body.webp из map-preview/tools/poly/people.py, выход — web/data/people/w_<имя>.json и картинки новых тканей.
    python wardrobe.py <папка> <web> m1 m2 …"""
import base64, json, sys
from pathlib import Path
import numpy as np
from PIL import Image
src, web = Path(sys.argv[1]), Path(sys.argv[2]); raw = lambda s, t: np.frombuffer(base64.b64decode(s), t); b64 = lambda a: base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()
for id in sys.argv[3:]:
    d = json.loads((src / f'{id}.json').read_text()); B = d['bones']; P = raw(d['pos'], '<i2').reshape(-1, 3); N = raw(d['nrm'], 'i1').reshape(-1, 3); uv = raw(d['uv'], '<f4').reshape(-1, 2).copy(); uv[:, 1] = 1 - uv[:, 1]; ji = raw(d['ji'], 'u1').reshape(-1, 4); jw = raw(d['jw'], 'u1').reshape(-1, 4); T = raw(d['idx'], '<u2')[:d['parts'][0]].reshape(-1, 3).astype(int)
    im = Image.open(src / f'{id}_body.webp').convert('RGB'); tex = np.asarray(im.resize((512, 512), Image.LANCZOS)).astype(float) / 255; lin = lambda c: np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    _, w = np.unique(np.round(uv * 2048).astype(int), axis=0, return_inverse=True); w = w.ravel(); par = np.arange(w.max() + 1)
    def f(x):
        while par[x] != x: par[x] = par[par[x]]; x = par[x]
        return x
    for t in T:
        a, b, c = f(w[t[0]]), f(w[t[1]]), f(w[t[2]]); par[b] = a; par[f(c)] = a
    isl = np.array([f(w[t[0]]) for t in T]); grp = np.array([3 if any(k in b for k in ('Hand', 'Finger')) else 2 if any(k in b for k in ('Foot', 'Toe')) else 1 if any(k in b for k in ('Thigh', 'Calf')) else 0 for b in B]); part = np.zeros(len(T), int)
    col = lambda t: tex[np.clip((uv[t].mean(1)[:, 1] % 1 * 512).astype(int), 0, 511), np.clip((uv[t].mean(1)[:, 0] % 1 * 512).astype(int), 0, 511)]
    skin = lambda c: (c[:, 0] > .35) & (c[:, 0] > c[:, 1] * 1.12) & (c[:, 1] > c[:, 2] * 1.02) & (c[:, 0] < c[:, 2] * 2.4) & (c[:, 2] > .18)
    log = []
    for k in np.unique(isl):
        m = isl == k; t = T[m]; h = np.bincount(grp[ji[t].ravel()], weights=jw[t].ravel().astype(float), minlength=4); h = h / h.sum(); s = skin(col(t)).mean(); g = 3 if h[3] > .5 else 2 if h[2] > .5 else 1 if h[1] > .42 else 0
        if g == 0 and id == "f2" and s > .8 and np.abs(P[t][..., 0]).mean() > 2800: g = 3  # футболка: голые руки
        part[m] = g; y = P[t][..., 1] / 1e4; log.append((g, len(t), round(float(y.min()), 2), round(float(y.max()), 2), round(float(s), 2)))
    o = np.argsort(part, kind='stable'); T, part = T[o], part[o]; u, inv = np.unique(T, return_inverse=True); n = len(B); W = []
    for i in range(n):
        x, y, z, q = np.array(d['q'][i]) / np.linalg.norm(d['q'][i]); M = np.eye(4); M[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * q), 2 * (x * z + y * q)], [2 * (x * y + z * q), 1 - 2 * (x * x + z * z), 2 * (y * z - x * q)], [2 * (x * z - y * q), 2 * (y * z + x * q), 1 - 2 * (x * x + y * y)]]; M[:3, 3] = d['p'][i]; W.append(M if d['parent'][i] < 0 else W[d['parent'][i]] @ M)
    lum = []; tone = [1, 1, 1]
    for g in range(4):
        c = lin(col(T[part == g])) if (part == g).any() else np.ones((1, 3))
        if g == 3: q = c[skin(col(T[part == g]))]; tone = np.median(q if len(q) else c, 0).round(4).tolist()
        else: lum.append(round(float(np.median(c @ [.2126, .7152, .0722])), 4))
    out = {'n': len(u), 'bones': [b.replace(' ', '_') for b in B], 'p': b64(P[u]), 'nr': b64(N[u]), 'uv': b64(np.round(np.clip(uv[u], 0, 1) * 65535).astype('<u2')), 'ji': b64(ji[u]), 'jw': b64(jw[u]), 'ix': b64(inv.ravel().astype('<u2')), 'parts': [int((part == g).sum() * 3) for g in range(4)], 'ibm': b64(np.array([np.linalg.inv(m).T.ravel() for m in W], '<f4')), 'lum': lum, 'tone': tone}
    p = web / f'data/people/w_{id}.json'; p.write_text(json.dumps(out, separators=(',', ':'))); print(id, out['parts'], lum, tone, p.stat().st_size // 1024, 'КБ', sorted(log, key=lambda q: -q[1])[:14])
    if not (web / f'img/{id}_body.webp').exists():
        im.resize((1024, 1024), Image.LANCZOS).save(web / f'img/{id}_body.webp', quality=82, method=6); Image.open(src / f'{id}_body_n.webp').convert('RGB').resize((768, 768), Image.LANCZOS).save(web / f'img/{id}_body_n.webp', quality=80, method=6)
