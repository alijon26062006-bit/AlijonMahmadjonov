"""Машины игры: python build.py [вид ...] → ../../data/cars/<вид>.glb  (нужны numpy и bpy — для расчёта затенения)

Машины собирательные: без марок, значков и копирования конкретных моделей. Кузов — одна гладкая поверхность, натянутая на
сечения; стёкла, фары, решётка, швы дверей и арки вырезаны в ней по контурам, поэтому лежат точно по форме.
Оси: x — вправо, y — вверх, u — вперёд (в файле z = -u). Атрибут _MAT: шероховатость, металл, «красится цветом», номер лампы.
"""
import json, math, os, struct, sys
import numpy as np
import bpy  # noqa: даёт mathutils
from mathutils import Vector
from mathutils.bvhtree import BVHTree

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'data', 'cars')
PI = math.pi
# цвет, шероховатость, металл, красится, лампа (1 фара, 2 стоп/габарит, 3 левый, 4 правый поворотник, 5 дневной огонь)
MAT = dict(paint=('#ffffff', .17, .3, 1, 0), glass=('#0c1216', .05, .55, 0, 0), rubber=('#131416', .75, 0, 0, 0), seam=('#0b0c0d', .9, 0, 0, 0), trim=('#1b1d20', .6, .1, 0, 0),
  chrome=('#d5d9dc', .16, 1, 0, 0), alloy=('#aeb4b9', .3, .85, 0, 0), steel=('#8f959a', .45, .6, 0, 0), disc=('#6d7175', .35, .8, 0, 0), dark=('#08090a', .95, 0, 0, 0), floor=('#101113', .95, 0, 0, 0),
  housing=('#22262a', .12, .7, 0, 0), lens=('#e9eef2', .08, .35, 0, 1), drl=('#f7fafc', .1, .2, 0, 5), tail=('#8e0c10', .12, .25, 0, 2), tail2=('#4d070a', .12, .3, 0, 0), white=('#d9dcdf', .15, .3, 0, 0),
  turnL=('#c9690c', .15, .3, 0, 3), turnR=('#c9690c', .15, .3, 0, 4), mirror=('#8fa3b0', .04, .95, 0, 0), yellow=('#f4b90d', .4, 0, 0, 0), black=('#15171a', .4, 0, 0, 0), sign=('#fff6d8', .5, 0, 0, 6),
  tent=('#4a7198', .85, 0, 0, 0), tent2=('#3f6388', .85, 0, 0, 0), wood=('#5b6167', .8, .1, 0, 0), board=('#ffb21e', .6, 0, 0, 5),
  dash=('#33363a', .8, 0, 0, 0), dash2=('#44484c', .75, 0, 0, 0), carpet=('#1a1b1d', .98, 0, 0, 0), seat=('#3b3a3a', .88, 0, 0, 0), seat2=('#4d4b49', .9, 0, 0, 0), beige=('#8d7f6b', .8, 0, 0, 0), beige2=('#a19480', .8, 0, 0, 0), brown=('#4a3a30', .85, 0, 0, 0), brown2=('#5c493c', .85, 0, 0, 0),
  walnut=('#5a3219', .28, .05, 0, 0), leather=('#1c1d1f', .5, 0, 0, 0), screen=('#0a1420', .12, .2, 0, 0), knob=('#dfe3e6', .4, .1, 0, 0), side=('#d9820f', .15, .3, 0, 0))
lin = lambda h: [((int(h[i:i + 2], 16) / 255 + .055) / 1.055) ** 2.4 if int(h[i:i + 2], 16) > 10 else int(h[i:i + 2], 16) / 255 / 12.92 for i in (1, 3, 5)]

def pchip(T):  # монотонная гладкая кривая по точкам (аргумент по убыванию или возрастанию)
    T = sorted(T); X = [t[0] for t in T]; Y = [t[1] for t in T]; n = len(X); h = [X[i + 1] - X[i] for i in range(n - 1)]; d = [(Y[i + 1] - Y[i]) / h[i] for i in range(n - 1)]; m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0: a = 2 * h[i] + h[i - 1]; b = h[i] + 2 * h[i - 1]; m[i] = (a + b) / (a / d[i - 1] + b / d[i])
    if n > 1: m[0], m[-1] = d[0], d[-1]
    def f(x):
        x = min(max(x, X[0]), X[-1]); i = max(0, min(n - 2, np.searchsorted(X, x) - 1)); t = (x - X[i]) / h[i]; a, b = Y[i], Y[i + 1]
        return (1 + 2 * t) * (1 - t) ** 2 * a + t * (1 - t) ** 2 * h[i] * m[i] + t * t * (3 - 2 * t) * b + t * t * (t - 1) * h[i] * m[i + 1]
    return f
def curve(*parts):  # куски с изломом между ними, спереди назад
    P = [(min(p[0] for p in q), max(p[0] for p in q), pchip(q)) for q in parts]
    def f(u):
        for a, b, g in P:
            if u >= a - 1e-9: return g(u)
        return P[-1][2](u)
    f.breaks = [a for a, b, g in P[:-1]]; return f
smooth = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(min(1, max(0, (x - a) / (b - a))))

class Mesh:
    def __init__(s): s.F = []  # грань: (точки, нормали|None, материал)
    def add(s, pts, mat, nrm=None): s.F.append((np.asarray(pts, float), None if nrm is None else np.asarray(nrm, float), mat))
    def smooth(s, crease=32, start=0):
        F = s.F; C = math.cos(math.radians(crease)); near = {}; fn = []
        for i in range(start, len(F)):
            P = F[i][0]; n = np.zeros(3)
            for k in range(len(P)): n += np.cross(P[k] - P[0], P[(k + 1) % len(P)] - P[0])
            a = np.linalg.norm(n); fn.append((n / a if a > 1e-12 else n, a))
            for p in P: near.setdefault(tuple(np.round(p, 4)), []).append(i - start)
        for i in range(start, len(F)):
            P, N, m = F[i]
            if N is not None: continue
            n0 = fn[i - start][0]; Q = []
            for p in P:
                v = np.zeros(3)
                for j in near[tuple(np.round(p, 4))]:
                    if fn[j][0] @ n0 > C: v += fn[j][0] * fn[j][1]
                a = np.linalg.norm(v); Q.append(v / a if a > 1e-12 else n0)
            F[i] = (P, np.array(Q), m)
    def cut(s, poly, ax, mat, lo=-9, hi=9, face=None, over=None, push=0, copy=False):
        """Вырезать на поверхности выпуклый контур poly в плоскости осей ax ('uy' сбоку, 'xy' спереди, 'xu' сверху). mat=None — дыра."""
        A = ['xyu'.index(c) for c in ax]; o = 3 - sum(A); P = np.array(poly, float); area = sum(P[i - 1][0] * P[i][1] - P[i][0] * P[i - 1][1] for i in range(len(P)))
        if area < 0: P = P[::-1]
        planes = []
        for i in range(len(P)):
            a, b = P[i], P[(i + 1) % len(P)]; n = np.zeros(3); n[A[0]], n[A[1]] = -(b[1] - a[1]), b[0] - a[0]; q = np.zeros(3); q[A[0]], q[A[1]] = a; planes.append((n / (np.linalg.norm(n) or 1), n @ q / (np.linalg.norm(n) or 1)))
        for d, v in ((1, lo), (-1, -hi)): n = np.zeros(3); n[o] = d; planes.append((n, v))
        lo3 = np.full(3, -99.0); hi3 = np.full(3, 99.0); lo3[A] = P.min(0); hi3[A] = P.max(0); lo3[o], hi3[o] = lo, hi; R = []
        for f in s.F:
            Q, N, m = f
            if N is None or (over and m not in over) or (Q.min(0) > hi3 - 1e-7).any() or (Q.max(0) < lo3 + 1e-7).any() or (face is not None and N.mean(0) @ np.array(face[:3]) < face[3]): R.append(f); continue
            keep = []; cur = (Q, N)
            for n, d in planes:
                D = cur[0] @ n - d
                if (D >= -1e-6).all(): continue
                if (D <= 1e-6).all(): keep.append(cur); cur = None; break
                inn, out = ([], []), ([], [])
                for i in range(len(D)):
                    j = (i + 1) % len(D); p, q = cur[0][i], cur[0][j]; a, b = cur[1][i], cur[1][j]
                    for side, ok in ((inn, D[i] >= 0), (out, D[i] <= 0)):
                        if ok: side[0].append(p); side[1].append(a)
                    if D[i] * D[j] < 0:
                        t = D[i] / (D[i] - D[j]); x = p + (q - p) * t; v = a + (b - a) * t; v = v / (np.linalg.norm(v) or 1)
                        for side in (inn, out): side[0].append(x); side[1].append(v)
                if len(out[0]) > 2: keep.append((np.array(out[0]), np.array(out[1])))
                cur = (np.array(inn[0]), np.array(inn[1])) if len(inn[0]) > 2 else None
                if cur is None: break
            if copy: R.append(f)
            else: R += [(a, b, m) for a, b in keep] if cur is not None else [f]
            if cur is not None and mat: R.append((cur[0] + cur[1] * push, cur[1], mat))
        s.F = R
    def mirror(s, start=0):  # половина → целая машина; левый поворотник станет правым
        sw = {'turnR': 'turnL'}; M = np.array([-1, 1, 1.0])
        s.F += [(P[::-1] * M, N[::-1] * M if N is not None else None, sw.get(m, m)) for P, N, m in s.F[start:]]
    def box(s, mat, x, y, u, w, h, d, r=0.0):
        X, Y, U = w / 2, h / 2, d / 2; i = len(s.F); v = lambda a, b, c: (x + a, y + b, u + c)
        if r:
            c = [(X - r, Y), (X, Y - r), (X, -Y + r), (X - r, -Y), (-X + r, -Y), (-X, -Y + r), (-X, Y - r), (-X + r, Y)]
            for k in range(8): a, b = c[k], c[(k + 1) % 8]; s.add([v(a[0], a[1], U), v(a[0], a[1], -U), v(b[0], b[1], -U), v(b[0], b[1], U)][::-1], mat)
            for k in range(8):  # торцы веером от середины — ровнее ложится тень
                a, b = c[k], c[(k + 1) % 8]
                for e in (U, -U): s.add([v(a[0], a[1], e), v(b[0], b[1], e), v(0, 0, e)], mat)
        else:
            for q in ([(X, -Y, -U), (X, Y, -U), (X, Y, U), (X, -Y, U)], [(-X, -Y, U), (-X, Y, U), (-X, Y, -U), (-X, -Y, -U)], [(-X, Y, U), (X, Y, U), (X, Y, -U), (-X, Y, -U)], [(-X, -Y, -U), (X, -Y, -U), (X, -Y, U), (-X, -Y, U)], [(-X, -Y, U), (X, -Y, U), (X, Y, U), (-X, Y, U)], [(X, -Y, -U), (-X, -Y, -U), (-X, Y, -U), (X, Y, -U)]): s.add([v(*p) for p in q], mat)
        s.fix(i, (x, y, u))
    def fix(s, i, c):  # все грани выпуклой детали — наружу
        for k in range(i, len(s.F)):
            P, N, m = s.F[k]; n = sum(np.cross(P[a] - P[0], P[(a + 1) % len(P)] - P[0]) for a in range(len(P)))
            if n @ (P.mean(0) - np.array(c)) < 0: s.F[k] = (P[::-1], None if N is None else N[::-1], m)
    def ball(s, mat, x, y, u, a, b, c, n=12, m=8, flat=None):  # эллипсоид; flat — срезать сзади плоскостью
        i = len(s.F); p = lambda t, f: (x + a * math.sin(f) * math.cos(t), y + b * math.cos(f), u + max(c * math.sin(f) * math.sin(t), -9 if flat is None else flat))
        for k in range(n):
            for j in range(m):
                q = [p(2 * PI * (k + d) / n, PI * (j + e) / m) for d, e in ((0, 0), (1, 0), (1, 1), (0, 1))]; q = [v for z, v in enumerate(q) if z == 0 or np.linalg.norm(np.subtract(v, q[z - 1])) > 1e-6]
                if len(q) > 2: s.add(q, mat)
        s.fix(i, (x, y, u))
    def lathe(s, mat, prof, n=28):  # вращение вокруг оси x: prof — (x, радиус)
        for (x0, r0), (x1, r1) in zip(prof, prof[1:]):
            for k in range(n):
                a, b = 2 * PI * k / n, 2 * PI * (k + 1) / n; q = [(x0, r0 * math.cos(a), r0 * math.sin(a)), (x1, r1 * math.cos(a), r1 * math.sin(a)), (x1, r1 * math.cos(b), r1 * math.sin(b)), (x0, r0 * math.cos(b), r0 * math.sin(b))]
                if r0 < 1e-6: q = q[:3]
                if r1 < 1e-6: q = [q[0], q[1], q[3]]
                s.add(q[::-1], mat)

class Car:
    """Кривые: T — верх по оси, S — плечо (низ стёкол), W — полуширина, B — низ. Всё от u (вперёд)."""
    def __init__(s, T, S, W, B, L, wheels, r, tumble=.36, bow=.14, nose=None, crown=.05, R=.05, flare=.022, step=.13, rear_bow=.09, roof=(.2, -.9), hoodx=.8, tail=None):
        s.__dict__.update(T=T, S=S, W=W, B=B, L=L, r=r, wh=wheels, tumble=tumble, bow=bow, nose=nose, crown=crown, R=R, flare=flare, roof=roof, hoodx=hoodx, rear_bow=rear_bow, tail=tail); s.m = Mesh()
        F, Bk = L; fr = [0, .3, .6, .85, 1]; U = [F - R + R * math.sin(t * PI / 2) for t in fr][::-1] + [Bk + R - R * math.sin(t * PI / 2) for t in fr]
        brk = set(round(v, 4) for c in (T, S, W, B) for v in getattr(c, 'breaks', [])); a = F - R; n = int(round((F - Bk - 2 * R) / step)); U += [a - (F - Bk - 2 * R) * k / n for k in range(1, n)]
        U = [v for v in U if all(abs(v - b) > step * .3 or v in (F, Bk) for b in brk)] + list(brk); s.U = sorted(set(round(v, 4) for v in U), reverse=True)
        G = [s.section(u) for u in s.U]
        for a, b in zip(G, G[1:]):
            for j in range(len(a) - 1):
                q = [a[j], a[j + 1], b[j + 1], b[j]]; q = [v for z, v in enumerate(q) if np.linalg.norm(v - q[z - 1]) > 1e-5]
                if len(q) > 2: s.m.add(q[::-1], 'floor' if j < 2 else 'paint')
        for g, sg in ((G[0], 1), (G[-1], -1)):  # торцы
            n = 5
            row = lambda p: [s.warp(np.array([p[0] * k / n, p[1], p[2]]), sg) for k in range(n + 1)]
            raw = s.raw[0 if sg > 0 else -1]; RR = [row(p) for p in raw]
            for a, b in zip(RR, RR[1:]):
                for k in range(n):
                    q = [a[k], a[k + 1], b[k + 1], b[k]]; q = [v for z, v in enumerate(q) if np.linalg.norm(v - q[z - 1]) > 1e-5]
                    if len(q) > 2: s.m.add(q if sg > 0 else q[::-1], 'paint')
        s.m.smooth(40)
        tr = [[Vector(p) for p in f[0]] for f in s.m.F]; V, I = [], []
        for f in tr: I.append(list(range(len(V), len(V) + len(f)))); V += f
        s.bvh = BVHTree.FromPolygons(V, I); Car.last = s; s.hood = Car.hood
    raw = None
    def side(s, u):  # край крыши: x и y верхней кромки боковых стёкол
        w, S, T = s.W(u), s.S(u), s.T(u); xb, yb = w - .1, S + .03; ye = max(yb + .012, T - s.crown * (1 + .6 * (T - yb < .3))); g = smooth(.02, .1, T - s.hood(u)) if s.hood else 1
        x = xb - s.tumble * (ye - yb); return (x * g + xb * s.hoodx * (1 - g), ye * g + (yb + (T - yb) * .72) * (1 - g))
    hood = None
    def section(s, u):
        d = max(0, abs(u - (s.L[0] + s.L[1]) / 2) - ((s.L[0] - s.L[1]) / 2 - s.R)); ins = s.R - math.sqrt(max(0, s.R ** 2 - d * d))
        w, S, T, B = s.W(u), s.S(u), s.T(u), s.B(u); xr, yr = s.side(u); xb, yb = w - .1, S + .03; f = lambda t: B + (S - B) * t
        P = [(0, B), (w * .5, B), (w - .1, B + .005), (w - .045, B + .03)] + [(w + o, f(t)) for t, o in ((.16, -.02), (.32, -.003), (.5, 0), (.68, -.004), (.8, -.003), (.88, -.016))] + [(w - .042, f(.965)), (w - .068, S + .012), (xb, yb)]
        h = yr - yb; P += [(xb + (xr - xb) * t + .012 * math.sin(PI * t) * min(1, h * 3), yb + h * t) for t in (.35, .7)]
        c = min(.06, h * .3); k = min(.07, xr * .1); P += [(xr + (xb - xr) * c / max(h, 1e-6) if h > .02 else xr + .012, yr - c), (xr - .008, yr - c * .15 + .003), (xr - k * .55, yr + (T - yr) * .18 + c * .1), ]
        P += [(xr * t, yr + (T - yr) * (1 - t * t) * 1.0 + 0 * t) for t in (.86, .66, .42, .2, 0)]
        P = [np.array(p) for p in P]
        for i in range(1, len(P)):
            if P[i][1] < P[i - 1][1]: P[i][1] = P[i - 1][1]
        if ins > 0:
            Q = []; cy = (B + T) / 2
            for i, p in enumerate(P):
                t = P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]; n = np.array([-t[1], t[0]]); a = np.linalg.norm(n); n = n / a if a else n; q = p + n * ins; Q.append(np.array([max(0, q[0]) if p[0] > 0 else 0, q[1]]))
            P = Q
            for i in range(1, len(P)):
                if P[i][1] < P[i - 1][1]: P[i][1] = P[i - 1][1]
        R = []
        for x, y in P:
            for cu in s.wh:
                e = math.hypot(u - cu, y - s.r); k = smooth(s.r + .19, s.r + .06, e) if y < s.S(u) and x > w - .06 else 0; x += s.flare * k
            R.append(np.array([x, y, u]))
        s.raw = (s.raw or []); s.raw.append(R)
        return [s.warp(p, 1 if u > 0 else -1) for p in R]
    def warp(s, p, sg):
        x, y, u = p; w = max(.3, s.W(u)); k = min(1.2, x / w) ** 2; F, Bk = s.L
        e = s.bow * smooth(F - 1.1, F, u); v = u - e * k
        if s.hood and u > 0: v -= .1 * k * smooth(.02, .15, s.T(u) - s.hood(u)) * smooth(s.roof[0] - .15, s.roof[0] + .25, u) * smooth(s.S(u), s.S(u) + .12, y)
        v += s.rear_bow * k * smooth(Bk + .9, Bk, u)
        if s.nose and u > 0: v += s.nose(y) * smooth(F - .45, F, u)
        if s.tail and u < 0: v += s.tail(y) * smooth(Bk + .45, Bk, u)
        return np.array([x, y, v])
    # --- вырезы ---
    def on(s, u, y, x=3):  # точка борта и нормаль
        h = s.bvh.ray_cast(Vector((x, y, u)), Vector((-1, 0, 0))); return (h[0].x, h[1]) if h[0] else (s.W(u), Vector((1, 0, 0)))
    def front(s, x, y, sg=1):
        h = s.bvh.ray_cast(Vector((x, y, sg * 9)), Vector((0, 0, -sg))); return h[0].z if h[0] else s.L[0 if sg > 0 else 1]
    def line(s, pts, w=.007, ax='uy', mat='seam', face=(1, 0, 0, .35), lo=.4, hi=9, over=('paint',)):
        for a, b in zip(pts, pts[1:]):
            a, b = np.array(a, float), np.array(b, float); d = b - a; d /= np.linalg.norm(d); n = np.array([-d[1], d[0]]) * w / 2; e = d * w / 2; s.m.cut([a - e + n, b + e + n, b + e - n, a - e - n], ax, mat, lo, hi, face, over)
    def arches(s, gap=.045, deep=.3):
        for cu in s.wh:
            R = s.r + gap; C = [(cu + R * math.cos(a), s.r + .01 + R * math.sin(a)) for a in [2 * PI * k / 26 for k in range(26)]]; w = s.W(cu); s.m.cut(C, 'uy', None, w - deep, 9)
            for k in range(26):
                (u0, y0), (u1, y1) = C[k], C[(k + 1) % 26]
                if max(y0, y1) < s.B(cu) - .02: continue
                x0, x1 = [min(s.on(u, max(y, s.B(cu) + .02))[0], w + .05) - .002 for u, y in ((u0, y0), (u1, y1))]; s.m.add([(w - deep, y0, u0), (x0, y0, u0), (x1, y1, u1), (w - deep, y1, u1)][::-1], 'dark')
            s.m.add([(w - deep, max(y, s.B(cu) - .03), u) for u, y in C], 'dark')
    def dlo(s, u0, u1, y0=.05, top=.06, split=(), mat='glass', edge=.022, slope=(0, 0), n=7):
        """Боковые стёкла: чёрная окантовка и стёкла внутри; верх повторяет крышу. split — середины стоек (u, ширина, наклон)."""
        def ring(k):
            U = [u0 + (u1 - u0) * i / n for i in range(n + 1)]; up = [(u, s.side(u)[1] - top - k) for u in U]; dn = [(u, s.S(u) + y0 + k) for u in U]; up = [(u, y) for u, y in up if y > s.S(u) + y0 + k + .004]
            return up, dn
        def poly(k, a, b):
            up, dn = ring(k); P = [p for p in up if b + k <= p[0] <= a - k]; f = lambda u: s.side(u)[1] - top - k; g = lambda u: s.S(u) + y0 + k
            hi = a - k; lo = b + k
            while f(hi) < g(hi): hi -= .004
            while f(lo) < g(lo): lo += .004
            P = [(hi, f(hi))] + [p for p in P if lo < p[0] < hi] + [(lo, f(lo)), (lo, g(lo)), (hi, g(hi))]; H = hull(P); return H
        s.m.cut(poly(0, u0, u1), 'uy', 'rubber', .3, 9, (1, 0, 0, .4))
        E = [u0] + [v for c in split for v in (c[0] + c[1] / 2, c[0] - c[1] / 2)] + [u1]
        for a, b in zip(E[::2], E[1::2]): s.m.cut(poly(edge, a, b) if 1 else 0, 'uy', mat, .3, 9, (1, 0, 0, .35), ('rubber',))
    def glass(s, y0, y1, x0, x1, ulo, uhi, sg=1, edge=.03, mat='glass', yc=0):
        """Лобовое или заднее стекло в проекции спереди: внизу полуширина x0, вверху x1."""
        f = (0, .15, sg * .5, .2)
        for k, m, ov in ((0, 'rubber', ('paint',)), (edge, mat, ('rubber',))): s.m.cut([(0, y0 + k - yc), (x0 * .6, y0 + k - yc * .5), (x0 - k, y0 + k), (x1 - k, y1 - k), (0, y1 - k)], 'xy', m, ulo, uhi, f, ov)
    def wells(s): pass
    def done(s):
        s.m.smooth(35); s.m.mirror(); return s.m

def hull(P):
    P = sorted(set((round(a, 5), round(b, 5)) for a, b in P)); H = []
    for Q in (P, P[::-1]):
        h = []
        for p in Q:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 1e-9: h.pop()
            h.append(p)
        H += h[:-1]
    return H

def mirror_arm(c, u, y, k=1.0):  # зеркало
    x = c.on(u, y - .05)[0]; i = len(c.m.F); c.m.ball('paint', 0, 0, 0, 1, 1, 1, 14, 10, -.3); q = lambda v: math.copysign(abs(v) ** .72, v)
    for j in range(i, len(c.m.F)): P, N, m = c.m.F[j]; c.m.F[j] = (np.array([(x + .115 * k + q(p[0]) * .11 * k, y + .02 + q(p[1]) * .068 * k, u + (p[2] if p[2] < 0 else p[2] ** .9) * .09 * k) for p in P]), N, m)
    c.m.box('trim', x + .02, y - .045, u + .01, .09, .03, .07); c.m.box('mirror', x + .115 * k, y + .02, u - .031 * k, .19 * k, .115 * k, .004, .03 * k)
def handle(c, u, y, mat='paint'):
    x, n = c.on(u, y); c.m.box('seam', x - .004, y, u, .012, .045, .15); c.m.box(mat, x + .014, y + .004, u, .018, .022, .17, .006)
def bars(c, y0, y1, x, n, mat='chrome', h=.012, push=.02):  # перекладины решётки
    for i in range(n):
        y = y0 + (y1 - y0) * (i + .5) / n; X = [x * k / 4 for k in range(5)]; Z = [c.front(v, y) + push for v in X]
        for k in range(4): a, b = (X[k], Z[k]), (X[k + 1], Z[k + 1]); c.m.add([(a[0], y - h / 2, a[1]), (b[0], y - h / 2, b[1]), (b[0], y + h / 2, b[1]), (a[0], y + h / 2, a[1])], mat); c.m.add([(a[0], y + h / 2, a[1]), (b[0], y + h / 2, b[1]), (b[0], y + h / 2, b[1] - .03), (a[0], y + h / 2, a[1] - .03)], mat)
def wiper(c, x0, x1, y, u): 
    for x in (x0, x1):
        a = c.front(abs(x), y); b = c.front(abs(x - .34), y + .07); d = .012; c.m.add([(x, y, a + d), (x, y + .016, a + d - .012), (x - .34, y + .086, b + d - .012), (x - .34, y + .07, b + d)][::-1], 'seam')
def plate_dark(c, y, sg, w=.3, h=.075): c.m.cut([(0, y - h), (w, y - h), (w, y + h), (0, y + h)], 'xy', 'trim', -9 if sg < 0 else 0, 0 if sg < 0 else 9, (0, 0, sg, .3))

F_ = (0, 0, 1, .02); R_ = (0, 0, -1, .02)
def lights_front(c, P, u, inner=None, drl=None, turn=None):  # фара: тёмный корпус, линза, полоса дневного света, поворотник
    c.m.cut(P, 'xy', 'seam', u, 9, None, ('paint',)); C = np.mean(P, 0); Q = [tuple(C + (np.array(p) - C) * (1 - .012 / max(.02, np.linalg.norm(np.array(p) - C)))) for p in P]; c.m.cut(Q, 'xy', 'housing', u, 9, None, ('seam',))
    for q, m in ((inner, 'lens'), (drl, 'drl'), (turn, 'turnR')):
        for z in (q or []): c.m.cut(z, 'xy', m, u, 9, None, ('housing',))
def lights_rear(c, P, u, parts):
    c.m.cut(P, 'xy', 'tail2', -9, u, None, ('paint',))
    for q, m in parts: c.m.cut(q, 'xy', m, -9, u, None, ('tail2',))
rq = lambda x0, x1, y0, y1, k=0, r=0: [(x0, y0), (x1, y0 + r), (x1 + k, y1 + r), (x0 + k, y1)]

# ---------------- машины ----------------
def sedan(taxi=True):
    L = (2.32, -2.34); wh = (1.42, -1.38); r = .33
    T = curve([(2.32, .70), (2.2, .765), (1.9, .845), (1.5, .915), (1.06, .975)], [(1.06, .975), (.75, 1.165), (.42, 1.335), (.12, 1.425), (-.35, 1.462), (-.8, 1.425), (-1.15, 1.31), (-1.72, 1.075)], [(-1.72, 1.075), (-2.0, 1.065), (-2.22, 1.04), (-2.34, .985)])
    S = curve([(2.32, .60), (2.1, .70), (1.7, .80), (1.1, .885), (.2, .915), (-.9, .945), (-1.7, .965), (-2.1, .945), (-2.34, .90)])
    W = curve([(2.32, .80), (2.1, .865), (1.7, .905), (1.0, .915), (-.2, .92), (-1.3, .92), (-1.8, .895), (-2.1, .86), (-2.34, .80)])
    B = curve([(2.32, .24), (2.05, .19), (1.0, .18), (-1.7, .18), (-2.1, .23), (-2.34, .30)])
    Car.hood = staticmethod(lambda u: max(.975 + (1.06 - u) * .03, 0) if u < 1.06 and u > -1.72 else T(u))
    c = Car(T, S, W, B, L, wh, r, nose=pchip([(.2, .0), (.42, .055), (.6, .04), (.72, -.03), (.9, -.03)]), tail=pchip([(.2, .03), (.45, -.05), (.62, -.045), (.8, .0), (1.0, -.015), (1.1, 0)])); m = c.m
    c.arches(); c.dlo(.90, -1.50, split=[(-.33, .075), (-1.10, .05)])
    c.glass(.985, 1.415, .765, .575, .05, 1.3); c.glass(1.085, 1.40, .70, .545, -1.9, -.6, -1)
    # швы: двери, капот, крышка багажника, лючок
    s0 = .235; c.line([(.86, .87), (.92, .62), (.90, s0 + .05), (.80, s0)]); c.line([(-.33, .92), (-.33, s0)]); c.line([(-1.38, .95), (-1.24, .80), (-1.02, .72), (-.95, .5), (-.93, s0)]); c.line([(.80, s0), (-.93, s0)])
    c.line([(.70, 2.12), (.775, 1.4), (.79, 1.0)], ax='xu', face=(0, 1, 0, .35), lo=.5); c.line([(.0, 2.16), (.4, 2.15), (.70, 2.12)], ax='xu', face=(0, .8, .3, .3), lo=.6)
    c.line([(.70, -1.76), (.715, -2.25)], ax='xu', face=(0, 1, 0, .4), lo=.8); c.line([(-1.62, .88), (-1.62, .76), (-1.76, .76), (-1.76, .88), (-1.62, .88)], .005)
    c.line([(2.02, .60), (1.93, .56)], .006); c.line([(-1.93, .60), (-1.80, .52)], .006)
    # перед
    lights_front(c, [(.50, .585), (.76, .60), (1.0, .655), (1.0, .755), (.82, .755), (.54, .685)], 1.86, [[(.57, .605), (.68, .612), (.68, .69), (.58, .672)], [(.70, .614), (.80, .625), (.80, .715), (.70, .694)]], [[(.52, .59), (.80, .603), (.80, .617), (.52, .604)]], [[(.83, .64), (1.0, .67), (1.0, .72), (.83, .71)]])
    m.cut([(0, .555), (.40, .565), (.46, .665), (.40, .695), (0, .705)], 'xy', 'dark', 1.5, 9, F_, ('paint',)); bars(c, .575, .695, .425, 4, 'chrome', .009, .006)
    m.cut([(0, .285), (.50, .285), (.56, .40), (.0, .41)], 'xy', 'dark', 1.5, 9, F_, ('paint',)); bars(c, .29, .40, .5, 3, 'trim', .012, .005); m.cut([(.60, .30), (.76, .33), (.74, .42), (.61, .41)], 'xy', 'dark', 1.5, 9, F_, ('paint',)); m.cut(rq(.645, .705, .345, .39), 'xy', 'drl', 1.5, 9, F_, ('dark',))
    m.cut([(0, .20), (.72, .20), (.74, .262), (0, .262)], 'xy', 'trim', 1.5, 9, F_)
    # зад
    lights_rear(c, [(.40, .765), (1.0, .765), (1.0, .915), (.72, .925), (.42, .895)], -1.92, [([(.44, .85), (1.0, .85), (1.0, .895), (.72, .905), (.44, .882)], 'tail'), (rq(.64, 1.0, .775, .84), 'tail'), (rq(.53, .63, .775, .84), 'turnR'), (rq(.43, .52, .775, .84), 'white')])
    m.cut([(0, .845), (.40, .845), (.40, .862), (0, .862)], 'xy', 'chrome', -9, -2, R_, ('paint',)); plate_dark(c, .74, -1, .29, .08); m.cut([(0, .2), (.70, .2), (.74, .36), (0, .36)], 'xy', 'trim', -9, -1.9, R_); m.cut(rq(.66, .80, .42, .45), 'xy', 'tail2', -9, -1.9, R_, ('paint',))
    c.line([(0, .60), (.62, .60), (.70, .75)], ax='xy', face=R_, lo=-9, hi=-1.9); m.cut([(0, 1.385), (.12, 1.385), (.12, 1.40), (0, 1.40)], 'xy', 'tail', -1.3, -.6, None, ('rubber',))
    m.cut([(1.02, .15), (-.98, .15), (-.98, .225), (1.02, .225)], 'uy', 'trim', .5, 9)
    mirror_arm(c, .70, 1.0); handle(c, -.17, .79); handle(c, -1.02, .815); wiper(c, .55, .0, 1.0, 1); m.box('dark', 0, 1.475, -.72, .03, .05, .14, .008)
    M = c.done(); X = None
    if taxi:
        X = Mesh(); src = Mesh(); src.F = [f for f in M.F if f[2] == 'paint' and abs(f[1].mean(0)[0]) > .8]
        for row in range(2):
            for i in range(30):
                a = .86 - i * .06; t = Mesh(); t.F = src.F; y = .585 + row * .06
                for lo, hi in ((.4, 9), (-9, -.4)): t2 = Mesh(); t2.F = src.F; t2.cut([(a, y), (a - .06, y), (a - .06, y + .06), (a, y + .06)], 'uy', 'black' if (i + row) % 2 else 'white', lo, hi, None, None, .004, True); X.F += [f for f in t2.F if f[2] in ('black', 'white')]
        X.box('trim', 0, 1.475, -.28, .50, .03, .16); X.box('sign', 0, 1.56, -.28, .62, .15, .17, .04); X.smooth(30)
    return M, dict(L=2.36, w=1.86, h=1.47, wheels=[[.80, 1.42], [.80, -1.38]], r=r, wheel='alloy', pf=[.49, c.front(0, .49) + .012], pr=[.74, c.front(0, .74, -1) - .012]), X

def face_std(c, y, u):  # нижняя часть переднего бампера: воздухозаборник, туманки, губа
    m = c.m; m.cut([(0, y), (.50, y), (.55, y + .1), (0, y + .11)], 'xy', 'dark', u, 9, F_, ('paint',)); bars(c, y + .005, y + .1, .5, 3, 'trim', .012, .005); m.cut([(.60, y + .02), (.74, y + .03), (.73, y + .11), (.61, y + .11)], 'xy', 'dark', u, 9, F_, ('paint',)); m.cut(rq(.645, .70, y + .045, y + .09), 'xy', 'white', u, 9, F_, ('dark',))

def classic():  # угловатый седан девяностых
    L = (2.22, -2.24); wh = (1.36, -1.30); r = .315
    T = curve([(2.22, .72), (2.1, .765), (1.6, .845), (1.02, .915)], [(1.02, .915), (.72, 1.10), (.38, 1.31), (.12, 1.385), (-.35, 1.405), (-.85, 1.385), (-1.12, 1.29), (-1.50, 1.02)], [(-1.50, 1.02), (-1.9, 1.01), (-2.12, 1.0), (-2.24, .965)])
    S = curve([(2.22, .665), (2.0, .71), (1.5, .79), (.9, .85), (-.8, .885), (-1.6, .90), (-2.24, .885)]); W = curve([(2.22, .79), (2.05, .835), (1.6, .85), (0, .855), (-1.5, .85), (-2.0, .835), (-2.24, .79)]); B = curve([(2.22, .27), (2.0, .21), (1.0, .2), (-1.7, .2), (-2.05, .24), (-2.24, .30)])
    Car.hood = staticmethod(lambda u: .915 + (1.02 - u) * .035 if -1.50 < u < 1.02 else T(u))
    c = Car(T, S, W, B, L, wh, r, tumble=.30, bow=.07, flare=.012, R=.035, rear_bow=.05, hoodx=.9, nose=pchip([(.2, .0), (.36, .05), (.54, .05), (.60, .0), (.9, -.02)]), tail=pchip([(.2, .0), (.36, -.05), (.54, -.05), (.60, .0), (1.0, .01)])); m = c.m
    c.arches(.04); c.dlo(.84, -1.30, split=[(-.30, .07), (-1.0, .045)]); c.glass(.925, 1.355, .72, .555, .05, 1.3); c.glass(1.035, 1.345, .665, .54, -1.7, -.6, -1); s0 = .25
    c.line([(.80, .83), (.80, s0)]); c.line([(-.30, .86), (-.30, s0)]); c.line([(-1.2, .88), (-1.12, .72), (-.95, .62), (-.92, s0)]); c.line([(.80, s0), (-.92, s0)]); c.line([(.70, 2.05), (.73, .95)], ax='xu', face=(0, 1, 0, .35), lo=.5); c.line([(.69, -1.54), (.69, -2.18)], ax='xu', face=(0, 1, 0, .4), lo=.8)
    for a, b in ((1.72, 1.03), (1.0, -.95), (-1.68, -2.2)): m.cut([(a, .50), (b, .50), (b, .565), (a, .565)], 'uy', 'trim', .5, 9, (1, 0, 0, .4), ('paint',))
    lights_front(c, [(.42, .575), (1.0, .575), (1.0, .70), (.42, .69)], 1.78, [rq(.44, .56, .59, .675), rq(.575, .70, .59, .675)], None, [rq(.715, 1.0, .59, .68)]); m.cut(rq(0, .40, .585, .69), 'xy', 'dark', 1.5, 9, F_, ('paint',)); bars(c, .60, .685, .395, 4, 'trim', .008, .006); m.cut([(0, .69), (.41, .69), (.41, .702), (0, .702)], 'xy', 'chrome', 1.5, 9, F_, ('paint',))
    m.cut(rq(0, 1, .42, .545), 'xy', 'trim', 1.75, 9, (0, 0, 1, .15), ('paint',)); m.cut(rq(0, .5, .28, .37), 'xy', 'dark', 1.5, 9, F_, ('paint',)); m.cut(rq(0, 1, .42, .545), 'xy', 'trim', -9, -1.75, (0, 0, -1, .15), ('paint',))
    lights_rear(c, [(.42, .635), (1.0, .635), (1.0, .85), (.42, .85)], -1.98, [(rq(.63, 1.0, .74, .84), 'tail'), (rq(.63, 1.0, .645, .73), 'turnR'), (rq(.43, .62, .645, .73), 'white'), (rq(.43, .62, .74, .84), 'tail')]); plate_dark(c, .74, -1, .32, .09)
    c.line([(0, .60), (.72, .60)], ax='xy', face=R_, lo=-9, hi=-1.9); mirror_arm(c, .70, .95, .9); handle(c, -.14, .765, 'trim'); handle(c, -.90, .775, 'trim'); wiper(c, .5, .0, .95, 1); m.box('trim', .5, .24, -2.1, .05, .05, .2, .012)
    return c.done(), dict(L=2.27, w=1.74, h=1.41, wheels=[[.735, 1.36], [.735, -1.30]], r=r, wheel='alloy', pf=[.48, c.front(0, .48) + .012], pr=[.74, c.front(0, .74, -1) - .012]), None

def hatch():
    L = (2.06, -1.98); wh = (1.24, -1.28); r = .325
    T = curve([(2.06, .72), (1.92, .80), (1.6, .89), (1.0, .99)], [(1.0, .99), (.62, 1.22), (.28, 1.40), (0, 1.475), (-.5, 1.50), (-1.1, 1.475), (-1.45, 1.435)], [(-1.45, 1.435), (-1.66, 1.25), (-1.84, 1.02)], [(-1.84, 1.02), (-1.93, .93), (-1.98, .85)])
    S = curve([(2.06, .62), (1.8, .73), (1.4, .83), (.8, .90), (-.6, .955), (-1.5, 1.0), (-1.75, .97), (-1.98, .80)]); W = curve([(2.06, .76), (1.85, .83), (1.4, .875), (.5, .885), (-1.2, .885), (-1.6, .86), (-1.85, .82), (-1.98, .77)]); B = curve([(2.06, .24), (1.85, .19), (1, .18), (-1.55, .19), (-1.85, .26), (-1.98, .32)])
    Car.hood = staticmethod(lambda u: .99 + (1.0 - u) * .02 if u < 1.0 else T(u))
    c = Car(T, S, W, B, L, wh, r, bow=.15, rear_bow=.1, nose=pchip([(.2, .0), (.42, .05), (.62, .03), (.75, -.03), (1, -.03)]), tail=pchip([(.2, .03), (.5, -.05), (.68, -.03), (.85, .01), (1.5, 0)])); m = c.m
    c.arches(); c.dlo(.84, -1.52, split=[(-.30, .075), (-1.08, .06)]); c.glass(1.0, 1.43, .73, .555, -.05, 1.3); c.glass(1.05, 1.40, .66, .56, -9, -1.2, -1); s0 = .235
    c.line([(.80, .88), (.86, .62), (.84, s0 + .05), (.76, s0)]); c.line([(-.30, .95), (-.30, s0)]); c.line([(-1.36, .99), (-1.18, .82), (-.96, .72), (-.9, .5), (-.88, s0)]); c.line([(.76, s0), (-.88, s0)]); c.line([(.66, 1.86), (.74, .98)], ax='xu', face=(0, 1, 0, .35), lo=.5); c.line([(0, 1.9), (.4, 1.9), (.66, 1.86)], ax='xu', face=(0, .8, .3, .3), lo=.6)
    lights_front(c, [(.46, .60), (.72, .60), (1.0, .67), (1.0, .80), (.80, .79), (.50, .70)], 1.55, [[(.53, .62), (.65, .62), (.65, .715), (.54, .69)], [(.67, .62), (.78, .64), (.78, .76), (.67, .72)]], [[(.48, .603), (.76, .608), (.76, .62), (.48, .617)]], [[(.81, .655), (1.0, .69), (1.0, .755), (.81, .745)]])
    m.cut([(0, .60), (.40, .61), (.44, .665), (0, .675)], 'xy', 'dark', 1.4, 9, F_, ('paint',)); bars(c, .60, .675, .42, 2, 'chrome', .01, .006); face_std(c, .29, 1.4); m.cut([(0, .41), (.42, .41), (.46, .50), (0, .52)], 'xy', 'dark', 1.4, 9, F_, ('paint',)); bars(c, .41, .51, .42, 4, 'trim', .01, .005); m.cut([(0, .20), (.72, .20), (.74, .262), (0, .262)], 'xy', 'trim', 1.4, 9, F_)
    lights_rear(c, [(.52, .77), (1.0, .79), (1.0, .99), (.62, .97), (.53, .88)], -1.62, [([(.56, .89), (1.0, .905), (1.0, .975), (.64, .955)], 'tail'), (rq(.70, 1.0, .80, .885, 0, .01), 'tail'), (rq(.62, .69, .80, .88), 'turnR'), (rq(.545, .61, .795, .875), 'white')]); plate_dark(c, .74, -1, .29, .08); m.cut([(0, .2), (.70, .2), (.74, .40), (0, .40)], 'xy', 'trim', -9, -1.5, R_)
    c.line([(0, .55), (.62, .55), (.66, .76)], ax='xy', face=R_, lo=-9, hi=-1.5); m.cut(rq(0, .13, 1.375, 1.39), 'xy', 'tail', -9, -1.2, None, ('rubber', 'paint')); m.cut([(1.0, .15), (-.9, .15), (-.9, .225), (1.0, .225)], 'uy', 'trim', .5, 9)
    mirror_arm(c, .64, 1.0); handle(c, -.14, .81); handle(c, -.95, .84); wiper(c, .55, .0, 1.02, 1)
    return c.done(), dict(L=2.1, w=1.78, h=1.5, wheels=[[.765, 1.24], [.765, -1.28]], r=r, wheel='alloy', pf=[.46, c.front(0, .46) + .012], pr=[.74, c.front(0, .74, -1) - .012]), None

def suv():
    L = (2.34, -2.32); wh = (1.42, -1.38); r = .385
    T = curve([(2.34, .93), (2.2, 1.02), (1.8, 1.09), (1.08, 1.17)], [(1.08, 1.17), (.74, 1.40), (.42, 1.60), (.12, 1.69), (-.5, 1.72), (-1.4, 1.69), (-1.88, 1.64)], [(-1.88, 1.64), (-2.04, 1.42), (-2.16, 1.18)], [(-2.16, 1.18), (-2.25, 1.10), (-2.32, 1.0)])
    S = curve([(2.34, .84), (2.1, .95), (1.7, 1.02), (1.0, 1.06), (-.6, 1.09), (-1.8, 1.13), (-2.1, 1.10), (-2.32, .96)]); W = curve([(2.34, .82), (2.12, .90), (1.7, .935), (1.0, .94), (-1.4, .94), (-1.9, .925), (-2.15, .89), (-2.32, .83)]); B = curve([(2.34, .36), (2.1, .29), (1, .27), (-1.8, .28), (-2.15, .36), (-2.32, .42)])
    Car.hood = staticmethod(lambda u: 1.17 + (1.08 - u) * .015 if u < 1.08 else T(u))
    c = Car(T, S, W, B, L, wh, r, tumble=.30, bow=.11, rear_bow=.08, flare=.035, hoodx=.86, nose=pchip([(.3, .0), (.52, .05), (.78, .035), (.95, -.02), (1.2, -.02)]), tail=pchip([(.3, .02), (.6, -.05), (.8, -.03), (1.0, .01), (1.7, 0)])); m = c.m
    c.arches(.055); c.dlo(.92, -1.98, split=[(-.32, .08), (-1.22, .085)]); c.glass(1.185, 1.64, .77, .61, .0, 1.3); c.glass(1.20, 1.60, .72, .62, -9, -1.5, -1); s0 = .36
    for cu in wh:  # чёрные накладки арок
        for k in range(16):
            a, b = PI * (k / 16) * 1.16 - .25, PI * ((k + 1) / 16) * 1.16 - .25; R0, R1 = r + .03, r + .115; m.cut([(cu + R * math.cos(t), r + .01 + R * math.sin(t)) for R, t in ((R0, a), (R1, a), (R1, b), (R0, b))], 'uy', 'trim', .55, 9, None, ('paint',))
    m.cut([(.95, .2), (-.9, .2), (-.9, .40), (.95, .40)], 'uy', 'trim', .5, 9, None, ('paint', 'floor')); c.line([(.86, 1.05), (.88, .7), (.84, .40)]); c.line([(-.32, 1.08), (-.32, .40)]); c.line([(-1.36, 1.11), (-1.22, .95), (-.98, .82), (-.88, .6), (-.86, .40)])
    c.line([(.74, 2.12), (.80, 1.06)], ax='xu', face=(0, 1, 0, .35), lo=.8); c.line([(0, 2.17), (.74, 2.12)], ax='xu', face=(0, .8, .3, .3), lo=.8)
    lights_front(c, [(.50, .80), (1.0, .82), (1.0, .945), (.52, .93)], 1.95, [rq(.55, .67, .82, .91), rq(.69, .80, .82, .915)], [rq(.52, .82, .803, .815)], [rq(.82, 1.0, .835, .92)])
    m.cut([(0, .70), (.42, .70), (.47, .92), (0, .935)], 'xy', 'dark', 1.6, 9, F_, ('paint',)); bars(c, .71, .925, .44, 3, 'chrome', .022, .012); m.cut(rq(0, 1, .3, .50), 'xy', 'trim', 1.6, 9, (0, 0, 1, .1), ('paint',)); m.cut([(0, .40), (.5, .40), (.54, .49), (0, .50)], 'xy', 'dark', 1.6, 9, F_, ('trim',)); m.cut(rq(0, .42, .33, .37), 'xy', 'steel', 1.6, 9, F_, ('trim',)); m.cut(rq(.62, .74, .56, .64), 'xy', 'dark', 1.6, 9, F_, ('paint',)); m.cut(rq(.65, .71, .575, .625), 'xy', 'white', 1.6, 9, F_, ('dark',))
    lights_rear(c, [(.62, .86), (1.0, .86), (1.0, 1.10), (.62, 1.09)], -2.0, [(rq(.64, 1.0, .985, 1.08), 'tail'), (rq(.75, 1.0, .875, .97), 'tail'), (rq(.69, .74, .875, .97), 'turnR'), (rq(.64, .68, .875, .97), 'white')]); plate_dark(c, .92, -1, .30, .08); m.cut(rq(0, 1, .3, .58), 'xy', 'trim', -9, -1.75, (0, 0, -1, .1), ('paint',)); m.cut(rq(.62, .76, .50, .53), 'xy', 'tail2', -9, -1.75, R_, ('trim',)); m.cut(rq(0, .42, 1.02, 1.04), 'xy', 'chrome', -9, -1.75, R_, ('paint',))
    c.line([(0, .62), (.60, .62), (.62, .86)], ax='xy', face=R_, lo=-9, hi=-1.75); m.cut(rq(0, .14, 1.60, 1.615), 'xy', 'tail', -9, -1.5, None, ('rubber', 'paint'))
    x = c.side(-.7)[0]; m.box('trim', x - .05, 1.735, -.75, .035, .03, 1.9, .008); [m.box('trim', x - .05, 1.70, u, .03, .06, .1) for u in (.18, -.75, -1.68)]
    mirror_arm(c, .72, 1.16, 1.15); handle(c, -.16, .93); handle(c, -1.06, .955); wiper(c, .55, .0, 1.20, 1)
    return c.done(), dict(L=2.38, w=1.92, h=1.76, wheels=[[.805, 1.42], [.805, -1.38]], r=r, wheel='alloy', pf=[.60, c.front(0, .60) + .012], pr=[.92, c.front(0, .92, -1) - .012]), None

def van():  # маршрутка
    L = (2.62, -2.58); wh = (1.78, -1.62); r = .335
    T = curve([(2.62, .92), (2.48, 1.04), (2.05, 1.20)], [(2.05, 1.20), (1.7, 1.55), (1.32, 1.93), (1.05, 2.10), (.5, 2.20), (-1.5, 2.21), (-2.3, 2.17), (-2.42, 2.13)], [(-2.42, 2.13), (-2.52, 1.7), (-2.56, 1.2), (-2.58, 1.0)])
    S = curve([(2.62, .82), (2.4, .98), (2.0, 1.10), (1.3, 1.16), (-2.3, 1.18), (-2.58, .95)]); W = curve([(2.62, .82), (2.4, .915), (2.0, .965), (1.2, .98), (-2.0, .98), (-2.4, .965), (-2.58, .92)]); B = curve([(2.62, .30), (2.4, .25), (1, .25), (-2.1, .27), (-2.58, .36)])
    Car.hood = staticmethod(lambda u: 1.20 if u < 2.05 else T(u))
    c = Car(T, S, W, B, L, wh, r, tumble=.13, bow=.16, rear_bow=.04, flare=.018, crown=.09, roof=(1.05, -2.2), hoodx=.85, step=.16, nose=pchip([(.25, .0), (.45, .05), (.65, .03), (.85, -.03), (1.2, -.03)])); m = c.m
    c.arches(.05); c.dlo(1.78, 1.02, .04, .17, n=6); c.dlo(.90, -2.36, .04, .20, [(-.14, .06), (-1.26, .06)]); c.glass(1.22, 1.96, .84, .745, 1.0, 2.4); c.glass(1.24, 1.92, .80, .74, -9, -2.2, -1); s0 = .32
    c.line([(1.62, 1.14), (1.40, .85), (1.36, .5), (1.30, s0)]); c.line([(.96, 2.04), (.96, s0)]); c.line([(-.20, 2.06), (-.20, s0)]); c.line([(.96, s0), (-.20, s0)]); c.line([(.96, 2.05), (-1.4, 2.06)]); c.line([(-.2, 1.10), (-1.42, 1.10)], .02, mat='trim'); c.line([(.72, 2.42), (.82, 2.02)], ax='xu', face=(0, .8, 0, .2), lo=.8)
    lights_front(c, [(.52, .66), (.80, .68), (1.0, .76), (1.0, .98), (.80, .95), (.55, .80)], 1.95, [[(.60, .69), (.70, .695), (.70, .84), (.60, .79)], [(.72, .70), (.82, .72), (.82, .92), (.72, .86)]], None, [[(.85, .75), (1.0, .79), (1.0, .94), (.85, .925)]])
    m.cut([(0, .68), (.42, .68), (.47, .79), (0, .81)], 'xy', 'dark', 1.7, 9, F_, ('paint',)); bars(c, .69, .80, .44, 3, 'chrome', .012, .008); m.cut(rq(0, 1, .27, .52), 'xy', 'trim', 2.1, 9, (0, 0, 1, .1), ('paint',)); m.cut([(0, .36), (.5, .36), (.54, .46), (0, .47)], 'xy', 'dark', 1.7, 9, F_, ('trim',)); m.cut(rq(.64, .74, .38, .45), 'xy', 'white', 1.7, 9, F_, ('trim',))
    lights_rear(c, rq(.78, 1.0, .80, 1.42), -2.4, [(rq(.80, 1.0, 1.20, 1.40), 'tail'), (rq(.80, 1.0, 1.02, 1.18), 'turnR'), (rq(.80, 1.0, .92, 1.0), 'white'), (rq(.80, 1.0, .82, .90), 'tail')]); plate_dark(c, .78, -1, .30, .08); m.cut(rq(0, 1, .3, .56), 'xy', 'trim', -9, -2.3, (0, 0, -1, .1), ('paint',)); c.line([(0, 1.98), (0, .56)], ax='xy', face=R_, lo=-9, hi=-2, w=.012); c.line([(0, .575), (.76, .575), (.77, 2.0)], ax='xy', face=R_, lo=-9, hi=-2)
    m.box('board', 0, 1.80, c.front(0, 1.80) + .0, .5, .12, .02) if 0 else None; mirror_arm(c, 1.55, 1.30, 1.35); handle(c, 1.06, 1.0, 'trim'); handle(c, .80, 1.0, 'trim'); wiper(c, .62, .0, 1.24, 1)
    m.box('paint', 0, 2.235, -.6, .9, .10, .8, .04) ; return c.done(), dict(L=2.66, w=2.0, h=2.29, wheels=[[.86, 1.78], [.86, -1.62]], r=r, wheel='steel', pf=[.56, c.front(0, .56) + .012], pr=[.78, c.front(0, .78, -1) - .012]), None

def truck():  # грузовичок с тентом
    L = (3.0, 1.42); wh = (2.15,); r = .39
    T = curve([(3.0, 1.18), (2.94, 1.24)], [(2.94, 1.24), (2.78, 1.62), (2.58, 1.98), (2.40, 2.12), (2.1, 2.18), (1.6, 2.17), (1.42, 2.12)]); S = curve([(3.0, 1.08), (2.8, 1.14), (2.3, 1.18), (1.42, 1.18)]); W = curve([(3.0, .90), (2.85, .955), (2.5, .98), (1.42, .98)]); B = curve([(3.0, .42), (2.8, .38), (1.42, .40)])
    Car.hood = staticmethod(lambda u: 1.24 if u < 2.94 else T(u))
    c = Car(T, S, W, B, L, wh, r, tumble=.13, bow=.09, rear_bow=0, flare=.02, crown=.08, roof=(2.4, 1.5), hoodx=.9, step=.12, nose=pchip([(.4, .03), (.7, .03), (1.0, .0), (1.2, -.01)])); m = c.m
    c.arches(.06, .34); c.dlo(2.72, 1.62, .05, .16, n=6); c.glass(1.25, 2.00, .83, .755, 2.0, 3.0); c.line([(2.70, 1.15), (2.66, .92), (2.62, .8)]); c.line([(1.56, 2.0), (1.56, .5)]); m.cut(rq(0, .6, 1.4, 1.95), 'xy', 'glass', 1.3, 1.5, R_, ('paint',))
    lights_front(c, [(.56, .74), (1.0, .76), (1.0, .96), (.58, .94)], 2.6, [rq(.61, .74, .765, .915)], None, [rq(.77, 1.0, .79, .92)]); m.cut([(0, .78), (.50, .78), (.53, .92), (0, .93)], 'xy', 'dark', 2.5, 9, F_, ('paint',)); bars(c, .79, .92, .5, 3, 'chrome', .014, .01); m.cut(rq(0, 1, .40, .66), 'xy', 'trim', 2.62, 9, (0, 0, 1, .1), ('paint',)); m.cut(rq(.62, .76, .50, .59), 'xy', 'white', 2.5, 9, F_, ('trim',)); m.cut(rq(0, .5, .44, .50), 'xy', 'dark', 2.5, 9, F_, ('trim',))
    mirror_arm(c, 2.62, 1.42, 1.5); handle(c, 1.72, 1.06, 'trim'); wiper(c, .60, .0, 1.27, 1); m.smooth(35)
    b = Mesh(); b.box('trim', .38, .60, -.75, .1, .2, 4.4); b.box('wood', 0, .80, -.86, 2.08, .10, 4.12, .02); b.box('steel', 1.03, .97, -.86, .03, .26, 4.1); b.box('steel', 0, .97, -2.90, 2.06, .26, .03); b.box('tent', 0, 1.80, -.86, 2.05, 1.42, 4.08, .09)
    for u in (1.1, .1, -.9, -1.9, -2.8): b.box('tent2', 0, 1.80, u, 2.07, 1.44, .035, .09)
    b.box('dark', .80, .55, -.2, .4, .34, .9, .03); b.box('trim', .85, .70, -1.75, .32, .06, 1.1, .02); b.box('trim', 0, .52, -2.92, 1.9, .12, .06); b.box('tail', .84, .60, -2.965, .16, .12, .03); b.box('turnR', .68, .60, -2.965, .13, .12, .03); b.box('white', .56, .60, -2.965, .09, .12, .03); b.smooth(35); b.F = [f for f in b.F if f[0][:, 0].mean() > -1e-4]
    m.F += b.F; m.mirror(); return m, dict(L=3.04, w=2.1, h=2.54, wheels=[[.80, 2.15, .39], [.79, -1.75, .39], [.55, -1.75, .39]], r=r, wheel='steel', pf=[.56, c.front(0, .56) + .012], pr=[.62, -2.99]), None

def bus():
    L = (5.62, -5.60); wh = (3.35, -2.75); r = .48
    T = curve([(5.62, 2.86), (5.45, 2.98), (5.0, 3.02), (-5.2, 3.02), (-5.5, 2.98), (-5.60, 2.9)]); S = curve([(5.62, 1.26), (5.3, 1.28), (-5.60, 1.28)]); W = curve([(5.62, 1.13), (5.4, 1.21), (5.0, 1.245), (-5.0, 1.245), (-5.4, 1.225), (-5.60, 1.17)]); B = curve([(5.62, .36), (5.3, .32), (-5.2, .32), (-5.60, .42)])
    Car.hood = None; c = Car(T, S, W, B, L, wh, r, tumble=.035, bow=.16, rear_bow=.05, flare=0, crown=.10, roof=(5.2, -5.2), step=.55, R=.09, nose=pchip([(.3, .04), (.8, .05), (1.3, .0), (2.2, -.10), (3.0, -.26)])); m = c.m; c.arches(.06, .4)
    # боковое остекление: тёмная лента, стёкла, двери справа (правый борт отличается — двери добавляются отдельно)
    c.dlo(4.95, -5.05, -.02, .34, [(u, .07) for u in (3.62, 2.30, .98, -.34, -1.66, -2.98, -4.2)], n=10); c.line([(5.1, .62), (-5.3, .62)], .012); c.line([(5.0, 1.12), (-5.2, 1.12)], .05, mat='white')
    for u in (2.55, 1.2, -.3, -1.8, -3.6, -4.6): c.line([(u, 1.09), (u, .36)], .008)
    m.cut([(0, 1.12), (1.06, 1.12), (1.10, 1.3), (1.05, 2.42), (0, 2.46)], 'xy', 'rubber', 4.5, 9, (0, 0, 1, .3), ('paint',)); m.cut([(0, 1.17), (1.02, 1.17), (1.05, 1.3), (1.0, 2.38), (0, 2.42)], 'xy', 'glass', 4.5, 9, (0, 0, 1, .3), ('rubber',)); m.cut(rq(0, .98, 2.50, 2.80), 'xy', 'rubber', 4.5, 9, (0, 0, 1, .2), ('paint',))
    lights_front(c, [(.66, .72), (1.2, .74), (1.2, .96), (.70, .94)], 5.0, [rq(.74, .86, .76, .91), rq(.89, 1.0, .765, .91)], [rq(.70, 1.0, .728, .742)], [rq(1.03, 1.2, .78, .92)]); m.cut(rq(0, .56, .74, .92), 'xy', 'dark', 4.5, 9, F_, ('paint',)); bars(c, .75, .91, .55, 4, 'trim', .015, .008); m.cut(rq(0, 1.2, .36, .60), 'xy', 'trim', 5.1, 9, (0, 0, 1, .1), ('paint',)); m.cut(rq(.8, .94, .44, .54), 'xy', 'white', 4.5, 9, F_, ('trim',))
    m.cut([(0, 1.75), (.92, 1.75), (.90, 2.5), (0, 2.55)], 'xy', 'glass', -9, -5, R_, ('paint',)); lights_rear(c, rq(.94, 1.1, .85, 1.75), -5.3, [(rq(.955, 1.085, 1.48, 1.72), 'tail'), (rq(.955, 1.085, 1.24, 1.45), 'turnR'), (rq(.955, 1.085, 1.06, 1.21), 'white'), (rq(.955, 1.085, .88, 1.03), 'tail')]); m.cut(rq(0, .75, .95, 1.55), 'xy', 'trim', -9, -5, R_, ('paint',)); [m.cut(rq(0, .72, 1.0 + i * .09, 1.04 + i * .09), 'xy', 'dark', -9, -5, R_, ('trim',)) for i in range(6)]; m.cut(rq(0, 1.2, .4, .66), 'xy', 'trim', -9, -5.2, (0, 0, -1, .1), ('paint',))
    wiper(c, .75, .0, 1.2, 1); s_ = len(m.F); m.smooth(35); m.mirror(); z = c.front(0, 2.65) + .012
    m.cut(rq(-.7, .7, 2.57, 2.74), 'xy', 'board', 4.5, 9, (0, 0, 1, .2), ('rubber',)); D = []
    for a in (4.86, .92):  # двустворчатые двери на правом борту
        w = 1.24; m.cut([(a, .40), (a - w, .40), (a - w, 2.50), (a, 2.50)], 'uy', 'rubber', .6, 9, (1, 0, 0, .3)); [m.cut([(b, .50), (b - w / 2 + .09, .50), (b - w / 2 + .09, 2.42), (b, 2.42)], 'uy', 'glass', .6, 9, (1, 0, 0, .3), ('rubber',)) for b in (a - .05, a - w / 2 - .04)]
    b = Mesh(); b.box('white', 0, 3.08, -.8, 1.7, .22, 2.9, .07); b.box('white', 0, 3.06, 2.9, 1.5, .16, 1.4, .06)
    for sx in (-1, 1): b.box('trim', sx * 1.33, 2.42, 5.42, .04, .04, .32); b.box('trim', sx * 1.38, 2.16, 5.56, .17, .42, .1, .03); b.box('mirror', sx * 1.38, 2.16, 5.507, .14, .38, .004)
    b.smooth(35); m.F += b.F
    return m, dict(L=5.72, w=2.55, h=3.2, wheels=[[1.07, 3.35], [1.07, -2.75]], r=r, wheel='steel', pf=[.54, c.front(0, .54) + .012], pr=[.78, c.front(0, .78, -1) - .012]), None


disc = lambda x, y, a, b=None, n=20, t=0: [(x + a * math.cos(k) * math.cos(t) - (b or a) * math.sin(k) * math.sin(t), y + a * math.cos(k) * math.sin(t) + (b or a) * math.sin(k) * math.cos(t)) for k in (2 * PI * i / n for i in range(n))]
def bumper(c, y, h, sg, mat, x=.79, push=.05, wrap=.42, ends=None):  # отдельный бампер, огибающий угол
    m = c.m; X = [x * k / 6 for k in range(7)]; P = [(v, c.front(v, y, sg) + sg * push) for v in X]; e = c.L[0 if sg > 0 else 1]; P += [(c.W(e - sg * .12) + push * .8, P[-1][1] - sg * .07), (c.W(e - sg * wrap) + push * .6, e - sg * wrap)]; q = (h / 2, h * .28, -h * .28, -h / 2); d = (.022, 0, 0, .022)
    for (x0, u0), (x1, u1) in zip(P, P[1:]):
        t = np.array([x1 - x0, u1 - u0]); t /= np.linalg.norm(t); n = np.array([-t[1], t[0]]) * (1 if sg > 0 else -1)
        if n @ np.array([.3, sg]) < 0: n = -n
        i = len(m.F)
        for k in range(3):
            A = [(x0 - n[0] * d[k], y + q[k], u0 - n[1] * d[k]), (x1 - n[0] * d[k], y + q[k], u1 - n[1] * d[k]), (x1 - n[0] * d[k + 1], y + q[k + 1], u1 - n[1] * d[k + 1]), (x0 - n[0] * d[k + 1], y + q[k + 1], u0 - n[1] * d[k + 1])]; m.add(A, ends if ends and k == 1 else mat)
        for yy in (q[0], q[3]): m.add([(x0 - n[0] * .022, y + yy, u0 - n[1] * .022), (x1 - n[0] * .022, y + yy, u1 - n[1] * .022), (x1 - n[0] * .09, y + yy, u1 - n[1] * .09), (x0 - n[0] * .09, y + yy, u0 - n[1] * .09)], mat)
        m.fix(i, ((x0 + x1) / 2 - n[0] * .3, y, (u0 + u1) / 2 - n[1] * .3))
def belt(c, a, b, dy=.035, w=.014, mat='chrome'):  # блестящая полоса под стёклами
    n = 9; U = [a + (b - a) * i / n for i in range(n + 1)]; c.line([(u, c.S(u) + dy) for u in U], w, mat=mat, over=('paint', 'rubber'))
def chromes(c, y, a, b, w=.014, mat='chrome'): c.line([(a, y), (b, y)], w, mat=mat)
def grille(c, P, n, mat='chrome', frame=.022, u=1.4, vert=0, bar=.007):  # решётка в рамке
    C = np.mean(P, 0); c.m.cut(P, 'xy', 'chrome', u, 9, F_, ('paint',)); Q = [(0 if p[0] < 1e-6 else p[0] - frame, p[1] + (frame if p[1] < C[1] else -frame)) for p in P]; c.m.cut(Q, 'xy', 'dark', u, 9, None, ('chrome',)); ys = [p[1] for p in Q]; xs = max(p[0] for p in Q); bars(c, min(ys) + .004, max(ys) - .004, xs * .96, n, mat, bar, .004)
    for i in range(vert): x = xs * (i + .5) / vert * .97; c.m.box(mat, x, (min(ys) + max(ys)) / 2, c.front(x, (min(ys) + max(ys)) / 2) + .004, .006, max(ys) - min(ys), .01)

def vaz(k):  # «шестёрка» и «семёрка»: один кузов, разные перед, фонари и отделка
    six = k == 6; L = (2.075, -2.075); wh = (1.232, -1.192); r = .29
    T = curve([(2.075, .845), (2.02, .872), (1.6, .915), (.97, .965)], [(.97, .965), (.74, 1.13), (.46, 1.335), (.34, 1.385), (0, 1.43), (-.4, 1.436), (-.78, 1.40), (-.90, 1.355), (-1.10, 1.19), (-1.30, 1.005)], [(-1.30, 1.005), (-1.6, .985), (-1.98, .955), (-2.075, .925)])
    S = curve([(2.075, .80), (1.9, .835), (1.4, .87), (.9, .90), (-.9, .92), (-1.5, .92), (-2.075, .885)]); W = curve([(2.075, .765), (1.95, .79), (1.5, .803), (0, .806), (-1.4, .80), (-1.9, .785), (-2.075, .755)]); B = curve([(2.075, .33), (1.9, .27), (1.0, .235), (-1.5, .24), (-1.95, .30), (-2.075, .35)])
    Car.hood = staticmethod(lambda u: .965 + (.97 - u) * .018 if -1.30 < u < .97 else T(u))
    c = Car(T, S, W, B, L, wh, r, tumble=.27, bow=.035, flare=.014, R=.028, rear_bow=.03, hoodx=.9, crown=.045, nose=pchip([(.3, -.05), (.42, -.01), (.52, .0), (.8, .0), (.9, -.02)]), tail=pchip([(.3, .04), (.5, .0), (.9, .0), (1.0, .02)])); m = c.m
    c.arches(.05); c.dlo(.80, -1.13, .045, .055, [(-.24, .06), (-.93, .035)]); c.glass(.985, 1.375, .69, .535, .05, 1.2); c.glass(1.025, 1.355, .645, .525, -1.6, -.6, -1); s0 = .275
    c.line([(.77, .88), (.77, .45), (.70, s0)]); c.line([(-.24, .90), (-.24, s0)]); c.line([(-1.08, .91), (-1.02, .70), (-.86, .56), (-.84, s0)]); c.line([(.70, s0), (-.84, s0)]); c.line([(.665, 2.0), (.69, .98)], ax='xu', face=(0, 1, 0, .35), lo=.5); c.line([(.66, -1.36), (.655, -2.03)], ax='xu', face=(0, 1, 0, .4), lo=.8)
    belt(c, .82, -1.2, .03); chromes(c, .655 if six else .60, 1.0, -.92, .022 if six else .04, 'chrome' if six else 'trim'); chromes(c, .655 if six else .60, 1.98, 1.50, .022 if six else .04, 'chrome' if six else 'trim'); chromes(c, .655 if six else .60, -1.48, -1.98, .022 if six else .04, 'chrome' if six else 'trim')
    m.cut(disc(1.60, .72, .028), 'uy', 'side', .5, 9, (1, 0, 0, .4), ('paint',)); m.box('dark', c.side(-1.16)[0] + .075, 1.12, -1.13, .012, .10, .07) if 0 else None
    if six:  # четыре круглые фары в чёрной панели с блестящей рамкой
        m.cut(rq(0, .735, .575, .805), 'xy', 'chrome', 1.7, 9, F_, ('paint',)); m.cut(rq(0, .722, .588, .792), 'xy', 'black', 1.7, 9, None, ('chrome',)); bars(c, .60, .78, .355, 7, 'trim', .009, .006); m.box('chrome', 0, .69, c.front(0, .69) + .012, .70, .012, .008)
        for x in (.45, .635): m.cut(disc(x, .69, .093), 'xy', 'chrome', 1.7, 9, None, ('black',)); m.cut(disc(x, .69, .081), 'xy', 'housing', 1.7, 9, None, ('chrome',)); m.cut(disc(x, .69, .074), 'xy', 'lens', 1.7, 9, None, ('housing',))
        for u in (0, .10, .20, .30): m.box('trim', u, .69, c.front(u, .69) + .006, .007, .18, .008)
        m.cut(rq(.48, .70, .385, .43), 'xy', 'turnR', 1.7, 9, F_, ('paint', 'floor')); lights_rear(c, rq(.36, .735, .665, .795), -1.9, [(rq(.60, .725, .675, .785), 'turnR'), (rq(.475, .59, .675, .785), 'tail'), (rq(.37, .465, .675, .785), 'white')]); m.cut(rq(0, .74, .81, .822), 'xy', 'chrome', -9, -1.9, R_, ('paint',))
    else:  # прямоугольные фары, высокая блестящая решётка
        grille(c, rq(0, .30, .565, .845), 5, 'chrome', .02, 1.7, 9, .006); m.cut(rq(.325, .745, .605, .80), 'xy', 'black', 1.7, 9, F_, ('paint',)); m.cut(rq(.335, .625, .615, .79), 'xy', 'housing', 1.7, 9, None, ('black',)); m.cut(rq(.35, .61, .628, .778), 'xy', 'lens', 1.7, 9, None, ('housing',)); m.cut(rq(.64, .742, .615, .79), 'xy', 'turnR', 1.7, 9, None, ('black',)); m.cut([(1.92, .615), (2.06, .615), (2.06, .79), (1.92, .79)], 'uy', 'turnR', .5, 9, (1, 0, 0, .35), ('paint',))
        lights_rear(c, rq(.37, .745, .60, .82), -1.9, [(rq(.62, .735, .61, .81), 'turnR'), (rq(.49, .61, .715, .81), 'tail'), (rq(.49, .61, .61, .705), 'tail'), (rq(.38, .48, .61, .705), 'white'), (rq(.38, .48, .715, .81), 'tail')])
    bumper(c, .475, .115 if six else .13, 1, 'chrome', .70, .055, .40, None if six else 'black'); bumper(c, .485, .115 if six else .13, -1, 'chrome', .70, .055, .42, None if six else 'black')
    if six:
        for sg in (1, -1): m.box('trim', .34, .475, c.front(.34, .475, sg) + sg * .075, .055, .17, .05, .012)
    plate_dark(c, .73 if six else .71, -1, .28, .075); mirror_arm(c, .62, .965, .72); handle(c, -.10, .80, 'chrome'); handle(c, -.80, .81, 'chrome'); wiper(c, .5, .0, .99, 1); m.box('steel', .48, .245, -2.02, .04, .04, .2, .012)
    U = [.30 - i * .13 for i in range(10)]; i0 = len(m.F)
    for a, b in zip(U, U[1:]):  # водосток над дверями
        (x0, y0), (x1, y1) = c.side(a), c.side(b); m.add([(x0 + .004, y0 - .020, a), (x0 + .012, y0 - .006, a), (x1 + .012, y1 - .006, b), (x1 + .004, y1 - .020, b)], 'chrome'); m.fix(len(m.F) - 1, (0, 1.2, (a + b) / 2))
    pf = [.475, c.front(0, .475) + .072]; pr = [.735, c.front(0, .735, -1) - .012]
    return c, dict(L=2.13, w=1.62, h=1.44, wheels=[[.67, 1.232], [.67, -1.192]], r=r, wheel='rim', pf=pf, pr=pr), dict(cowl=(.96, .955), style='vaz6' if six else 'vaz7'), 'cap'

def w124():
    L = (2.37, -2.37); wh = (1.42, -1.38); r = .317
    T = curve([(2.37, .80), (2.30, .835), (1.9, .885), (1.06, .955)], [(1.06, .955), (.80, 1.13), (.47, 1.335), (.28, 1.40), (0, 1.438), (-.5, 1.446), (-.92, 1.41), (-1.08, 1.35), (-1.32, 1.17), (-1.55, 1.02)], [(-1.55, 1.02), (-1.9, 1.005), (-2.28, .985), (-2.37, .95)])
    S = curve([(2.37, .745), (2.1, .80), (1.6, .845), (1.0, .88), (-1.0, .925), (-1.7, .935), (-2.37, .90)]); W = curve([(2.37, .79), (2.2, .835), (1.8, .862), (0, .87), (-1.4, .865), (-2.0, .84), (-2.37, .775)]); B = curve([(2.37, .27), (2.15, .215), (1.0, .2), (-1.7, .2), (-2.15, .25), (-2.37, .31)])
    Car.hood = staticmethod(lambda u: .955 + (1.06 - u) * .026 if -1.55 < u < 1.06 else T(u))
    c = Car(T, S, W, B, L, wh, r, tumble=.30, bow=.075, flare=.016, R=.035, rear_bow=.055, hoodx=.9, crown=.05, nose=pchip([(.2, -.03), (.34, .045), (.50, .045), (.56, .0), (.72, -.03), (.85, -.07)]), tail=pchip([(.2, .03), (.36, -.035), (.52, -.035), (.58, .0), (1.0, .03)])); m = c.m
    c.arches(.045); c.dlo(.87, -1.36, .045, .055, [(-.31, .07), (-1.06, .04)]); c.glass(.97, 1.385, .735, .565, .05, 1.3); c.glass(1.045, 1.375, .69, .555, -1.8, -.6, -1); s0 = .245
    c.line([(.83, .86), (.83, s0)]); c.line([(-.31, .90), (-.31, s0)]); c.line([(-1.25, .92), (-1.17, .74), (-.97, .63), (-.94, s0)]); c.line([(.83, s0), (-.94, s0)]); c.line([(.70, 2.18), (.745, .98)], ax='xu', face=(0, 1, 0, .35), lo=.5); c.line([(.71, -1.60), (.69, -2.31)], ax='xu', face=(0, 1, 0, .4), lo=.8)
    belt(c, .88, -1.42, .028, .012)
    for a, b in ((1.98, 1.06), (.82, -.30), (-.32, -.93), (-1.75, -2.02)): m.cut([(a, s0 + .01), (b, s0 + .01), (b, .555), (a, .555)], 'uy', 'dash2', .5, 9, (1, 0, 0, .3), ('paint',)); m.cut([(a, .54), (b, .54), (b, .552), (a, .552)], 'uy', 'chrome', .5, 9, (1, 0, 0, .3), ('dash2',))  # накладки низа дверей
    grille(c, [(0, .565), (.265, .565), (.30, .80), (0, .805)], 6, 'steel', .022, 1.9, 1, .007); m.box('chrome', 0, .69, c.front(0, .69) + .008, .014, .22, .01)
    lights_front(c, [(.325, .575), (1.0, .575), (1.0, .74), (.355, .745)], 1.95, [rq(.36, .485, .59, .73, .005), rq(.50, .655, .59, .73)], None, [rq(.672, 1.0, .588, .732)])
    m.cut(rq(0, 1, .375, .545), 'xy', 'dash2', 2.05, 9, (0, 0, 1, .15), ('paint',)); m.cut(rq(0, 1, .53, .545), 'xy', 'chrome', 2.05, 9, (0, 0, 1, .15), ('dash2',)); m.cut(rq(0, .52, .27, .36), 'xy', 'dark', 1.9, 9, F_, ('paint',)); bars(c, .28, .355, .5, 2, 'trim', .012, .004); m.cut(rq(.58, .72, .28, .355), 'xy', 'white', 1.9, 9, F_, ('paint',)); m.cut(rq(0, 1, .375, .545), 'xy', 'dash2', -9, -2.0, (0, 0, -1, .15), ('paint',)); m.cut(rq(0, 1, .53, .545), 'xy', 'chrome', -9, -2.0, (0, 0, -1, .15), ('dash2',))
    lights_rear(c, [(.445, .63), (1.0, .63), (1.0, .865), (.49, .865)], -2.02, [(rq(.655, 1.0, .755, .855), 'turnR'), (rq(.655, 1.0, .64, .745), 'tail'), (rq(.505, .645, .755, .855), 'tail'), (rq(.475, .645, .64, .745), 'white')]); plate_dark(c, .745, -1, .32, .085); c.line([(0, .60), (.70, .60)], ax='xy', face=R_, lo=-9, hi=-1.9)
    mirror_arm(c, .74, .975, .92); handle(c, -.17, .79); handle(c, -.92, .80); wiper(c, .1, .1, .99, 1); m.box('steel', .50, .24, -2.24, .05, .05, .22, .012)
    return c, dict(L=2.42, w=1.77, h=1.45, wheels=[[.755, 1.42], [.755, -1.38]], r=r, wheel='rim', pf=[.46, c.front(0, .46) + .012], pr=[.745, c.front(0, .745, -1) - .012]), dict(cowl=(1.05, .945), style='w124'), 'holes'

def w210():
    L = (2.40, -2.418); wh = (1.436, -1.396); r = .322
    T = curve([(2.40, .67), (2.30, .745), (2.0, .835), (1.6, .905), (1.10, .965)], [(1.10, .965), (.80, 1.155), (.46, 1.335), (.18, 1.41), (-.3, 1.43), (-.78, 1.405), (-1.10, 1.32), (-1.42, 1.16), (-1.68, 1.035)], [(-1.68, 1.035), (-2.0, 1.02), (-2.3, .985), (-2.418, .93)])
    S = curve([(2.40, .58), (2.1, .72), (1.7, .81), (1.1, .88), (.1, .915), (-1.0, .94), (-1.8, .95), (-2.2, .925), (-2.418, .87)]); W = curve([(2.40, .765), (2.2, .845), (1.8, .885), (1.0, .897), (-1.3, .899), (-1.9, .87), (-2.2, .835), (-2.418, .77)]); B = curve([(2.40, .25), (2.15, .195), (1.0, .185), (-1.8, .185), (-2.2, .235), (-2.418, .30)])
    Car.hood = staticmethod(lambda u: .965 + (1.10 - u) * .026 if -1.68 < u < 1.10 else T(u))
    c = Car(T, S, W, B, L, wh, r, tumble=.35, bow=.17, flare=.02, rear_bow=.095, crown=.055, nose=pchip([(.2, .0), (.40, .05), (.56, .03), (.70, -.06), (.9, -.08)]), tail=pchip([(.2, .03), (.44, -.045), (.60, -.035), (.8, .0), (1.05, .015)])); m = c.m
    c.arches(.045); c.dlo(.90, -1.46, .045, .058, [(-.33, .075), (-1.12, .045)]); c.glass(.98, 1.385, .755, .565, .05, 1.35); c.glass(1.055, 1.365, .70, .545, -1.95, -.7, -1); s0 = .235
    c.line([(.85, .87), (.89, .60), (.87, s0 + .05), (.79, s0)]); c.line([(-.33, .92), (-.33, s0)]); c.line([(-1.33, .94), (-1.22, .79), (-1.01, .69), (-.95, .5), (-.94, s0)]); c.line([(.79, s0), (-.94, s0)]); c.line([(.60, 2.18), (.735, 1.6), (.775, 1.0)], ax='xu', face=(0, 1, 0, .3), lo=.5); c.line([(.70, -1.74), (.70, -2.32)], ax='xu', face=(0, 1, 0, .4), lo=.8); belt(c, .92, -1.5, .03, .011)
    for a, b in ((2.02, 1.02), (.86, -.32), (-.34, -.94), (-1.8, -2.1)): m.cut([(a, .485), (b, .485), (b, .545), (a, .545)], 'uy', 'chrome', .5, 9, (1, 0, 0, .3), ('paint',)); m.cut([(a, .485), (b, .485), (b, .533), (a, .533)], 'uy', 'paint', .5, 9, (1, 0, 0, .3), ('chrome',))
    for x, y, a, b, t in ((.655, .655, .118, .105, .32), (.425, .60, .098, .083, .22)):  # четыре овальные фары
        m.cut(disc(x, y, a, b, 26, t), 'xy', 'seam', 1.7, 9, None, ('paint',)); m.cut(disc(x, y, a - .008, b - .008, 26, t), 'xy', 'housing', 1.7, 9, None, ('seam',)); m.cut(disc(x, y, a - .03, b - .028, 22, t), 'xy', 'lens', 1.7, 9, None, ('housing',))
    m.cut([(.79, .60), (1.0, .66), (1.0, .735), (.80, .715)], 'xy', 'turnR', 1.7, 9, F_, ('paint',)); grille(c, [(0, .565), (.20, .565), (.295, .715), (0, .73)], 5, 'steel', .02, 1.8, 1, .006)
    m.cut([(0, .285), (.46, .285), (.52, .385), (0, .40)], 'xy', 'dark', 1.6, 9, F_, ('paint',)); bars(c, .29, .39, .47, 3, 'trim', .012, .005); m.cut(disc(.65, .345, .055, .042), 'xy', 'dark', 1.6, 9, F_, ('paint',)); m.cut(disc(.65, .345, .042, .032), 'xy', 'white', 1.6, 9, F_, ('dark',)); m.cut(rq(0, .95, .492, .503), 'xy', 'chrome', 1.7, 9, (0, 0, 1, .1), ('paint',))
    lights_rear(c, [(.47, .675), (1.0, .70), (1.0, .90), (.78, .905), (.52, .855)], -1.98, [([(.55, .79), (1.0, .805), (1.0, .885), (.78, .89), (.56, .845)], 'tail'), (rq(.74, 1.0, .72, .79, 0, .005), 'turnR'), (rq(.62, .73, .70, .775), 'white'), (rq(.50, .61, .695, .77), 'tail')]); plate_dark(c, .755, -1, .31, .08); m.cut(rq(0, .44, .855, .872), 'xy', 'chrome', -9, -2, R_, ('paint',)); c.line([(0, .60), (.64, .60), (.68, .67)], ax='xy', face=R_, lo=-9, hi=-1.9); m.cut(rq(0, .95, .492, .503), 'xy', 'chrome', -9, -1.9, (0, 0, -1, .1), ('paint',)); m.cut([(0, .2), (.70, .2), (.74, .31), (0, .31)], 'xy', 'trim', -9, -1.9, R_)
    mirror_arm(c, .74, 1.0, .98); handle(c, -.18, .79); handle(c, -1.0, .81); wiper(c, .5, .0, 1.0, 1); m.box('steel', .55, .24, -2.28, .08, .05, .2, .015)
    return c, dict(L=2.46, w=1.82, h=1.44, wheels=[[.78, 1.436], [.78, -1.396]], r=r, wheel='rim', pf=[.445, c.front(0, .445) + .012], pr=[.755, c.front(0, .755, -1) - .012]), dict(cowl=(1.08, .95), style='w210'), 'spoke'

def w212():
    L = (2.42, -2.448); wh = (1.457, -1.417); r = .333
    T = curve([(2.42, .745), (2.34, .80), (2.0, .895), (1.5, .965), (1.08, 1.005)], [(1.08, 1.005), (.80, 1.17), (.44, 1.355), (.14, 1.445), (-.3, 1.47), (-.8, 1.44), (-1.18, 1.335), (-1.72, 1.09)], [(-1.72, 1.09), (-2.0, 1.08), (-2.32, 1.055), (-2.448, 1.0)])
    S = curve([(2.42, .64), (2.15, .76), (1.7, .85), (1.1, .915), (.1, .95), (-1.0, .985), (-1.8, 1.0), (-2.2, .975), (-2.448, .91)]); W = curve([(2.42, .81), (2.2, .88), (1.8, .92), (1.0, .925), (-1.3, .927), (-1.9, .905), (-2.2, .865), (-2.448, .81)]); B = curve([(2.42, .24), (2.15, .19), (1.0, .18), (-1.8, .18), (-2.2, .23), (-2.448, .30)])
    Car.hood = staticmethod(lambda u: 1.005 + (1.08 - u) * .03 if -1.72 < u < 1.08 else T(u))
    c = Car(T, S, W, B, L, wh, r, bow=.14, flare=.024, rear_bow=.085, nose=pchip([(.2, .0), (.42, .05), (.60, .03), (.74, -.03), (.9, -.05)]), tail=pchip([(.2, .03), (.45, -.05), (.62, -.045), (.8, .0), (1.0, -.012), (1.1, 0)])); m = c.m
    c.arches(.04); c.dlo(.90, -1.50, .05, .06, [(-.34, .075), (-1.10, .05)]); c.glass(1.015, 1.425, .77, .58, .05, 1.35); c.glass(1.10, 1.40, .71, .55, -1.95, -.6, -1); s0 = .235
    c.line([(.86, .90), (.92, .62), (.90, s0 + .05), (.80, s0)]); c.line([(-.34, .955), (-.34, s0)]); c.line([(-1.40, .98), (-1.25, .82), (-1.04, .74), (-.97, .5), (-.95, s0)]); c.line([(.80, s0), (-.95, s0)]); c.line([(.62, 2.2), (.765, 1.5), (.80, 1.03)], ax='xu', face=(0, 1, 0, .3), lo=.5); c.line([(.70, -1.78), (.71, -2.36)], ax='xu', face=(0, 1, 0, .4), lo=.8); belt(c, .92, -1.56, .032, .013)
    c.line([(1.9, .60), (.9, .665), (-.9, .72), (-1.8, .80)], .006); m.cut([(1.02, .24), (-.98, .24), (-.98, .262), (1.02, .262)], 'uy', 'chrome', .5, 9, (1, 0, 0, .2), ('paint',))
    for P, q in (([(.62, .60), (.88, .655), (.92, .79), (.80, .805), (.635, .74)], .02), ([(.39, .60), (.585, .60), (.60, .735), (.41, .71)], .018)):  # две угловатые фары с каждой стороны
        C = np.mean(P, 0); m.cut(P, 'xy', 'seam', 1.7, 9, None, ('paint',)); m.cut([tuple(C + (np.array(p) - C) * .94) for p in P], 'xy', 'housing', 1.7, 9, None, ('seam',)); m.cut(disc(C[0], C[1] - .004, .06), 'xy', 'chrome', 1.7, 9, None, ('housing',)); m.cut(disc(C[0], C[1] - .004, .052), 'xy', 'lens', 1.7, 9, None, ('chrome',))
    m.cut([(.90, .70), (1.0, .735), (1.0, .79), (.91, .785)], 'xy', 'turnR', 1.7, 9, F_, ('paint',)); grille(c, [(0, .52), (.31, .52), (.365, .60), (.33, .745), (0, .765)], 4, 'chrome', .022, 1.8, 1, .012)
    m.cut([(0, .27), (.40, .27), (.44, .40), (0, .41)], 'xy', 'dark', 1.6, 9, F_, ('paint',)); bars(c, .28, .40, .40, 4, 'trim', .01, .005); m.cut([(.52, .28), (.80, .31), (.78, .42), (.50, .41)], 'xy', 'dark', 1.6, 9, F_, ('paint',)); m.cut(rq(.53, .76, .375, .395, 0, .01), 'xy', 'drl', 1.6, 9, F_, ('dark',))
    lights_rear(c, [(.43, .77), (1.0, .755), (1.0, .945), (.74, .955), (.46, .905)], -2.0, [([(.47, .855), (1.0, .865), (1.0, .93), (.74, .94), (.48, .892)], 'tail'), (rq(.68, 1.0, .77, .80), 'tail'), (rq(.68, 1.0, .81, .85), 'turnR'), (rq(.47, .66, .785, .84), 'white')]); m.cut(rq(0, .42, .865, .882), 'xy', 'chrome', -9, -2, R_, ('paint',)); plate_dark(c, .77, -1, .29, .08); m.cut([(0, .2), (.72, .2), (.76, .34), (0, .34)], 'xy', 'trim', -9, -1.9, R_); c.line([(0, .62), (.64, .62), (.70, .76)], ax='xy', face=R_, lo=-9, hi=-1.9)
    for x in (.52,): m.box('chrome', x, .27, c.front(x, .30, -1) - .0, .17, .055, .03, .015)
    mirror_arm(c, .72, 1.03, 1.0); handle(c, -.18, .83); handle(c, -1.03, .855); wiper(c, .5, .0, 1.04, 1); m.box('dark', 0, 1.485, -.8, .03, .045, .12, .008)
    return c, dict(L=2.49, w=1.88, h=1.48, wheels=[[.80, 1.457], [.80, -1.417]], r=r, wheel='rim', pf=[.45, c.front(0, .45) + .012], pr=[.77, c.front(0, .77, -1) - .012]), dict(cowl=(1.05, .985), style='w212'), 'ten'

# ---------------- салон ----------------
STYLE = dict(  # обивка, вторая обивка, дерево или пластик на панели, руль
    taxi=('seat', 'seat2', 'dash2', 3), hatch=('seat', 'seat2', 'dash2', 3), suv=('leather', 'dash', 'steel', 4), vaz6=('brown', 'brown2', 'walnut', 2), vaz7=('seat', 'carpet', 'dash2', 2), w124=('beige', 'beige2', 'walnut', 4), w210=('leather', 'dash2', 'walnut', 4), w212=('leather', 'dash', 'steel', 3))
def cabin(c, cowl, style, auto=True, ex=None):
    seat, seat2, deco, spokes = STYLE[style]; uc, yc = cowl; old = style.startswith('vaz'); m = Mesh(); Wi = c.W(uc) - .10; ud = uc - (.36 if old else .44); xd = -.35 if old else -.37; yd = yc + (-.02 if old else .005)
    def slab(P, x0, x1, mat):  # профиль (u, y) вытянут поперёк машины
        i = len(m.F); P = [(p[0], p[1]) for p in P]; C = np.mean(P, 0)
        for a, b in zip(P, P[1:] + P[:1]): m.add([(x0, a[1], a[0]), (x1, a[1], a[0]), (x1, b[1], b[0]), (x0, b[1], b[0])], mat)
        for x in (x0, x1): m.add([(x, y, u) for u, y in P], mat)
        m.fix(i, ((x0 + x1) / 2, C[1], C[0]))
    def cushion(x, y, u, w, h, d, tilt, mat, mid=None):  # мягкая подушка: скруглённый ящик под наклоном
        i = len(m.F); m.box(mat, 0, 0, 0, w, h, d, min(h, w) * .28)
        if mid: m.box(mid, 0, h * .06, .0, w * .56, h * .98, d * 1.03, h * .2)
        s, k = math.sin(tilt), math.cos(tilt)
        for j in range(i, len(m.F)): P, N, t = m.F[j]; m.F[j] = (np.array([(p[0] + x, p[1] * k - p[2] * s + y, p[1] * s + p[2] * k + u) for p in P]), None, t)
    slab([(uc + .10, yc + .012), (ud + .10, yd + .01), (ud + .02, yd - .015), (ud, yd - .06), (ud + .05, yd - .20), (ud + .16, yd - .36), (uc + .1, yd - .36)], -Wi, Wi, 'dash')  # панель
    slab([(ud + .004, yd - .07), (ud - .008, yd - .075), (ud + .022, yd - .155), (ud + .04, yd - .15)], -Wi + .02, Wi - .02, deco)
    slab([(uc + .2, .30), (uc + .12, yd - .30), (uc + .16, yd - .3), (uc + .24, .30)], -Wi, Wi, 'carpet'); m.box('carpet', 0, .27 if not style == 'suv' else .42, -.25, 2 * Wi, .03, 2.9)
    cw, ch = (.36, .125) if old else (.34, .12); yb = yd + (.105 if old else .11); m.box('dash', xd, yb + .043, ud + .10, cw + .07, .035, .22, .015); [m.box('dash', xd + q * (cw / 2 + .02), yb, ud + .11, .03, .13, .2, .012) for q in (-1, 1)]; m.box('black', xd, yb - .03, ud + .135, cw + .03, ch + .02, .06)
    dial = [xd, yb - .03, ud + .088, cw, ch, .16]
    ycon = .30 if style != 'suv' else .45  # тоннель и консоль
    slab([(ud + .12, yd - .16), (ud - .02, yd - .20), (ud - .06, ycon + .20), (-.42, ycon + .20), (-.45, ycon - .02), (ud + .12, ycon - .02)] if not old else [(ud + .12, ycon + .14), (-.2, ycon + .12), (-.5, ycon - .02), (ud + .12, ycon - .02)], -.105, .105, 'dash2')
    m.box('dark' if old else 'black', 0, yd - .115, ud + .02, .20, .07, .03, .008); m.box('screen' if style in ('w212', 'taxi', 'hatch', 'suv') else 'trim', 0, yd - .115 if style != 'w212' else yd + .02, ud + .0, .17, .055 if style != 'w212' else .095, .02, .006); [m.box('knob' if old else 'chrome', q, yd - .19, ud + .02, .028, .028, .03, .008) for q in (-.065, 0, .065)]
    for q in ([-.62, -.13, .13, .62] if not old else [-.68, .68]): m.box('black', q * Wi / .82, yd - .045, ud + .012, .10, .05, .03, .012); [m.box('trim', q * Wi / .82, yd - .045 + z, ud - .004, .09, .005, .012) for z in (-.012, .012)]
    m.box('dash2', .40, yd - .23, ud + .055, .40, .11, .03, .01); m.box('chrome', .40, yd - .19, ud + .036, .05, .012, .01)
    seatY = ycon + (.10 if not old else .09); us = ud - .60
    for x in (xd, -xd):  # передние сиденья
        cushion(x, seatY + .05, us + .02, .50, .16, .52, -.10, seat, seat2); cushion(x, seatY + .40, us - .30, .48, .60, .13, .24, seat, seat2); cushion(x, seatY + .80, us - .40, .25, .17, .09, .2, seat); m.box('steel', x, seatY + .70, us - .375, .13, .1, .012)
    ur = max(us - .98, c.L[1] + .95); cushion(0, seatY + .07, ur + .10, 2 * Wi - .12, .18, .50, -.08, seat); cushion(0, seatY + .38, ur - .18, 2 * Wi - .14, .56, .14, .30, seat); [cushion(x, seatY + .41, ur - .12, .46, .44, .07, .30, seat2) for x in (-.36, .36)]
    m.box('dash2', 0, c.S(ur - .4) + .01, ur - .46, 2 * Wi - .1, .02, .42)
    for sx in (-1, 1):  # двери: подлокотник, ручка, карман
        for a, b in ((ud - .02, us - .28), (us - .42, ur + .05)):
            L_ = a - b; um = (a + b) / 2; m.box(seat2 if seat2 != 'carpet' else 'dash2', sx * (Wi + .045), seatY + .16, um, .03, .36, L_, .01); m.box('dash2', sx * (Wi + .01), seatY + .25, um - .04, .07, .045, L_ * .62, .015); m.box('chrome', sx * (Wi + .02), seatY + .36, um + L_ * .28, .015, .02, .10, .005); m.box('dash', sx * (Wi + .02), seatY - .0, um, .04, .10, L_ * .8, .012)
    yt = c.T(uc - .62) - .085; m.box('black', 0, yt, uc - .60, .24, .068, .022, .02); m.box('mirror', 0, yt, uc - .614, .222, .052, .004); m.box('black', 0, yt + .05, uc - .575, .02, .07, .02)
    m.box('dash2', 0, c.T(uc - .74) - .03, uc - .74, .16, .02, .12, .006)  # плафон
    P = [(xd + .10, .055, .10), (xd - .01, .10, .06)] + ([] if auto else [(xd - .13, .055, .06)])
    for x, w, h in P: m.box('rubber', x, .40 if style != 'suv' else .54, uc + .10, w, h if w < .08 else .055, .02, .006); m.box('steel', x, .47 if style != 'suv' else .62, uc + .13, .012, .14, .012)
    m.smooth(38)
    R = .205 if old else .188; h = Mesh(); n, k = 40, 10; t = .0115 if old else .0165; ring = lambda a, b: ((R + t * math.cos(b)) * math.cos(a), (R + t * math.cos(b)) * math.sin(a), t * 1.15 * math.sin(b))
    for i in range(n):
        for j in range(k): h.add([ring(2 * PI * (i + d) / n, 2 * PI * (j + e) / k) for d, e in ((0, 0), (1, 0), (1, 1), (0, 1))], 'leather')
    A = {2: (200, 340), 3: (180, 360, 270), 4: (172, 368, 235, 305)}[spokes]; hub = .055 if old else .075
    for a in A:
        a = math.radians(a); e = np.array([math.cos(a), math.sin(a)]); q = np.array([-e[1], e[0]]); i = len(h.F); w0, w1 = (.022, .013) if old else (.036, .02)
        Q = [(*(e * hub * .7 - q * w0), .03), (*(e * hub * .7 + q * w0), .03), (*(e * (R - .004) + q * w1), .0), (*(e * (R - .004) - q * w1), .0)]; h.add(Q, 'trim'); h.add([(p[0], p[1], p[2] + .012) for p in Q][::-1], 'trim'); h.add([Q[0], Q[3], (Q[3][0], Q[3][1], Q[3][2] + .012), (Q[0][0], Q[0][1], Q[0][2] + .012)], 'trim'); h.add([Q[1], Q[2], (Q[2][0], Q[2][1], Q[2][2] + .012), (Q[1][0], Q[1][1], Q[1][2] + .012)][::-1], 'trim'); h.fix(i, (*(e * R * .5), .02))
    h.ball('trim' if not old else 'black', 0, 0, .02, hub * (1.15 if not old else 1), hub, .035, 20, 10); h.lathe('trim', [(0, .02), (.001, .02)], 6); i = len(h.F); h.box('dash', 0, 0, .16, .05, .05, .26, .015); h.smooth(45)
    tilt = .42; g = Mesh(); H_ = .20 if old else .10; g.box('steel' if old else 'dash2', 0, H_ / 2, 0, .014 if old else .035, H_, .014 if old else .03); g.ball('black' if old else 'leather', 0, H_ + .015, 0, .023, .027, .023); g.ball('carpet', 0, .005, 0, .055, .03, .055)
    if not old and auto: g.box('chrome', 0, H_ - .02, 0, .04, .008, .036, .004)
    g.smooth(45)
    wheel_at = [xd, yd - .035, ud - .13]; lev = [0, ycon + (.13 if old else .20), ud - (.26 if not old else .16)]
    cab = dict(wheel=wheel_at, tilt=tilt, lever=lev, dial=dial, eye=[xd, c.T(us + .05) - (.17 if old else .185), us + .06], style=style)
    r3 = lambda v: [round(float(z), 4) for z in v]; cab = {q: r3(v) if isinstance(v, list) else v for q, v in cab.items()}
    return m, h, g, cab

def rim(kind):  # колёса этих машин; радиус 1, лицом в +x
    m = Mesh(); tall = kind in ('cap', 'holes'); ri = .60 if kind == 'cap' else .635 if tall else .70
    m.lathe('rubber', [(-.33, ri), (-.35, ri + .2), (-.29, .982), (-.1, 1.0), (.1, 1.0), (.29, .982), (.345, .90), (.345, ri + .1), (.30, ri)], 34); m.lathe('rubber', [(.346, .86), (.350, .85), (.350, .80), (.346, .79)], 34)
    if kind == 'cap':
        m.lathe('steel', [(.30, ri), (.315, .585), (.29, .555), (.15, .53), (.12, .44), (.19, .31), (.21, .25)], 30); m.lathe('chrome', [(.20, .25), (.25, .235), (.28, .15), (.285, 0)], 24)
        for k in range(12): a = 2 * PI * k / 12; e = np.array([math.cos(a), math.sin(a)]); t = np.array([-e[1], e[0]]); m.add([(.147, *(e * (.44 + .045 * math.cos(i * PI / 4)) + t * .042 * math.sin(i * PI / 4))) for i in range(8)], 'dark')
    elif kind == 'holes':
        m.lathe('alloy', [(.30, ri), (.33, .625), (.31, .60), (.25, .585), (.235, .50), (.24, .30), (.27, .17), (.275, 0)], 34)
        for k in range(15): a = 2 * PI * k / 15; e = np.array([math.cos(a), math.sin(a)]); t = np.array([-e[1], e[0]]); m.add([(.252, *(e * (.47 + .062 * math.cos(i * PI / 6)) + t * .062 * math.sin(i * PI / 6))) for i in range(12)], 'dark')
    else:
        m.lathe('alloy', [(.30, ri), (.33, ri - .012), (.30, ri - .04), (.1, ri - .06), (-.1, ri - .065)], 34); m.lathe('dark', [(-.02, ri - .06), (-.02, 0)], 20); m.lathe('disc', [(0, .47), (.02, .46), (.02, .2)], 22); n = 8 if kind == 'spoke' else 10
        for k in range(n):
            a = 2 * PI * k / n; e = np.array([math.cos(a), math.sin(a)]); t = np.array([-e[1], e[0]]); w = (.075, .055, .085) if kind == 'spoke' else (.05, .032, .045); q = [[(x, *(e * rr - t * z)), (x, *(e * rr + t * z)), (x - .12, *(e * rr + t * z * 1.4)), (x - .12, *(e * rr - t * z * 1.4))] for rr, x, z in zip((.14, .42, ri - .02), (.23, .27, .28), w)]
            for a0, b0 in zip(q, q[1:]):
                for i, j in ((0, 1), (1, 2), (3, 0)): m.add([a0[i], b0[i], b0[j], a0[j]], 'alloy')
        m.lathe('alloy', [(.12, .22), (.25, .21), (.265, .1), (.265, 0)], 20)
        for k in range(5): a = 2 * PI * k / 5; m.lathe('steel', [(0, 0)] * 2, 3) if 0 else None
    m.smooth(38); return m
NEW = dict(vaz2106=lambda: vaz(6), vaz2107=lambda: vaz(7), w124=w124, w210=w210, w212=w212)
OLD_CAB = dict(sedan=((1.0, .975), 'taxi', True), hatch=((.95, .99), 'hatch', False), suv=((1.02, 1.165), 'suv', True))  # салон прежних машин игрока

# ---------------- колёса ----------------
def wheel(kind):
    m = Mesh(); r = 1.0  # радиус 1, лицом в +x; ширина в долях радиуса
    if kind == 'alloy':
        m.lathe('rubber', [(-.33, .70), (-.34, .90), (-.27, .985), (-.1, 1.0), (.1, 1.0), (.27, .985), (.335, .92), (.34, .82), (.29, .72)], 32); m.lathe('alloy', [(.29, .72), (.31, .705), (.28, .675), (.1, .655), (-.1, .65)], 32); m.lathe('dark', [(-.02, .66), (-.02, 0)], 20); m.lathe('disc', [(.0, .46), (.02, .45), (.02, .2)], 20)
        for k in range(5):
            for d in (-.17, .17):
                a = 2 * PI * k / 5; q = []
                for rr, w, x in ((.14, .055, .22), (.42, .048, .25), (.67, .05, .27)):
                    c0 = a + d * (rr / .67) ** .6 * 1.05; e = np.array([math.cos(c0), math.sin(c0)]); t = np.array([-e[1], e[0]]); q.append([(x, *(e * rr - t * w)), (x, *(e * rr + t * w)), (x - .1, *(e * rr + t * w * 1.3)), (x - .1, *(e * rr - t * w * 1.3))])
                for a0, b0 in zip(q, q[1:]):
                    for i, j in ((0, 1), (1, 2), (3, 0)): m.add([a0[i], b0[i], b0[j], a0[j]], 'alloy')
        m.lathe('alloy', [(.12, .2), (.24, .19), (.25, .1), (.25, 0)], 16)
    else:
        m.lathe('rubber', [(-.36, .62), (-.37, .88), (-.3, .985), (-.1, 1.0), (.1, 1.0), (.3, .985), (.365, .90), (.36, .72), (.31, .62)], 28); m.lathe('steel', [(.31, .62), (.32, .60), (.29, .57), (.14, .54), (.1, .46), (.17, .30), (.2, .22)], 28); m.lathe('trim', [(.2, .22), (.29, .19), (.3, .0)], 14)
        for k in range(10):
            a = 2 * PI * k / 10; e = np.array([math.cos(a), math.sin(a)]); t = np.array([-e[1], e[0]]); x = .135; m.add([(x + (.0 if i < 4 else 0), *(e * (.415 + .05 * math.cos(i * PI / 4)) + t * .05 * math.sin(i * PI / 4))) for i in range(8)], 'dark')
    m.smooth(38)
    return m

# ---------------- запись ----------------
def shade(m, ground=True):  # затенение в углах и у земли
    V, I = [], []
    for P, N, k in m.F: I.append(list(range(len(V), len(V) + len(P)))); V += [Vector(p) for p in P]
    if ground: b = len(V); V += [Vector(p) for p in ((-6, 0, -9), (6, 0, -9), (6, 0, 9), (-6, 0, 9))]; I.append([b, b + 1, b + 2, b + 3])
    T = BVHTree.FromPolygons(V, I); D = [Vector((math.sqrt(1 - z * z) * math.cos(a), math.sqrt(1 - z * z) * math.sin(a), z)) for z, a in [((i + .5) / 28, i * 2.39996) for i in range(28)]]; cache = {}; R = []
    for P, N, k in m.F:
        q = []
        for p, n in zip(P, N):
            key = (*np.round(p, 2), *np.round(n, 1))
            if key not in cache:
                n_ = Vector(n); n_ = n_.normalized() if n_.length > 1e-6 else Vector((0, 1, 0)); o = Vector(p) + n_ * .012; rot = Vector((0, 0, 1)).rotation_difference(n_); h = 0
                for d in D:
                    c = T.ray_cast(o, rot @ d, 1.2)
                    if c[0] is not None: h += 1 - c[3] / 1.2 * .7
                cache[key] = 1 - .8 * h / len(D)
            q.append(max(.25, cache[key]))
        R.append(q)
    return R
def tri(m, ao):
    I, idx, V = [], {}, []
    for (P, N, k), A in zip(m.F, ao):
        h, ro, me, pa, la = MAT[k]; c = lin(h); q = []
        for p, n, a in zip(P, N, A):
            key = (*np.round(p, 4), *np.round(n, 2), k); 
            if key not in idx: idx[key] = len(V); V.append((p[0], p[1], -p[2], n[0], n[1], -n[2], *[x * a for x in c], ro, me, pa, la))
            q.append(idx[key])
        for i in range(1, len(q) - 1):
            a, b, c_ = q[0], q[i], q[i + 1]
            if len({a, b, c_}) == 3: I += [a, c_, b]  # z перевёрнут — порядок тоже
    return np.array(V), np.array(I)
def save(name, parts, extra):
    buf = b''; views, acc, meshes, nodes = [], [], [], []
    def put(arr, comp, typ, norm=False, target=34962, mm=False):
        nonlocal buf
        while len(buf) % 4: buf += b'\0'
        d = arr.tobytes(); views.append(dict(buffer=0, byteOffset=len(buf), byteLength=len(d), target=target, **({'byteStride': arr.itemsize * arr.shape[1]} if arr.ndim > 1 else {}))); buf += d
        a = dict(bufferView=len(views) - 1, componentType=comp, count=len(arr), type=typ)
        if norm: a['normalized'] = True
        if mm: a['min'] = arr.min(0).tolist(); a['max'] = arr.max(0).tolist()
        acc.append(a); return len(acc) - 1
    n = 0
    for k, m in parts.items():
        V, I = tri(m, shade(m, k in ('body', 'taxi'))); n += len(I) // 3; v4 = lambda a: np.concatenate([a, np.zeros((len(a), 1))], 1)
        nr = V[:, 3:6] / np.maximum(1e-9, np.linalg.norm(V[:, 3:6], axis=1, keepdims=True))
        at = dict(POSITION=put(V[:, :3].astype('<f4'), 5126, 'VEC3', mm=True), NORMAL=put(np.round(nr * 32767).astype('<i2')[:, :3] if 0 else (nr).astype('<f4'), 5126, 'VEC3'), COLOR_0=put(np.round(v4(V[:, 6:9]) * 65535 + [0, 0, 0, 65535]).astype('<u2'), 5123, 'VEC4', True), _MAT=put(np.round(V[:, 9:13] * [255, 255, 255, 1]).astype('u1'), 5121, 'VEC4'))
        meshes.append(dict(name=k, primitives=[dict(attributes=at, indices=put(I.astype('<u2') if len(V) < 65536 else I.astype('<u4'), 5123 if len(V) < 65536 else 5125, 'SCALAR', target=34963))])); nodes.append(dict(mesh=len(meshes) - 1, name=k))
    while len(buf) % 4: buf += b'\0'
    j = json.dumps(dict(asset=dict(version='2.0', generator='dushanbe-drive cars'), scene=0, scenes=[dict(nodes=list(range(len(nodes))), extras=extra)], nodes=nodes, meshes=meshes, accessors=acc, bufferViews=views, buffers=[dict(byteLength=len(buf))]), separators=(',', ':')).encode(); j += b' ' * (-len(j) % 4)
    os.makedirs(OUT, exist_ok=True); f = os.path.join(OUT, name + '.glb'); open(f, 'wb').write(struct.pack('<III', 0x46546C67, 2, 28 + len(j) + len(buf)) + struct.pack('<II', len(j), 0x4E4F534A) + j + struct.pack('<II', len(buf), 0x004E4942) + buf)
    print('МАШИНА', name, n, 'треугольников', os.path.getsize(f) >> 10, 'КБ')

MODELS = dict(sedan=sedan, classic=classic, hatch=hatch, suv=suv, van=van, truck=truck, bus=bus)
if __name__ == '__main__':
    for k in sys.argv[1:] or [*MODELS, *NEW, 'alloy', 'steel']:
        if k in ('alloy', 'steel'): save(k, dict(wheel=wheel(k)), {}); continue
        if k in NEW: c, ex, cb, rm = NEW[k](); body = c.done(); cm, h, g, ex['cab'] = cabin(c, cb['cowl'], cb['style'], k[0] == 'w'); save(k, dict(body=body, cabin=cm, helm=h, lever=g, rim=rim(rm)), ex); continue
        m, ex, taxi = MODELS[k](); P = dict(body=m, **({'taxi': taxi} if taxi else {}))
        if k in OLD_CAB: cw, st, au = OLD_CAB[k]; cm, h, g, ex['cab'] = cabin(Car.last, cw, st, au); P.update(cabin=cm, helm=h, lever=g)
        save(k, P, ex)
