"""Форма кузова ВАЗ-2106. Размеры паспортные (4166 × 1611 × 1440 мм, база 2424, свесы 650 и 1092, колея 1365/1321), кривые сняты с фотографии
белой машины: по известным размерам восстановлена камера снимка, и линии кузова перенесены в метры."""
from kit import *

UF, UR, TRF, TRR, RW = 1.433, -.991, .6825, .6605, .285  # оси колёс, половина колеи, радиус колеса под нагрузкой
Wm = curve([(2.0, .776), (1.9, .787), (1.6, .794), (1.2, .797), (.5, .80), (-.8, .80), (-1.3, .792), (-1.7, .772), (-1.95, .742)])  # полуширина
Sh = curve([(2.0, .832), (1.7, .850), (1.3, .875), (.86, .905), (0, .912), (-.7, .902), (-1.2, .885), (-1.75, .856), (-2.0, .838)])  # плечо
Hc = curve([(2.02, .868), (1.8, .893), (1.4, .938), (.98, .975), (.7, .99), (-1.0, .965), (-1.3, .955), (-1.6, .938), (-1.9, .905), (-2.0, .89)])  # середина капота и багажника
Cr = curve([(2.0, .012), (1.5, .024), (.98, .032), (-1.2, .02), (-1.98, .014)])
Kt = curve([(1.2, .33), (.98, .36), (.80, 1.0), (-.95, 1.0), (-1.15, .55), (-1.6, .42)])  # наклон полки от плеча к стеклу
Pr = curve([(.95, -.012), (.90, -.004), (.77, 0), (.60, -.001), (.50, -.003), (.42, -.012), (.36, -.026), (.30, -.050), (.22, -.09)])
Bt = curve([(2.0, .355), (1.86, .358), (1.70, .33), (1.62, .29), (1.0, .285), (-.8, .285), (-1.3, .33), (-1.5, .36), (-2.0, .372)])
ARCH = {1: (1.425, .360, .327), -1: (-.985, .190, .420)}  # окружность проёма: центр, высота, радиус (снято с фото)

def arch_d(u, y, k):  # расстояние до края арки (меньше нуля — в проёме)
    c, h, r = ARCH[k]; du, dy = u - c, y - h; return np.where(dy > 0, np.hypot(du, dy) - r, np.abs(du) - r)
def side_x(u, y):
    x = Wm(u) + Pr(y) + .0055 * (1 - step(.556, .570, y))
    for k in (1, -1): d = arch_d(u, y, k); x = x + .013 * (1 - step(.012, .055, d)) - .0055 * (1 - step(.03, .07, d)) * (1 - step(.556, .570, y))
    return x
def top_y(u, x): w = Wm(u); c = Hc(u) - Cr(u) * (x / .62) ** 2; s = Sh(u) + Kt(u) * (w - x); return rmin(.03, c, s)
def front_u(x, y): return 2.02 + .15 * (np.minimum(y, .86) - .82) - .05 * (x / .72) ** 2.2
def rear_u(x, y): return -(1.950 + .03 * (np.minimum(y, .9) - .85) - .035 * (x / .72) ** 2.2)
def low(P):
    x, y, u = np.abs(P[:, 0]), P[:, 1], P[:, 2]; a = rmax(.026, x - side_x(u, y), y - top_y(u, x)); a = rmax(.045, a, u - front_u(x, y)); a = rmax(.045, a, rear_u(x, y) - u); return rmax(.02, a, Bt(u) - y)
def win_x(u, y): return .718 - .205 * (y - .98) + .008 * (1 - ((y - 1.15) / .2) ** 2) - .022 * ((u + .1) / .9) ** 2
def ws_u(x, y): return .905 - .93 * (y - .985) - .17 * x * x
def rs_u(x, y): return -1.325 + .86 * (y - .955) + .13 * x * x
def roof_y(u, x): d = u + .22; return 1.440 - np.where(d > 0, .075, .115) * d * d - .055 * (x / .6) ** 2
def up(P):
    x, y, u = np.abs(P[:, 0]), P[:, 1], P[:, 2]; a = rmax(.070, (x - win_x(u, y)) * .98, y - roof_y(u, x)); a = rmax(.045, a, (u - ws_u(x, y)) * .73); a = rmax(.05, a, (rs_u(x, y) - u) * .76); return rmax(.01, a, .80 - y)
body = Surf(lambda P: rmin(.012, low(P), up(P)))
green = Surf(up); lower = Surf(low)

if __name__ == '__main__':  # точки снимка → кузов: python shape.py x,y …
    import sys
    C = json.load(open(sys.argv[1]))['cam']; f, cx, cy, cz, yaw, pit, rol = C
    def pix(p):
        p = np.asarray(p, float); X, Y = (p[:, 0] - 870) / f, -(p[:, 1] - 580) / f; cr, sr, cp, sp = math.cos(rol), math.sin(rol), math.cos(pit), math.sin(pit); x = X * cr + Y * sr; y2 = -X * sr + Y * cr; z = cp + y2 * sp; y = y2 * cp - sp; a, b = math.cos(yaw), math.sin(yaw); D = unit(np.stack([-x * a - z * b, y, x * b - z * a], 1)); O = np.tile([cx, cy, cz], (len(p), 1)); t = np.full(len(p), 6.0)
        hit = np.full(len(p), np.nan); prev = body.f(O + D * t[:, None])
        for t1 in np.arange(6, 13, .01):
            v = body.f(O + D * t1); n = np.isnan(hit) & (v < 0) & (prev >= 0); hit[n] = t1 - .01 * v[n] / (v[n] - prev[n]); prev = v
        return O + D * hit[:, None]
    c = lambda x, y: ((600 + x / 5) * 2, (90 + y / 5) * 2); w = lambda x, y: ((270 + x / 4) * 2, (85 + y / 4) * 2)
    G = json.load(open(sys.argv[2]))
    for n, L in G.items(): R = pix([{'c': c, 'w': w, 'p': lambda *q: q}[n[0]](*q) for q in L]); print(n, [tuple(float(v) for v in r.round(3)) for r in R])
