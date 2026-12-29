"""Лётное поле для city.py (в regions.json у района стоит "air": 1): ровный рельеф, полоса, рулёжки, перрон и их разметка.
Контуры — Overture (runway, stopway, taxiway, apron, international_airport). Ширина рулёжек (22 м), стоянки самолётов и рисунок
разметки — типовые: в открытых данных их нет. Стоянки STANDS те же, что в online/web/src/airport.js."""
from lib import *
from shapely import affinity
STANDS, SMALL, NOSE, TAXI = [3172, 3222, 3284, 3340, 3400], [3570, 3596, 3622], 2988, 3107
def pick(infra, k): return [r["g"] for r in infra if r["class"] == k]
class Airfield:
    def __init__(s, infra, area):
        s.zone = max(pick(infra, "international_airport"), key=lambda g: g.area).buffer(0); rw = next(g for g in pick(infra, "runway") if g.intersects(s.zone)); s.a, s.b = (np.array(p) for p in sorted((rw.coords[0], rw.coords[-1]))); s.stop = np.array(max(next(g for g in pick(infra, "stopway") if g.intersects(s.zone)).coords))  # с запада на восток
        d = s.stop - s.a; s.d = d / np.hypot(*d); s.n = np.array([-s.d[1], s.d[0]]); s.L, s.T = float(np.dot(s.stop - s.a, s.d)), float(np.dot(s.b - s.a, s.d))  # вся длина и порог 27
        s.apron = unary_union([g.buffer(0) for g in pick(infra, "apron")]); s.lines = [g for g in pick(infra, "taxiway") if g.geom_type == "LineString" and g.intersects(s.zone)]
        s.run = LineString([s.a - s.d * 30, s.stop + s.d * 30]).buffer(22.5, cap_style="flat"); s.shoulder = LineString([s.a - s.d * 60, s.stop + s.d * 60]).buffer(30, cap_style="flat")
        s.taxi = unary_union([g.buffer(11, cap_style="round") for g in s.lines]).buffer(6).buffer(-6).difference(unary_union([s.run, s.apron])); s.hard = unary_union([s.run, s.shoulder, s.taxi, s.apron])
    def at(s, u, v): return tuple(s.a + s.d * u + s.n * v)
    def bar(s, u0, u1, v0, v1): return Polygon([s.at(u0, v0), s.at(u1, v0), s.at(u1, v1), s.at(u0, v1)])
    def flat(s, G):
        """продольный профиль полосы сглажен, поперёк — ровный уклон к полосе; привокзальная сторона горизонтальна"""
        nx, nz = G.g.shape[1], G.g.shape[0]; X = G.x0 + np.arange(nx) * G.step; Z = G.z0 + np.arange(nz) * G.step; z0, zr = 2950, 3460; jr, jt = int(np.argmin(abs(Z - zr))), int(np.argmin(abs(Z - z0))); from scipy.ndimage import gaussian_filter1d
        f = gaussian_filter1d(G.g[jr], 7, mode="nearest"); m = (X >= 2300) & (X <= 4500); c = float(np.mean((G.g[jt] - G.g[jr])[m])) / (zr - z0)  # уклон от вокзала к полосе
        f = np.where((X >= 3100) & (X <= 3500), np.mean(f[(X >= 3100) & (X <= 3500)]), f); f = gaussian_filter1d(f, 1.2, mode="nearest"); q = (X >= 3100) & (X <= 3300); f[q] = f[q].mean()  # под залом пол ровный
        P = f[None, :] + c * (zr - np.maximum(Z, z0))[:, None]; XX, ZZ = np.meshgrid(X, Z); D = shapely.distance(s.zone, shapely.points(XX, ZZ)); k = np.clip(1 - D / 200, 0, 1); k = k * k * (3 - 2 * k); far = np.clip((zr + 160 - ZZ) / 1, 0, 1); G.g = G.g * (1 - k) + P * k
        print("лётное поле: уклон", round(c * 100, 2), "% к полосе, полоса", round(float(f[X >= 2530][0]), 1), "…", round(float(np.interp(5620, X, f)), 1), "зал", round(float(P[jt, int(np.argmin(abs(X - 3200)))]), 2)); return G
    def digits(s, txt, u, turn):
        D = {"0": [[(0, 0), (3, 0), (3, 9), (0, 9), (0, 0)]], "9": [[(3, 0), (3, 9), (0, 9), (0, 5), (3, 5)]], "2": [[(0, 9), (3, 9), (3, 5), (0, 5), (0, 0), (3, 0)]], "7": [[(0, 9), (3, 9), (1, 0)]]}; out = []
        for i, ch in enumerate(txt):
            for l in D[ch]: out.append(LineString([s.at(u + turn * y, turn * (x - 1.5 + (i - .5) * 6)) for x, y in l]).buffer(.6, cap_style="square", join_style="mitre"))
        return out
    def white(s):
        W = [s.bar(0, s.L, v - .45, v + .45) for v in (-21.3, 21.3)]
        for t, sg in ((6, 1), (s.T - 6, -1)):  # порог: 12 полос, номер, зона касания, прицельные знаки
            for k in range(6):
                for h in (-1, 1): v = h * (2.6 + k * 3.1); W.append(s.bar(t, t + sg * 30, v - .9, v + .9))
            W += s.digits("09" if sg > 0 else "27", t + sg * 42, sg)
            for u, n in ((150, 3), (450, 2), (600, 2), (750, 1)):
                for k in range(n):
                    for h in (-1, 1): v = h * (9.9 + k * 3.3); W.append(s.bar(t + sg * u, t + sg * (u + 22.5), v - .9, v + .9))
            for h in (-1, 1): W.append(s.bar(t + sg * 300, t + sg * 345, h * 9.9 - 3, h * 9.9 + 3))
        u = 72
        while u < s.T - 100: W.append(s.bar(u, u + 30, -.45, .45)); u += 50
        W.append(s.bar(s.T, s.T + 1.8, -21, 21)); return unary_union([shapely.make_valid(Polygon(p.exterior, p.interiors)) if p.geom_type == "Polygon" else p for p in W]).intersection(s.run)
    def yellow(s):
        Y = [g.buffer(.09, cap_style="flat") for g in s.lines]; u = s.T + 40
        while u < s.L: Y += [LineString([s.at(u + 14, h * 18), s.at(u, 0)]).buffer(.45, cap_style="flat") for h in (-1, 1)]; u += 30  # концевая полоса: «ёлочка»
        for x in STANDS: Y += [LineString([(x, NOSE - 2), (x, TAXI)]).buffer(.09, cap_style="flat"), LineString([(x - 4, NOSE - 2), (x + 4, NOSE - 2)]).buffer(.15, cap_style="flat")] + [LineString([(x + h * 19, NOSE - 6), (x + h * 19, NOSE + 42)]).buffer(.07, cap_style="flat") for h in (-1, 1)]
        for x in SMALL: Y += [LineString([(x, 2994), (x, TAXI - 4)]).buffer(.09, cap_style="flat"), LineString([(x - 2, 2994), (x + 2, 2994)]).buffer(.12, cap_style="flat")]
        for g in s.lines:  # черта «стой» за 60 м до полосы
            for q in lines(g.intersection(LineString([s.at(-200, -60), s.at(s.L + 200, -60)]).buffer(.5))): p = q.centroid; Y += [LineString([(p.x - 11, p.y + k), (p.x + 11, p.y + k)]).buffer(.15, cap_style="flat") for k in (0, .6)]
        return unary_union(Y)
    def layers(s, LOT, CONC, UP): return [(LOT, UP, s.run), (LOT, UP, s.taxi), (CONC, UP, s.apron), (LOT, UP, s.shoulder)]
