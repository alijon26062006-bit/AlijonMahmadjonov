"""Сетка по кускам: материал × участок 60 м. Точки в метрах, цвет вершины умножается на текстуру."""
import math
import numpy as np
import mapbox_earcut as earcut
from shapely.geometry import Polygon

class Batch:
    def __init__(s, cell=60): s.d = {}; s.cell = cell
    def put(s, mat, P, N, U, C, I, at=None):
        P = np.asarray(P, float); c = P.mean(0) if at is None else at; k = (mat, int(c[0] // s.cell), int(c[2] // s.cell)); b = s.d.setdefault(k, [[], [], [], [], [], 0]); b[0].append(P); b[1].append(np.broadcast_to(N, P.shape)); b[2].append(np.asarray(U, float)); b[3].append(np.broadcast_to(C, (len(P), 3))); b[4].append(np.asarray(I).ravel() + b[5]); b[5] += len(P)
    def quad(s, mat, a, b, c, d, col=(1, 1, 1), uv=None, k=1., n=None):
        """a-b-c-d против часовой, если смотреть снаружи; uv в метрах × k"""
        a, b, c, d = (np.asarray(v, float) for v in (a, b, c, d)); e, f = b - a, d - a
        if n is None: n = np.cross(e, f); n = n / (np.linalg.norm(n) or 1)
        if uv is None:
            if abs(n[1]) > .7: uv = [(p[0] * k, p[2] * k) for p in (a, b, c, d)]
            else: t = np.array([n[2], 0, -n[0]]); uv = [(p @ t * k, -p[1] * k) for p in (a, b, c, d)]
        s.put(mat, [a, b, c, d], n, uv, col, [0, 1, 2, 0, 2, 3])
    def box(s, mat, o, ax, az, sx, sy, sz, col=(1, 1, 1), k=1., skip=""):
        """ящик: o — середина низа, ax — вдоль ширины, az — вперёд"""
        o, ax, az = np.asarray(o, float), np.asarray(ax, float), np.asarray(az, float); x, z, y = ax * sx / 2, az * sz / 2, np.array([0, sy, 0.]); q = s.quad
        if "f" not in skip: q(mat, o - x + z, o + x + z, o + x + z + y, o - x + z + y, col, k=k)
        if "b" not in skip: q(mat, o + x - z, o - x - z, o - x - z + y, o + x - z + y, col, k=k)
        if "l" not in skip: q(mat, o - x - z, o - x + z, o - x + z + y, o - x - z + y, col, k=k)
        if "r" not in skip: q(mat, o + x + z, o + x - z, o + x - z + y, o + x + z + y, col, k=k)
        if "t" not in skip: q(mat, o - x + z + y, o + x + z + y, o + x - z + y, o - x - z + y, col, k=k)
        if "u" not in skip: q(mat, o - x - z, o + x - z, o + x + z, o - x + z, col, k=k)
    def tube(s, mat, a, b, r0, r1, n=10, col=(1, 1, 1), cap=True):
        a, b = np.asarray(a, float), np.asarray(b, float); d = b - a; L = np.linalg.norm(d); d = d / L; u = np.cross(d, [0, 0, 1] if abs(d[2]) < .9 else [1, 0, 0]); u /= np.linalg.norm(u); v = np.cross(d, u); t = np.linspace(0, 2 * math.pi, n + 1); R = np.cos(t)[:, None] * u + np.sin(t)[:, None] * v; P = np.r_[a + R * r0, b + R * r1]; U = np.r_[np.c_[t * r0, t * 0], np.c_[t * r0, t * 0 + L]]; I = [q for i in range(n) for q in (i, i + 1, i + n + 1, i + 1, i + n + 2, i + n + 1)]
        nn = R + d * (r0 - r1) / L; s.put(mat, P, np.r_[nn, nn], U, col, I)
        if cap and r1 > .005: s.put(mat, np.r_[[b], b + R * r1], d, np.r_[[[0, 0]], np.c_[np.cos(t), np.sin(t)] * r1], col, [q for i in range(n) for q in (0, i + 1, i + 2)])
    def lathe(s, mat, o, prof, n=16, col=(1, 1, 1)):
        """тело вращения: prof — [(радиус, высота)…] снизу вверх"""
        o = np.asarray(o, float); t = np.linspace(0, 2 * math.pi, n + 1); c, z = np.cos(t), np.sin(t); p = np.array(prof, float); P = np.concatenate([np.c_[c * r, np.full(n + 1, y), z * r] for r, y in p]) + o; dn = np.gradient(p, axis=0); nr = np.c_[dn[:, 1], -dn[:, 0]]; nr /= np.maximum(np.linalg.norm(nr, axis=1), 1e-6)[:, None]; N = np.concatenate([np.c_[c * a, np.full(n + 1, b), z * a] for a, b in nr]); U = np.concatenate([np.c_[t * max(r, .05), np.full(n + 1, -y)] for r, y in p]); w = n + 1
        s.put(mat, P, N, U, col, [q for j in range(len(p) - 1) for i in range(n) for q in (j * w + i, (j + 1) * w + i, j * w + i + 1, j * w + i + 1, (j + 1) * w + i, (j + 1) * w + i + 1)])
    def flat(s, mat, poly, y, col=(1, 1, 1), k=1.):
        """горизонтальный многоугольник (shapely, x–z), режется по клеткам, чтобы видимость отсекала лишнее"""
        from shapely.geometry import box
        if poly.is_empty: return
        x0, z0, x1, z1 = poly.bounds; c = s.cell
        for i in range(int(x0 // c), int(x1 // c) + 1):
            for j in range(int(z0 // c), int(z1 // c) + 1):
                g = poly.intersection(box(i * c, j * c, (i + 1) * c, (j + 1) * c))
                for p in getattr(g, "geoms", [g]):
                    if p.geom_type != "Polygon" or p.area < .01: continue
                    rings = [np.array(r.coords)[:-1] for r in (p.exterior, *p.interiors)]; v = np.concatenate(rings); t = earcut.triangulate_float64(v, np.cumsum([len(r) for r in rings]).astype(np.uint32)).reshape(-1, 3)
                    if len(t) == 0: continue
                    a, b, d = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]; fl = (b[:, 0] - a[:, 0]) * (d[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (d[:, 0] - a[:, 0]) > 0; t[fl] = t[fl][:, ::-1]
                    s.put(mat, np.c_[v[:, 0], np.full(len(v), y), v[:, 1]], [0, 1, 0], v * k, col, t, at=((i + .5) * c, 0, (j + .5) * c))
    def edge(s, mat, poly, y0, y1, col=(1, 1, 1), out=True, step=1e9):
        """вертикальная грань по краю многоугольника; out — смотрит наружу"""
        for p in getattr(poly, "geoms", [poly]):
            if p.geom_type != "Polygon": continue
            p = Polygon(p.exterior, p.interiors); from shapely.geometry.polygon import orient; p = orient(p)
            for r in (p.exterior, *p.interiors):
                q = np.array(r.coords)
                for a, b in zip(q[:-1], q[1:]):
                    if not out: a, b = b, a
                    m = max(1, int(np.ceil(np.hypot(*(b - a)) / step)))
                    for k in range(m): c, d = a + (b - a) * k / m, a + (b - a) * (k + 1) / m; s.quad(mat, (d[0], y0, d[1]), (c[0], y0, c[1]), (c[0], y1, c[1]), (d[0], y1, d[1]), col)
    def tris(s): return sum(sum(len(i) for i in b[4]) // 3 for b in s.d.values())
    def write(s, g, prefix="", lift=None):
        for (mat, i, j), b in sorted(s.d.items()):
            P, N, U, C = (np.concatenate(v) for v in b[:4]); I = np.concatenate(b[4])
            if lift is not None: P = P.copy(); P[:, 1] += lift(P[:, 0], P[:, 2])
            g.node(f"{prefix}{mat}_{i}_{j}", mesh=g.mesh(f"{prefix}{mat}_{i}_{j}", [g.prim(mat, P, I, N, U, color=C)]))
