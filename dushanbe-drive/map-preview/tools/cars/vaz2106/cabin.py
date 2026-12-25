"""Салон по фотографии: щиток с семью приборами, руль, педали, рычаг, ручник, сиденья в серую клетку, карты дверей, потолок."""
from outside import *

for a in [('fabric', '#ffffff', .92, 0, 0, 0, 'fabric'), ('vinyl', '#3a3b3d', .62, 0, 0, 0, None), ('dash', '#3c3d3f', .66, 0, 0, 0, None), ('dash2', '#2c2d2f', .6, 0, 0, 0, None), ('carpet', '#34353a', .98, 0, 0, 0, 'carpet'), ('ribs', '#2a2b2c', .8, 0, 0, 0, 'ribs'), ('liner', '#cfcdc4', .9), ('gauge_s', '#ffffff', .4, 0, 0, 10, 'speedo'), ('gauge_t', '#ffffff', .4, 0, 0, 10, 'tacho'), ('gauge_f', '#ffffff', .4, 0, 0, 10, 'g_fuel'), ('gauge_c', '#ffffff', .4, 0, 0, 10, 'g_temp'), ('gauge_o', '#ffffff', .4, 0, 0, 10, 'g_oil'), ('clockf', '#ffffff', .4, 0, 0, 10, 'clock'),
          ('needle', '#e8401c', .4, 0, 0, 10), ('white', '#eceeee', .5), ('heater', '#ffffff', .5, 0, 0, 10, 'heater'), ('hazard', '#ffffff', .4, 0, 0, 0, 'hazard'), ('knob', '#ffffff', .35, 0, 0, 0, 'knob'), ('orn', '#2b2c2e', .5, 0, 0, 0, 'ornament'), ('warn_r', '#5a0d0a', .3, 0, 0, 11), ('warn_g', '#0f4a1c', .3, 0, 0, 12), ('warn_b', '#12305e', .3, 0, 0, 13), ('dome', '#f2efe2', .5, 0, 0, 14), ('dimred', '#a3231c', .35)]: mat(*a)
DX, GY = -.335, .872  # ось руля по ширине, высота приборов

def ribbon(p, m, L, d0, d1, toward, s=body, smooth=30, inset=0):  # лента внутрь от линии на поверхности
    L = s.snap(np.asarray(L, float)); sx = np.sign(L[:, 0].mean()) or 1; p.sheet(m, [L + A(-sx * d, 0, 0) for d in (d0, d1)], toward=toward, smooth=smooth)
def cushion(p, c, R, w, l, h, bulge=.02, bol=.03, m='fabric', side='vinyl', nx=15, ny=9, r=.045, uv=(0, 1, 0, 1), taper=0):
    """Подушка: лицо из ткани с валиками по бокам, борта из кожзама. Местные оси: x — ширина, y — нормаль лица, z — длина."""
    nx, ny = seg(nx, 5), seg(ny, 4); X = np.linspace(-1, 1, nx); Z = np.linspace(-1, 1, ny); G = np.zeros((nx, ny, 3))
    for i, a in enumerate(X):
        for j, b in enumerate(Z): W = w / 2 * (1 - taper * (b + 1) / 2); e = 1 - abs(a) ** 6; f = 1 - abs(b) ** 6; G[i, j] = (a * W, bulge * e * f * (1 - .35 * a * a) + bol * math.exp(-((abs(a) - .80) / .14) ** 2) * f - (r * .55) * (abs(a) ** 10 + abs(b) ** 10), b * l / 2)
    P = G @ R.T + A(*c); U = np.stack(np.meshgrid(np.linspace(uv[0], uv[1], nx), np.linspace(uv[2], uv[3], ny), indexing='ij'), -1); p.sheet(m, P, U, 80, toward=A(*c) + R @ A(0, 5, 0))
    ed = [(i, 0) for i in range(nx)] + [(nx - 1, j) for j in range(1, ny)] + [(i, ny - 1) for i in range(nx - 2, -1, -1)] + [(0, j) for j in range(ny - 2, 0, -1)]; E = np.array([G[i, j] for i, j in ed]); rows = []
    for k, (o, y) in enumerate(((0, 0), (.010, -.25), (.012, -.6), (-.004, -.92), (-.03, -1))): q = E.copy(); d = unit(np.c_[E[:, 0], np.zeros(len(E)), E[:, 2]]); q += d * o; q[:, 1] = E[:, 1] * (1 + y) + (-h) * -y; rows.append(q @ R.T + A(*c))
    p.loft(side, rows, caps=True, smooth=70, ends=(False, True)); p.tube(side, (E + unit(E * A(1, 0, 1)) * .001 + A(0, .003, 0)) @ R.T + A(*c), .0035, 5, closed=True)

def front_seat(p, x):
    u = .06; R = rot(0) ; tilt = lambda a: A([1, 0, 0], [0, math.cos(a), math.sin(a)], [0, -math.sin(a), math.cos(a)]); Rc = tilt(math.radians(9)); cushion(p, (x, .505, u), Rc, .50, .50, .13, .018, .022, uv=(0, 1, .0, .62))
    B = tilt(math.radians(-68)); by = (x, .775, -.262)  # спинка наклонена назад
    B = np.stack([A(1, 0, 0), A(0, .36, .933), A(0, .933, -.36)], 1); cushion(p, by, B, .49, .56, .105, .014, .030, uv=(0, 1, .38, 1), taper=.12)
    hd = A(x, 1.135, -.375); p.loft('vinyl', [np.c_[q[:, 0] + hd[0], q[:, 1] + hd[1], np.full(len(q), z) + hd[2] - q[:, 1] * .3] for q, z in [(rrect(.23 * k, .135 * k, .05 * k, 5), z) for k, z in ((.62, -.052), (.93, -.040), (1, -.005), (.95, .030), (.70, .046))]]); [p.tube('chrome', [(x + s * .06, 1.08, -.372), (x + s * .06, 1.01, -.345)], .005, 7) for s in (1, -1)]
    for s in (1, -1): p.box('black', (x + s * .19, .315, u - .02), (.03, .022, .44), .004); p.box('black', (x + s * .19, .355, u + .12), (.02, .07, .03), .003); p.box('black', (x + s * .19, .355, u - .16), (.02, .07, .03), .003)
    p.lathe('vinyl', [(0, .035), (.018, .035), (.024, .028), (.024, 0)], (x + (.262 if x > 0 else -.262), .50, -.20), (1 if x > 0 else -1, 0, 0), 18)
def rear_bench(p):
    t = lambda a: A([1, 0, 0], [0, math.cos(a), math.sin(a)], [0, -math.sin(a), math.cos(a)])
    for k, s in enumerate((-1, 1)): cushion(p, (s * .325, .50, -.76), t(math.radians(8)), .64, .50, .16, .022, .016, uv=(0, 1, 0, .6)); cushion(p, (s * .315, .765, -1.045), np.stack([A(1, 0, 0), A(0, .36, .933), A(0, .933, -.36)], 1), .62, .52, .10, .020, .016, uv=(0, 1, .4, 1))
    p.box('fabric', (0, .80, -1.0), (.14, .20, .05), .02, np.stack([A(1, 0, 0), A(0, .933, -.36), A(0, .36, .933)], 1))

def gauge(p, m, x, y, u, r, M):  # циферблат в хромированном кольце под стеклом
    at = A(x, y, u); n = M[:, 2]; p.lathe('black', [(-.02, r + .004), (.010, r + .004), (.013, r + .001), (.011, r - .003)], at, n, 28); p.lathe('chrome', [(.008, r - .001), (.0115, r - .002), (.008, r - .005)], at, n, 28); p.disk(m, r - .003, at + n * .0005, n, 32, up=M[:, 1])
def needle(name, x, y, u, L, M, a0, a1, w=.0032):  # стрелка на своей оси: углы минимума и максимума
    at = A(x, y, u) + M[:, 2] * .004; q = Part(name, at, axis=M[:, 2].tolist(), a0=a0, a1=a1); a = math.radians(a0); d = -math.cos(a) * M[:, 0] * -1 + math.sin(a) * M[:, 1]; t = np.cross(M[:, 2], d); q.sheet('needle', [[at - d * L * .22 - t * w * .7, at - d * L * .22 + t * w * .7], [at + d * L - t * w * .25, at + d * L + t * w * .25]], toward=at + M[:, 2]); q.lathe('black', [(-.001, L * .13), (.003, L * .12), (.004, .0)], at, M[:, 2], 14); return q

def dashboard():
    p = Part('cabin'); out = [p]; n = 31; xs = np.linspace(-.705, .705, n)
    prof = spline([(.905, .962), (.84, .960), (.75, .957), (.66, .955), (.585, .948), (.552, .925), (.545, .89), (.555, .82), (.575, .775), (.62, .755), (.70, .75)], 5)  # (u, y) верх и лицо
    G = [[(x, y + .004 * (1 - (x / .7) ** 2) - .02 * step(.60, .705, abs(x)) * (y > .9) * step(.8, .65, u), u + .045 * step(-.17, -.21, x) * step(-.70, -.66, x) * step(.70, .62, u) - .015 * (1 - (x / .7) ** 2) * step(.75, .6, u) - .17 * x * x * step(.62, .88, u) + .05 * step(.62, .705, abs(x)) * step(.7, .6, u)) for u, y in prof] for x in xs]; U = np.stack(np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, len(prof)), indexing='ij'), -1); p.sheet('dash', G, U * [1, .35], 60, toward=(0, 1.6, -1))
    # козырёк приборов: ниже над малыми, выше над большими
    H = rounded([(-.672, .795), (-.668, .905), (-.635, .922), (-.465, .922), (-.425, .945), (-.375, .957), (-.255, .957), (-.195, .935), (-.180, .795)], [0, .03, .03, .04, .04, .05, .05, .05, 0], 5, closed=False); M = frame((0, .10, -1)); C = A(0, .0, .522); path = np.array([(x, y, .507 - (y - .86) * .02) for x, y in H]); lo = lambda d, q: [(x, y, q + d) for x, y in q]
    o2 = np.array([(x, y) for x, y in H]); c0 = A(-.42, .84); g = lambda k, u: np.array([(c0[0] + (x - c0[0]) * k[0], c0[1] + (y - c0[1]) * k[1], u) for x, y in o2]); p.sheet('dash', [g((.95, .93), .536), g((.965, .95), .495), g((1, 1), .482), g((1.03, 1.03), .490), g((1.06, 1.05), .53), g((1.09, 1.07), .64)], smooth=70, toward=(-.42, 1.5, .0)); face = np.vstack([g((.955, .935), 0)[:, :2]]); V, F = fill([ccw(face)]); p.add('dash2', np.c_[V, .531 + (V[:, 1] - .86) * .10], F, None, None)
    Mg = frame((0, .10, -1)); fu = lambda y: .529 + (y - .86) * .10
    for m, x, y, r in (('gauge_f', -.602, .868, .0285), ('gauge_c', -.536, .868, .0285), ('gauge_o', -.470, .868, .0285), ('gauge_t', -.382, .882, .0535), ('gauge_s', -.258, .882, .0535)): gauge(p, m, x, y, fu(y), r, Mg)
    out += [needle('needleFuel', -.602, .868, fu(.868), .019, Mg, 215, -35, .0022), needle('needleTemp', -.536, .868, fu(.868), .019, Mg, 215, -35, .0022), needle('needleOil', -.470, .868, fu(.868), .019, Mg, 215, -35, .0022), needle('needleTach', -.382, .882, fu(.882), .042, Mg, 225, -45), needle('needleSpeed', -.258, .882, fu(.882), .042, Mg, 225, -45)]
    for x, y, m in ((-.396, .848, 'warn_r'), (-.368, .848, 'warn_r'), (-.270, .8485, 'warn_g'), (-.258, .8475, 'warn_b'), (-.246, .8485, 'warn_g')): p.disk(m, .0042, A(x, y, fu(y)) + Mg[:, 2] * .0016, Mg[:, 2], 10)
    p.lathe('chrome', [(0, .006), (.008, .006), (.010, 0)], (-.322, .838, fu(.838)), Mg[:, 2], 10)
    # круглые дефлекторы и часы
    for x in (-.094, .094):
        at = A(x, .916, .533); Mv = frame((0, .28, -1)); nv = Mv[:, 2]; p.lathe('dash2', [(-.03, .052), (.004, .052), (.009, .048), (.009, .044), (-.01, .042)], at, nv, 28); p.disk('dark', .044, at - nv * .012, nv, 20); R = Mv @ A([math.cos(.6), -math.sin(.6), 0], [math.sin(.6), math.cos(.6), 0], [0, 0, 1])
        for k in range(-4, 5): h = math.sqrt(max(0, .041 ** 2 - (k * .0092) ** 2)); p.box('black', at + R @ A(0, k * .0092, .002), (2 * h, .0022, .014), 0, R)
        p.box('black', at + nv * .004, (.008, .080, .012), .002, R)
    at = A(0, .866, .532); Mv = frame((0, .06, -1)); p.lathe('dash', [(-.03, .050), (.008, .046), (.014, .040), (.012, .035)], at, Mv[:, 2], 28); gauge(p, 'clockf', 0, .866, .526, .033, Mv); out += [needle('clockH', 0, .866, .5255, .015, Mv, 90, -270, .003), needle('clockM', 0, .866, .5250, .024, Mv, 90, -270, .002)]
    # бардачок и полка
    p.box('dash', (.412, .858, .536), (.355, .098, .02), .008); p.box('chrome', (.412, .815, .524), (.06, .010, .006), .002); p.box('dash2', (.412, .789, .545), (.362, .032, .03), .006); p.box('dash2', (.440, .735, .585), (.52, .018, .11), .006); p.box('dash2', (.44, .752, .532), (.52, .030, .012), .005)
    p.box('dash2', (-.42, .755, .56), (.50, .05, .04), .01)
    # середина: печка, заглушка, кнопки, приёмник
    tr = lambda y: .150 - (.80 - y) * .28; Z = [(-tr(y), y) for y in (.805, .655)] + [(tr(y), y) for y in (.655, .805)]; Mc = frame((0, .16, -1)); at = A(0, 0, .530); p.prism('dash2', Z, -.16, 0, A([-1, 0, 0], [0, 1, 0], [0, 0, -1]).T, at, .006); fr = rounded(np.array(Z), .012, 3); p.sweep('black', [(x, y, .529) for x, y in np.vstack([fr])], rrect(.012, .010, .003, 2), up=(0, 0, -1), closed=True)
    f = lambda x, y, m, w, h, d=.004, b=.002, uv=True: p.prism(m, rrect(w, h, .004, 2), 0, d, frame((0, 0, -1)), (x, y, .530), b, uv=uv, side='black', back=False)
    f(-.062, .789, 'heater', .108, .030); f(.066, .789, 'black', .108, .030); f(.066, .789, 'dash2', .080, .010, .006); [p.box('white', (x, y, .523), (.006, .006, .006), .001) for x, y in ((-.075, .7945), (-.05, .789), (-.09, .7835))]
    for x, m in ((-.092, 'dimred'), (-.031, 'black'), (.028, 'hazard'), (.086, 'black')):
        p.lathe('black', [(0, .014), (.004, .014), (.005, .011)], (x, .752, .530), (0, 0, -1), 16)
        if m == 'hazard': f(x, .752, 'hazard', .020, .020, .010)
        else: p.lathe('chrome' if m == 'dimred' else 'black', [(.004, .010), (.014, .0095), (.016, .007)], (x, .752, .530), (0, 0, -1), 14); p.disk(m if m == 'dimred' else 'white', .007, (x, .752, .5138), (0, 0, -1), 12)
    f(0, .705, 'dash', .205, .050, .003); f(0, .705, 'black', .105, .020, .006, .002)
    p.prism('dash2', [(-.108, .655), (-.095, .47), (.095, .47), (.108, .655)], -.10, -.012, A([-1, 0, 0], [0, 1, 0], [0, 0, -1]).T, at, .006)
    for s in (1, -1): p.lathe('black', [(0, .012), (.03, .010), (.05, .004), (.05, 0)][::1], (DX + s * .06, .80, .52), (s, .12, -.25), 8)
    return out

def steering():
    """Руль: ось колонки смотрит на водителя; повёрнут вокруг неё."""
    c = A(DX, .800, .395); n = unit(A(0, .42, -.907)); M = frame(n); w = Part('steer', c, axis=n.tolist()); a = np.linspace(0, 2 * PI, seg(56) + 1)[:-1]; ring = c + np.outer(np.cos(a), M[:, 0]) * .200 + np.outer(np.sin(a), M[:, 1]) * .200 - n * 0; w.tube('black', ring, .0098, 10, closed=True)
    # широкая горизонтальная спица с хромированными концами
    S0 = lambda k, z: [(x * k, y * k, z) for x, y in rounded([(-.118, -.021), (-.05, -.032), (.05, -.032), (.118, -.021), (.118, .017), (.05, .026), (-.05, .026), (-.118, .017)], .006, 2)]; w.loft('vinyl', [np.array(S0(k, z)) @ M.T + c for k, z in ((.96, -.045), (1, -.040), (1, -.026), (.95, -.020))]); w.prism('orn', rounded([(-.105, -.017), (.105, -.017), (.105, .013), (-.105, .013)], .004, 2), -.021, -.0185, M, c, .001, uv=True)
    for s in (1, -1):
        w.loft('chrome', [np.array([(s * x, y, z) for x, y in q]) @ M.T + c for q, z in ((rounded([(.116, -.019), (.180, -.013), (.180, .009), (.116, .015)], .004, 2), -.034), (rounded([(.118, -.017), (.178, -.011), (.178, .007), (.118, .013)], .004, 2), -.021))]); [w.box('steel', c + M @ A(s * (.124 + k * .0065), -.002, -.0207), (.0012, .024 - k * .0008, .0012), 0, M) for k in range(8)]
        w.tube('black', [c + M @ A(s * .15, -.004, -.034), c + M @ A(s * .178, -.003, -.018), c + M @ A(s * .198, 0, 0)], [.012, .010, .008], 8)
    w.lathe('black', [(-.10, .030), (-.045, .034), (-.040, .030)], c, n, 20)
    p = Part('cabin'); b = c - n * .07; e = c - n * .52; p.tube('black', [b, e], .020, 10); p.loft('dash2', [np.array([(x, y, z) for x, y in rounded([(-.050, -.052), (.050, -.052), (.050, .034), (-.050, .034)], .012, 3) * k]) @ M.T + c for z, k in ((-.10, .8), (-.11, 1), (-.21, 1.05), (-.24, .9))]); f = Part('stalks', c - n * .11)
    st = lambda s, dy, r: f.tube('black', [c - n * .12 + M @ A(s * .045, dy, 0), c - n * .11 + M @ A(s * .11, dy, .0), c - n * .095 + M @ A(s * .165, dy * 1.05, .012)], [.0045, .004, .006], 7)
    st(1, .010, 0); st(1, -.012, 0); st(-1, .004, 0); p.take(f); p.lathe('chrome', [(0, .012), (.012, .011), (.013, 0)], c - n * .17 + M @ A(-.052, -.02, 0), M @ A(-1, 0, 0), 12); return w, p
def controls():
    out = []; P = lambda n, x, u: Part(n, (x, .67, u), axis=[1, 0, 0])
    for n, x, w, h in (('pedalClutch', -.44, .052, .058), ('pedalBrake', -.325, .056, .058)): q = P(n, x, .77); q.tube('black', spline([(x, .67, .77), (x, .55, .775), (x, .45, .745), (x, .425, .720)], 4), .008, 7); M = frame((0, .55, -.83)); q.prism('ribs', rrect(w, h, .008, 3), 0, .012, M, (x, .425, .715), .003, uv=True, side='rubber'); out.append(q)
    q = Part('pedalGas', (-.215, .345, .70), axis=[1, 0, 0]); M = frame((0, .62, -.78)); q.prism('ribs', rounded([(-.022, -.0), (.022, 0), (.026, .12), (-.026, .12)], .006, 2), 0, .010, M, (-.215, .35, .70), .003, uv=True, side='rubber'); out.append(q)
    b = A(.0, .487, .335); g = Part('lever', b, axis=[1, 0, 0]); g.loft('vinyl', [np.array([(x * k, h, z * k) for x, z in circle(1, 20)]) + b for k, h in ((.066, -.02), (.062, .004), (.045, .018), (.050, .030), (.032, .046), (.036, .058), (.018, .078), (.012, .098))], caps=False); g.tube('black', [b + A(0, .08, .0), b + A(0, .15, -.013), b + A(0, .20, -.022)], [.0095, .008, .006], 8); g.lathe('chrome', [(0, .0085), (.006, .010), (.012, .009), (.013, 0)], b + A(0, .192, -.0205), (0, 1, -.18), 12); k = b + A(0, .222, -.026); g.ball('black', k, (.021, .023, .021), 16, 10); nk = unit(A(0, 1, -.18)); g.disk('knob', .0125, k + nk * .0215, nk, 18, up=(0, .18, 1)); out.append(g)
    b = A(0, .497, -.16); h = Part('handbrake', b, axis=[1, 0, 0]); d = unit(A(0, .30, 1)); h.tube('black', [b, b + d * .17], .0065, 7); h.tube('ribs', [b + d * .16, b + d * .17, b + d * .255, b + d * .262], [.009, .012, .0125, .009], 10); h.lathe('chrome', [(0, .0055), (.010, .0055), (.012, 0)], b + d * .262, d, 8); out.append(h); return out

def floor(p):
    TW, TH = lambda u: .145 + .05 * step(.55, .95, u), lambda u: .195 + .01 * step(.35, .95, u) + .085 * step(.60, .72, u)  # тоннель: у щита выше, там картер сцепления
    us = np.r_[np.linspace(-.52, .55, 9), np.linspace(.66, .98, 5)]; xs = np.array([-.735, -.72, -.70, -.5, -.3, -.22, -.18, -.14, -.10, -.05, 0, .05, .10, .14, .18, .22, .3, .5, .70, .72, .735])
    def y(x, u): f = .292 + .30 * step(.80, 1.06, u) ** 1.0 * 1.3; t = TH(u) * step(TW(u) + .03, TW(u) - .055, abs(x)); return max(f, .292 + t) + (.055 * step(.69, .73, abs(x)))
    G = [[(x, y(x, u), u) for x in xs] for u in us]; U = [[(x / 1.5 + .5, u / 2 + .5) for x in xs] for u in us]; p.sheet('carpet', G, U, 60, toward=(0, 3, 0)); p.sheet('carpet', [[(x, .30 + t, -.52 - .02 * t) for x in np.linspace(-.72, .72, 9)] for t in (0, .13)], toward=(0, .5, 3)); p.sheet('carpet', [[(x, .425, u) for x in np.linspace(-.72, .72, 9)] for u in (-.52, -1.10)], toward=(0, 3, -.8))
    for x0, x1 in ((-.69, -.185), (.185, .69)): xm = np.linspace(x0, x1, 5); p.sheet('ribs', [[(x, y(x, u) + .010, u) for x in xm] for u in np.linspace(.32, .86, 8)], [[(i / 4, j / 7) for i in range(5)] for j in range(8)], toward=(0, 3, 0)); p.sheet('ribs', [[(x, .302, u) for x in xm] for u in (-.50, -.27)], [[(i / 4, j * .4) for i in range(5)] for j in (0, 1)], toward=(0, 3, 0))
    p.loft('black', [np.array([(x, yy, u) for x, yy in rounded([(-.055, .465), (.055, .465), (.045, .527), (-.045, .527)], .01, 2)]) for u in (-.30, -.10)]); p.box('dark', (0, .518, -.17), (.035, .02, .16), .002)
    [p.sheet('dash2', [[(s * (.700 - .01 * (y > .8)), y, u) for u in (.74, 1.0)] for y in (.30, .60, .93)], toward=(0, .6, .8)) for s in (1, -1)]
    p.sheet('dash2', [[(x, y, .985 - (y - .5) * .02) for x in np.linspace(-.72, .72, 7)] for y in (.45, .90)], toward=(0, .7, -2))  # щит моторного отсека изнутри
def liner(p, R):  # потолок и обивка стоек
    P = R['roof']; panel(p, 'liner', body, Chart('u', (0, .95, 0), -.75, .30, .4), P, h=.12, he=.05, open_=(0, 1, 2, 3, 4, 5), push=-.024, lip=0, gap=0); p.turn(0)
    for k, n in (('ws', 9), ('rs', 9)):  # обшивка стоек и верхней кромки у стёкол
        W = resample(R[k][n - 1:], .04); T = unit(np.gradient(W, axis=0)); N = body.grad(W); O = np.cross(T, N); O *= np.sign((O * (W - R[k][:n].mean(0))).sum(1))[:, None]; p.sheet('liner', [W - O * .020 - N * .018, W - N * .020, body.snap(W + O * .036) - N * .024], smooth=50, toward=(0, 1.0, .1))
def trims(p):
    for s in (1, -1):  # козырьки и стойки
        p.box('vinyl', (s * .30, 1.338, .355), (.40, .014, .135), .006, rot(0) @ A([1, 0, 0], [0, .94, .34], [0, -.34, .94])); p.box('vinyl', (s * .685, .66, U_B), (.05, .70, .075), .012); p.box('vinyl', (s * .648, 1.15, U_B - .0), (.035, .37, .05), .010, rot(0, 0, s * 11))
        p.tube('black', spline([(s * .575, 1.345, .20), (s * .56, 1.315, .17), (s * .56, 1.31, .08), (s * .575, 1.345, .05)], 5), .007, 7) if s > 0 else None; [p.tube('black', spline([(q * .580, 1.340, -.50), (q * .565, 1.305, -.53), (q * .565, 1.30, -.62), (q * .578, 1.335, -.65)], 5), .007, 7) for q in (s,)]
        b = A(s * .672, .345, U_B + .05); p.box('steel', b, (.012, .05, .04), .003); p.sweep('black', spline([(s * .650, 1.21, U_B + .01), (s * .668, .95, U_B + .03), b + A(0, .02, 0)], 6), rrect(.046, .003, .001, 1), up=(-s, 0, 0)); p.lathe('black', [(0, .022), (.012, .022), (.014, 0)], (s * .647, 1.215, U_B + .01), (-s, 0, 0), 12)
    m = A(0, 1.272, .435); p.tube('black', [(0, 1.352, .47), (0, 1.315, .455), m + A(0, .02, .01)], .006, 7); p.loft('black', [np.c_[q, np.full(len(q), z)] + m for q, z in ((rrect(.215, .052, .02, 4), .012), (rrect(.232, .062, .024, 4), 0), (rrect(.228, .058, .022, 4), -.012))]); p.prism('mirror', rrect(.218, .050, .018, 4), 0, .001, frame((-.30, -.10, -1)) if 0 else frame((0, 0, -1)), m + A(0, 0, -.0125))
    p.box('black', (0, 1.375, .10), (.13, .018, .062), .006); p.box('dome', (0, 1.364, .10), (.10, .010, .045), .005)
    p.box('vinyl', (0, .925, -1.20), (1.26, .020, .235), .006)
def door_inside(p, k):
    """Дверь изнутри (правая): торцы, внутренняя панель, карта, подлокотник, ручка замка, стеклоподъёмник. Возвращает ручку подъёмника отдельно."""
    if k == 'F': L = [(U_F - .004, Y_D + .004), (U_F - .004, .88), (.772, .922), (.704, .950), (U_B + .004, .938), (U_B + .004, Y_D + .004)]; cr, ah, gr = (.50, .60), (.36, .74), (.30, .63)
    else: q = rounded(SEAM_R, [0, 0, .03] + [0] * (len(SEAM_R) - 3), 4, closed=False); q = q[::-1][:, :] ; L = [(U_B - .004, Y_D + .004), (U_B - .004, .938)] + [(a + .004, b - .001) for a, b in q[::-1]]; cr, ah, gr = (-.42, .60), (-.52, .74), (-.60, .63)
    L = ccw(np.array(L)); I = offset2(L, -.022); I[:, 1] = np.minimum(I[:, 1], .925); I3 = resample(rounded(I, .02, 3), .05, True); L3 = resample(L, .05, True); O = S(L3); c = O.mean(0); xi = lambda P, d: P + A(-d, 0, 0); T = .058; closed = np.vstack([O, O[:1]]); p.sheet('paint', [xi(closed, .010), xi(closed, T)], smooth=30, toward=None); G0 = np.stack(np.meshgrid(np.linspace(L[:, 0].min(), L[:, 0].max(), 12), np.linspace(.40, .93, 9), indexing='ij'), -1).reshape(-1, 2); G0 = G0[inside(G0, offset2(L, -.02))]; G0 = G0[np.sqrt(((G0[:, None] - I3[None]) ** 2).sum(-1)).min(1) > .02]; V, F = fill([L3], np.vstack([G0, I3, offset2(ccw(I3), .010)])); p.add('paint', S(V) - A(T, 0, 0), F, np.tile(A(-1, 0, 0), (len(V), 1)))
    G = np.stack(np.meshgrid(np.linspace(I[:, 0].min(), I[:, 0].max(), 14), np.linspace(.40, .92, 9), indexing='ij'), -1).reshape(-1, 2); G = G[inside(G, offset2(ccw(I3), -.02))]; V, F = fill([ccw(I3)], G); X = S(V) - A(T + .009, 0, 0); d = np.sqrt(((V[:, None] - I3[None]) ** 2).sum(-1)).min(1); X[:, 0] -= .008 * step(0, .03, d) + .004 * np.where(np.abs(V[:, 1] - .80) < .012, -1, 0); lo, hi = V.min(0), V.max(0); p.add('vinyl', X, F, None, (V - lo) / (hi - lo), smooth=50)
    x = lambda u, y: S([(u, y)])[0][0] - T - .016; u, y = gr; p.loft('vinyl', [np.array([(x(u, y) + .004 - d, b, a) for a, b in rrect(.26 * k_, .055 * k_, .022 * k_, 4, u, y)]) for d, k_ in ((0, 1), (.030, .98), (.042, .90))]); p.box('dark', (x(u, y) - .036, y + .024, u), (.02, .012, .10), .003)
    a = ah; p.prism('black', rrect(.105, .040, .012, 4), -.004, .005, frame((-1, 0, 0)), (x(*a), a[1], a[0]), .002); p.box('chrome', (x(*a) - .010, a[1], a[0] - .006), (.008, .016, .072), .003); p.lathe('black', [(0, .008), (.02, .007), (.024, 0)], (x(U_B + .1, .925) + .01 if k == 'F' else x(-.80, .92) + .01, .924, U_B + .07 if k == 'F' else -.84), (0, 1, 0), 8)
    if k == 'F': p.box('vinyl', (x(.45, .47) - .012, .475, .33), (.03, .10, .46), .010); 
    e = A(x(*cr), cr[1], cr[0]); w = Part('crank' + k + 'R', e, axis=[-1, 0, 0], parent=p.name); w.lathe('black', [(-.004, .022), (.008, .021), (.012, .016), (.012, 0)], e, (-1, 0, 0), 16); d = unit(A(0, .55, .84)); w.tube('chrome', [e + A(-.008, 0, 0), e + A(-.020, 0, 0) + d * .03, e + A(-.022, 0, 0) + d * .105], [.007, .0065, .0055], 7); w.lathe('black', [(-.004, .010), (.010, .0125), (.026, .011), (.030, 0)], e + A(-.022, 0, 0) + d * .105, (-1, 0, 0), 12)
    if k == 'F': p.sweep('black', [S([(U_F - .06, y)])[0] - A(T, 0, 0) for y in (.60, .66)], rrect(.03, .02, .004, 1), up=(1, 0, 0))
    return w
def jambs(p, R):  # проёмы дверей: торцы кузова, стойка, резина
    c, h, r = ARCH[-1]; FL = np.vstack([[(U_F + .003, .885), (U_F + .003, .37), (U_B - .03, .37)]]); post = [(U_B, .37), (U_B, .945)]
    ribbon(p, 'paint', S(resample([(U_F + .002, .372), (U_F + .002, .90)], .06)), .012, .13, (0, .6, 0)); us = np.linspace(U_F, -.56, 8); p.sheet('paint', [S(np.stack([us, np.full(8, .3685)], 1)) - A(d, 0, 0) for d in (.004, .085)], toward=(.7, 3, 0)); p.sheet('paint', [S(np.stack([us, np.full(8, .3685)], 1)) - A(.085, y, 0) for y in (0, .09)], toward=(0, .3, 0))
    q = S(rounded(SEAM_R, [0, 0, .03] + [0] * (len(SEAM_R) - 3), 4, closed=False) - A(.002, 0)); ribbon(p, 'paint', q, .012, .13, (.6, .6, 0)); p.box('paint', (.713, .655, U_B), (.05, .575, .078), .006)
    top = rounded(WIN, [0, .02, .02, 0, 0, .02, .04, 0], 4, closed=False); g = green.side(resample(top, .05)); ribbon(p, 'paint', g, .010, .055, (.6, 1.0, -.1), green); ribbon(p, 'rubber', green.side(resample(offset2(ccw(top), -.006), .06, False)), .040, .052, (.6, 1.1, -.1), green); p.box('paint', (.668, 1.145, U_B), (.045, .40, .045), .006, rot(0, 0, 11.5)); p.box('chrome', (.700, .72, U_B - .042), (.02, .05, .006), .002)
    for y in (.52, .78): [p.tube('steel', [(.752, y - .022, u), (.752, y + .022, u)], .009, 8) for u in (U_F + .006, U_B - .034)]
