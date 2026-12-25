"""Набор для построения машины из точных деталей: гладкие поверхности, панели по чертежным линиям, трубки, профили, выгрузка.

Оси: x — вправо, y — вверх, u — вперёд, метры; в файле z = -u. Направление граней берётся из нормалей, поэтому о порядке точек думать не надо.
"""
import json, math, os, struct
import numpy as np
import bpy  # noqa: даёт mathutils
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt

PI = math.pi
A = lambda *v: np.array(v, float)
unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)
lin = lambda h: [((int(h[i:i + 2], 16) / 255 + .055) / 1.055) ** 2.4 if int(h[i:i + 2], 16) > 10 else int(h[i:i + 2], 16) / 255 / 12.92 for i in (1, 3, 5)]
Q = [1.0]  # подробность: 1 — полная модель, меньше — упрощённые
seg = lambda n, lo=5: max(lo, int(round(n * Q[0])))

# материал: цвет, шероховатость, металл, доля краски кузова, лампа, участок картинки
MAT = {}
def mat(name, color, rough, metal=0, paint=0, lamp=0, tex=None): MAT[name] = (lin(color), rough, metal, paint, lamp, tex)
TEX = {}  # имя → (x0, y0, x1, y1) в долях картинки

# ---------- кривые ----------
def curve(pts, clamp=True):  # монотонная гладкая кривая (PCHIP); pts — (аргумент, значение)
    P = np.array(sorted(pts), float); X, Y = P[:, 0], P[:, 1]; h = np.diff(X); d = np.diff(Y) / h; m = np.zeros(len(X)); m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(X) - 1):
        if d[i - 1] * d[i] > 0: a = 2 * h[i] + h[i - 1]; b = h[i] + 2 * h[i - 1]; m[i] = (a + b) / (a / d[i - 1] + b / d[i])
    def f(x):
        x = np.asarray(x, float); q = np.clip(x, X[0], X[-1]); i = np.clip(np.searchsorted(X, q, side='right') - 1, 0, len(X) - 2); t = (q - X[i]) / h[i]
        y = (1 + 2 * t) * (1 - t) ** 2 * Y[i] + t * (1 - t) ** 2 * h[i] * m[i] + t * t * (3 - 2 * t) * Y[i + 1] + t * t * (t - 1) * h[i] * m[i + 1]
        return y + np.where(x < X[0], (x - X[0]) * m[0], 0) + np.where(x > X[-1], (x - X[-1]) * m[-1], 0)
    return f
def step(a, b, x): t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)
def resample(P, h, closed=False, sharp=14):  # равномерно по длине, углы круче sharp градусов остаются на месте
    P = np.asarray(P, float); P = np.vstack([P, P[:1]]) if closed else P; d = np.linalg.norm(np.diff(P, axis=0), axis=1); keep = np.r_[True, d > 1e-9]; P = P[keep]; d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]; e = unit(np.diff(P, axis=0)); turn = np.r_[True, (e[1:] * e[:-1]).sum(1) < math.cos(math.radians(sharp)), True]; ks = np.where(turn)[0]; out = []
    for a, b in zip(ks, ks[1:]): n = max(1, int(math.ceil((d[b] - d[a]) / h - .05))); t = np.linspace(d[a], d[b], n + 1)[:-1]; out.append(np.stack([np.interp(t, d, P[:, i]) for i in range(P.shape[1])], 1))
    out = np.vstack(out + [P[-1:]]); return out[:-1] if closed else out
def rounded(P, r, n=5, closed=True):  # скруглить углы ломаной; r — число или список
    P = np.asarray(P, float); N = len(P); r = [r] * N if np.isscalar(r) else r; out = []
    for i in range(N):
        if (not closed and i in (0, N - 1)) or r[i] <= 0: out.append(P[i]); continue
        a, b, c = P[i - 1], P[i], P[(i + 1) % N]; u, v = unit(a - b), unit(c - b); ang = math.acos(np.clip(u @ v, -1, 1))
        if ang > PI - .02: out.append(b); continue
        d = min(r[i] / math.tan(ang / 2), .49 * np.linalg.norm(a - b), .49 * np.linalg.norm(c - b)); rr = d * math.tan(ang / 2); o = b + unit(u + v) * rr / math.sin(ang / 2); s, e = b + u * d - o, b + v * d - o; w = math.acos(np.clip(unit(s) @ unit(e), -1, 1)); k = max(1, int(round(n * w / (PI / 2))))
        for j in range(k + 1): t = j / k; out.append(o + (s * math.sin((1 - t) * w) + e * math.sin(t * w)) / math.sin(w) if w > 1e-3 else o + s)
    return np.array(out)
def rrect(w, h, r, n=5, cx=0, cy=0): return rounded([(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)], r, n)
def circle(r, n, cx=0, cy=0, a0=0): a = a0 + np.arange(n) * 2 * PI / n; return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], 1)
def arc(cx, cy, r, a, b, n): t = np.radians(np.linspace(a, b, n)); return np.stack([cx + r * np.cos(t), cy + r * np.sin(t)], 1)
def spline(P, n=8):  # гладкая кривая через точки (Кэтмулл — Ром)
    P = np.asarray(P, float); E = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]]); out = []
    for i in range(1, len(E) - 2):
        for t in np.arange(n) / n: out.append(.5 * (2 * E[i] + (E[i + 1] - E[i - 1]) * t + (2 * E[i - 1] - 5 * E[i] + 4 * E[i + 1] - E[i + 2]) * t * t + (3 * E[i] - 3 * E[i + 1] + E[i + 2] - E[i - 1]) * t ** 3))
    return np.array(out + [P[-1]])

# ---------- поворот и сдвиг ----------
def rot(ax, ay=0, az=0):  # градусы; порядок: вокруг x, потом y, потом u
    a, b, c = np.radians([ax, ay, az]); X = A([1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]); Y = A([math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]); Z = A([math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]); return Z @ Y @ X
def frame(z, up=(0, 1, 0)):  # матрица, у которой третья ось смотрит вдоль z, а первая — вправо для того, кто смотрит на эту грань
    z = unit(A(*z)); x = np.cross(z, A(*up)); x = unit(x) if np.linalg.norm(x) > 1e-6 else A(1, 0, 0); return np.stack([x, np.cross(x, z), z], 1)

class Part:
    """Деталь со своей осью: точки складываются в общих координатах, при выгрузке сдвигаются к оси."""
    def __init__(s, name, pivot=(0, 0, 0), **extra): s.name = name; s.pivot = A(*pivot); s.extra = extra; s.V, s.N, s.F, s.UV, s.M = [], [], [], [], []; s.n = 0
    def add(s, m, V, F, N=None, uv=None, smooth=35):
        V = np.asarray(V, float); F = [tuple(f) for f in F] if not isinstance(F, np.ndarray) else F
        if not isinstance(F, np.ndarray): F = np.array([(f[0], f[i], f[i + 1]) for f in F for i in range(1, len(f) - 1)], int)
        if not len(F): return
        if N is None: V, F, N, uv = autosmooth(V, F, smooth, uv)
        n0 = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]); ok = np.linalg.norm(n0, axis=1) > 1e-12; F = F[ok]; n0 = n0[ok]; bad = (n0 * N[F].sum(1)).sum(1) < 0; F = F.copy(); F[bad] = F[bad][:, ::-1]
        t = MAT[m][5]
        if uv is None or not t: w = TEX.get('white', (0, 0, 0, 0)); U = np.tile([(w[0] + w[2]) / 2, (w[1] + w[3]) / 2], (len(V), 1))
        else: b = TEX[t]; uv = np.clip(np.asarray(uv, float), 0, 1); U = np.stack([b[0] + (b[2] - b[0]) * uv[:, 0], b[3] - (b[3] - b[1]) * uv[:, 1]], 1)
        s.V.append(V); s.N.append(unit(N)); s.UV.append(U); s.F.append(F + s.n); s.M.append((m, len(V), len(F))); s.n += len(V)
    def turn(s, *ix):  # вывернуть куски наизнанку: нормаль и обход
        for i in ix: s.N[i] = -s.N[i]; s.F[i] = s.F[i][:, ::-1]
    def arrays(s): return np.vstack(s.V), np.vstack(s.N), np.vstack(s.UV), np.vstack(s.F)
    @property
    def tris(s): return sum(len(f) for f in s.F)

    # ---------- простые формы ----------
    def tube(s, m, path, r, n=8, caps=True, closed=False, tex=None):
        n = seg(n, 4); P = np.asarray(path, float); r = np.full(len(P), r) if np.isscalar(r) else np.asarray(r, float); T = unit(np.gradient(P, axis=0) if not closed else np.roll(P, -1, 0) - np.roll(P, 1, 0)); up = A(0, 1, 0) if abs(T[0][1]) < .9 else A(1, 0, 0); X = unit(np.cross(up, T[0])); a = np.arange(n) * 2 * PI / n; V, N, uv = [], [], []; d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        for i in range(len(P)): X = unit(X - T[i] * (X @ T[i])); Y = np.cross(T[i], X); D = np.cos(a)[:, None] * X + np.sin(a)[:, None] * Y; V.append(P[i] + D * r[i]); N.append(D); uv.append(np.stack([np.arange(n) / n, np.full(n, d[i] / max(d[-1], 1e-9))], 1))
        L = len(P); F = [(i * n + j, i * n + (j + 1) % n, ((i + 1) % L) * n + (j + 1) % n, ((i + 1) % L) * n + j) for i in range(L if closed else L - 1) for j in range(n)]; s.add(m, np.vstack(V), F, np.vstack(N), np.vstack(uv))
        if caps and not closed:
            for i, sg in ((0, -1), (L - 1, 1)): s.add(m, V[i], [tuple(range(n))], np.tile(T[i] * sg, (n, 1)))
    def lathe(s, m, prof, at=(0, 0, 0), axis=(1, 0, 0), n=28, crease=35, a0=0, a1=360, uv=None, up=(0, 1, 0)):  # prof — (вдоль оси, радиус)
        n = seg(n, 6); M = frame(axis, up); full = abs(a1 - a0) >= 360; k = n if full else n + 1; t = np.radians(np.linspace(a0, a1, n + 1)[:k]); C = np.stack([np.cos(t), np.sin(t), np.zeros(k)], 1) @ M.T; D = M[:, 2]; P = [tuple(p) for p in prof]
        nr = []
        for i in range(len(P) - 1): dx, dr = P[i + 1][0] - P[i][0], P[i + 1][1] - P[i][1]; l = math.hypot(dx, dr) or 1; nr.append((-dr / l, dx / l))  # (вдоль оси, по радиусу)
        out = 1  # знак подберёт порядок точек: профиль идёт так, что поверхность смотрит влево от хода
        for i in range(len(P) - 1):
            na = nr[i]; nb = nr[i]
            if i and nr[i - 1][0] * na[0] + nr[i - 1][1] * na[1] > math.cos(math.radians(crease)): na = (na[0] + nr[i - 1][0], na[1] + nr[i - 1][1])
            if i + 2 < len(P) and nr[i + 1][0] * nb[0] + nr[i + 1][1] * nb[1] > math.cos(math.radians(crease)): nb = (nb[0] + nr[i + 1][0], nb[1] + nr[i + 1][1])
            V = np.vstack([A(*at) + D * p[0] + C * p[1] for p in (P[i], P[i + 1])]); N = np.vstack([D * q[0] + C * q[1] for q in (na, nb)]) * out; F = [(j, (j + 1) % k, k + (j + 1) % k, k + j) for j in range(n)]
            U = None if uv is None else np.vstack([uv(np.cos(t), np.sin(t), p[1], p[0], t) for p in (P[i], P[i + 1])]); s.add(m, V, F, N, U)
    def disk(s, m, r, at, axis, n=24, uv=None, up=(0, 1, 0), r0=0):
        n = seg(n, 6); M = frame(axis, up); c = circle(1, n); V = np.vstack([A(*at) + (c * r) @ M[:, :2].T, A(*at) + (c * r0) @ M[:, :2].T]); U = np.vstack([.5 + c / 2, .5 + c / 2 * (r0 / r)]) if uv is None else np.vstack([uv(c), uv(c * (r0 / r))]); s.add(m, V, [(j, (j + 1) % n, n + (j + 1) % n, n + j) for j in range(n)], np.tile(M[:, 2], (2 * n, 1)), U)
    def box(s, m, c, size, r=0.0, R=None, n=2, uv=None, tex=None):  # ящик со скруглёнными рёбрами
        R = np.eye(3) if R is None else R; h = A(*size) / 2; r = min(r, h.min() * .98); n = n if Q[0] > .5 else 1
        if r <= 0 or Q[0] < .3: g = [-1, 1]; T = [[-h[i], h[i]] for i in range(3)]
        else: a = np.linspace(0, PI / 2, n + 1)
        V, N, F, U = [], [], [], []; k = 0
        for ax in range(3):
            for sg in (-1, 1):
                i, j = [q for q in range(3) if q != ax]
                if r <= 0 or Q[0] < .3: gi = np.array([-h[i], h[i]]); gj = np.array([-h[j], h[j]])
                else:
                    e = (h - r); w = np.tan(np.linspace(-PI / 4, PI / 4, 2 * n + 1)); wi = [-1 * e[i] + r * t for t in w[:n + 1]] + [e[i] + r * t for t in w[n:]]; wj = [-e[j] + r * t for t in w[:n + 1]] + [e[j] + r * t for t in w[n:]]; gi, gj = np.array(wi), np.array(wj)
                p = np.zeros((len(gi) * len(gj), 3)); I, J = np.meshgrid(gi, gj, indexing='ij'); p[:, i] = I.ravel(); p[:, j] = J.ravel(); p[:, ax] = sg * h[ax]
                if r > 0 and Q[0] >= .3: c0 = np.clip(p, -(h - r), h - r); d = unit(p - c0); v = c0 + d * r; nn = d
                else: v = p; nn = np.zeros_like(p); nn[:, ax] = sg
                V.append(v); N.append(nn); m2 = len(gj); F += [(k + a * m2 + b, k + (a + 1) * m2 + b, k + (a + 1) * m2 + b + 1, k + a * m2 + b + 1) for a in range(len(gi) - 1) for b in range(m2 - 1)]; k += len(p)
                U.append(np.stack([v[:, i] / size[i] + .5, v[:, j] / size[j] + .5], 1) if uv is None or uv == (ax, sg) else np.zeros((len(v), 2)))
        s.add(m, A(*c) + np.vstack(V) @ R.T, F, np.vstack(N) @ R.T, np.vstack(U))
    def prism(s, m, poly, d0, d1, M=None, at=(0, 0, 0), bevel=0, holes=(), uv=False, back=True, side=None, smooth=35):
        """Плоская деталь: контур в осях (1, 2) матрицы M, толщина вдоль третьей от d0 до d1."""
        M = np.eye(3) if M is None else M; poly = np.asarray(poly, float); at = A(*at); L = [ccw(poly)] + [ccw(np.asarray(h, float))[::-1] for h in holes]; put = lambda q, d: at + np.c_[q, np.full(len(q), d)] @ M.T; lo, hi = L[0].min(0), L[0].max(0)
        def cap(rings, d, sg): V, F = fill(rings); s.add(m, put(V, d), F, np.tile(M[:, 2] * sg, (len(V), 1)), (V - lo) / (hi - lo) if uv else None)
        b = bevel; inn = [offset2(q, -b) for q in L] if b else L; cap(inn, d1, 1); back and cap(inn if b else L, d0, -1); mm = side or m
        for q, w in zip(L, inn):
            rows = [(w, d0), (q, d0 + b), (q, d1 - b), (w, d1)] if b else [(q, d0), (q, d1)]
            for (a, x), (c, y) in zip(rows, rows[1:]): n = len(q); V = np.vstack([put(a, x), put(c, y)]); e = unit(np.roll(a, -1, 0) - a if a is not c else np.roll(q, -1, 0) - q); F = [(j, (j + 1) % n, n + (j + 1) % n, n + j) for j in range(n)]; strip(s, mm, V, F, np.vstack([sidenormals(q, smooth)[0]] * 1), q, M, x, y, a, c, smooth)
    def sweep(s, m, path, prof, up=None, closed=False, caps=True, smooth=35, uv=None, scale=None):
        """Протянуть профиль (вбок, вверх) по пути; up — «верх» в каждой точке."""
        P = np.asarray(path, float); L = len(P); T = unit(np.roll(P, -1, 0) - np.roll(P, 1, 0)) if closed else unit(np.gradient(P, axis=0)); U = np.tile(A(0, 1, 0), (L, 1)) if up is None else np.broadcast_to(np.asarray(up, float), (L, 3)); X = unit(np.cross(U, T)); Y = np.cross(T, X); prof = ccw(np.asarray(prof, float)); k = len(prof); sc = np.ones(L) if scale is None else np.asarray(scale); V = np.stack([P + X * (p[0] * sc)[:, None] + Y * (p[1] * sc)[:, None] for p in prof], 1).reshape(-1, 3)
        F = [(i * k + j, i * k + (j + 1) % k, ((i + 1) % L) * k + (j + 1) % k, ((i + 1) % L) * k + j) for i in range(L if closed else L - 1) for j in range(k)]
        if caps and not closed: c, f = fill([prof]); F0 = [tuple(x) for x in f]; F += [tuple(np.array(x)) for x in F0] + [tuple(np.array(x) + (L - 1) * k) for x in F0] if len(c) == k else []
        V2, F2, N2, _ = autosmooth(V, tri(F), smooth, None, solid=True); s.add(m, V2, F2, N2)
    def loft(s, m, rings, closed=True, caps=True, smooth=40, uv=None, ends=(True, True)):  # кожа по одинаковым контурам
        R = np.asarray(rings, float); L, k = R.shape[:2]; F = [(i * k + j, i * k + (j + 1) % k, (i + 1) * k + (j + 1) % k, (i + 1) * k + j) for i in range(L - 1) for j in range(k if closed else k - 1)]; V = R.reshape(-1, 3)
        if caps and closed:
            for e, on in zip((0, L - 1), ends):
                if on: V = np.vstack([V, R[e].mean(0)]); F += [(e * k + j, e * k + (j + 1) % k, len(V) - 1) for j in range(k)]
        U = None if uv is None else np.asarray(uv(R), float).reshape(-1, 2)
        if U is not None and len(U) < len(V): U = np.vstack([U, np.zeros((len(V) - len(U), 2))])
        V2, F2, N2, U2 = autosmooth(V, tri(F), smooth, U, solid=closed and caps); s.add(m, V2, F2, N2, U2)
    def sheet(s, m, G, uv=None, smooth=60, flip=False, toward=None):  # сетка точек [i][j]
        G = np.asarray(G, float); a, b = G.shape[:2]; F = tri([(i * b + j, (i + 1) * b + j, (i + 1) * b + j + 1, i * b + j + 1) for i in range(a - 1) for j in range(b - 1)]); V, F, N, U = autosmooth(G.reshape(-1, 3), F, smooth, None if uv is None else np.asarray(uv, float).reshape(-1, 2))
        if toward is not None:
            d = (N * (A(*toward) - V)).sum(1).mean(); N = -N if d < 0 else N
        elif flip: N = -N
        s.add(m, V, F, N, U)
    def ball(s, m, c, r, n=12, k=8, R=None, cut=None):  # эллипсоид
        n, k = seg(n, 6), seg(k, 4); r = A(*([r] * 3 if np.isscalar(r) else r)); t = np.linspace(0, PI, k + 1); f = np.arange(n) * 2 * PI / n; D = np.stack([np.outer(np.sin(t), np.cos(f)), np.outer(np.cos(t), np.ones(n)), np.outer(np.sin(t), np.sin(f))], -1).reshape(-1, 3); V = D * r; N = unit(D / r); R = np.eye(3) if R is None else R; F = [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for i in range(k) for j in range(n)]
        if cut is not None: V[:, 1] = np.maximum(V[:, 1], cut)
        s.add(m, A(*c) + V @ R.T, F, N @ R.T)
    def bolt(s, c, axis, r=.006, h=.005, m='steel'): M = frame(axis); s.prism(m, circle(r, 6), 0, h, M, c, back=False)
    def mirror(s, name=None, swap=None):  # отражённая деталь
        q = Part(name or s.name, s.pivot * A(-1, 1, 1), **s.extra); q.V = [v * A(-1, 1, 1) for v in s.V]; q.N = [v * A(-1, 1, 1) for v in s.N]; q.F = [f[:, ::-1] for f in s.F]; q.UV = [u if not MAT[m][5] else np.c_[TEX[MAT[m][5]][0] + TEX[MAT[m][5]][2] - u[:, 0], u[:, 1]] for u, (m, _, _) in zip(s.UV, s.M)]; q.M = [((swap or {}).get(m, m), a, b) for m, a, b in s.M]; q.n = s.n; return q
    def take(s, o):  # слить другую деталь в эту
        for v, n, f, w, m in zip(o.V, o.N, o.F, o.UV, o.M): pass
        off = s.n; s.V += o.V; s.N += o.N; s.UV += o.UV; s.F += [f + off for f in o.F]; s.M += o.M; s.n += o.n; return s

def strip(s, m, V, F, _, q, M, x, y, a, c, smooth):
    N2, dup = sidenormals(q, smooth); n = len(q); dx = y - x; sh = np.linalg.norm((a - c), axis=1).mean() * (1 if np.linalg.norm(a - q, axis=1).mean() > np.linalg.norm(c - q, axis=1).mean() else -1)
    k = unit(A(abs(dx), -sh)); W = np.empty((0, 3)); NN = []; FF = []; VV = []
    for j in range(n):
        i2 = (j + 1) % n; n1, n2 = N2[j][1], N2[i2][0]; quad = [V[j], V[i2], V[n + i2], V[n + j]]; nr = [n1, n2, n2, n1]; b = len(VV); VV += quad; NN += [M @ A(p[0] * k[0], p[1] * k[0], k[1]) for p in nr]; FF.append((b, b + 1, b + 2, b + 3))
    s.add(m, np.array(VV), FF, np.array(NN))
def sidenormals(q, smooth):  # нормали контура наружу: для каждой точки — (от прошлого ребра, к следующему)
    e = unit(np.roll(q, -1, 0) - q); n = np.stack([e[:, 1], -e[:, 0]], 1); C = math.cos(math.radians(smooth)); out = []
    for i in range(len(q)):
        a, b = n[i - 1], n[i]; out.append((unit(a + b), unit(a + b)) if a @ b > C else (a, b))
    return out, None
def tri(F): return np.array([(f[0], f[i], f[i + 1]) for f in F for i in range(1, len(f) - 1)], int).reshape(-1, 3)
def area2(P): x, y = P[:, 0], P[:, 1]; return ((x * np.roll(y, -1) - np.roll(x, -1) * y).sum()) / 2
def ccw(P): return P if area2(P) > 0 else P[::-1]
def offset2(P, d):  # сдвинуть замкнутый контур наружу на d (против часовой — наружу)
    e = unit(np.roll(P, -1, 0) - P); n = np.stack([e[:, 1], -e[:, 0]], 1); a = np.roll(n, 1, 0); b = a + n; k = np.maximum((b * n).sum(1), .3); return P + b / k[:, None] * d
def inside(P, L):  # точки внутри контура
    x, y = P[:, 0], P[:, 1]; r = np.zeros(len(P), bool); a = L; b = np.roll(L, -1, 0)
    for (x0, y0), (x1, y1) in zip(a, b):
        if y0 == y1: continue
        c = (y0 > y) != (y1 > y); r ^= c & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
    return r
def fill(rings, extra=None, links=()):  # заполнить контур с дырами треугольниками; extra — точки внутри
    P = np.vstack(list(rings) + ([extra] if extra is not None and len(extra) else [])); E = []; k = 0
    for r in rings: E += [(k + i, k + (i + 1) % len(r)) for i in range(len(r))]; k += len(r)
    n0 = len(P) - (0 if extra is None else len(extra)); E += [(n0 + a, n0 + b) for a, b in links]
    V, _, F, *_ = delaunay_2d_cdt([Vector(p) for p in P], E, [], 0, 1e-7); V = np.array([v[:] for v in V]); F = np.array(F, int).reshape(-1, 3); c = V[F].mean(1); ok = inside(c, rings[0])
    for r in rings[1:]: ok &= ~inside(c, r)
    return V, F[ok]
def autosmooth(V, F, ang, uv=None, solid=False):  # сгладить рёбра положе ang, остальные оставить острыми
    V = np.asarray(V, float); key = np.round(V, 5); _, ix = np.unique(key, axis=0, return_inverse=True); ix = ix.ravel(); n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]); ar = np.linalg.norm(n, axis=1); ok = ar > 1e-12; F, n, ar = F[ok], n[ok], ar[ok]; fn = n / ar[:, None]; C = math.cos(math.radians(ang)); near = [[] for _ in range(ix.max() + 1)]
    if solid:  # замкнутое тело: нормали наружу
        c = V[F].mean(1); vol = (V[F[:, 0]] * n).sum() / 6 - 0
        F, fn = orient(F, ix, fn, V)
    for k, f in enumerate(F):
        for v in f: near[ix[v]].append(k)
    out = {}; VV, NN, UU, FF = [], [], [], []
    for k, f in enumerate(F):
        t = []
        for v in f:
            q = near[ix[v]]; m = fn[q]; g = m @ fn[k] > C; w = (m[g] * ar[q][g][:, None]).sum(0); w = w / (np.linalg.norm(w) or 1); kk = (v, tuple(np.round(w, 3)))
            if kk not in out: out[kk] = len(VV); VV.append(V[v]); NN.append(w); UU.append(uv[v] if uv is not None else (0, 0))
            t.append(out[kk])
        FF.append(t)
    return np.array(VV), np.array(FF, int), np.array(NN), (np.array(UU) if uv is not None else None)
def orient(F, ix, fn, V):  # согласовать грани соседей и повернуть наружу
    E = {}; F = F.copy(); fn = fn.copy()
    for k, f in enumerate(F):
        for a, b in ((0, 1), (1, 2), (2, 0)): E.setdefault(frozenset((ix[f[a]], ix[f[b]])), []).append((k, ix[f[a]]))
    adj = [[] for _ in F]
    for e in E.values():
        if len(e) == 2: same = e[0][1] == e[1][1]; adj[e[0][0]].append((e[1][0], same)); adj[e[1][0]].append((e[0][0], same))
    seen = np.zeros(len(F), bool)
    for s0 in range(len(F)):
        if seen[s0]: continue
        comp = [s0]; seen[s0] = True; flip = {s0: False}
        for k in comp:
            for j, same in adj[k]:
                if not seen[j]: seen[j] = True; flip[j] = flip[k] ^ same; comp.append(j)
        for k in comp:
            if flip[k]: F[k] = F[k][::-1]; fn[k] = -fn[k]
        P = V[F[comp]]; c = P.reshape(-1, 3).mean(0); vol = (np.cross(P[:, 1] - c, P[:, 2] - c) * (P[:, 0] - c)).sum()
        if vol < 0: F[comp] = F[comp][:, ::-1]; fn[comp] = -fn[comp]
    return F, fn

# ---------- гладкие поверхности ----------
def rmax(r, *f):  # пересечение тел со скруглением радиуса r
    q = [a + r for a in f]; return np.sqrt(sum(np.maximum(a, 0) ** 2 for a in q)) - r + np.minimum(np.maximum.reduce(q), 0)
def rmin(r, a, b): return -rmax(r, -a, -b)

class Surf:
    """Поверхность f(P) = 0, внутри f < 0. Умеет ставить точки на себя и давать точные нормали."""
    def __init__(s, f): s.f = f
    def grad(s, P, e=4e-4):
        return unit(np.stack([s.f(P + d) - s.f(P - d) for d in np.eye(3) * e], 1))
    def ray(s, O, D, t1=3.0, it=46, t0=0.0):  # пересечение лучей изнутри наружу
        a = np.full(len(O), t0); b = np.full(len(O), t1); g = np.linspace(t0, t1, 61)
        inn = np.stack([s.f(O + D * t) < 0 for t in g], 1); last = inn.shape[1] - 1 - np.argmax(inn[:, ::-1], 1); a = g[last]; b = g[np.minimum(last + 1, 60)]
        for _ in range(it): m = (a + b) / 2; i = s.f(O + D * m[:, None]) < 0; a = np.where(i, m, a); b = np.where(i, b, m)
        return O + D * ((a + b) / 2)[:, None]
    def snap(s, P, it=6):
        P = np.array(P, float)
        for _ in range(it): g = np.stack([(s.f(P + d) - s.f(P - d)) / 8e-4 for d in np.eye(3) * 4e-4], 1); P = P - g * (s.f(P) / np.maximum((g * g).sum(1), .05))[:, None]
        return P
    def side(s, uy, sx=1): q = np.asarray(uy, float); O = np.c_[np.zeros(len(q)), q[:, 1], q[:, 0]]; return s.ray(O, np.tile([float(sx), 0, 0], (len(q), 1)), 1.2)
    def front(s, xy, d=1, at=.9): q = np.asarray(xy, float); O = np.c_[q[:, 0], q[:, 1], np.full(len(q), at * d)]; return s.ray(O, np.tile([0, 0, float(d)], (len(q), 1)), 1.6)
    def top(s, xu, y0=.5): q = np.asarray(xu, float); O = np.c_[q[:, 0], np.full(len(q), y0), q[:, 1]]; return s.ray(O, np.tile([0., 1, 0], (len(q), 1)), 1.2)

class Chart:
    """Развёртка: лучи от отрезка вдоль оси ax; за концами отрезка — веером. Точки развёртки в метрах."""
    def __init__(s, ax, c, a, b, R=.5, sg=1): s.ax = ax; s.c = A(*c); s.a, s.b, s.R = a, b, R; s.i = {'u': (0, 1, 2), 'x': (2, 1, 0), 'y': (0, 2, 1)}[ax]; s.sg = sg
    def fwd(s, q):
        i, j, k = s.i; t = q[:, 1] / s.R; w = q[:, 0]; m = np.clip(w, s.a, s.b); f = (w - m) / s.R; O = np.zeros((len(q), 3)); O[:, i], O[:, j], O[:, k] = s.c[i], s.c[j], m; D = np.zeros_like(O); D[:, i] = np.cos(f) * np.cos(t); D[:, j] = np.cos(f) * np.sin(t); D[:, k] = np.sin(f); return O, D
    def inv(s, P):
        i, j, k = s.i; d = P - s.c; t = np.arctan2(d[:, j], d[:, i]); r = np.hypot(d[:, i], d[:, j]); m = np.clip(P[:, k], s.a, s.b); f = np.arctan2(P[:, k] - m, r); return np.stack([m + f * s.R, t * s.R], 1)
class Flat:  # обычная проекция: 's' сбоку, 'f' спереди/сзади, 't' сверху
    def __init__(s, k, d=1, at=None): s.k = k; s.d = d; s.i = {'s': (2, 1, 0), 'f': (0, 1, 2), 't': (0, 2, 1)}[k]; s.at = {'s': 0, 'f': .9 * d, 't': .5}[k] if at is None else at
    def fwd(s, q): i, j, k = s.i; O = np.zeros((len(q), 3)); O[:, i], O[:, j], O[:, k] = q[:, 0], q[:, 1], s.at; D = np.zeros_like(O); D[:, k] = s.d; return O, D
    def inv(s, P): return P[:, list(s.i[:2])].copy()

def panel(part, m, surf, chart, loop, holes=(), h=.04, he=.02, gap=.0018, lip=.0022, flange=.014, open_=(), push=0.0, uv=None, cut_lip=True, thick=0, inner=None, extra=None):
    """Панель кузова: loop — список кусков границы на поверхности (N×3). Куски с номерами из open_ — без кромки (панель продолжается в соседней).
    Кромка скруглена и загнута внутрь, между соседними панелями остаётся зазор 2·gap."""
    he, h = he / min(1, Q[0] + .1), h / min(1, Q[0] + .05); rings = []; tags = []
    def ring(pieces, op, hole):
        P, T = [], []
        for i, p in enumerate(pieces):
            p = resample(np.asarray(p, float), he); P += list(p[:-1]); T += [i not in op] * (len(p) - 1)
        P = surf.snap(np.array(P)); q = chart.inv(P); a = area2(q); keep = np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-5]; P = P[keep]; T = np.array(T)[keep]; T = T & True
        if (a < 0) != hole: P = P[::-1]; T = np.roll(T[::-1], -1)
        return P, T
    rings3 = [ring(loop, set(open_), False)] + [ring(hh if isinstance(hh, list) else [np.vstack([hh, hh[:1]])], set(), True) for hh in holes]; out3 = []; lips = []
    for P, T in rings3:
        n = surf.grad(P); nx = np.roll(P, -1, 0) - P; pv = P - np.roll(P, 1, 0); q = chart.inv(P); Tn = T; Tp = np.roll(T, 1); sgn = None
        def outdir(e): return unit(np.cross(unit(e), n))
        o1, o2 = outdir(pv), outdir(nx)  # наружу от панели, для ребра до и после
        test = chart.inv(P + o2 * .002) - q; e2 = np.roll(q, -1, 0) - q; sg = np.sign(np.median(e2[:, 1] * test[:, 0] - e2[:, 0] * test[:, 1])) or 1; o1, o2 = o1 * sg, o2 * sg; d = (gap + lip)
        b = o1 + o2; k = np.maximum((b * o2).sum(1), .5)[:, None]; mv = np.where((Tn & Tp)[:, None], b / k, np.where(Tn[:, None], o2, np.where(Tp[:, None], o1, 0))); both = Tn & Tp
        solo = ~both & (Tn | Tp)
        if solo.any():  # конец кромки у сквозного стыка: сдвиг вдоль стыка, чтобы край не разошёлся
            along = np.where(Tn[:, None], -unit(pv), unit(nx)); w = np.where(Tn[:, None], o2, o1); c = np.maximum(np.abs((along * w).sum(1)), .35) * np.sign((along * w).sum(1) + 1e-9); mv = np.where(solo[:, None], along / c[:, None], mv)
        P2 = surf.snap(P - mv * d); out3.append(P2); lips.append((P2, unit(np.where((Tn & Tp)[:, None], b, np.where(Tn[:, None], o2, o1))), Tn))
    R2 = [chart.inv(p) for p in out3]; lo, hi = R2[0].min(0), R2[0].max(0); nx, ny = [max(1, int(round((hi[i] - lo[i]) / h))) for i in (0, 1)]; gx, gy = np.linspace(lo[0], hi[0], nx + 1), np.linspace(lo[1], hi[1], ny + 1); G = np.stack(np.meshgrid(gx, gy, indexing='ij'), -1); G[:, 1::2, 0] += (hi[0] - lo[0]) / nx / 2; G = G.reshape(-1, 2); ok = inside(G, R2[0])
    for r in R2[1:]: ok &= ~inside(G, r)
    G = G[ok]; allb = np.vstack(R2)
    if len(G): dm = np.sqrt(((G[:, None] - allb[None]) ** 2).sum(-1)).min(1); G = G[dm > h * .45]
    links = []
    if extra is not None and Q[0] > .4:  # линии выштамповок и арок становятся рёбрами сетки: блики ложатся ровно
        E, k = [], 0
        for l in extra:
            e = chart.inv(l); ok = inside(e, R2[0])
            for r in R2[1:]: ok &= ~inside(e, r)
            ok[ok] &= np.sqrt(((e[ok][:, None] - allb[None]) ** 2).sum(-1)).min(1) > .006; ix = np.where(ok)[0]
            links += [(k + a, k + a + 1) for a in range(len(ix) - 1) if ix[a + 1] == ix[a] + 1]; E.append(e[ok]); k += len(ix)
        E = np.vstack(E)
        if len(E): G = G[np.sqrt(((G[:, None] - E[None]) ** 2).sum(-1)).min(1) > .016] if len(G) else G.reshape(0, 2); links = [(a + len(G), b + len(G)) for a, b in links]; G = np.vstack([G, E])
    V, F = fill(R2, G, links); nb = len(allb); O, D = chart.fwd(V); X = surf.ray(O, D); X = np.where((np.linalg.norm(X - surf.snap(X), axis=1) < .01)[:, None], surf.snap(X, 2), X); B = np.vstack(out3); same = np.linalg.norm(V[:nb] - allb, axis=1) < 1e-5 if len(V) >= nb else np.zeros(0, bool); X[:nb][same] = B[same]; N = surf.grad(X); X = X + N * push
    part.add(m, X, F, N, None if uv is None else uv(X))
    if inner: part.add(inner, X - N * thick, F[:, ::-1], -N)
    if lip and cut_lip:
        for P, o, T in lips:
            n = surf.grad(P); P = P + n * push; rows = [(P, n)]; al = (45, 90) if Q[0] > .5 else (90,)
            for a in np.radians(al): rows.append((P + o * lip * math.sin(a) - n * lip * (1 - math.cos(a)), n * math.cos(a) + o * math.sin(a)))
            e = P + o * lip - n * (lip + flange); rows += [(rows[-1][0], o), (e, o)]; k = len(P); idx = np.where(T)[0]
            for (a, na), (b, nb2) in zip(rows, rows[1:]):
                if a is b: continue
                part.add('paintd' if m == 'paint' and b is e else m, np.vstack([a, b]), [(j, (j + 1) % k, k + (j + 1) % k, k + j) for j in idx], np.vstack([na, nb2]))
    return X, F

# ---------- тень в углах и выгрузка ----------
def tree(parts): V, F, k = [], [], 0; [(V.append(p.arrays()[0]), F.append(p.arrays()[3])) for p in parts]; off = np.cumsum([0] + [len(v) for v in V[:-1]]); return BVHTree.FromPolygons(np.vstack(V).tolist(), np.vstack([f + o for f, o in zip(F, off)]).tolist())
def dirs(n): i = np.arange(n) + .5; z = 1 - i / n; r = np.sqrt(1 - z * z); a = i * 2.399963; return np.stack([r * np.cos(a), r * np.sin(a), z], 1)
def occlusion(part, bvh, n=24, dist=.45, lo=.3):  # доля открытого неба у каждой точки
    V, N, _, _ = part.arrays(); D = dirs(n); key = np.round(np.c_[V, N * .2], 3); uq, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True); out = np.empty(len(first))
    for a, i in enumerate(first):
        M = frame(N[i]); o = Vector(V[i] + N[i] * .004); h = 0
        for d in D @ M.T:
            q = bvh.ray_cast(o, Vector(d), dist)
            if q[0] is not None: h += 1 - (q[3] / dist) ** 1.5 * .8
        out[a] = 1 - h / n
    return lo + (1 - lo) * out[inv.ravel()] ** .8
