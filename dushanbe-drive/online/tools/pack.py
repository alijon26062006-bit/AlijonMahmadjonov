"""Карта Душанбе одним сжатым файлом: python pack.py <race/web/data> <online/web/map>"""
import sys, json, base64, gzip; from pathlib import Path
import numpy as np
REC = np.dtype([('x', '<i2'), ('z', '<i2'), ('d', 'i1'), ('l', 'u1')])
def squeeze(h, b):
    """вершины и индексы земли — в виде, который gzip сжимает вдвое лучше; размеры и адреса те же. Обратно: unsqueeze() и world.js, unpack()"""
    b = bytearray(b); zz = lambda q: ((q << 1) ^ (q >> 31)).astype(np.uint32); pl = lambda q, k: b''.join(q.astype('<u4').view(np.uint8).reshape(-1, 4)[:, i].tobytes() for i in range(k))
    for c in h['chunks']:
        if not c.get('n'): continue
        w = 4 if c['i32'] else 2; o, k = c['v'], c['ix']; a = np.frombuffer(bytes(b[o[0]:o[0] + c['n'] * 6]), REC); y = np.frombuffer(bytes(b[k[0]:k[0] + k[1] * w]), '<u%d' % w).astype(np.int64)
        u, f = np.unique(y, return_index=True); order = np.concatenate([u[np.argsort(f)], np.setdiff1d(np.arange(len(a)), u)]); rk = np.empty(len(a), np.int64); rk[order] = np.arange(len(a)); y = rk[y]; a = a[order]  # вершины — в порядке первого появления
        hi = np.maximum.accumulate(np.concatenate([[-1], y[:-1]])) + 1; d = lambda q: zz(np.diff(q.astype(np.int32), prepend=0)); b[o[0]:o[0] + c['n'] * 6] = pl(d(a['x']), 2) + pl(d(a['z']), 2) + a['d'].tobytes() + a['l'].tobytes(); b[k[0]:k[0] + k[1] * w] = pl(hi - y, w)
    h['flt'] = 1; return bytes(b)
def unsqueeze(h, b):
    """обычный вид city.bin для проверок (tools/audit.py): вершины x, z, высота, слой по 6 байт и индексы"""
    if not h.get('flt'): return b
    b = bytearray(b); un = lambda q, n, k: sum(q[i * n:(i + 1) * n].astype(np.int64) << (8 * i) for i in range(k)); dz = lambda u: np.cumsum((u >> 1) ^ -(u & 1))
    for c in h['chunks']:
        if not c.get('n'): continue
        n, w = c['n'], 4 if c['i32'] else 2; o, k = c['v'][0], c['ix']; q = np.frombuffer(bytes(b[o:o + n * 6]), np.uint8); a = np.empty(n, REC); a['x'], a['z'] = dz(un(q, n, 2)), dz(un(q[2 * n:], n, 2)); a['d'], a['l'] = q[4 * n:5 * n].view(np.int8), q[5 * n:]
        r = un(np.frombuffer(bytes(b[k[0]:k[0] + k[1] * w]), np.uint8), k[1], w); hi = np.concatenate([[0], np.cumsum(r == 0)[:-1]]); b[o:o + n * 6] = a.tobytes(); b[k[0]:k[0] + k[1] * w] = (hi - r).astype('<u%d' % w).tobytes()
    return bytes(b)
if __name__ == '__main__':
    src, out = map(Path, sys.argv[1:]); out.mkdir(parents=True, exist_ok=True); h = json.loads((src / 'city.json').read_text())
    b = b''.join(base64.b64decode(json.loads((src / f'city_{i}.json').read_text())[0]) for i in range(h['files'])); assert len(b) == h['bytes']
    z = squeeze(h, b); assert len(z) == len(b)
    (out / 'city.bin.gz').write_bytes(gzip.compress(z, 9, mtime=0)); h.pop('files'); h.pop('size'); NAMES = {'Rudaki-Allee': 'хиёбони Рӯдакӣ', 'Karaboev Avenue': 'хиёбони Қарабоев', 'Sokak Depovskaya': 'кӯчаи Деповская', 'Hamza Hakimzoda Street': 'кӯчаи Ҳамза Ҳакимзода'}; h['names'] = [NAMES.get(n, n) for n in h['names']]; (out / 'city.json').write_text(json.dumps(h, ensure_ascii=False, separators=(',', ':'))); print(len(b), (out / 'city.bin.gz').stat().st_size)
