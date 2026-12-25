"""Фасады с настоящим рельефом. Рисунок типовой: контуры и этажность домов — из карты, оформление придумано."""
import math
import numpy as np
from build import Batch
V = lambda x, y, z: np.array([x, y, z], float); UP = V(0, 1, 0)
PASTEL = [(.93, .84, .66), (.90, .78, .66), (.86, .87, .80), (.93, .89, .80), (.80, .86, .86), (.92, .82, .74), (.88, .84, .74), (.84, .80, .74)]
FRAME, DARK = (.93, .93, .91), (.10, .105, .115)

class Wall:
    """Стена от a к b (если смотреть с улицы — слева направо): точка (вдоль, вверх, наружу)"""
    def __init__(s, B, D, a, b, y): s.B, s.D, s.a, s.y = B, D, V(a[0], 0, a[1]), y; e = V(b[0], 0, b[1]) - s.a; s.L = np.linalg.norm(e); s.t = e / s.L; s.n = V(-s.t[2], 0, s.t[0])
    def p(s, u, v, w=0.): return s.a + s.t * u + s.n * w + V(0, s.y + v, 0)
    def q(s, m, u0, v0, u1, v1, w=0., c=(1, 1, 1), B=None, uv=None): (B or s.B).quad(m, s.p(u0, v0, w), s.p(u1, v0, w), s.p(u1, v1, w), s.p(u0, v1, w), c, uv=uv, n=s.n)
    def bar(s, m, u0, v0, u1, v1, w0, w1, c=(1, 1, 1), B=None, skip="b"): (B or s.B).box(m, s.p((u0 + u1) / 2, v0, (w0 + w1) / 2), s.t, s.n, abs(u1 - u0), v1 - v0, w1 - w0, c, skip=skip)
    def hole(s, u0, v0, u1, v1, d, m, c):  # откосы проёма
        q, p = s.B.quad, s.p; q(m, p(u0, v0, 0), p(u0, v0, -d), p(u0, v1, -d), p(u0, v1, 0), c); q(m, p(u1, v0, -d), p(u1, v0, 0), p(u1, v1, 0), p(u1, v1, -d), c); q(m, p(u0, v1, -d), p(u1, v1, -d), p(u1, v1, 0), p(u0, v1, 0), c, n=-UP); q(m, p(u0, v0, 0), p(u1, v0, 0), p(u1, v0, -d), p(u0, v0, -d), c, n=UP)
    def glass(s, u0, v0, u1, v1, d, r, m="glass"):
        t = r.random(); c = (.16 + r.random() * .1,) * 3 if t < .62 else (.62, .58, .5) if t < .86 else (.42, .47, .5); s.q(m, u0, v0, u1, v1, -d, c, uv=[(0, 1), (1, 1), (1, 0), (0, 0)])
    def frame(s, u0, v0, u1, v1, d, c=FRAME, nx=1, top=.32, t=.07, B=None):
        B = B or s.D; w0, w1 = -d, -d + .05; g = lambda a, b, e, f: s.bar("frame", a, b, e, f, w0, w1, c, B)
        g(u0, v0, u1, v0 + t); g(u0, v1 - t, u1, v1); g(u0, v0 + t, u0 + t, v1 - t); g(u1 - t, v0 + t, u1, v1 - t)
        for i in range(1, nx + 1): u = u0 + (u1 - u0) * i / (nx + 1); g(u - t / 2, v0 + t, u + t / 2, v1 - t)
        if top: v = v1 - (v1 - v0) * top; g(u0 + t, v - t / 2, u1 - t, v + t / 2)
    def rows(s, m, c, bays, v0, v1, lo, hi, ww, d, w=0.):  # сплошная стена с проёмами
        if lo > 0: s.q(m, 0, v0, s.L, v0 + lo, w, c)
        if hi < v1 - v0: s.q(m, 0, v0 + hi, s.L, v1, w, c)
        e = [0.] + [x for u in bays for x in (u - ww / 2, u + ww / 2)] + [s.L]
        for i in range(0, len(e), 2):
            if e[i + 1] - e[i] > .01: s.q(m, e[i], v0 + lo, e[i + 1], v0 + hi, w, c)
        for u in bays: s.hole(u - ww / 2, v0 + lo, u + ww / 2, v0 + hi, d, m, c)
    def cornice(s, v, prof, m, c):  # [(вынос, высота)…]
        y = v
        for w, h in prof: s.bar(m, -w, y, s.L + w, y + h, 0, w, c); y += h
        return y
    def balusters(s, u0, u1, v, w, h=.85, c=(.92, .9, .85), step=.24):
        s.bar("plaster", u0, v, u1, v + .1, w - .1, w + .1, c); s.bar("plaster", u0, v + h - .1, u1, v + h, w - .1, w + .1, c)
        for i in range(int((u1 - u0) / step)):
            o = s.p(u0 + (i + .5) * step, v + .1, w); k = (h - .2); s.D.lathe("plaster", o, [(.055, 0), (.075, k * .18), (.035, k * .5), (.06, k * .85), (.05, k)], 6, c)
    def balcony(s, u, v, w=2.4, dep=1.0, col=(.9, .88, .84), rail="iron", r=None):
        s.bar("plaster", u - w / 2, v - .16, u + w / 2, v, 0, dep, col); [s.bar("plaster", u + k * (w / 2 - .25) - .09, v - .55, u + k * (w / 2 - .25) + .09, v - .16, 0, dep * .6, col, s.D) for k in (-1, 1)]
        if rail == "stone": s.balusters(u - w / 2, u + w / 2, v, dep - .1, .9); return
        g = lambda a, b, e, f, x, y: s.bar("iron", a, b, e, f, x, y, DARK, s.D, ""); g(u - w / 2, v + .95, u + w / 2, v + 1., dep - .05, dep); g(u - w / 2, v + .08, u + w / 2, v + .12, dep - .04, dep)
        for i in range(int(w / .14) + 1): a = u - w / 2 + i * .14; g(a - .009, v, a + .009, v + .95, dep - .035, dep - .015)
        for k in (-1, 1): a = u + k * w / 2; g(a - .02, v + .95, a + .02, v + 1., 0, dep); [g(a - .009, v, a + .009, v + .95, x - .009, x + .009) for x in np.arange(.14, dep, .14)]
    def ac(s, u, v): s.bar("white", u - .42, v, u + .42, v + .56, .12, .42, (.86, .86, .84), s.D, ""); s.q("iron", u - .34, v + .06, u + .12, v + .5, .425, (.25, .26, .27), s.D)

def bays(L, w, m=1.2): n = max(0, int((L - m) / w)); g = L / n if n else 0; return [g * (i + .5) for i in range(n)]

def shops(W, h, r, stone=(1, 1, 1), signs=None, bay=4.4):
    """первый этаж с витринами: гранитный цоколь, стекло в тёмных рамах, двери, вывески"""
    bs = bays(W.L, bay, .8); ww = (W.L / max(1, len(bs))) - .95
    if not bs: W.q("stone", 0, 0, W.L, h, 0, stone); return
    W.rows("stone", stone, bs, 0, h, .5, h - 1.15, ww, .32); W.bar("granite", 0, 0, W.L, .5, 0, .06, (.75, .72, .7))
    for i, u in enumerate(bs):
        a, b, v1 = u - ww / 2, u + ww / 2, h - 1.15; W.glass(a, .5, b, v1, .32, r, "shop"); W.frame(a, .5, b, v1, .32, DARK, 2, .24, .06)
        if i % 3 == 1: W.bar("frame", u - .9, 0, u + .9, 2.5, -.3, .03, DARK, None, "b"); W.q("shop", u - .82, .08, u - .04, 2.42, .04, (.3, .3, .3), uv=[(0, 1), (1, 1), (1, 0), (0, 0)]); W.q("shop", u + .04, .08, u + .82, 2.42, .04, (.3, .3, .3), uv=[(0, 1), (1, 1), (1, 0), (0, 0)]); [W.bar("metal", u + k * .1 - .015, .9, u + k * .1 + .015, 1.5, .05, .1, (.8, .8, .8), W.D, "") for k in (-1, 1)]
        if signs is not None and r.random() < .62:
            n = int(r.integers(0, 16)); x, y = n % 2 / 2, n // 2 / 8; sw = min(ww, 3.9); W.bar("sign", u - sw / 2, v1 + .22, u + sw / 2, v1 + .22 + sw / 4.6, .02, .16, (.12, .12, .13), None, "bf"); W.q("sign", u - sw / 2, v1 + .22, u + sw / 2, v1 + .22 + sw / 4.6, .16, uv=[(x + .004, y + .121), (x + .496, y + .121), (x + .496, y + .004), (x + .004, y + .004)])

def classic(W, floors, r, col, street, signs=True):
    """дом проспекта середины XX века: руст, пилястры, наличники, карниз, балюстрада"""
    g, f, trim = 4.6, 3.45, (.95, .93, .88)
    if street: shops(W, g, r, (.93, .88, .8), signs)
    else: b = bays(W.L, 3.3); W.rows("plaster", tuple(c * .9 for c in col), b, 0, g, 1.3, 3.2, 1.35, .22); [(W.glass(u - .675, 1.3, u + .675, 3.2, .22, r), W.frame(u - .675, 1.3, u + .675, 3.2, .22)) for u in b]; W.bar("granite", 0, 0, W.L, .6, 0, .05, (.7, .68, .66))
    v = W.cornice(g, [(.14, .12), (.24, .1), (.32, .12)], "plaster", trim); b = bays(W.L, 3.3); step = W.L / max(1, len(b))
    top = v + floors * f
    for k in range(floors):
        y = v + k * f; lo, hi, ww = .82, 2.72, 1.38; W.rows("plaster", col, b, y, y + f, lo, hi, ww, .24)
        for i, u in enumerate(b):
            balk = street and i % 4 == 2 and k < floors - 1; W.glass(u - ww / 2, y + lo, u + ww / 2, y + hi, .24, r); W.frame(u - ww / 2, y + lo, u + ww / 2, y + hi, .24)
            for a, c in ((-1, 0), (1, 0)): W.bar("plaster", u + a * (ww / 2 + .1) - .1, y + lo - .05, u + a * (ww / 2 + .1) + .1, y + hi + .12, 0, .07, trim, W.D)
            W.bar("plaster", u - ww / 2 - .28, y + hi + .1, u + ww / 2 + .28, y + hi + .24, 0, .15, trim); W.bar("plaster", u - ww / 2 - .22, y + lo - .15, u + ww / 2 + .22, y + lo, 0, .16, trim)
            if k == 0 and street: q = y + hi + .24; W.B.put("plaster", [W.p(u - ww / 2 - .28, q, .1), W.p(u + ww / 2 + .28, q, .1), W.p(u, q + .42, .1)], W.n, [(0, 0), (1, 0), (.5, .4)], trim, [0, 1, 2])
            if balk: W.balcony(u, y + .06, 2.5, .95, trim, "stone" if k == 0 else "iron")
            elif r.random() < .1: W.ac(u + ww / 2 + .55, y + .4)
        if k == 0: W.bar("plaster", 0, y + f - .09, W.L, y + f + .05, 0, .06, trim)
    if street:
        for i in range(0, len(b) + 1, 2): u = min(max(i * step, .28), W.L - .28); W.bar("plaster", u - .27, v, u + .27, top - .35, 0, .13, trim); W.bar("plaster", u - .34, top - .35, u + .34, top - .12, 0, .2, trim); W.bar("plaster", u - .33, v, u + .33, v + .3, 0, .18, trim)
    y = W.cornice(top - .12, [(.18, .16), (.3, .12), (.5, .1), (.62, .14)], "plaster", trim)
    if street:
        for i in range(int(W.L / .55)): W.bar("plaster", i * .55 + .15, top + .02, i * .55 + .38, top + .15, .18, .44, trim, W.D)
        for i in range(len(b) + 1): u = min(max(i * step, .2), W.L - .2); W.bar("plaster", u - .2, y, u + .2, y + 1.05, -.45, -.05, trim, None, "")
        for i in range(len(b)): W.balusters(i * step + .2, (i + 1) * step - .2, y, -.25, .95, trim, .3)
    else: W.bar("plaster", 0, y, W.L, y + .7, -.25, 0, col, None, "")
    return W.y + y

def panel(W, floors, r, col, street, signs=True):
    """жилой дом: панели со швами, лоджии, стеклопакеты, кондиционеры"""
    g, f = (4.2 if street else 3.3), 3.0
    if street: shops(W, g, r, (.8, .79, .77), signs)
    b = bays(W.L, 3.2, .4); step = W.L / max(1, len(b)); st = 0 if not street else 1
    for k in range(st, floors):
        y = g + (k - 1) * f if street else k * f + .5; W.rows("plaster", tuple(c * (.97 + .05 * r.random()) for c in col), b, y, y + f, .85, 2.4, 1.6, .16)
        for i, u in enumerate(b):
            log = i % 4 in (1, 2)
            if log:
                W.bar("plaster", u - step / 2 + .04, y - .02, u + step / 2 - .04, y + 1.05, .0, 1.05, tuple(c * .92 for c in col)); W.bar("plaster", u - step / 2 + .04, y + f - .12, u + step / 2 - .04, y + f - .02, 0, 1.05, col, None, "b")
                if r.random() < .7: W.q("glass", u - step / 2 + .08, y + 1.05, u + step / 2 - .08, y + f - .12, 1.0, (.3, .32, .34), uv=[(0, 1), (1, 1), (1, 0), (0, 0)]); W.frame(u - step / 2 + .06, y + 1.05, u + step / 2 - .06, y + f - .12, -.98, FRAME, 3, 0, .05); [W.B.quad("glass", *((W.p(u - step / 2 + .06, y + 1.05, 0), W.p(u - step / 2 + .06, y + 1.05, 1.), W.p(u - step / 2 + .06, y + f - .12, 1.), W.p(u - step / 2 + .06, y + f - .12, 0)) if z < 0 else (W.p(u + step / 2 - .06, y + 1.05, 1.), W.p(u + step / 2 - .06, y + 1.05, 0), W.p(u + step / 2 - .06, y + f - .12, 0), W.p(u + step / 2 - .06, y + f - .12, 1.))), (.3, .32, .34)) for z in (-1, 1)]
            W.glass(u - .8, y + .85, u + .8, y + 2.4, .16, r); W.frame(u - .8, y + .85, u + .8, y + 2.4, .16, FRAME, 1, 0)
            if not log: W.bar("metal", u - .86, y + .78, u + .86, y + .84, 0, .13, (.8, .8, .8), W.D); r.random() < .3 and W.ac(u + .1, y + .16)
        W.bar("concrete", 0, y - .03, W.L, y + .03, 0, .025, (.62, .6, .58), W.D)
    if not street: W.q("granite", 0, 0, W.L, .5, .03, (.8, .8, .8))
    top = (g + (floors - 1) * f) if street else floors * f + .5; W.bar("concrete", -.1, top, W.L + .1, top + .9, -.25, .1, (.86, .85, .83), None, ""); return W.y + top + .9

def tower(W, h, r, tint=(.2, .27, .32), stone=(.82, .76, .66), base=6.):
    """стеклянная высотка: навесной фасад, каменные рёбра, пояса через шесть этажей"""
    if W.L < .8: W.q("stone", 0, 0, W.L, h, 0, stone); return W.y + h
    f, n = 3.6, max(1, round(W.L / 1.5)); s = W.L / n; W.q("shop", 0, 0, W.L, base - .6, 0, (.3, .32, .33), uv=[(0, base - .6), (W.L, base - .6), (W.L, 0), (0, 0)]); W.bar("metal", 0, base - .6, W.L, base, 0, .35, (.5, .48, .45)); k, y = 0, base
    while y < h - 1:
        y1 = min(y + f, h)
        for i in range(n): t = .8 + r.random() * .4; W.q("curtain", i * s, y + .55, (i + 1) * s, y1, 0, tuple(c * t for c in tint), uv=[(0, 1), (1, 1), (1, 0), (0, 0)])
        W.q("curtain", 0, y, W.L, y + .55, 0, tuple(c * .5 for c in tint)); W.bar("metal", 0, y + .52, W.L, y + .58, 0, .06, (.55, .56, .58), W.D); k += 1
        if k % 6 == 0: W.bar("stone", 0, y1 - .5, W.L, y1 + .05, 0, .3, stone)
        y = y1
    for i in range(n + 1): W.bar("metal", i * s - .03, base, i * s + .03, h, 0, .12, (.6, .61, .63), W.D if i % 4 else None)
    for i in range(0, n + 1, 4): u = min(max(i * s, .35), W.L - .35); W.bar("stone", u - .3, 0, u + .3, h + .4, 0, .42, stone)
    W.bar("stone", -.2, h, W.L + .2, h + 1.6, -.4, .45, stone, None, ""); return W.y + h + 1.6
