"""Кузов: наружные панели."""
from shape import *

for a in [('paint', '#ffffff', .16, 0, 1), ('chrome', '#dfe2e4', .10, 1), ('steel', '#9a9ea2', .38, .85), ('rubber', '#141516', .72), ('black', '#131415', .45), ('plastic', '#17181a', .55), ('dark', '#070808', .95),
          ('glass', '#ffffff', .03), ('amber', '#d9650a', .12, .1), ('lampwhite', '#e8ecee', .1, .2), ('red', '#8e0c10', .14, .1), ('paintd', '#6b6b6b', .5, 0, 1)]: mat(*a)

S = lambda pts, sx=1: body.side(np.array(pts, float), sx)          # линия на боку (u, y)
T = lambda pts: body.top(np.array(pts, float))                      # линия сверху (x, u)
Fr = lambda pts: body.front(np.array(pts, float), 1)                # линия спереди (x, y)
Re = lambda pts: body.front(np.array(pts, float), -1)               # линия сзади (x, y)
def arch_line(k, a0, a1, n=30, dr=0): c, h, r = ARCH[k]; return arc(c, h, r + dr, a0, a1, n)

U_F, U_B, U_R, Y_D = .790, -.135, -.890, .378  # швы: переднее крыло — дверь, дверь — дверь, дверь — заднее крыло, низ дверей
# контур проёма боковых окон (по наружному краю рам), вид сбоку
WIN = [(.700, .962), (.455, 1.296), (.405, 1.336), (.36, 1.345), (-.62, 1.338), (-.70, 1.318), (-.745, 1.28), (-.935, .944)]
SEAM_F = [(U_F, Y_D), (U_F, .88), (.772, .925), (.705, .957)]
SEAM_R = np.vstack([[(-.935, .944), (-.905, .915), (U_R, .885), (U_R, .72)], arc(-.985, .19, .465, 70, 24, 14)])
SEAM_R = np.vstack([[(-.935, .944), (-.905, .915), (U_R, .885), (U_R - .002, .76), (-.868, .675)], arc(-.985, .19, .470, 66, 23.6, 14)])
HOOD = [(.0, .985), (.60, .962), (.672, .950), (.686, .925), (.672, 1.4), (.655, 1.75), (.648, 1.93)]
def outline(xb, yb, sb, xt, yt, st, r0, r1):  # край стекла спереди: низ, угол, стойка, угол, выгнутый верх
    L = [(x, yb - sb * (x / xb) ** 2) for x in np.linspace(0, xb, 9)] + [(x, yt - st * (x / xt) ** 2) for x in np.linspace(xt, 0, 9)]; return rounded(L, [0] * 8 + [r0, r1] + [0] * 8, 7, closed=False)
WS = outline(.712, .992, .010, .588, 1.392, .034, .075, .080)
RS = outline(.685, .972, .006, .578, 1.350, .028, .070, .075)

def features(k=0):  # выштамповка на боку и отбортовка арок
    L = [np.stack([np.linspace(-1.92, 1.9, 78), np.full(78, y)], 1) for y in (.553, .5585, .5675, .573)] + [arch_line(j, 2, 178, 30, d) for j in (1, -1) if k in (0, j) for d in (.012, .024, .036, .048, .060)]
    return [S(l) for l in L]

# киль по середине капота и крышки багажника: от решётки (замка) расходится к стеклу; видно на снимке заказчика и на фото сзади
KEEL = dict(hood=(1.90, .985, .030, .092, .0080), trunk=(-1.895, -1.372, .034, .100, .0045))
def keel_w(k, u): a, b, w0, w1, _ = KEEL[k]; t = np.clip((np.asarray(u, float) - a) / (b - a), 0, 1); return w0 + (w1 - w0) * t
def keel_h(k, x, u):
    a, b, _, _, H = KEEL[k]; t = (np.asarray(u, float) - a) / (b - a); e = lambda v: np.clip(v, 0, 1) ** 2 * (3 - 2 * np.clip(v, 0, 1)); return H * e(1 - (np.abs(x) - keel_w(k, u)) / .020) * e(t / .10) * e((1 - t) / .06)
def keel_lines(k): a, b = KEEL[k][:2]; us = np.linspace(a + (b - a) * .01, b - (b - a) * .01, 26); return [T(np.stack([s * (keel_w(k, us) + d), us], 1)) for s in (1, -1) for d in (0, .007, .013, .020)]
def emboss(p, k):
    e = 5e-4
    for i, (m, _, _) in enumerate(p.M):
        if m != 'paint': continue
        V, N = p.V[i], p.N[i]; x, u = V[:, 0], V[:, 2]; hx, hu = (keel_h(k, x + e, u) - keel_h(k, x - e, u)) / (2 * e), (keel_h(k, x, u + e) - keel_h(k, x, u - e)) / (2 * e); up = np.clip(N[:, 1], 0, 1)
        p.V[i] = V + np.stack([0 * x, keel_h(k, x, u) * (up > .3), 0 * x], 1); p.N[i] = unit(N - np.stack([hx, 0 * x, hu], 1) * up[:, None] * (up > .3)[:, None])

def split(P, i): return P[:i + 1], P[i:]
def nearest(P, q): return int(np.argmin(np.linalg.norm(P - A(*q), axis=1)))
def screen(P, d):  # край стекла: точки (x, y) → на поверхность вдоль машины
    return green.front(P, d, .2)

def panels(h=.045):
    R = {}; ws, rs = screen(WS, 1), screen(RS, -1); iw = nearest(WS, (.60, .985)); ic = nearest(WS, (.692, .998)); jr = nearest(RS, (.668, .978))
    sf = S(SEAM_F); hood = T(HOOD); front_c = Fr([(.648, .822)])[0]
    hr = rounded(HOOD, [0, 0, .03, .03, 0, 0, 0], 4, closed=False); ih = nearest(hr, (.60, .962)); hoodP = T(hr); hf = Fr([(.648, .84), (.648, .8125)])
    # --- переднее крыло с боковиной под стеклом
    p = Part('body'); R['body'] = p; low_f = [(.55, .362), (.70, .364)]
    fr_top, fr_side, fr_bot = [(.648, .8085), (.735, .808)], [(.735, .808), (.733, .583)], [(.733, .583), (.55, .583)]
    arch = S(np.vstack([[(1.425 + .327, .372)], arch_line(1, 0, 180, 36), [(1.425 - .327, .372)]])); bl = S([(1.97, .366), (1.86, .368), (1.425 + .327, .372)])
    loop = [sf, np.vstack([sf[-1:], ws[ic:ic + 1]]), ws[iw:ic + 1][::-1], np.vstack([ws[iw:iw + 1], hoodP[ih:ih + 1]]), np.vstack([hoodP[ih:], hf]), Fr(fr_top), Fr(fr_side), Fr(fr_bot), Fr([(.55, .583), (.55, .362)]), np.vstack([Fr(low_f), bl[1:]]), arch, S([(1.425 - .327, .372), (U_F, .372)])]
    ch = Chart('u', (.30, .55, 0), .75, 1.62, .45); panel(p, 'paint', body, ch, loop, h=h, open_=(1, 3, 8), flange=.02, extra=features())
    # --- перед под решёткой
    slots = [rrect(.272, .040, .012, 3, s * .146, .527) for s in (1, -1)]; mid = [Fr([(-.55, .583), (.55, .583)]), Fr([(.55, .583), (.55, .362)]), Fr([(.55, .362), (-.55, .362)]), Fr([(-.55, .362), (-.55, .583)])]
    panel(p, 'paint', body, Flat('f'), mid, [Fr(q) for q in slots], h=h, open_=(1, 3), flange=.016)
    # --- полка под лобовым стеклом
    hb = np.vstack([hoodP[:ih + 1] * A(-1, 1, 1)][0][::-1][:-1].tolist() + hoodP[:ih + 1].tolist()); wb = np.vstack([(ws[:iw + 1] * A(-1, 1, 1))[::-1][:-1], ws[:iw + 1]])
    panel(p, 'paint', body, Flat('t'), [hb, np.vstack([hb[-1:], wb[-1:]]), wb[::-1], np.vstack([wb[:1], hb[:1]])], h=h, open_=(1, 3))
    # --- крыша со стойками (половина)
    door = S(WIN); i0 = nearest(np.array(WIN), (.70, .962)); a_top = green.top([(0, .40)], 1.0)
    rear_foot = np.vstack([S([(-.935, .944)]), rs[jr:jr + 1]])
    roof = [ws[ic:], np.vstack([ws[-1:], rs[-1:]]), rs[jr:][::-1], rear_foot[::-1], S(rounded(WIN, [0, .02, 0, 0, 0, 0, .03, 0], 4, closed=False))[::-1], np.vstack([sf[-1:], ws[ic:ic + 1]])]
    roof[1] = body.ray(*Chart('u', (0, .95, 0), -.75, .30, .4).fwd(np.stack([np.linspace(*[Chart('u', (0, .95, 0), -.75, .30, .4).inv(q)[0][0] for q in (ws[-1:], rs[-1:])], 40), np.full(40, PI / 2 * .4)], 1)))
    roof[1][0], roof[1][-1] = ws[-1], rs[-1]
    panel(p, 'paint', body, Chart('u', (0, .95, 0), -.75, .30, .4), roof, h=h, open_=(1, 3, 5), flange=.02)
    R['roof'] = roof
    # --- капот
    hoodF = np.vstack([hoodP[ih:], hf]); full = [np.vstack([(hoodP[:ih + 1] * A(-1, 1, 1))[::-1][:-1], hoodP[:ih + 1]]), hoodF, np.vstack([Fr([(x, .8125 + .003 * (1 - (x / .648) ** 2)) for x in np.linspace(.648, -.648, 30)])]), (hoodF * A(-1, 1, 1))[::-1]]
    vents = [T(rrect(.300, .040, .012, 3, s * .262, 1.082)) for s in (1, -1)]; hd = Part('hood', (0, .80, 1.93)); R['hood'] = hd; panel(hd, 'paint', body, Chart('x', (0, .45, 1.35), -.9, .9, .45), full, vents, h=h, extra=keel_lines('hood')); emboss(hd, 'hood')
    # --- двери (наружная обшивка)
    top_f = S([(.705, .957), (U_B - .005, .941)]); fd = Part('doorFR', (.78, .65, U_F - .01)); R['doorFR'] = fd
    sb = S([(U_B, .938), (U_B, Y_D)]); panel(fd, 'paint', body, Flat('s'), [sf, S([(.705, .957), (U_B, .942)]), S([(U_B, .942), (U_B, Y_D)]), S([(U_B, Y_D), (U_F, Y_D)])], h=h, extra=features())
    rd = Part('doorRR', (.78, .65, U_B - .01)); R['doorRR'] = rd; sr = S(rounded(SEAM_R, [0, 0, .03] + [0] * (len(SEAM_R) - 3), 4, closed=False)); e = SEAM_R[-1]
    panel(rd, 'paint', body, Flat('s'), [S([(U_B, Y_D), (U_B, .942)]), S([(U_B, .942), (-.935, .944)]), sr, S([(e[0], e[1]), (U_B, Y_D)])], h=h, extra=features())
    R['sr'] = sr; R['rear_foot'] = rear_foot; R['rs'] = rs; R['ws'] = ws; R['jr'] = jr; return R

def rear_panels(R, h=.045):
    p = R['body']; sr, rs, jr = R['sr'], R['rs'], R['jr']; c, hh, r = ARCH[-1]; x0 = c + r * math.cos(math.asin((.372 - hh) / r)); x1 = 2 * c - x0
    a0 = math.degrees(math.asin((.372 - hh) / r)); arch = S(arch_line(-1, a0, 180 - a0, 36)); LID = [(.0, -1.352), (.565, -1.340), (.615, -1.30), (.632, -1.36), (.625, -1.7), (.612, -1.925)]
    lid = rounded(LID, [0, 0, .035, .02, 0, 0], 4, closed=False); lp = T(lid); lf = Re([(.612, .83), (.606, .80)]); # крышка и граница фонарей
    i = nearest(lid, (.565, -1.34)); foot = rs[jr]
    loop = [sr, S([tuple(SEAM_R[-1]), (x0, .372)]), arch, S([(x1, .372), (-1.60, .372), (-1.90, .378)]), Re([(.70, .378), (.55, .380)]), Re([(.55, .380), (.55, .572)]), Re(rounded([(.55, .572), (.662, .572), (.668, .80), (.613, .80)], [0, .035, .028, 0], 5, closed=False)), np.vstack([Re([(.613, .80)]), lf[::-1][1:], lp[i:][::-1]]), np.vstack([lp[i:i + 1], rs[nearest(RS, (.58, .9675)):][:1]]), rs[nearest(RS, (.58, .9675)):jr + 1], np.vstack([foot[None], sr[:1]])]
    panel(p, 'paint', body, Chart('u', (.30, .55, 0), -1.62, -.8, .45), loop, h=h, open_=(5, 8, 10), flange=.02, extra=features())
    ir = nearest(RS, (.58, .9675)); rb = np.vstack([(rs[:ir + 1] * A(-1, 1, 1))[::-1][:-1], rs[:ir + 1]]); lb = np.vstack([(lp[:i + 1] * A(-1, 1, 1))[::-1][:-1], lp[:i + 1]])
    panel(p, 'paint', body, Flat('t'), [rb, np.vstack([rb[-1:], lb[-1:]]), lb[::-1], np.vstack([lb[:1], rb[:1]])], h=h, open_=(1, 3))
    tl = Part('trunk', (0, .93, -1.30)); R['trunk'] = tl; e = np.vstack([lp[i:], lf]); bot = Re([(x, .80 - 0 * x) for x in np.linspace(.606, -.606, 20)])
    panel(tl, 'paint', body, Chart('x', (0, .55, -1.55), -.9, .9, .4, ), [lb, e, bot, (e * A(-1, 1, 1))[::-1]], h=h, extra=keel_lines('trunk')); emboss(tl, 'trunk')
    panel(p, 'paint', body, Flat('f', -1), [Re([(-.55, .572), (.55, .572)]), Re([(.55, .572), (.55, .380)]), Re([(.55, .380), (-.55, .380)]), Re([(-.55, .380), (-.55, .572)])], h=h, open_=(1, 3))

def build():
    R = panels(); rear_panels(R); half = R['body']; half.take_mirror = None
    q = Part('body'); return R
