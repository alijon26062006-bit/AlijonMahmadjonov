"""Наружные детали: решётка, фары, бамперы, молдинги, стёкла, рамы дверей, дворники, колёса, зад."""
from body import *

for a in [('housing', '#0d0e0f', .35, .1), ('lens', '#f3f5f4', .10, .85, 0, 1, 'lens'), ('lensH', '#f3f5f4', .10, .85, 0, 7, 'lens'), ('turnL', '#e06a0a', .14, .05, 0, 3, 'ribbed'), ('turnR', '#e06a0a', .14, .05, 0, 4, 'ribbed'), ('park', '#f4f4ee', .12, .1, 0, 8, 'ribbed'), ('stop', '#a80d12', .14, .05, 0, 2, 'ribbed'), ('tailred', '#8f0c10', .14, .05, 0, 8, 'ribbed'), ('reverse', '#eceeec', .12, .1, 0, 9, 'ribbed'), ('reflex', '#b0141a', .3, .2, 0, 0, 'ribbed'),
          ('emblem', '#ffffff', .25, .3, 0, 0, 'emblem'), ('disc', '#dcdad0', .35, 0), ('tyre', '#1b1c1e', .82, 0, 0, 0, 'sidewall'), ('tread', '#1d1e20', .88, 0, 0, 0, 'tread'), ('mirror', '#c9d2d8', .02, 1), ('b2106', '#ffffff', .3, .2, 0, 0, 'b2106'), ('blada', '#ffffff', .3, .2, 0, 0, 'blada'), ('alu', '#c8ccd0', .28, .9), ('plate_l', '#f2f0e0', .4, 0, 0, 8), ('iron', '#3a3c3e', .55, .7), ('hub', '#26282a', .5, .6)]: mat(*a)

NZ = lambda P, s=body: s.grad(np.asarray(P, float))
def on(P, d, s=body): P = s.snap(P); return P + s.grad(P) * d
half = lambda w, h, r=.002, n=2: rrect(w, h, r, n)
def strip3(p, m, P, w, h, lift=0, s=body, closed=False, r=.002, ends=True, he=.03):  # накладка по поверхности
    P = s.snap(resample(P, he, closed)); N = s.grad(P); p.sweep(m, P + N * (lift + h / 2), half(w, h, min(r, h * .45, w * .45)), up=N, closed=closed, caps=ends)
def quad_on(p, m, poly, lift, thick, bevel=.002, d='f', s=body, uv=True, side=None):  # пластина по форме поверхности (простая, плоская по центру)
    P = {'f': lambda q: s.front(q, 1), 'r': lambda q: s.front(q, -1), 's': lambda q: s.side(q)}[d](np.asarray(poly, float)); c = P.mean(0); n = s.grad(c[None])[0]; M = frame(n); q = (P - c) @ M[:, :2]; p.prism(m, q, lift - thick, lift, M, c, bevel, uv=uv, side=side); return c, M

def front_face(p):  # всё между крыльями спереди
    y0, y1, X = .588, .806, .733; F0 = lambda q, d=0: np.asarray([(x, y, front_u(abs(x), y) + d) for x, y in q])
    ring = F0(resample(rounded([(-X, y0), (X, y0), (X, y1), (-X, y1)], .012, 3), .06, True), .003); up = np.tile(A(0, 0, 1), (len(ring), 1)); p.sweep('chrome', ring, rrect(.011, .016, .004, 3), up=up, closed=True)
    for s in (1, -1):
        # чёрный короб двух фар
        bx = [(.352, y0 + .008), (X - .006, y0 + .008), (X - .006, y1 - .008), (.352, y1 - .008)]; c1, c2 = (.605, .698), (.432, .700); C = [circle(.0765, 26, *c) for c in (c1, c2)]; back = -.045
        fr = np.array(bx) * [s, 1]; holes = [q * [s, 1] for q in C]; V, F = fill([ccw(fr)] + [ccw(h) for h in holes]); W = F0(V, back); W[:, 2] = np.where(np.isin(np.round(np.abs(V[:, 0]), 3), [.352, round(X - .006, 3)]) | np.isin(np.round(V[:, 1], 3), [round(y0 + .008, 3), round(y1 - .008, 3)]), F0(V, -.012)[:, 2], W[:, 2]); p.add('housing', W, F, smooth=20)
        edge = F0(fr, -.012); e2 = F0(fr, -.10); p.loft('housing', [e2, edge], caps=False, smooth=20)
        for (x, y), m in ((c1, 'lens'), (c2, 'lensH')):
            u = front_u(x, y) + back; at = (s * x, y, u); p.lathe('housing', [(-.06, .078), (.012, .0785), (.020, .0755), (.016, .0725), (.004, .0715)], at, (0, 0, 1), 30); p.lathe('chrome', [(.004, .0725), (.0135, .0745), (.0165, .0725), (.013, .0695)], at, (0, 0, 1), 30)
            p.lathe('chrome', [(-.072, .022), (-.055, .046), (-.03, .062), (.008, .070)][::-1], at, (0, 0, 1), 26); p.ball('park', (s * x, y, u - .03), .011, 8, 6)
            uvf = lambda c, sn, r, a, t, s=s: np.stack([.5 + s * c * r / .142, .5 + sn * r / .142], 1); p.lathe(m, [(.008, .0700), (.015, .062), (.021, .045), (.0245, .024), (.0255, .0)], at, (0, 0, 1), 26, uv=uvf)
    # решётка: две половины сходятся килем
    g = lambda x: front_u(x, .70) + .002 + .024 * (1 - np.abs(x) / .345); n, k = 12, 13
    for i in range(n):
        y = y0 + .017 + (y1 - y0 - .034) * i / (n - 1)
        for s in (1, -1): xs = np.linspace(.008, .342, 5); P = np.stack([s * xs, np.full(5, y), g(xs) - .008 + .15 * (y - .70)], 1); p.sweep('chrome', P, rrect(.0042, .016, .0012, 1), up=(0, 0, 1), caps=False)
    for s in (1, -1):
        for j in range(k): x = .008 + .334 * (j + .5) / k; p.box('chrome', (s * x, (y0 + y1) / 2, g(x) - .012), (.0026, y1 - y0 - .03, .012), 0)
        P = [(s * x, (y0 + y1) / 2, g(x) - .060) for x in (0, .345)]; p.sheet('dark', [[(a[0], y, a[2]) for y in (y0, y1)] for a in P], toward=(0, .7, 5)); p.sheet('housing', [[(s * .346, y, front_u(.346, y) + d) for y in (y0 + .006, y1 - .006)] for d in (.004, -.07)], toward=(0, .7, 2))
    p.box('black', (0, (y0 + y1) / 2, g(0) - .006), (.012, y1 - y0 - .012, .022), .003); at = A(0, .712, g(0) + .007); p.box('chrome', at, (.043, .062, .014), .004); p.prism('emblem', rrect(.036, .054, .002, 2), 0, .0015, frame((0, 0, 1)), at + A(0, 0, .0066), uv=True, side='chrome')
    # поворотники: рыжая часть снаружи, белая внутри
    for s in (1, -1):
        cx, cy = .622, .536; un = front_u(cx, cy); M = frame((s * .17, .0, 1)); at = (s * cx, cy, un + .002); p.prism('black', rrect(.204, .090, .008, 3), -.02, .010, M, at, .002, back=False); p.prism('chrome', rrect(.198, .084, .008, 3), .008, .020, M, at, .003, back=False)
        o = -s * .031; p.prism('turnR' if s > 0 else 'turnL', rrect(.128, .072, .005, 2, o), .015, .030, M, at, .005, uv=True, back=False); p.prism('park', rrect(.054, .072, .005, 2, s * .063), .015, .029, M, at, .005, uv=True, back=False)
    for s in (1, -1): p.sheet('dark', [[(s * .146 + a, .527 + b, front_u(.146, .527) - .05) for b in (-.03, .03)] for a in (-.15, .15)], toward=(0, .5, 5))
    p.tube('iron', [(.30, .375, 1.93), (.30, .345, 1.95), (.30, .33, 1.975), (.30, .345, 2.0), (.30, .37, 1.99)], .006, 7)

def rear_face(p):
    """Зад по снимку ВАЗ-2106 сзади: ниша в цвет кузова в хромированной рамке, фонари из трёх секций, фонари номера и номер между ними, кнопка замка."""
    F0 = lambda q, d=0: np.asarray([(x, y, rear_u(abs(x), y) + d) for x, y in q]); y0, y1, X = .574, .797, .667
    L = rounded([(-X + .006, y0), (X - .006, y0), (X, y1), (-X, y1)], [.035, .035, .026, .026], 5); ring = F0(resample(L, .06, True), -.002); p.sweep('chrome', ring, rrect(.011, .013, .004, 3), up=np.tile(A(0, 0, -1), (len(ring), 1)), closed=True)
    I = offset2(ccw(L), -.004); V, F = fill([ccw(resample(I, .08, True))], np.array([(x, y) for x in np.linspace(-.6, .6, 9) for y in (.63, .69, .75)])); W = F0(V, .030); p.add('paint', W, F, None, None, smooth=30); r = resample(I, .06, True); r = np.vstack([r, r[:1]]); p.sheet('paint', [F0(r, -.001), F0(r, .031)], smooth=30, toward=(0, .69, -1.9))
    for s in (1, -1):
        cx, cy = .482, .690; at = F0([(s * cx, cy)], .028)[0]; du = (rear_u(.62, cy) - rear_u(.34, cy)) / .28; M = frame((s * du, .02, -1)); o = 1 if M[0, 0] * s > 0 else -1  # o: куда смотрит местная ось x — наружу или внутрь
        pr = lambda m, a, b, c, d, t=.030, k=.004: p.prism(m, rrect(abs(b - a), d - c, .003, 2, o * ((a + b) / 2 - cx), (c + d) / 2 - cy), .006, t, M, at, k, uv=True, back=False)
        p.prism('black', rrect(.304, .134, .008, 3), -.01, .010, M, at, .002, back=False); p.prism('chrome', rrect(.300, .130, .007, 3), .008, .021, M, at, .003, back=False)
        pr('turnR' if s > 0 else 'turnL', .552, .628, .630, .750); pr('stop', .426, .550, .714, .750); pr('reverse', .426, .550, .674, .712); pr('tailred', .426, .550, .630, .672); pr('stop', .337, .424, .692, .750); pr('reflex', .337, .424, .630, .690)
        q = F0([(s * .297, .690)], .004)[0]; p.box('black', q, (.052, .098, .054), .008); p.box('plate_l', q + A(-s * .025, 0, -.008), (.006, .050, .022), .002)
    p.box('black', F0([(0, .690)], .020)[0], (.50, .09, .010), .003); c = F0([(0, .822)])[0]; n = NZ(c[None])[0]; p2 = Part('trunk'); p2.lathe('chrome', [(-.004, .021), (.004, .021), (.008, .016), (.014, .015), (.017, .011), (.017, 0)], c, n, 20); p2.box('dark', c + n * .0172, (.002, .011, .002), 0)
    c = F0([(.40, .826)])[0]; M = frame(NZ(c[None])[0]); p2.prism('blada', rrect(.150, .030, .003, 2), -.002, .005, M, c, .001, uv=True, side='chrome', back=False); return p2
def plate(name, at, n):  # место под номерной знак: рисунок ставит игра
    q = Part(name); M = frame(n); q.prism('white', rrect(.520, .112, .010, 3), -.002, 0, M, at, 0); return q
def filler(p):  # лючок бензобака на правом заднем крыле
    L = rrect(.168, .160, .024, 5, -1.250, .800); C = S(np.vstack([L, L[:1]])); strip3(p, 'dark', C, .0035, .0006, .0002, closed=False, ends=False, he=.02); c = S([(-1.250, .800)])[0]; M = frame(NZ(c[None])[0]); p.prism('dark', rrect(.026, .010, .004, 3, 0, -.066), 0, .0008, M, c, 0, back=False)

BLADE = rounded([(-.036, -.012), (-.040, .004), (-.030, .016), (-.012, .020), (.012, .020), (.030, .016), (.040, .004), (.036, -.012), (.028, -.006), (.020, .008), (-.020, .008), (-.028, -.006)], .004, 2)
def bumper(p, d=1):  # d: 1 перёд, -1 зад
    yb, U, W, uc = (.466, 2.040, .815, 1.835) if d > 0 else (.505, 2.040, .795, 1.80); k = lambda x: U - .055 * (abs(x) / .70) ** 2.3
    pts = [(x, k(x)) for x in np.linspace(0, .70, 12)] + [(.755, k(.70) - .022), (.793, k(.70) - .062), (W, k(.70) - .125), (W + .004, uc)]; path = spline(pts, 4); path = np.vstack([(path * [-1, 1])[::-1][:-1], path]); P = np.stack([path[:, 0], np.full(len(path), yb), d * path[:, 1]], 1)
    T = unit(np.gradient(P, axis=0)); N = unit(np.cross(T, A(0, 1, 0))); N *= np.sign((N * (P - A(0, yb, d * 1.2))).sum(1))[:, None]; mid = np.abs(P[:, 0]) < .74; p.sweep('chrome', P[mid], BLADE, up=N[mid])
    for s in (1, -1):  # резиновые наконечники и клыки
        i = (P[:, 0] * s > .705); Q_, n = P[i], N[i]; p.sweep('black', Q_ + n * .004, rrect(.108, .040, .010, 3), up=n); x = .405; j = np.argmin(np.abs(P[:, 0] - s * x)); at = P[j]; M = frame(N[j]); p.prism('black', rounded([(-.036, -.075), (.036, -.075), (.036, .052), (.026, .064), (-.026, .064), (-.036, .052)], .006, 2), -.02, .043, M, at, .012)
        for xb in (.16,): q = np.argmin(np.abs(P[:, 0] - s * xb)); p.ball('chrome', P[q] + N[q] * .020, (.008, .008, .005), 10, 5)
        p.box('iron', (s * .36, yb, d * (U - .09)), (.04, .035, .13), .004)

MLD = curve([(1.76, .790), (.8, .789), (-.12, .783), (-.9, .769), (-1.93, .737)])
def moulding(p, u0, u1):
    us = np.linspace(u0, u1, max(3, int(abs(u1 - u0) / .06))); P = S(np.stack([us, MLD(us)], 1)); strip3(p, 'chrome', P, .013, .004, 0, r=.0018); strip3(p, 'black', P, .008, .0062, 0, r=.0018)
def handle(p, u, y):  # утопленная ручка
    c = S([(u, y)])[0]; n = NZ(c[None])[0]; M = frame(n); p.prism('chrome', rrect(.128, .046, .010, 4), -.004, .007, M, c, .003, holes=[rrect(.106, .026, .006, 3, 0, -.002)], back=False); p.prism('dark', rrect(.108, .028, .006, 3, 0, -.002), -.008, .0005, M, c, 0, back=False); s = 1 if M[2, 0] > 0 else -1
    p.prism('chrome', rounded([(-.050, -.004), (.050, -.004), (.050, .010), (-.050, .010)], .004, 2), .003, .012, M, c + n * 0, .003, back=False)
def lock(p, u, y): c = S([(u, y)])[0]; n = NZ(c[None])[0]; p.lathe('chrome', [(0, .012), (.004, .0115), (.006, .009), (.006, 0)], c, n, 16); p.box('dark', c + n * .0062, (.001, .009, .002), 0)
def wing_mirror(p, s=1):
    f = S([(.755, .935)])[0]; n = NZ(f[None])[0]; p.lathe('black', [(-.004, .022), (.006, .022), (.016, .013), (.022, .009), (.022, 0)], f, n, 14); h = A(.835, 1.036, .775); p.tube('black', spline([f + n * .012, f + n * .03 + A(0, .012, .004), h + A(-.02, -.045, .004), h + A(-.014, -.02, 0)], 5), .0055, 8)
    M = rot(0, 12, 0) @ np.eye(3); sh = [(rrect(w, q, r, 4), z) for w, q, r, z in ((.166, .082, .020, -.020), (.172, .088, .022, -.010), (.170, .086, .022, .008), (.150, .070, .024, .022), (.100, .040, .018, .030))]; p.loft('black', [np.c_[q, np.full(len(q), z)] @ M.T + h for q, z in sh]); p.prism('mirror', rrect(.156, .073, .016, 4), 0, .002, frame(M @ A(0, 0, -1)), h + M @ A(0, 0, -.0195))

# ---------- стёкла и рамы ----------
def screen_glass(p, R, k):
    W, e = (WS, R['ws']) if k == 'ws' else (RS, R['rs']); d = 1 if k == 'ws' else -1; full = np.vstack([W, (W * [-1, 1])[::-1][1:-1]]); P = green.front(resample(full, .025, True), d, .2); N = green.grad(P)
    p.sweep('rubber', P - N * .001, rrect(.026, .012, .004, 3), up=N, closed=True); q = green.front(resample(offset2(ccw(full), -.005), .025, True), d, .2); p.sweep('chrome', q + green.grad(q) * .0045, rrect(.0095, .006, .0025, 3), up=green.grad(q), closed=True)
    g = green.front(resample(offset2(ccw(full), -.008), .05, True), d, .2); G = Part('glass_' + k); panel(G, 'glass', green, Flat('f', d, .2 * d), [np.vstack([g, g[:1]])], h=.09, he=.05, gap=0, lip=0, open_=(0,), push=-.004); return G
def winline(u): return None
def door_frames(fd, rd):
    """Рамы окон в плоскости боковин: чёрный уплотнитель, хромированная рама, стекло, форточка."""
    out = []; B = lambda y: U_B - .0; top = .0; O = rounded(WIN, [0, .02, .02, 0, 0, .02, .04, 0], 4, closed=False)
    i = [j for j in range(len(O) - 1) if (O[j][0] - U_B) * (O[j + 1][0] - U_B) <= 0][0]; t = (O[i][0] - U_B) / (O[i][0] - O[i + 1][0]); x = O[i] + (O[i + 1] - O[i]) * t; bl = (U_B, .945)
    LF = np.vstack([O[:i + 1], x[None], [bl]]); LR = np.vstack([x[None], O[i + 1:], [bl]])
    for part, L, name in ((fd, LF, 'F'), (rd, LR, 'R')):
        L = ccw(L); a = offset2(L, -.004); b = offset2(L, -.030); g = offset2(L, -.024)
        w = lambda q, he=.03: green.side(resample(q, he, True)); ring = Part('t'); 
        def band(m, o, n_, lift, he=.03): V, F = fill([o, n_[::-1]]); q = green.side(V); N = green.grad(q); part.add(m, q + N * lift, F, N)
        ra, rb = resample(a, .02, True), resample(b, .02, True); band('black', ra, rb, .001); c = resample(offset2(L, -.011), .03, True); P = green.side(c); N = green.grad(P); part.sweep('chrome', P + N * .003, rrect(.012, .007, .0025, 3), up=N, closed=True); c2 = resample(offset2(L, -.029), .03, True); P2 = green.side(c2); N2 = green.grad(P2); part.sweep('rubber', P2, rrect(.007, .012, .002, 2), up=N2, closed=True)
        Pi = green.side(rb); Ni = green.grad(Pi); part.sweep('black', Pi - Ni * .014, rrect(.004, .026, .001, 1), up=Ni, closed=True); Pi = green.side(ra); Ni = green.grad(Pi); part.sweep('black', Pi - Ni * .012, rrect(.004, .026, .001, 1), up=Ni, closed=True)  # толщина рамы
        lo, hi = g.min(0), g.max(0); ub = .452 if name == 'F' else -.655  # перегородка форточки
        ys = [min(y for u, y in g if abs(u - ub) < .08), 0]; line = resample([(ub + (.02 if name == 'F' else .0), .95), (ub - (.0 if name == 'F' else .02), 1.33)], .04); inn = inside(line, offset2(L, -.015)); line = line[inn]; P = green.side(line); N = green.grad(P); part.sweep('chrome', P - N * .002, rrect(.013, .016, .003, 3), up=N)
        from_poly = lambda keep: clip2(g, keep)
        main = clip2(g, (ub, 1 if name == 'R' else -1)); quart = clip2(g, (ub, -1 if name == 'R' else 1)); 
        for nm, poly in (('win', main), ('quart', quart)):
            G = Part(nm + name + 'R', part.pivot, parent=part.name); q = green.side(resample(poly, .06, True)); panel(G, 'glass', green, Flat('s'), [np.vstack([q, q[:1]])], h=.12, he=.06, gap=0, lip=0, open_=(0,), push=-.012); out.append(G)
    return out
def clip2(P, c):  # часть контура по одну сторону от вертикали u = c[0]
    u0, s = c; out = []
    for a, b in zip(P, np.roll(P, -1, 0)):
        da, db = (a[0] - u0) * s, (b[0] - u0) * s
        if da >= 0: out.append(a)
        if da * db < 0: out.append(a + (b - a) * da / (da - db))
    return np.array(out)
def drip(p):  # водосток с хромом над дверями
    L = rounded(WIN, [0, .02, .02, 0, 0, .03, .05, 0], 4, closed=False); L = offset2(ccw(np.vstack([L])), .009)[::-1] if area2(L) < 0 else offset2(L, .009); m = (L[:, 1] > .985); P = body.side(resample(L[m], .03)); N = body.grad(P); p.sweep('chrome', P + N * .003, rrect(.007, .008, .002, 2), up=N); 
def sill(p):
    c, h, r = ARCH[-1]; x0 = c + r * math.cos(math.asin((.366 - h) / r)); L = [S([(1.425 - .327, .366), (x0, .366)]), S([(x0, .366), (x0 + .02, .292)]), S([(x0 + .02, .292), (1.425 - .327, .292)]), S([(1.425 - .327, .292), (1.425 - .327, .366)])]; panel(p, 'paint', body, Flat('s'), L, h=.06, flange=.03)
    P = S(resample([(1.075, .343), (x0 + .012, .343)], .06)); strip3(p, 'black', P, .026, .006, 0); [strip3(p, 'chrome', S(resample([(1.075, y), (x0 + .012, y)], .08)), .004, .007, 0, r=.001) for y in (.3575, .3285)]
def repeater(p): c = S([(1.828, .766)])[0]; n = NZ(c[None])[0]; M = frame(n); p.prism('black', rrect(.146, .046, .005, 2), -.004, .004, M, c, .001, back=False); p.prism('turnR', rrect(.138, .039, .005, 3), .003, .020, M, c, .006, uv=True, back=False)
def wiper(name, x, sx):  # левый и правый дворник: ось, рычаг, щётка
    b = A(x, 0, .872); b[1] = body.top([(x, .872)])[0][1]; n = unit(A(0, .82, .57)); W = Part(name, b, axis=n.tolist()); W.lathe('black', [(-.01, .013), (.012, .013), (.020, .010), (.022, 0)], b, n, 14); L = .40; e = .30
    tip = lambda t, y: green.front([(x + t, y)], 1, .2)[0]; ay = b[1] + .022; a0 = b + n * .015; p1 = tip(sx * .10, 1.012); p2 = tip(sx * L * .62, 1.030); nn = lambda P: green.grad(P[None])[0]
    W.tube('black', spline([a0, p1 + nn(p1) * .026, p2 + nn(p2) * .020], 6), [.006] * 3 + [.0045] * 10, 6)
    q = np.array([tip(sx * t, 1.026 + .016 * (t - .12)) for t in np.linspace(.03, .45, 9)]); N = green.grad(q); W.sweep('rubber', q + N * .005, rrect(.004, .010, .001, 1), up=N); W.sweep('black', q + N * .012, rrect(.008, .004, .001, 1), up=N); m = q[4] + N[4] * .022
    for i, j in ((1, 4), (7, 4)): W.tube('black', [q[i] + N[i] * .014, (q[i] + q[j]) / 2 + N[4] * .024, m], .0028, 5)
    return W
def cowl_bits(p):
    for s in (1, -1): c = body.top([(s * .228, .958)])[0]; p.lathe('black', [(-.002, .008), (.005, .008), (.009, .005), (.010, 0)], c, NZ(c[None])[0], 10)
def hood_vents(hd):
    for s in (1, -1):
        q = body.top(rrect(.304, .044, .013, 3, s * .262, 1.082)); c = q.mean(0); n = NZ(c[None])[0]; M = frame(n); hd.prism('black', (q - c) @ M[:, :2], -.02, .003, M, c, .001, holes=[offset2(ccw((q - c) @ M[:, :2]), -.005)], back=False)
        for k in range(4): z = 1.082 + (k - 1.5) * .0085; P = body.top([(s * .262 + t, z) for t in np.linspace(-.146, .146, 5)]); hd.sweep('black', P - n * .003, rrect(.0035, .010, .001, 1), up=n)
        hd.sheet('dark', [[(s * .262 + a, c[1] - .024, 1.082 + b) for b in (-.025, .025)] for a in (-.155, .155)], toward=(0, 5, 1))
def badge_c(p):  # чёрная накладка с хромом у основания задней стойки
    c = [(-.905, 1.046), (-.948, .982)]; W = np.array(WIN)
    u1 = lambda y: np.interp(y, [.944, 1.28], [-.935, -.745]) - .012; rs = lambda y: rs_u(.6, y) + .035
    P = [S([(u1(y), y) for y in (.982, 1.046)]), S([(a, 1.046) for a in np.linspace(u1(1.046), rs(1.046), 5)]), S([(rs(y), y) for y in (1.046, .982)]), S([(a, .982) for a in np.linspace(rs(.982), u1(.982), 5)])]
    panel(p, 'black', body, Flat('s'), P, h=.03, he=.015, push=.0035, flange=.002); [strip3(p, 'chrome', S([(a, y) for a in np.linspace(u1(y), rs(y), 5)]), .004, .005, .001, r=.001) for y in (.984, 1.044)]; [strip3(p, 'housing', S([(a, y) for a in np.linspace(u1(y) - .012, rs(y) + .012, 4)]), .0045, .0035, .003, r=.001) for y in np.linspace(.993, 1.036, 6)]
    y = .949; strip3(p, 'black', S([(a, y) for a in np.linspace(u1(y), rs(y) - .02, 6)]), .007, .004, 0, r=.001)
def flap(p): p.prism('rubber', rounded([(-.105, .0), (.105, 0), (.110, -.225), (-.10, -.225)], .012, 3), -.004, .004, frame((0, .06, 1)), (.690, .372, -1.40), .001); p.box('steel', (.690, .366, -1.394), (.16, .016, .004), .001)

def wheel():
    """Колесо 5J×13 с шиной 175/70 R13: ось вдоль x, лицом в +x."""
    w = Part('wheel'); R0, b = .2885, .0875; sw = lambda c, s, r, a, t: np.stack([(np.asarray(t) / (2 * PI) * 2) % 1.0001, np.full(len(t), (r - .182) / (.272 - .182))], 1)
    for k in range(2):  # боковины двумя половинами: надпись дважды
        w.lathe('tyre', [(.060, .179), (.074, .196), (.0865, .222), (.0875, .238), (.0835, .258), (.074, .274)], n=28, a0=180 * k, a1=180 * k + 180, uv=sw); w.lathe('tyre', [(-.074, .274), (-.0835, .258), (-.0875, .238), (-.0865, .222), (-.074, .196), (-.060, .179)], n=20, a0=180 * k, a1=180 * k + 180)
    n = 10
    for k in range(n): w.lathe('tread', [(-.074, .274), (-.066, .2815), (-.045, .2862), (0, R0), (.045, .2862), (.066, .2815), (.074, .274)], n=6, a0=360 * k / n, a1=360 * (k + 1) / n, crease=60, uv=lambda c, s, r, a, t, k=k: np.stack([np.full(len(t), .5 + a / .15), np.clip((np.degrees(np.asarray(t)) - 360 * k / n) / (360 / n), 0, 1)], 1))
    w.lathe('disc', [(-.070, .176), (-.072, .183), (-.064, .181), (-.060, .171), (-.030, .166), (.0, .150), (.012, .150), (.036, .164), (.056, .168), (.064, .178), (.070, .1825), (.0725, .179), (.069, .1745), (.060, .1655), (.040, .1605), (.020, .152), (.010, .147)], n=40)
    H = 18; ph = circle(.147, 54); hs = [circle(.0085, 8, .1365 * math.cos(2 * PI * i / H), .1365 * math.sin(2 * PI * i / H)) for i in range(H)]; hs = [np.stack([(q[:, 0] * math.cos(a) + q[:, 1] * math.sin(a) - .1365) * .8 + .1365, (-q[:, 0] * math.sin(a) + q[:, 1] * math.cos(a)) * 1.25], 1) @ A([math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]) for i, q in enumerate(hs) for a in [2 * PI * i / H]]
    V, F = fill([ph] + hs + [circle(.118, 54)]); r = np.hypot(*V.T); x = .010 + .010 * np.clip((.147 - r) / .02, 0, 1); M = frame((1, 0, 0)); w.add('disc', np.c_[V, x] @ M.T, F, smooth=60)
    w.lathe('disc', [(.020, .1185), (.028, .108), (.030, .060), (.030, .034)], n=36); w.lathe('hub', [(.0, .147), (-.004, .12), (-.004, .05)][::-1], n=20); w.disk('dark', .150, (-.012, 0, 0), (-1, 0, 0), 24)
    w.lathe('chrome', [(.020, .1215), (.026, .1235), (.030, .1205), (.032, .117), (.044, .106), (.055, .090), (.062, .072), (.0645, .0585), (.0635, .056), (.0655, .054), (.0675, .046), (.0665, .040), (.0670, .034), (.066, .0305), (.052, .029)], n=44, crease=50); w.disk('dark', .030, (.053, 0, 0), (1, 0, 0), 20)
    w.tube('rubber', [(.050, .150, .0), (.062, .147, 0)], .0045, 6); return w
