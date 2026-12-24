"""Знаменитые здания Душанбе: python build.py [имя ...] → ../../data/landmarks/<имя>.glb

Контуры и повороты — настоящие (Overture/OSM, footprints.json); вид — по открытым фото с Викисклада (sources.json).
Модель стоит в осях карты: x — восток, y — север, начало — середина контура. Чего на фото не видно, достроено по симметрии.
"""
import json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *

HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, '..', '..', 'data', 'landmarks')
FOOT = json.load(open(os.path.join(HERE, 'footprints.json')))


def foot(k):
    r = FOOT[k]; xs, zs = [p[0] for p in r], [p[1] for p in r]; c = ((min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2)
    p = [(x - c[0], c[1] - z) for x, z in r]
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) < 0: p.reverse()
    return p, c


def centroid(r):
    a = [(p, q, p[0] * q[1] - q[0] * p[1]) for p, q in zip(r, r[1:] + r[:1])]; s = sum(t[2] for t in a) * 3
    return round(sum((p[0] + q[0]) * k for p, q, k in a) / s, 1), round(sum((p[1] + q[1]) * k for p, q, k in a) / s, 1)


def row(b, glass, frame, L, z, w, h, step, margin=1.0, **k):
    n = max(0, int((L - 2 * margin) / step + 0.35))
    for i in range(n): b.window(glass, frame, (i - (n - 1) / 2) * step, 0, z, w, h, **k)


def nation():  # Дворец нации
    b = Build('nation'); P, c = foot('nation')
    b.material('stone', '#f3ecdb', 0.7); b.material('trim', '#fffaf0', 0.6); b.material('gold', '#e3b03a', 0.28, 0.85); b.material('glass', '#22343f', 0.08, 0.5); b.material('base', '#cbbfa8', 0.85); b.material('roof', '#b9b2a4', 0.9)
    H = 25.0; b.prism('base', offset(P, 5.2), 0, 0.7); b.prism('base', offset(P, 4.4), 0.7, 0.7); b.prism('stone', P, 1.4, H, top=False)
    b.prism('trim', offset(P, 0.25), 1.4, 1.3); b.cornice('trim', P, 9.0, [(0.3, 0.35), (0.55, 0.25)])

    def wall(L, i):
        q, r = P[i], P[(i + 1) % len(P)]; nx = (r[1] - q[1]) / L  # наружу по x
        if L > 5:
            row(b, 'glass', 'trim', L, 3.6, 1.9, 3.9, 4.2, bars=(1, 1), sill=False); row(b, 'glass', 'trim', L, 11.2, 1.9, 5.2, 4.2, bars=(1, 2), kind='round'); row(b, 'glass', 'trim', L, 18.8, 1.9, 3.6, 4.2, bars=(1, 1))
            n = max(1, round(L / 4.2)); colon = abs(nx) > 0.6
            for k in range(n + 1):
                x = (k / n - 0.5) * (L - (1.6 if colon else 0.8))
                if colon: b.column('trim', x, -2.1, 1.4, H - 1.0, 0.85, seg=7)
                else: b.box('trim', x, 0, 1.4, 0.9, 0.7, H - 1)
        elif L > 2: b.window('glass', 'trim', 0, 0, 3.6, min(1.5, L * 0.55), 3.9, sill=False); b.window('glass', 'trim', 0, 0, 11.2, min(1.5, L * 0.55), 5.2, kind='round'); b.window('glass', 'trim', 0, 0, 18.8, min(1.5, L * 0.55), 3.6)
    b.wall_rows(P, wall)
    # полукруглые портики: колонны по дуге
    for i, p in enumerate(P):
        q, r = P[i - 1], P[(i + 1) % len(P)]
        if math.dist(p, q) < 5 and math.dist(p, r) < 5.2 and (abs(p[0]) > 37.5 or abs(p[1]) > 60.5): o = offset(P, 2.1)[i]; b.column('trim', o[0], o[1], 1.4, H - 1.0, 0.85, seg=7)
    z = b.cornice('trim', P, 1.4 + H - 1.0, [(3.1, 1.5), (3.4, 0.3), (3.2, 1.2), (3.9, 0.45), (4.3, 0.4)])
    A = offset(P, 1.6); b.prism('stone', A, z, 2.2); b.prism('trim', offset(P, 1.9), z + 2.2, 0.4); top = z + 2.6; b.prism('roof', offset(P, 1.2), top, 0.05)
    for k in (-1, 1): b.prism('stone', rect(0, k * 26, 26, 14), top, 2.4); b.prism('trim', rect(0, k * 26, 27, 15), top + 2.4, 0.4)
    # барабан и купол
    R = 13.0; b.prism('stone', ring(0, 0, R + 3, 32), top, 1.6); b.lathe('stone', 0, 0, [(R - 0.4, top + 1.6), (R - 0.4, top + 6.6)], 32)
    for i in range(24):
        a = 2 * PI * i / 24
        with b.at(math.cos(a) * (R + 0.5), math.sin(a) * (R + 0.5), 0, a + PI / 2): b.box('trim', 0, 0, top + 1.6, 0.6, 0.6, 5.0)
        a += PI / 24; b.window('glass', 'trim', math.cos(a) * (R - 0.42), math.sin(a) * (R - 0.42), top + 2.4, 1.3, 3.2, rot=a + PI / 2, kind='round', sill=False)
    b.prism('trim', ring(0, 0, R + 1.1, 32), top + 6.6, 0.8, bottom=True); b.dome('gold', 0, 0, top + 7.4, R, 9.2, seg=48, rings=9, rib='gold', ribs=24); b.lathe('gold', 0, 0, [(1.8, top + 16.4), (1.8, top + 17.6), (0.6, top + 18.6), (0.25, top + 19.4), (0.12, top + 25), (0, top + 25.1)], 12)
    # парадные лестницы
    for s in (-1, 1):
        with b.at(s * 48.5, 0, 0, s * PI / 2): b.stairs('base', 0, 0, 0, 26, 8, rise=0.175, step=0.6)
    return b, c


def turned(P, rot):
    """Контур в осях, повёрнутых на rot (как внутри b.at(0, 0, 0, rot))."""
    c, s = math.cos(rot), math.sin(rot); return [(x * c + y * s, -x * s + y * c) for x, y in P]


def opera():  # Театр оперы и балета имени Айни, 1940-е
    b = Build('opera'); P, c = foot('opera')
    b.material('wall', '#f1e2bf', 0.8); b.material('trim', '#fffaf0', 0.6); b.material('gold', '#cfa24a', 0.4, 0.6); b.material('glass', '#3a4448', 0.1, 0.4); b.material('wood', '#7a4a2c', 0.6); b.material('base', '#e2d8c4', 0.85); b.material('roof', '#a9a297', 0.9); b.material('blue', '#3f86c4', 0.7); b.material('green', '#8cc27a', 0.7)
    rot = -math.atan2(0.77, 0.64); T = turned(P, rot)
    with b.at(0, 0, 0, rot):
        H = 18.2; b.prism('wall', T, 0, H, top=False); b.prism('base', offset(T, 0.25), 0, 1.1); z = b.cornice('trim', T, H - 3.4, [(0.35, 0.5), (0.2, 1.5), (0.6, 0.4), (1.2, 0.45), (1.45, 0.3)]); b.prism('wall', offset(T, 0.1), z, 1.7); b.prism('trim', offset(T, 0.3), z + 1.7, 0.3); b.prism('roof', T, z + 1.6, 0.05)
        b.prism('wall', rect(2, 24, 27, 24), z, 7.5); b.cornice('trim', rect(2, 24, 27, 24), z + 7.0, [(0.3, 0.4), (0.7, 0.3)])  # сценическая коробка
        def side(L, i):
            q, r = T[i], T[(i + 1) % len(T)]
            if L > 9 and min(q[1], r[1]) > -36: row(b, 'glass', 'trim', L, 5.2, 1.6, 3.4, 4.0); row(b, 'glass', 'trim', L, 10.2, 1.6, 2.9, 4.0); row(b, 'glass', 'trim', L, 1.6, 1.5, 1.7, 4.0, sill=False)
        b.wall_rows(T, side)
        X, F, R = 0.4, -40.4, -35.1  # середина, лицо павильонов, линия ниши
        # высокое крыльцо и двери
        b.prism('base', rect(X, F + 1.2, 27.5, 8.0), 0, 4.2); b.prism('wall', rect(X, F - 3.6, 15.4, 3.4), 0, 4.2); b.prism('trim', rect(X, F - 3.6, 16.2, 4.0), 4.2, 0.35)
        for x in (-4.4, 0, 4.4):
            with b.at(X + x, F - 5.32): b.box('trim', 0, 0, 0, 2.5, 0.24, 3.6); b.box('wood', 0, -0.1, 0.1, 1.9, 0.16, 3.1); b.box('gold', 0, -0.19, 1.4, 0.08, 0.06, 0.5)
        for s in (-1, 1):  # боковые лестницы вдоль стены
            for k in range(14): b.box('base', X + s * (8.4 + k * 0.42), F - 3.4, 0, 0.42, 3.0, 4.2 - k * 0.3)
            b.box('trim', X + s * 11.2, F - 5.0, 0, 6.4, 0.35, 1.2)
        # колонны: шесть впереди, две в глубине, у павильонов — ещё по одной
        zc, hc = 4.5, H - 3.4 - 4.5
        for x in (-7.3, -5.4, -1.9, 1.9, 5.4, 7.3): ion(b, X + x, F - 3.4, zc, hc, 0.62)
        for x in (-10.4, 10.4, -13.6, 13.6): ion(b, X + x, F - 0.4, zc, hc, 0.62)
        b.prism('trim', rect(X, F - 1.6, 17.6, 5.2), H - 3.4, 1.9, bottom=True); z2 = b.cornice('trim', rect(X, F - 1.6, 17.6, 5.2), H - 1.5, [(0.5, 0.4), (1.0, 0.45), (1.3, 0.3)])
        b.prism('trim', rect(X, F + 2.6, 28, 7.2), H - 3.4, 1.9, bottom=True); b.cornice('trim', rect(X, F + 2.6, 28, 7.2), H - 1.5, [(0.4, 0.4), (0.8, 0.45), (1.0, 0.3)])
        b.prism('wall', rect(X, F + 1.0, 15.8, 6), z2, 2.6); b.prism('trim', rect(X, F + 1.0, 16.4, 6.6), z2 + 2.6, 0.4)
        for k in range(5): b.box('gold', X + (k - 2) * 3.0, F - 2.05, z2 + 0.6, 2.5, 0.14, 1.5); b.lathe('trim', X + (k - 2) * 3.0, F - 2.2, [(0.45, z2 + 1.1), (0.45, z2 + 1.6)], 8)
        # окна в нише: два яруса, балкон с балюстрадой
        for x in (-10.6, -4.9, 0, 4.9, 10.6): b.window('glass', 'trim', X + x * 0.98, R, 6.0, 2.0, 4.3, bars=(1, 2)); b.window('glass', 'trim', X + x * 0.98, R, 11.6, 2.0, 2.8, bars=(1, 1))
        b.box('wood', X, R - 0.1, 4.4, 1.7, 0.14, 2.9); b.box('trim', X, R - 1.0, 10.6, 15, 1.8, 0.3, bottom=True); balus(b, X, F - 5.3, 4.55, 15.4); balus(b, X, R - 1.8, 10.9, 15)
        for s in (-1, 1):  # павильоны: афиши, балкончики, лепнина
            px = X + s * 17.4; b.box('blue' if s < 0 else 'green', px, F - 0.06, 5.6, 3.6, 0.1, 9.0); b.box('trim', px + s * 0, F - 0.5, 3.7, 6.6, 1.2, 0.35, bottom=True); balus(b, px, F - 1.0, 4.05, 6.4); b.window('wood', 'trim', px, F, 1.3, 1.3, 1.5, sill=False)
            for q in (-3.0, 3.0): b.box('trim', px + q, F, 4.4, 0.9, 0.5, hc + 0.1)
            b.box('gold', px, F - 0.6, H + 0.3, 1.6, 0.3, 1.2)
    return b, c


def ion(b, x, y, z, h, r):  # ионическая колонна с завитками
    b.column('trim', x, y, z, h, r, seg=8)
    for s in (-1, 1):
        with b.at(x + s * r * 1.15, y): b.box('trim', 0, 0, z + h - r * 1.5, r * 0.7, r * 2.4, r * 0.75)


def balus(b, x, y, z, w, key='trim', h=0.95):
    b.box(key, x, y, z + h - 0.16, w, 0.32, 0.16, bottom=True); b.box(key, x, y, z, w, 0.32, 0.14); n = max(2, int(w / 0.75))
    for i in range(n): b.lathe(key, x + (i - (n - 1) / 2) * w / n, y, [(0.07, z + 0.14), (0.14, z + 0.36), (0.07, z + h - 0.16)], 5)


def vahdat():  # Кохи Вахдат после обновления фасада
    b = Build('vahdat'); P, c = foot('vahdat')
    b.material('white', '#fbfaf6', 0.55); b.material('stone', '#e4d6bb', 0.7); b.material('glass', '#1c4a86', 0.12, 0.35); b.material('glassd', '#26313a', 0.1, 0.4); b.material('gold', '#c9a24c', 0.35, 0.7); b.material('roof', '#bdb8ae', 0.9)
    W, F0, Fc, H = 45.4, 26.3, 33.4, 16.2; rot = -PI / 2  # фасад смотрит на запад
    b.prism('white', P, 5.0, H - 5.0, top=False); b.prism('stone', offset(P, -1.2), 0, 5.0); b.prism('roof', P, H, 0.05)
    with b.at(0, 0.6, 0, rot):
        bays = [(-3, F0), (-2, F0), (-1, Fc), (0, Fc), (1, Fc), (2, F0), (3, F0)]; bw = W / 7
        b.prism('white', rect(0, -(F0 + Fc) / 2 + 1, bw * 3 + 0.4, Fc - F0 + 2), 5.0, H - 5.0); b.prism('stone', rect(0, -(F0 + Fc) / 2 + 2.6, bw * 3 - 1.5, Fc - F0), 0, 5); b.prism('white', rect(0, -F0 + 3, W, 6), 5.0, H - 5.0)
        for i, f in bays:
            x = i * bw; y = -f - 0.02
            with b.at(x, y):
                b.window('glass', 'white', 0, 0, 5.6, 3.5, 7.9, kind='round', bars=(0, 3), sill=False, t=0.2); b.lattice('white', 0, -0.12, 5.7, 1.75, 7.2, 0.88, bar=0.17, depth=0.3)
                for s in (-1, 1): twist(b, s * 2.15, -0.35, 5.3, 6.6, 0.27); b.box('white', s * 2.8, 0, 5.0, 0.8, 0.5, 8.6)
            if abs(i) > 1: b.box('glassd', x, y + 1.3, 0.6, bw - 1.2, 0.1, 3.2); b.lattice('white', x, y + 1.15, 0.6, bw - 1.2, 3.2, 1.25, bar=0.12)
            else: b.box('glassd', x, y + 1.7, 0.4, bw - 1.6, 0.1, 3.8)
        for i in range(8): b.box('stone', (i - 3.5) * bw, -(Fc if 1.6 < i < 5.4 else F0) + 0.5, 0, 1.1, 1.1, 4.4)
        for x, w, f in ((0, bw * 3 + 1.4, Fc), (-2.5 * bw, bw * 2, F0), (2.5 * bw, bw * 2, F0)):
            b.box('white', x, -f - 0.4, 4.2, w, 2.6, 0.8, bottom=True); b.lattice('white', x, -f - 1.55, 5.0, w, 0.95, 0.95, bar=0.13); b.box('white', x, -f - 1.55, 5.95, w, 0.35, 0.16, bottom=True)
        for p, q in ((rect(0, -(F0 + Fc) / 2 + 1, bw * 3 + 0.4, Fc - F0 + 2), 0.35), (rect(0, 1.5, W, 2 * F0 + 2.8), 0)):
            z = b.cornice('white', p, H - 1.6 + q, [(0.25, 0.4), (0.6, 0.5), (1.1, 0.35), (1.7, 0.4), (1.5, 1.0), (1.8, 0.25)])
        b.prism('white', rect(0, -Fc + 7, bw * 3.7, 10), H, 2.8); b.text('gold', 'ҚОХИ  ВАҲДАТ', 0, -Fc - 1.2, z + 0.75, 1.9, depth=0.3, width=15); b.box('gold', 0, -Fc - 1.2, z + 0.5, 15.4, 0.2, 0.12)
        b.lathe('white', 0, -Fc + 7, [(0.05, H + 2.8), (0.04, H + 8)], 6)
        b.stairs('stone', 0, -Fc - 1.2, 0, 17, 4, step=0.5, rise=0.15)
    b.wall_rows(P, lambda L, i: row(b, 'glass', 'white', L, 6.6, 1.8, 5.6, 4.4, kind='round') if L > 30 else None)
    return b, c


def twist(b, x, y, z, h, r, key='white', seg=8, turns=2.5, n=14):  # витая колонка
    v, f = [], []
    for j in range(n + 1):
        for i in range(seg):
            a = 2 * PI * i / seg + turns * PI * j / n; k = r * (1 if i % 2 else 0.78); v.append((x + math.cos(a) * k, y + math.sin(a) * k, z + 0.3 + (h - 0.6) * j / n))
    for j in range(n):
        for i in range(seg): p, q = j * seg + i, j * seg + (i + 1) % seg; f.append((p, q, q + seg, p + seg))
    b.put(key, v, f, True); b.box(key, x, y, z, r * 2.7, r * 2.7, 0.3); b.box(key, x, y, z + h - 0.3, r * 2.8, r * 2.8, 0.3)


def museum():  # Национальный музей Таджикистана
    b = Build('museum'); P, c = foot('museum'); P = [p for p in P if not p[0] > 46]  # выступ с востока — козырёк входа
    b.material('brown', '#8c5f4c', 0.55); b.material('trim', '#efe3ca', 0.65); b.material('grey', '#b9b6ae', 0.8); b.material('glass', '#2f5c84', 0.08, 0.5); b.material('steel', '#8f979c', 0.35, 0.7); b.material('gold', '#c98a3a', 0.45, 0.4); b.material('roof', '#8a837b', 0.9); b.material('step', '#c9c1b2', 0.85)
    B, H = 6.8, 19.5; b.prism('grey', offset(P, 0.6), 0, B); b.prism('trim', offset(P, 0.9), B, 0.5); b.prism('brown', P, B, H - B, top=False)
    def wall(L, i):
        if L < 4.4: return
        n = max(1, round(L / 5.7)); st = L / n
        for k in range(n):
            x = (k - (n - 1) / 2) * st
            if st > 4: b.window('glass', 'trim', x, 0, B + 1.6, 1.9, 8.4, kind='round', bars=(1, 4), t=0.3)
        for k in range(n + 1): b.column('trim', (k / n - 0.5) * (L - 1.2), -1.15, B + 0.5, H - B - 2.6, 0.55, seg=7)
        for r in range(1, 5):  # швы каменной облицовки цоколя
            b.box('step', 0, -0.62, r * 1.35, L, 0.05, 0.06, bottom=True)
        for r in range(1, 9): b.box('trim', 0, -0.005, B + 0.5 + r * 1.35, L, 0.03, 0.03, bottom=True)
    b.wall_rows(P, wall); z = b.cornice('trim', P, H - 2.1, [(1.9, 1.3), (2.1, 0.25), (2.5, 0.45), (2.8, 0.3)]); b.prism('roof', offset(P, 1.5), z, 0.1)
    with b.at(43.2, -10.6, 0, PI / 2):  # козырёк главного входа с востока, к бассейну
        for x in (-9.4, -3.4, 3.4, 9.4): b.box('trim', x, -7.4, 0, 0.9, 0.9, 6.2)
        b.prism('trim', rect(0, -4.2, 21, 8.6), 6.2, 0.9, bottom=True); b.cornice('trim', rect(0, -4.2, 21, 8.6), 7.1, [(0.4, 0.3)]); balus(b, 0, -8.2, 7.4, 20.6); b.box('glass', 0, -0.75, 0.6, 15, 0.3, 5.2); b.stairs('step', 0, -8.6, 0, 20, 4, step=0.5, rise=0.15)
        for k in range(6): b.box('trim', (k - 2.5) * 2.6, -0.95, 0.6, 0.18, 0.1, 5.2)
    # бурый аттик и пять световых фонарей «пилой» вдоль восточной стороны
    b.prism('brown', rect(33.5, -17, 15, 19), z, 4.6); b.prism('trim', rect(33.5, -17, 15.5, 19.5), z + 4.6, 0.3)
    for k in range(5):
        y = -4.6 + k * 10.6; v = [(x, yy, zz) for x in (27.0, 40.4) for yy, zz in ((y, z), (y, z + 5.0), (y + 3.2, z + 5.0), (y + 9.4, z + 1.2), (y + 9.4, z))]; b.put('brown', v, [(0, 1, 2, 3, 4), (9, 8, 7, 6, 5), (5, 6, 1, 0), (6, 7, 2, 1), (8, 9, 4, 3)]); b.put('glass', [(27.0, y + 3.2, z + 5.0), (40.4, y + 3.2, z + 5.0), (40.4, y + 9.4, z + 1.2), (27.0, y + 9.4, z + 1.2)], [(0, 1, 2, 3)])
    # «глаз» — наклонный эллипс над круглым атриумом
    n = 40; cx, cy = -1.0, -2.0; lo, hi = [], []
    for i in range(n): a = 2 * PI * i / n; x, y = math.cos(a) * 25, math.sin(a) * 16; lo.append((cx + x * 0.86, cy + y * 0.86, z)); hi.append((cx + x, cy + y, z + 6.0 - y * 0.15 + x * 0.04))
    b.put('steel', lo + hi, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)], True); mid = [(cx + (p[0] - cx) * 0.86, cy + (p[1] - cy) * 0.86, p[2] + 0.25) for p in hi]; inn = [(cx + (p[0] - cx) * 0.5, cy + (p[1] - cy) * 0.5, z + 6.4 - (p[1] - cy) * 0.08 + (p[0] - cx) * 0.025) for p in hi]
    b.put('steel', hi + mid, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]); b.put('gold', mid + inn, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]); b.put('glass', inn, [tuple(range(n))])
    return b, c


def circus():  # Цирк, 1976: шатёр из складок над стеклянным фойе
    b = Build('circus'); P, c = foot('circus')
    b.material('white', '#f6f4ee', 0.6); b.material('glass', '#2b3c44', 0.08, 0.5); b.material('base', '#b9b1a3', 0.85); b.material('red', '#c8322b', 0.5); b.material('green', '#1f9a52', 0.5); b.material('grey', '#d5d2c9', 0.7)
    R = 35.5; b.prism('base', ring(0, 0, R + 4, 48), 0, 0.9); b.stairs('base', 0, -R - 3.6, 0, 22, 5, step=0.5, rise=0.18)
    b.lathe('glass', 0, 0, [(R - 9, 0.9), (R - 9, 8.6)], 48, smooth=False); b.lathe('white', 0, 0, [(R - 8.8, 4.4), (R - 7.4, 4.4), (R - 7.4, 5.3), (R - 8.8, 5.3)], 48, smooth=False)
    for i in range(48):
        a = 2 * PI * i / 48
        with b.at(math.cos(a) * (R - 8.9), math.sin(a) * (R - 8.9), 0, a + PI / 2): b.box('white', 0, 0, 0.9, 0.22, 0.3, 7.7)
        if i % 2 == 0:
            with b.at(math.cos(a) * (R - 3.4), math.sin(a) * (R - 3.4), 0, a + PI / 2): b.box('white', 0, 0, 0.9, 0.55, 0.9, 8.2, taper=0.7)
    # складчатый зонт: рёбра через одно выше, край нависает
    n = 96; r0, r1, r2 = R + 3.2, R - 6, 8.6; v, f = [], []
    for r, z, d in ((r0, 9.4, 0.65), (r0 - 0.5, 10.2, 0.75), (r1, 12.6, 0.6), (r2, 17.6, 0.18)):
        for i in range(n): a = 2 * PI * i / n; v.append((math.cos(a) * r, math.sin(a) * r, z + (d if i % 2 else -d)))
    for j in range(3):
        for i in range(n): p, q = j * n + i, j * n + (i + 1) % n; f.append((p, q, q + n, p + n))
    b.put('white', v, f); u = [(math.cos(2 * PI * i / n) * r, math.sin(2 * PI * i / n) * r, z) for r, z in ((r0, 9.1), (R - 9, 8.4)) for i in range(n)]; b.put('grey', u, [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)]); b.put('white', v[:n] + u[:n], [(n + i, n + (i + 1) % n, (i + 1) % n, i) for i in range(n)])
    b.lathe('white', 0, 0, [(8.2, 17.0), (8.2, 21.0), (8.5, 21.0), (8.5, 21.5), (7.6, 21.5), (0, 21.9)], 48, smooth=False, flute=0.03)
    for word, mat, a0 in (('ЦИРК', 'red', -PI / 2 - 0.55), ('СИРК', 'green', -PI / 2 + 0.55), ('ЦИРК', 'red', PI / 2 - 0.55), ('СИРК', 'green', PI / 2 + 0.55)):
        for i, ch in enumerate(word):
            a = a0 + (i - 1.5) * 0.235
            with b.at(math.cos(a) * 8.75, math.sin(a) * 8.75, 0, a + PI / 2): b.text(mat, ch, 0, 0, 18.4, 2.2, depth=0.3)
    return b, c


def istiqlol():  # Монумент «Истиқлол ва Озодӣ», 121 м
    b = Build('istiqlol'); P, c = foot('istiqlol')
    b.material('stone', '#f4e8cf', 0.65); b.material('trim', '#fffaf0', 0.55); b.material('glass', '#3d5f86', 0.08, 0.55); b.material('gold', '#e2a92c', 0.25, 0.9); b.material('dome', '#c9d2d6', 0.4, 0.3); b.material('step', '#d2c4aa', 0.85)
    b.prism('step', offset(P, 5), 0, 0.5); b.prism('step', offset(P, 3), 0.5, 0.5); b.prism('stone', P, 1, 11.5); b.cornice('trim', P, 11.2, [(0.4, 0.5), (0.9, 0.5), (1.3, 0.4)]); b.wall_rows(P, lambda L, i: b.window('glass', 'trim', 0, 0, 2.2, min(3.4, L * 0.5), 6.6, kind='round', sill=False) if L > 4 else None)
    for k in range(8):  # беседки с куполами по краю основания
        a = PI / 8 * (2 * k) + PI / 8; r = 34 if k % 2 else 34; x, y = math.cos(a) * r, math.sin(a) * r
        for q in range(8): b.lathe('trim', x + math.cos(q * PI / 4) * 3.0, y + math.sin(q * PI / 4) * 3.0, [(0.32, 12.5), (0.28, 16.6)], 8)
        b.lathe('trim', x, y, [(3.6, 16.6), (3.9, 17.0), (3.9, 17.5), (3.3, 17.6)], 24, smooth=False); b.dome('dome', x, y, 17.6, 3.3, 3.0, seg=20, rings=6, rib='trim', ribs=10); b.finial('gold', x, y, 20.5, 2.2)
    # раструб основания: стекло и белые рёбра
    prof = [(31 - 21.5 * (t / 10) ** 0.62, 12.5 + 17.5 * t / 10) for t in range(11)]; b.lathe('glass', 0, 0, prof, 48)
    for k in range(24):
        a = 2 * PI * k / 24; w = 0.42; v, f = [], []
        for r, z in prof:
            for q in (-w, w): v.append((math.cos(a) * (r + 0.7) - math.sin(a) * q, math.sin(a) * (r + 0.7) + math.cos(a) * q, z)); v.append((math.cos(a) * (r - 0.2) - math.sin(a) * q, math.sin(a) * (r - 0.2) + math.cos(a) * q, z))
        for j in range(len(prof) - 1): o = 4 * j; f += [(o, o + 2, o + 6, o + 4), (o + 1, o, o + 4, o + 5), (o + 2, o + 3, o + 7, o + 6)]
        b.put('trim', v, f)
    # резное кольцо
    b.lathe('trim', 0, 0, [(9.5, 29.4), (15.5, 30.0), (16.4, 30.6), (16.4, 31.2), (15.8, 31.4), (15.8, 35.0), (16.6, 35.2), (16.6, 36.0), (14.5, 36.2), (9.0, 36.4)], 48, smooth=False)
    for k in range(48):
        a = 2 * PI * k / 48
        with b.at(math.cos(a) * 15.8, math.sin(a) * 15.8, 0, a + PI / 2): b.box('gold', 0, 0, 32.0, 1.0, 0.16, 2.2); b.box('stone', 0, -0.1, 32.5, 0.5, 0.2, 1.2)
    # стеклянный ствол с перехватами
    R = lambda z: 8.3 - 1.9 * (z - 36) / 52; b.lathe('glass', 0, 0, [(R(z), z) for z in range(36, 89, 4)], 32)
    for z in range(40, 88, 4): b.lathe('trim', 0, 0, [(R(z) + 0.02, z), (R(z) + 0.18, z), (R(z) + 0.18, z + 0.35), (R(z) + 0.02, z + 0.35)], 32, smooth=False)
    for s in range(4):  # витые белые ленты с узором
        n, v, f = 44, [], []; g = []
        for j in range(n + 1):
            z = 36 + 52 * j / n; a = s * PI / 2 + 1.35 * PI * j / n; r = R(z) + 0.75
            for q in (-1, 1):
                da = q * 0.16; v += [(math.cos(a + da) * r, math.sin(a + da) * r, z - q * 0.75), (math.cos(a + da) * (r - 0.75), math.sin(a + da) * (r - 0.75), z - q * 0.75)]
            if j % 2 == 0 and 0 < j < n: g.append((a, r, z))
        for j in range(n): o = 4 * j; f += [(o, o + 2, o + 6, o + 4), (o + 1, o, o + 4, o + 5), (o + 2, o + 3, o + 7, o + 6)]
        b.put('trim', v, f)
        for a, r, z in g:
            with b.at(math.cos(a) * r, math.sin(a) * r, 0, a + PI / 2): b.box('gold', 0, 0, z - 0.5, 0.9, 0.14, 1.0)
    # смотровые барабаны и корона
    b.lathe('trim', 0, 0, [(6.4, 86.5), (8.2, 88.5), (9.6, 89.6), (9.6, 90.4), (9.0, 90.6), (9.0, 93.6), (9.8, 94.0), (9.8, 94.8), (8.0, 95.2)], 40, smooth=False); b.lathe('trim', 0, 0, [(7.4, 95.2), (7.4, 96.0), (8.6, 97.6), (9.2, 98.2), (9.2, 99.0), (8.4, 99.2), (8.4, 101.6), (9.0, 102.0), (9.0, 102.8), (7.6, 103.2)], 40, smooth=False)
    for k in range(40):
        a = 2 * PI * k / 40
        for r, z, h in ((9.02, 91.0, 2.2), (8.42, 99.5, 1.8)):
            with b.at(math.cos(a) * r, math.sin(a) * r, 0, a + PI / 2): b.box('glass', 0, 0, z, 0.85, 0.12, h)
        if k % 2 == 0:
            with b.at(math.cos(a) * 9.6, math.sin(a) * 9.6, 0, a + PI / 2): b.box('gold', 0, 0, 89.7, 0.5, 0.14, 0.55)
    b.lathe('stone', 0, 0, [(7.8, 103.0), (7.4, 105.0), (6.0, 107.2), (4.4, 109.0), (3.4, 110.6), (3.4, 111.4), (2.4, 111.8)], 32, flute=0.05)
    b.lathe('gold', 0, 0, [(2.2, 111.6), (2.2, 113.0), (2.9, 113.4), (3.4, 115.0), (3.4, 116.0), (2.6, 116.2)], 24)
    for k in range(8): a = PI / 4 * k; b.lathe('gold', math.cos(a) * 3.2, math.sin(a) * 3.2, [(0.55, 116.0), (0.75, 117.0), (0.3, 118.0), (0, 118.9)], 8)
    b.dome('gold', 0, 0, 116.0, 2.5, 2.4, seg=20, rings=5); b.finial('gold', 0, 0, 118.2, 2.8)
    return b, c


def parliament():  # новый парламент, 2024
    b = Build('parliament'); P, c = foot('parliament')
    b.material('white', '#fbfaf7', 0.5); b.material('trim', '#ffffff', 0.45); b.material('glass', '#4a5963', 0.1, 0.4); b.material('blue', '#2f5f9e', 0.35, 0.2); b.material('gold', '#d9a63a', 0.3, 0.8); b.material('step', '#dcdad4', 0.8); b.material('roof', '#c4c2bc', 0.9); b.material('wood', '#8a5a34', 0.6)
    H = 19.0; b.prism('step', offset(P, 1.2), 0, 1.6); b.prism('white', P, 1.6, H - 1.6, top=False); z = b.cornice('trim', P, H - 2.2, [(0.3, 0.4), (0.15, 0.9), (0.6, 0.35), (1.1, 0.4), (1.35, 0.25)]); b.prism('white', offset(P, -0.2), z, 1.5); b.prism('trim', offset(P, 0.1), z + 1.5, 0.3); b.prism('roof', offset(P, -0.3), z + 1.2, 0.35)
    b.cornice('trim', P, 5.6, [(0.35, 0.35), (0.55, 0.25)])
    def wall(L, i):
        if L < 3: return
        q, r = P[i], P[(i + 1) % len(P)]
        if L > 35 and q[0] < -50 and abs(q[1] + r[1]) / 2 < 6: return
        if L < 17: b.box('white', 0, 0, 6.2, 4.2, 0.5, 9.6); b.lattice('trim', 0, -0.3, 6.6, 3.0, 8.4, 1.5, bar=0.2); b.window('glass', 'trim', 0, 0.02, 2.0, 1.5, 2.8, sill=False); return
        n = max(2, round(L / 4.4)); st = (L - 3) / n
        for k in range(n): x = (k - (n - 1) / 2) * st; b.window('glass', 'trim', x, 0, 2.0, 1.6, 2.7, sill=False); b.window('glass', 'trim', x, 0, 6.7, 1.8, 5.0, bars=(1, 2)); b.window('glass', 'trim', x, 0, 13.1, 1.8, 2.4)
        for k in range(n + 1): b.column('trim', (k - n / 2) * st, -0.95, 6.2, H - 2.2 - 6.2, 0.5, seg=8, flute=0)
    b.wall_rows(P, wall)
    def cupola(x, y, r=4.4):
        b.box('white', x, y, z, r * 2.5, r * 2.5, 2.6); b.prism('trim', rect(x, y, r * 2.7, r * 2.7), z + 2.6, 0.4, bottom=True); b.lathe('white', x, y, [(r, z + 3.0), (r, z + 5.2), (r * 1.1, z + 5.4), (r * 1.1, z + 5.8)], 24, smooth=False); b.lathe('blue', x, y, [(r * 1.0, z + 5.8), (r * 0.97, z + 7.2)], 24); b.dome('white', x, y, z + 7.2, r * 0.97, r * 0.75, seg=24, rings=6, rib='trim', ribs=12); b.finial('gold', x, y, z + 7.1 + r * 0.72, 3.4)
        for s in (-1, 1):
            for t in (-1, 1): b.lathe('trim', x + s * r * 1.1, y + t * r * 1.1, [(0.5, z + 3), (0.6, z + 4.2), (0.2, z + 5.0), (0, z + 6.4)], 8)
    X = lambda x: x - c[0]; Y = lambda zz: c[1] - zz
    for x, zz in ((884, -226), (936, -226), (882.5, -53), (933.5, -53)): cupola(X(x), Y(zz))
    cupola(X(985), Y(-109), 3.6); cupola(X(985), Y(-170), 3.6)
    # повышенная середина: портик на проспект Рудаки с надписью, над ним ярус окон, ступень и большой купол
    x0, x1, y0, y1 = X(873.2), X(941), Y(-105.7), Y(-170.4); mid = rect((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0); b.prism('white', mid, H - 1, 9.4); z0 = z; z = b.cornice('trim', mid, H + 7.4, [(0.3, 0.4), (0.7, 0.4), (1.2, 0.35)])
    with b.at((x0 + x1) / 2, (y0 + y1) / 2): b.wall_rows(rect(0, 0, x1 - x0, y1 - y0), lambda L, i: row(b, 'glass', 'trim', L, H + 2.2, 2.0, 3.6, 4.6))
    ym = (y0 + y1) / 2
    with b.at(X(877), ym, 0, -PI / 2):
        b.prism('white', rect(0, 0.2, 46, 6), H - 4.6, 5.6, bottom=True); b.cornice('trim', rect(0, -0.6, 42, 6.6), H - 5.0, [(0.2, 0.5), (0.4, 0.3)]); b.cornice('trim', rect(0, -0.6, 42, 6.6), H - 0.6, [(0.4, 0.4), (0.9, 0.4), (1.3, 0.3)]); b.text('gold', 'ПАРЛУМОНИ   ТОҶИКИСТОН', 0, -4.2, H - 3.2, 1.7, depth=0.3, width=25)
        for k in range(7): x = (k - 3) * 5.6; b.window('glass', 'trim', x, 0.0, 5.4, 2.8, 8.4, kind='round', bars=(2, 5), sill=False)
        for k in range(8):
            for q in (-0.85, 0.85): b.column('trim', (k - 3.5) * 5.6 + q, -2.6, 5.0, H - 9.8, 0.62, seg=9)
        b.box('step', 0, -2.2, 0, 42, 5.4, 5.0); b.box('wood', 0, -0.2, 5.0, 2.8, 0.2, 5.0); b.stairs('step', 0, -4.8, 0, 26, 20, step=0.42, rise=0.25)
        for q in (-15, 15): b.box('step', q, -8.4, 0, 3.0, 8.0, 3.4); b.lathe('trim', q, -11, [(1.0, 3.4), (1.2, 4.4), (0.5, 5.0), (0.9, 5.8), (0.2, 7.2), (0, 8.2)], 12)
    for x, zz in ((880, -164.5), (880, -112)): cupola(X(x), Y(zz), 4.0)
    mx, my = X(907), ym; b.prism('white', rect(mx, my, 40, 40), z, 6.2); z1 = b.cornice('trim', rect(mx, my, 40, 40), z + 5.4, [(0.3, 0.4), (0.9, 0.4), (1.2, 0.3)])
    with b.at(mx, my): b.wall_rows(rect(0, 0, 40, 40), lambda L, i: [b.box('trim', (k - 2) * 7, -0.0, z + 1.0, 4.6, 0.3, 3.6) or b.lattice('gold' if k % 2 else 'white', (k - 2) * 7, -0.16, z + 1.3, 4.0, 3.0, 1.0, bar=0.13) for k in range(5)])
    b.prism('white', ring(mx, my, 17.5, 8, PI / 8), z1, 3.2); b.prism('trim', ring(mx, my, 18.2, 8, PI / 8), z1 + 3.2, 0.5, bottom=True); R = 14.0; zz = z1 + 3.7; b.lathe('white', mx, my, [(R, zz), (R, zz + 6.4)], 48)
    for k in range(24):
        a = 2 * PI * k / 24
        with b.at(mx + math.cos(a) * (R + 0.6), my + math.sin(a) * (R + 0.6)): b.column('trim', 0, 0, zz, 6.4, 0.42, seg=6)
        a += PI / 24; b.window('glass', 'trim', mx + math.cos(a) * R, my + math.sin(a) * R, zz + 1.0, 1.6, 4.2, rot=a + PI / 2, kind='round', sill=False)
    b.lathe('trim', mx, my, [(R, zz + 6.4), (R + 1.5, zz + 6.6), (R + 1.5, zz + 7.4), (R + 0.3, zz + 7.6)], 48, smooth=False); b.lathe('blue', mx, my, [(R + 0.3, zz + 7.6), (R + 0.1, zz + 9.6)], 48); b.lathe('gold', mx, my, [(R + 0.1, zz + 9.6), (R + 0.35, zz + 9.7), (R + 0.35, zz + 10.0), (R, zz + 10.1)], 48, smooth=False); b.dome('white', mx, my, zz + 10.0, R, 10.6, seg=48, rings=9, rib='trim', ribs=24); b.lathe('white', mx, my, [(1.8, zz + 20.2), (1.8, zz + 22.2), (0, zz + 23.4)], 12); b.finial('gold', mx, my, zz + 22.8, 7)
    # балюстрада с вазонами
    def balu(L, i):
        n = max(1, round(L / 6))
        for k in range(n + 1): b.lathe('trim', (k / n - 0.5) * L, 0.4, [(0.45, z0 + 1.8), (0.62, z0 + 2.9), (0.15, z0 + 3.5), (0, z0 + 4.2)], 6)
    b.wall_rows(P, balu)
    with b.at(X(910), Y(-233.1), 0, PI):  # северный вход: портик и лестница
        for x in (-10.5, -6.3, -2.1, 2.1, 6.3, 10.5): b.column('trim', x, -5.2, 5.0, 11.4, 0.72, seg=8)
        b.box('step', 0, -3.2, 0, 26, 6.4, 5.0); b.prism('white', rect(0, -3.0, 25, 7), 16.4, 2.0, bottom=True); b.cornice('trim', rect(0, -3.0, 25, 7), 18.4, [(0.4, 0.4), (0.9, 0.4)]); b.stairs('step', 0, -6.4, 0, 22, 20, step=0.42, rise=0.25)
        for x in (-6.3, 0, 6.3): b.box('wood', x, -0.12, 5.0, 2.4, 0.2, 4.6)
    return b, c


def navruz():  # Кохи Навруз, 2014
    b = Build('navruz'); P, c = foot('navruz'); P = [p for p in P if not (abs(p[0]) < 17 and p[1] > 57)]  # место портала
    b.material('stone', '#d9b99a', 0.6); b.material('dark', '#8d6248', 0.55); b.material('white', '#fff8ea', 0.6); b.material('gold', '#d9a63a', 0.3, 0.8); b.material('glass', '#4b5b60', 0.1, 0.4); b.material('step', '#cdb79c', 0.85); b.material('dome', '#3f8fa8', 0.35, 0.25); b.material('lightsign', '#ffffff', 0.5, glow='#ffffff', power=0.6)
    H = 21.0; b.prism('step', offset(P, 2.4), 0, 1.0); b.prism('white', P, 1.0, H - 1.0); T = offset(P, 0.3)
    b.cornice('stone', P, H - 2.6, [(0.5, 1.2), (0.9, 0.4), (1.4, 0.4), (0.7, 1.6), (0.9, 0.35)]); b.cornice('stone', P, 10.2, [(0.6, 0.9), (1.0, 0.4), (0.5, 0.9)]); b.prism('stone', offset(P, 0.25), 0.9, 1.3)
    def wall(L, i):
        if L < 5: return
        n = max(1, round(L / 6.2)); st = L / n
        for k in range(n): x = (k - (n - 1) / 2) * st; b.window('glass', 'white', x, 0, 3.0, 2.2, 5.4, bars=(1, 2)); b.window('glass', 'white', x, 0, 13.0, 2.2, 4.4, kind='round', bars=(1, 1)); b.box('gold', x, -0.06, 11.0, 2.6, 0.1, 0.25)
        for k in range(n + 1):
            x = (k / n - 0.5) * (L - 1.6)
            for q in (-0.62, 0.62): b.box('stone', x + q, -0.5, 1.0, 0.85, 1.0, H - 3.4); b.box('dark', x + q, -1.02, 2.4, 0.34, 0.12, 7.4); b.box('dark', x + q, -1.02, 12.6, 0.34, 0.12, 5.4)
            b.box('stone', x, -0.6, H + 1.2, 1.7, 1.2, 1.7)
    b.wall_rows(P, wall)
    with b.at(1, 55.5, 0, PI):  # главный портал смотрит на север, на проспект Сомони
        W, D, T1 = 33, 14, 32.0; n = 14
        for s in (-1, 1):
            b.box('stone', s * 12.4, 0, 0, 8.2, D, T1)
            for q in (-3.3, 0, 3.3): b.box('stone', s * 12.4 + q, -D / 2, 0, 1.5, 1.3, T1 - 2.5); b.box('dark', s * 12.4 + q, -D / 2 - 0.66, 2.0, 0.5, 0.14, T1 - 7); b.box('gold', s * 12.4 + q, -D / 2 - 0.7, 17.0, 0.7, 0.14, 1.4)
            for q in (-3.6, 3.6): b.box('stone', s * 12.4 + q, -D / 2 + 1, T1, 1.8, 1.8, 2.6); b.lathe('stone', s * 12.4 + q, -D / 2 + 1, [(0.9, T1 + 2.6), (0.5, T1 + 3.4), (0, T1 + 4.2)], 8)
        P1 = b.arc(16.6, 22.5, 14.0, 'point', n); m = len(P1); top = [(x, 0, zz) for x, zz in P1]
        with b.at(0, -D / 2 + 1.0):  # стена над стрельчатой аркой и глубокая ниша
            v = [(x, 0, zz) for x, zz in P1[1:-1]] + [(x, 0, T1 - 1.5) for x, zz in P1[1:-1]]; q = m - 2; b.put('stone', v, [(i, i + 1, q + i + 1, q + i) for i in range(q - 1)])
            v = [(x, 0, zz) for x, zz in P1] + [(x, 6.4, zz) for x, zz in P1]; b.put('white', v, [(i, i + 1, m + i + 1, m + i)[::-1] for i in range(m - 1)]); b.put('white', [(x, 6.4, zz) for x, zz in P1], [tuple(range(m))[::-1]])
            k = [(x * 1.07, zz + (0.7 if 0 < i < m - 1 else 0)) for i, (x, zz) in enumerate(P1)]; b.put('gold', [(x, -0.15, zz) for x, zz in P1] + [(x, -0.15, zz) for x, zz in k], [(i, i + 1, m + i + 1, m + i) for i in range(m - 1)])
            for x in (-5.2, 0, 5.2): b.window('glass', 'white', x, 6.4, 1.4, 3.4, 5.6, bars=(1, 2), sill=False); b.window('glass', 'white', x, 6.4, 10, 3.0, 5.4, kind='round', bars=(1, 2))
            b.box('white', 0, 5.2, 8.2, 16.4, 2.4, 0.5, bottom=True); balus(b, 0, 4.2, 8.7, 16, key='white')
        b.prism('stone', rect(0, 0, W, D), T1 - 1.5, 1.5); b.cornice('stone', rect(0, 0, W, D), T1 - 2.4, [(0.7, 0.8), (1.2, 0.5), (0.5, 1.4), (0.9, 0.4)]); b.text('lightsign', 'Кохи Наврӯз', 0, -D / 2 + 0.55, T1 - 5.6, 2.6, depth=0.3, width=13.5)
        b.stairs('step', 0, -D / 2 - 0.6, 0, 30, 8, step=0.5, rise=0.14)
    # зал в южной части — под куполом
    b.prism('stone', ring(-5, -40, 17, 32), H, 2.4); b.lathe('white', -5, -40, [(15.6, H + 2.4), (15.6, H + 6.0)], 32); b.lathe('stone', -5, -40, [(16.4, H + 6.0), (16.4, H + 6.8), (15.4, H + 7)], 32, smooth=False); b.dome('dome', -5, -40, H + 6.9, 15.4, 10.5, seg=40, rings=8, rib='gold', ribs=20, point=0.6); b.finial('gold', -5, -40, H + 17, 5)
    for k in range(20): a = 2 * PI * k / 20; b.window('glass', 'stone', -5 + math.cos(a) * 15.6, -40 + math.sin(a) * 15.6, H + 2.9, 1.7, 2.6, rot=a + PI / 2, kind='round', sill=False)
    return b, c


def mosque():  # Большая мечеть имени Имама Аъзама Абу Ханифы: контур с карты, высоты 74 м и 43 м, купола — 17 малых и большой
    b = Build('mosque'); P, c = foot('mosque'); rot = PI / 2 + math.radians(27.9)  # вход напротив михраба: стена киблы смотрит на 243°
    b.material('white', '#fdfcf8', 0.4); b.material('seam', '#e3e1da', 0.6); b.material('navy', '#1f2f66', 0.4); b.material('blue', '#3d67b0', 0.4); b.material('dome', '#9db4c8', 0.35, 0.15); b.material('gold', '#e0ad3c', 0.28, 0.85); b.material('black', '#1c1e26', 0.35); b.material('glass', '#33414e', 0.1, 0.4); b.material('step', '#c9c5ba', 0.85)
    def bands(Q, zs, d=0.12):
        for z, h, k in zs: b.prism(k, offset(Q, d), z, h, bottom=True)
    def tiles(Q, H, z0=1.6):
        for z in range(3, int(H), 3): b.prism('seam', offset(Q, 0.03), z0 + z, 0.06, top=False)
    def portal(w, h, H, inner='white', d=5):
        Pp = b.arc(w, h, h * 0.58, 'point', 10); m = len(Pp); k = Pp[1:-1]; q = len(k)
        b.put('white', [(x, 0, z) for x, z in k] + [(x, 0, H) for x, z in k], [(i, i + 1, q + i + 1, q + i) for i in range(q - 1)]); b.put(inner, [(x, 0, z) for x, z in Pp] + [(x, d, z) for x, z in Pp], [(i, i + 1, m + i + 1, m + i)[::-1] for i in range(m - 1)]); b.put(inner, [(x, d, z) for x, z in Pp], [tuple(range(m))[::-1]])
        for t, kk in ((0.18, 'navy'), (0.4, 'gold')):
            e = [(x * (1 + 2 * t / w), z + (t if 0 < i < m - 1 else 0)) for i, (x, z) in enumerate(Pp)]; b.put(kk, [(x, -0.06 - 0.02 * (t < 0.2), z) for x, z in Pp] + [(x, -0.06 - 0.02 * (t < 0.2), z) for x, z in e], [(i, i + 1, m + i + 1, m + i) for i in range(m - 1)])
        b.box('black', 0, d - 0.1, 0, w * 0.5, 0.14, h * 0.45); b.box('gold', 0, d - 0.18, h * 0.45, w * 0.55, 0.14, 0.2)
    with b.at(0, 0, 0, rot):
        W, D, H = 113, 98, 21.0; T = turned(P, rot); b.prism('step', offset(T, 6), 0, 0.5); b.prism('step', offset(T, 3), 0.5, 0.5); b.prism('black', offset(T, 0.2), 1, 1.4); b.prism('white', T, 1, 10.5); bands(T, [(10.4, 1.0, 'navy'), (10.7, 0.4, 'blue')], 0.2); b.prism('white', offset(T, 0.1), 11.4, 0.7); tiles(T, 8)
        def low(L, i):  # галереи по контуру: стрельчатые ниши с панджарой
            n = int((L - 3) / 5.2)
            for k in range(n): x = (k - (n - 1) / 2) * 5.2; b.window('glass', 'seam', x, 0, 2.6, 2.6, 6.2, kind='point', sill=False); b.box('navy', x, -0.02, 9.0, 3.4, 0.08, 1.0)
        b.wall_rows(T, low)
    with b.at(0, 0, 0, rot), b.at(4.2, -9):  # главный зал с минаретами по углам
        Q = rect(0, 0, W, D); b.prism('white', Q, 1, H - 1); tiles(Q, H - 3); bands(Q, [(H - 2.2, 1.4, 'navy'), (H - 1.75, 0.5, 'blue'), (H - 0.6, 0.7, 'white')], 0.25)
        def wall(L, i):
            n = int((L - 14) / 9.4)
            for k in range(n):
                x = (k - (n - 1) / 2) * 9.4
                if abs(x) < 10 and i != 2: continue
                b.window('glass', 'seam', x, 0, 12.6, 1.5, 3.6, kind='point', sill=False); b.box('navy', x, -0.02, 16.6, 6.4, 0.12, 1.8); b.lattice('gold', x, -0.06, 16.7, 6.2, 1.6, 0.8, bar=0.09, depth=0.06)
        b.wall_rows(Q, wall)
        for r, f in ((0, -D / 2 - 7 - 1e-3), (PI / 2, -W / 2 - 7), (-PI / 2, -W / 2 - 7)):  # три портала с боковыми галереями
            with b.at(0, 0, 0, r):
                b.box('white', 0, f + 4.5, 1, 40, 9, 12.5); bands(rect(0, f + 4.5, 40, 9), [(12.2, 1.1, 'navy'), (12.5, 0.4, 'blue')], 0.2)
                for x in (-16, -11.4, 11.4, 16):
                    with b.at(x, f - 0.03, 1): portal(3.4, 8.2, 8.6, d=-0.0 + 0.02); b.box('black', 0, -0.02, 0, 2.6, 0.03, 6.0)
                    b.box('navy', x, f - 0.03, 10.0, 4.0, 0.12, 1.7); b.lattice('gold', x, f - 0.07, 10.1, 3.8, 1.5, 0.75, bar=0.09, depth=0.06)
                for s in (-1, 1): b.box('white', s * 7.2, f - 0.5, 1, 4.0, 9, 23)
                with b.at(0, f - 4.0, 1): portal(10.4, 17.5, 23.0, d=6)
                b.box('white', 0, f - 0.5, 23.9, 18.4, 9, 0.8); bands(rect(0, f - 0.5, 18.4, 9), [(22.9, 1.0, 'navy'), (23.2, 0.4, 'blue')], 0.15); b.box('navy', 0, f - 4.02, 20.1, 9.6, 0.1, 2.2); b.lattice('gold', 0, f - 4.08, 20.2, 9.4, 2.0, 1.0, bar=0.1, depth=0.06); b.stairs('step', 0, f - 5.4, 0, 22, 6, step=0.5, rise=0.16)
        for sx in (-1, 1):  # четыре минарета
            for sy in (-1, 1):
                x, y = sx * W / 2, sy * D / 2; b.lathe('white', x, y, [(6.4, 1), (6.4, 23.0)], 32); b.lathe('black', x, y, [(6.55, 1), (6.55, 2.8)], 32); b.lathe('navy', x, y, [(6.5, 18.4), (6.5, 19.6)], 32); b.lathe('white', x, y, [(6.4, 23), (7.2, 23.6), (7.2, 24.4), (4.3, 25.0), (4.0, 44.0), (4.9, 45.0), (5.6, 46.0), (5.6, 47.2), (3.5, 47.2), (3.3, 59.0), (4.2, 60.0), (4.6, 60.6), (4.6, 61.4), (2.7, 61.4), (2.7, 65.6), (3.1, 65.8)], 28, smooth=False)
                for z0, r in ((34, 4.2), (43, 4.08), (56.8, 3.4)): b.lathe('navy', x, y, [(r, z0), (r, z0 + 1.0)], 28)
                for k in range(8): a = k * PI / 4; b.window('glass', 'seam', x + math.cos(a) * 2.7, y + math.sin(a) * 2.7, 61.8, 1.0, 3.2, rot=a + PI / 2, kind='point', sill=False)
                b.dome('dome', x, y, 65.8, 2.9, 4.0, seg=20, rings=6, point=1, bulge=0.05, rib='white', ribs=10); b.finial('gold', x, y, 69.2, 4.8)
        # большой купол, 43 м, и малые
        b.prism('white', rect(0, 0, 40, 40), H, 3.0); b.prism('navy', rect(0, 0, 40.3, 40.3), H + 2.0, 0.6, bottom=True); R = 16.5; b.lathe('white', 0, 0, [(R, H + 3), (R, H + 7.4), (R + 0.7, H + 7.7), (R + 0.7, H + 8.2), (R - 0.4, H + 8.4)], 48, smooth=False)
        for k in range(32): a = 2 * PI * k / 32; b.window('glass', 'seam', math.cos(a) * R, math.sin(a) * R, H + 3.8, 1.5, 3.0, rot=a + PI / 2, kind='point', sill=False)
        b.lathe('navy', 0, 0, [(R - 0.35, H + 8.4), (R - 0.3, H + 9.3)], 48); b.dome('dome', 0, 0, H + 9.2, R - 0.4, 12.6, seg=48, rings=10, point=1, bulge=0.03, rib='white', ribs=32); b.finial('gold', 0, 0, H + 20.4, 6)
        S = [(sx * 42, y) for sx in (-1, 1) for y in (-36, -18, 0, 18, 36)] + [(x, sy * 36) for sy in (-1, 1) for x in (-26, 0, 26)] + [(0, 0)]
        for x, y in S[:-1]: b.lathe('white', x, y, [(5.0, H), (5.0, H + 2.6), (5.3, H + 2.8), (5.3, H + 3.1)], 24, smooth=False); b.lathe('navy', x, y, [(5.04, H + 1.5), (5.04, H + 2.0)], 24); b.dome('dome', x, y, H + 3.1, 4.9, 4.8, seg=24, rings=6, point=1, rib='white', ribs=14); b.finial('gold', x, y, H + 7.5, 1.8)
    return b, c


def band(b, key, x0, inner, outer, y0, y1, n=28, a0=0, a1=PI):
    """Дуга-арка: inner/outer(t) → (x, z); полоса между ними, лицо на y0, спина на y1."""
    I = [inner(a0 + (a1 - a0) * i / n) for i in range(n + 1)]; O = [outer(a0 + (a1 - a0) * i / n) for i in range(n + 1)]; m = n + 1
    v = [(x, y0, z) for x, z in I] + [(x, y0, z) for x, z in O] + [(x, y1, z) for x, z in I] + [(x, y1, z) for x, z in O]; f = []
    for i in range(n): f += [(i, m + i, m + i + 1, i + 1)[::-1], (2 * m + i, 3 * m + i, 3 * m + i + 1, 2 * m + i + 1), (m + i, 3 * m + i, 3 * m + i + 1, m + i + 1)[::-1], (i, 2 * m + i, 2 * m + i + 1, i + 1)]
    b.put(key, v, f)


def star(b, key, x, y, z, r, n=8, k=0.42):
    v = [(x, y, z)] + [(x + math.cos(PI * i / n) * r * (1 if i % 2 == 0 else k), y, z + math.sin(PI * i / n) * r * (1 if i % 2 == 0 else k)) for i in range(2 * n)]; b.put(key, v, [(0, 1 + i, 1 + (i + 1) % (2 * n)) for i in range(2 * n)])


def somoni():  # памятник Исмоилу Сомони на площади Дусти; место — между точками карты, лицом к проспекту Рудаки
    b = Build('somoni'); c = (750.0, 103.0)
    b.material('stone', '#d8c29a', 0.55); b.material('trim', '#efe0bd', 0.5); b.material('gold', '#e8b02e', 0.25, 0.9); b.material('granite', '#a8604f', 0.45); b.material('granited', '#8a4a3d', 0.4); b.material('bronze', '#8d6a42', 0.42, 0.65); b.material('lightlamp', '#fff1cf', 0.5, glow='#ffe2a6', power=0.3)
    with b.at(0, 0, 0, PI / 2):
        for i, r in enumerate((20.0, 17.6, 15.2, 12.8, 10.6)): Q = ring(0, 0, r, 12, PI / 12, 1, 0.86); b.prism('granite' if i % 2 == 0 else 'granited', Q, i * 0.95, 0.95); b.prism('granited', offset(Q, 0.15), i * 0.95 + 0.76, 0.17, bottom=True)
        b.stairs('granite', 0, -9.0, 0, 9, 30, step=0.4, rise=0.158); Z = 4.75
        R, r, y0, y1, S = 7.4, 3.3, 0.4, 4.4, 21.0  # арка: две ноги и полукруг
        P = lambda q: (lambda t: (math.cos(t) * q, Z + S + math.sin(t) * q))
        for s in (-1, 1): b.box('stone', s * (R + r) / 2, (y0 + y1) / 2, Z, R - r, y1 - y0, S); b.box('granited', s * (R + r) / 2, (y0 + y1) / 2, Z, R - r + 0.7, y1 - y0 + 0.7, 1.6)
        band(b, 'stone', 0, P(r), P(R), y0, y1)
        for q, w, key, d in ((r - 0.05, 0.5, 'gold', 0.18), (r + 1.0, 0.35, 'trim', 0.12), (R - 1.5, 0.35, 'trim', 0.12), (R - 0.42, 0.5, 'trim', 0.2)):  # обрамления
            band(b, key, 0, P(q), P(q + w), y0 - d, y1 + d)
            for s in (-1, 1): b.box(key, s * (q + w / 2), (y0 + y1) / 2, Z + 1.6, w, y1 - y0 + 2 * d, S - 1.6)
        for s in (-1, 1):  # золотая резьба внутри проёма и на ногах
            b.box('gold', s * (r - 0.06), (y0 + y1) / 2, Z + 1.7, 0.16, y1 - y0 - 0.8, S - 1.6); b.lattice('gold', s * (r + 2.15), y0 - 0.02, Z + 2.2, 1.5, S - 3, 1.5, bar=0.12); b.box('granited', s * 11.6, 2.4, Z - 0.2, 4.4, 2.2, 3.4); b.box('trim', s * 11.6, 2.4, Z + 3.2, 5.0, 2.8, 0.5, bottom=True); b.lathe('gold', s * 12.6, 2.4, [(0.5, Z + 3.7), (0.8, Z + 4.6), (0.3, Z + 5.4)], 10)
        band(b, 'gold', 0, P(r - 0.14), P(r + 0.04), y0 + 0.4, y1 - 0.4)
        zt = Z + S + R; b.box('trim', 0, 2.4, zt - 0.3, 3.4, 3.6, 0.9)  # корона
        b.lathe('gold', 0, 2.4, [(1.5, zt + 0.6), (1.5, zt + 1.2), (1.9, zt + 1.5), (2.3, zt + 2.6), (2.0, zt + 2.7)], 20)
        for k in range(8): a = k * PI / 4; b.lathe('gold', math.cos(a) * 2.05, 2.4 + math.sin(a) * 2.05, [(0.42, zt + 2.4), (0.55, zt + 3.2), (0.2, zt + 3.9), (0, zt + 4.7)], 7)
        b.dome('gold', 0, 2.4, zt + 2.4, 1.7, 1.6, seg=16, rings=4); b.finial('gold', 0, 2.4, zt + 3.8, 1.8)
        b.box('granited', 0, -4.2, Z, 5.0, 4.6, 0.7); b.box('granite', 0, -4.2, Z + 0.7, 3.8, 3.6, 2.2, taper=0.9); b.box('granited', 0, -4.2, Z + 2.9, 4.0, 3.8, 0.35, bottom=True); b.box('gold', 0, -5.98, Z + 1.3, 1.9, 0.12, 0.9); b.statue('bronze', os.path.join(HERE, 'statues', 'somoni.glb'), 0, -4.2, Z + 3.2, 9.6)
        for k in range(8):
            a = PI / 8 + k * PI / 4
            if abs(math.cos(a)) > 0.3 or math.sin(a) > 0: x, y = math.cos(a) * 21.5, math.sin(a) * 18.6; b.lathe('granited', x, y, [(0.5, 0), (0.3, 0.5), (0.12, 0.8), (0.1, 6.6), (0.5, 6.9)], 8); b.lathe('lightlamp', x, y, [(0.5, 6.9), (0.62, 7.5), (0.2, 8.0), (0, 8.4)], 8)
    return b, c


def rudaki():  # памятник Рудаки в парке: мозаичная арка и фигура на гранитном уступе
    b = Build('rudaki'); c = (533.0, -139.0)
    b.material('mosaic', '#c9b98f', 0.6); b.material('blue', '#28416b', 0.45); b.material('teal', '#3c7f86', 0.5); b.material('gold', '#e0a63a', 0.35, 0.5); b.material('red', '#b4502f', 0.5); b.material('white', '#f3ecd8', 0.6); b.material('granite', '#8f918c', 0.5); b.material('granited', '#5f625f', 0.45); b.material('bronze', '#a7a8a2', 0.6, 0.15); b.material('plinth', '#c3c5b4', 0.5)
    b.prism('granited', ring(0, 0, 14.4, 40), 0, 0.08); b.prism('granite', ring(0, 0, 13.6, 40), 0.08, 0.06)
    E = lambda w, h: (lambda t: (math.cos(t) * w, 0.4 + math.sin(t) ** 0.92 * h if 0 < t < PI else 0.4)); T = [(11.6, 11.8), (8.4, 9.0)]; y0, y1 = 3.0, 5.4; lerp = lambda q: E(T[1][0] + (T[0][0] - T[1][0]) * q, T[1][1] + (T[0][1] - T[1][1]) * q)
    band(b, 'mosaic', 0, lerp(0), lerp(1), y0, y1, 40)
    for q0, q1, key in ((0, 0.1, 'white'), (0.9, 1.0, 'white')): band(b, key, 0, lerp(q0), lerp(q1), y0 - 0.08, y1 + 0.08, 40)
    for a0, a1, key in ((0.12, 0.62, 'blue'), (0.80, 1.32, 'blue'), (PI - 1.32, PI - 0.80, 'blue'), (PI - 0.62, PI - 0.12, 'blue')):
        band(b, 'gold', 0, lerp(0.17), lerp(0.83), y0 - 0.05, y1 + 0.05, 10, a0 - 0.025, a1 + 0.025); band(b, key, 0, lerp(0.21), lerp(0.79), y0 - 0.09, y1 + 0.09, 10, a0, a1)
        for k in range(5):
            t = a0 + (a1 - a0) * (0.14 + 0.18 * k); x, zz = lerp(0.36 if k % 2 else 0.62)(t)
            star(b, ('gold', 'white', 'gold', 'teal', 'red')[k], x, y0 - 0.11, zz, 0.62 if k % 2 == 0 else 0.36)
    for t in (0.71, PI - 0.71): x, zz = lerp(0.5)(t); star(b, 'red', x, y0 - 0.12, zz, 0.75, 8, 0.7); star(b, 'gold', x, y0 - 0.14, zz, 0.42, 8, 0.6)
    x, zz = lerp(0.5)(PI / 2); star(b, 'red', 0, y0 - 0.12, zz, 1.25, 12, 0.86); star(b, 'gold', 0, y0 - 0.14, zz, 1.05, 6, 0.55); star(b, 'red', 0, y0 - 0.16, zz, 0.45, 6, 0.6)
    # гранитный уступ волной и постамент
    for i, (w, d) in enumerate(((10.4, 5.0), (8.6, 4.2), (7.0, 3.5), (5.6, 2.9))): b.box('granited' if i % 2 else 'granite', 0, 0, 0.5 + i * 0.6, w, d, 0.6, taper=0.94)
    b.box('granite', 0, -2.4, 0.5, 5.2, 1.4, 0.9); b.box('plinth', 0, -0.4, 0.5, 2.0, 2.0, 3.1); b.statue('bronze', os.path.join(HERE, 'statues', 'rudaki.glb'), 0, -0.4, 3.6, 5.4)
    return b, c


def library():  # Национальная библиотека, 2012: «раскрытая книга», вход с севера
    b = Build('library'); P, c = foot('library')
    b.material('wall', '#eee9dc', 0.7); b.material('trim', '#fbf8ef', 0.6); b.material('glass', '#4a5e6e', 0.1, 0.45); b.material('dome', '#5d7f77', 0.4, 0.3); b.material('step', '#c9bfae', 0.85); b.material('roof', '#bdb8ad', 0.9)
    f = 4.0; HW, HC = 25.5, 39.0; wing = [q for q in P if q[1] > 0]; W1 = [(33.9, 36.1), (18.5, 22.8), (18.5, 3.6), (77.8, 3.8), (77.4, 36.5)]; W2 = [(-77.8, 34.9), (-77.1, 4.3), (-17, 4.6), (-17, 21.6), (-34.7, 35.9)]
    mid = [(24, -12), (24, 14), (13.9, 18.8), (-12.1, 17.7), (-22, 13), (-22, -12)]; back = [(16.4, -16), (11.4, -36.3), (-14.2, -36.4), (-17, -16)]
    b.prism('step', offset(P, 1.6), 0, 0.9)
    def shell(Q, H, floors, arch=True):
        b.prism('wall', Q, 0.9, H - 0.9); b.prism('trim', offset(Q, 0.25), 0.9, 1.0); b.cornice('trim', Q, 5.3, [(0.35, 0.3), (0.6, 0.3)]); b.cornice('trim', Q, H - 1.5, [(0.3, 0.4), (0.8, 0.4), (1.1, 0.35)]); b.prism('trim', offset(Q, 0.1), H - 0.35, 1.1); b.prism('roof', offset(Q, -0.3), H + 0.76, 0.05)
        def w(L, i):
            if L < 4: return
            row(b, 'glass', 'trim', L, 1.9, 1.7, 2.7, 3.7, sill=False); row(b, 'glass', 'trim', L, 6.4, 1.9, 3.6, 3.7, kind='round' if arch else 'flat')
            for k in range(2, floors): row(b, 'glass', 'trim', L, 3.5 + k * f, 1.5, 2.3, 3.7, bars=(1, 0))
            b.box('trim', 0, -0.06, 10.6, L, 0.3, 0.3, bottom=True)
        b.wall_rows(Q, w)
    shell(W1, HW, 6); shell(W2, HW, 6); shell(back, 22, 5, False); shell(mid, HC, 9, False)
    def turret(x, y, r, z0, H, dome=True):
        b.lathe('wall', x, y, [(r, z0), (r, H)], 24)
        for z in range(int(z0) + 5, int(H) - 1, 4): b.lathe('trim', x, y, [(r + 0.02, z - 0.5), (r + 0.25, z - 0.5), (r + 0.25, z - 0.1), (r + 0.02, z - 0.1)], 24, smooth=False)
        for k in range(8):
            a = k * PI / 4 + PI / 8
            for z in range(int(z0) + 5, int(H) - 2, 4): b.window('glass', 'trim', x + math.cos(a) * r, y + math.sin(a) * r, z, 1.2, 2.5, rot=a + PI / 2, sill=False, bars=(0, 1))
        b.lathe('trim', x, y, [(r, H), (r + 0.6, H + 0.2), (r + 0.6, H + 0.7), (r * 0.9, H + 0.9)], 24, smooth=False); b.dome('dome', x, y, H + 0.8, r * 0.92, r * 0.75, seg=20, rings=5)
    for x, y in ((74.5, 33.5), (-74.6, 32), (74.8, 7), (-74.2, 7.6)): turret(x, y, 4.2, 1, HW + 3)
    turret(23.0, 12.5, 4.0, 1, HC + 3.2); turret(-21.0, 11.8, 4.0, 1, HC + 3.2)
    with b.at(0.9, 18.2, 0, PI + 0.042):  # вход: шесть колонн во всю высоту
        for k in range(6): b.column('trim', (k - 2.5) * 4.2, -3.2, 5.0, 26.0, 0.95, seg=10)
        b.prism('trim', rect(0, -2.2, 25, 5.4), 31.0, 2.0, bottom=True); b.cornice('trim', rect(0, -2.2, 25, 5.4), 33.0, [(0.4, 0.4), (0.9, 0.4), (0.3, 1.2)]); b.box('glass', 0, -0.25, 5.2, 21, 0.2, 25); b.box('step', 0, -2.4, 0, 27, 6.4, 5.0); b.stairs('step', 0, -5.6, 0, 24, 20, step=0.42, rise=0.25)
        for k in range(8): b.box('trim', (k - 3.5) * 2.9, -0.4, 5.2, 0.22, 0.2, 25)
        for k in range(7): b.box('trim', 0, -0.4, 8.2 + k * 3.6, 21, 0.2, 0.25)
    return b, c


def station():  # железнодорожный вокзал, 1963: фасад и площадь с севера
    b = Build('station'); P, c = foot('station')
    b.material('red', '#8e3f39', 0.8); b.material('trim', '#ece6d8', 0.7); b.material('glass', '#4a5a62', 0.1, 0.4); b.material('steel', '#c9ced1', 0.4, 0.4); b.material('step', '#b9b0a3', 0.85); b.material('sign', '#8a3b30', 0.5); b.material('lightboard', '#e2402f', 0.6, glow='#ff4a30', power=0.5)
    H = 13.0; b.prism('red', P, 0, H); b.prism('step', offset(P, 0.3), 0, 0.9); b.cornice('trim', P, H - 0.5, [(0.25, 0.35), (0.7, 0.4)]); b.prism('red', offset(P, 0.05), H + 0.2, 0.7)
    def w(L, i):
        if L < 20: return
        n = round(L / 4.6); st = (L - 2) / n
        for k in range(n):
            x = (k - (n - 1) / 2) * st; b.box('trim', x, -0.02, 1.0, 3.3, 0.16, 11.0)
            for q in range(3): b.window('glass', 'trim', x, -0.1, 1.5 + q * 3.7, 2.8, 2.6, bars=(2, 1), sill=False); b.box('red', x, -0.1, 4.2 + q * 3.7, 2.9, 0.1, 0.8) if q < 2 else 0
    b.wall_rows(P, w); rot = PI + math.atan2(6.9, 98.8)
    with b.at(-0.4, 7.0, 0, rot):  # стеклянный входной объём и надпись на крыше
        b.box('glass', 0, -1.6, 0.6, 30, 5.0, 8.4); b.box('trim', 0, -2.4, 9.0, 33, 8.0, 0.9, bottom=True); b.box('trim', 0, -4.1, 4.4, 30.2, 0.25, 0.6)
        for k in range(13): b.box('trim', (k - 6) * 2.5, -4.15, 0.6, 0.18, 0.2, 8.4)
        for k in range(5): b.box('trim', (k - 2) * 7.6, -6.0, 0, 0.5, 0.5, 9.0)
        b.box('lightboard', 0, -4.35, 6.4, 5.0, 0.2, 1.0); b.stairs('step', 0, -4.6, 0, 26, 4, step=0.5, rise=0.15); b.text('sign', 'Душанбе', 0, -0.2, H + 2.4, 4.2, depth=0.35, width=20)
        for k in range(9): b.box('steel', (k - 4) * 2.5, 0.2, H + 0.9, 0.12, 0.12, 5.2)
        for z in (H + 2.1, H + 4.4): b.box('steel', 0, 0.2, z, 21, 0.1, 0.12)
    return b, c


def ismaili():  # Исмаилитский центр, 2009: кирпич, бирюзовые пояса, башня с фонарём
    b = Build('ismaili'); P, c = foot('ismaili')
    b.material('brick', '#d9bd8c', 0.85); b.material('brickd', '#c0a06c', 0.85); b.material('teal', '#3f9aa3', 0.4); b.material('glass', '#36434a', 0.08, 0.5); b.material('roof', '#7f9690', 0.6); b.material('lightlantern', '#dfeef0', 0.3, glow='#cfe9ff', power=0.3); b.material('wood', '#9b6334', 0.6); b.material('step', '#c6b79d', 0.85)
    H = 8.4; b.prism('brick', P, 0, H); b.prism('step', offset(P, 1.4), 0, 0.4); b.prism('teal', offset(P, 0.06), H - 1.1, 0.28, bottom=True); b.prism('brickd', offset(P, 0.1), H - 0.5, 0.5, bottom=True); b.prism('roof', offset(P, 0.5), H, 0.3, bottom=True)
    for z in range(1, 7): b.prism('brickd', offset(P, 0.02), z * 1.05, 0.07, top=False)
    def w(L, i):
        if L < 5: return
        n = max(1, round(L / 6.5))
        for k in range(n):
            x = ((k + 0.5) / n - 0.5) * L
            if (k + i) % 3 == 1: b.box('brickd', x, -0.02, 1.4, 3.2, 0.22, 4.6); b.lattice('brick', x, -0.14, 1.6, 2.8, 4.2, 1.4, bar=0.16)
            else: b.window('glass', 'brickd', x, 0, 1.2, 3.0, 4.6, bars=(2, 1), sill=False); b.box('teal', x, -0.05, 6.1, 3.2, 0.12, 0.25)
    b.wall_rows(P, w)
    inside = lambda x, y: sum((q[1] > y) != (r[1] > y) and x < (r[0] - q[0]) * (y - q[1]) / (r[1] - q[1]) + q[0] for q, r in zip(P, P[1:] + P[:1])) % 2 == 1
    def fit(w, d): return [(x, y) for x in range(-70, 71, 3) for y in range(-46, 47, 3) if all(inside(x + sx * w / 2, y + sy * d / 2) for sx in (-1, 1) for sy in (-1, 1))]
    used = []
    for w_, d_, h_ in ((26, 22, 5.6), (18, 16, 4.0), (18, 14, 3.4)):  # залы повыше
        L = [p for p in fit(w_ + 2, d_ + 2) if all(math.dist(p, u) > 34 for u in used)]
        if L: x, y = min(L, key=lambda p: math.hypot(p[0], p[1]) if not used else -math.dist(p, used[0])); used.append((x, y)); b.prism('brick', rect(x, y, w_, d_), H, h_); b.prism('teal', rect(x, y, w_ + 0.12, d_ + 0.12), H + h_ - 1.2, 0.3, bottom=True); b.prism('roof', rect(x, y, w_ + 1.4, d_ + 1.4), H + h_, 0.35, bottom=True); b.prism('lightlantern', rect(x, y, w_ * 0.3, d_ * 0.3), H + h_ + 0.3, 1.8)
    for k, off in enumerate(((30, -10), (-32, 12), (8, 26))):  # башни со светильником
        L = [p for p in fit(6, 6)]
        x, y = min(L, key=lambda p: math.dist(p, off)); T = 21 - k * 3.2; b.box('brick', x, y, 0, 5.4, 5.4, T); b.lattice('brickd', x, y - 2.74, H + 1, 4.8, T - H - 3.6, 1.6, bar=0.18)
        with b.at(x, y, 0, PI): b.lattice('brickd', 0, -2.74, H + 1, 4.8, T - H - 3.6, 1.6, bar=0.18)
        b.prism('teal', rect(x, y, 5.55, 5.55), T - 1.8, 0.35, bottom=True); b.prism('brickd', rect(x, y, 5.8, 5.8), T - 0.5, 0.5, bottom=True); b.prism('lightlantern', rect(x, y, 4.2, 4.2), T, 3.2)
        for q in range(5): b.box('roof', x + (q - 2) * 1.02, y - 2.12, T, 0.12, 0.12, 3.2); b.box('roof', x + (q - 2) * 1.02, y + 2.12, T, 0.12, 0.12, 3.2)
        b.prism('roof', rect(x, y, 4.6, 4.6), T + 3.2, 0.3, bottom=True)
    return b, c


def borbad():  # Кохи Борбад, 1984: узкий корпус; вид — по описанию, без фото
    b = Build('borbad'); P, c = foot('borbad')
    b.material('stone', '#ece3d0', 0.75); b.material('dark', '#c9bda4', 0.8); b.material('glass', '#3a4a52', 0.1, 0.45); b.material('step', '#bdb3a2', 0.85)
    H = 18.0; b.prism('step', offset(P, 4), 0, 0.8); b.prism('stone', P, 0.8, H - 0.8); b.prism('stone', offset(P, 1.2), H - 2.6, 2.6, bottom=True); b.prism('dark', offset(P, 1.25), H - 2.8, 0.25, bottom=True)
    def w(L, i):
        n = max(2, round(L / 3.9))
        for k in range(n + 1): b.box('stone', (k / n - 0.5) * (L - 0.7), -0.5, 0.8, 0.7, 1.1, H - 3.4)
        for k in range(n): x = ((k + 0.5) / n - 0.5) * (L - 0.7); b.box('glass', x, 0, 1.4, L / n - 1.0, 0.12, 4.6); b.box('glass', x, 0, 7.4, L / n - 1.0, 0.12, 7.0); b.box('dark', x, -0.02, 6.1, L / n - 0.8, 0.2, 1.1); b.box('dark', x, -0.02, 10.8, L / n - 0.8, 0.2, 0.5)
    b.wall_rows(P, w); return b, c


def borbad2():  # большой зал Кохи Борбад: цилиндр 30 м с узорным бетоном
    b = Build('borbad2'); P, c = foot('borbad2')
    b.material('stone', '#e6dcc6', 0.8); b.material('dark', '#c2b496', 0.85); b.material('glass', '#33424a', 0.1, 0.45); b.material('step', '#bdb3a2', 0.85); b.material('roof', '#a8a294', 0.9)
    R, H = 29.5, 30.0; b.prism('step', ring(0, 0, R + 4, 48), 0, 0.8); b.lathe('glass', 0, 0, [(R - 3, 0.8), (R - 3, 6.4)], 48); b.lathe('stone', 0, 0, [(R - 3, 6.4), (R, 6.4), (R, H), (R - 1, H), (R - 1, H - 1), (0, H - 0.6)], 48, smooth=False); b.lathe('dark', 0, 0, [(R + 0.02, H - 2.4), (R + 0.5, H - 2.2), (R + 0.5, H - 1.0), (R + 0.02, H - 0.8)], 48, smooth=False)
    for k in range(48):
        a = 2 * PI * k / 48; w = 2 * PI * R / 48
        with b.at(math.cos(a) * R, math.sin(a) * R, 0, a + PI / 2): b.lattice('dark', 0, -0.02, 7.2, w, H - 10.0, w, bar=0.42, depth=0.2)
        if k % 2 == 0:
            with b.at(math.cos(a) * (R - 1.2), math.sin(a) * (R - 1.2), 0, a + PI / 2): b.box('stone', 0, 0, 0.8, 0.9, 1.6, 5.8)
    b.lathe('roof', 0, 0, [(12, H - 0.7), (12, H + 1.8), (0, H + 3.0)], 32, smooth=False); return b, c


def solid(c, rot, *parts):
    """Непроходимые контуры в координатах карты — для того, чего на карте нет."""
    k, s = math.cos(rot), math.sin(rot); return [[[round(c[0] + x * k - y * s, 1), round(c[1] - x * s - y * k, 1)] for x, y in P] for P in parts]


# own пустой: на карте этого здания нет; solid — столкновения, clear — радиус, где убрать деревья
EXTRA = dict(
    navruz=dict(drop=[[-746.4, -931.1, 4]]),  # на фото перед порталом открытая площадь с фонтаном
    somoni=dict(own=[], clear=24, solid=solid((750, 103), PI / 2, ring(0, 0, 20.2, 12, PI / 12, 1, 0.86))),
    rudaki=dict(own=[], clear=15, solid=solid((533, -139), 0, rect(0, 0, 10.4, 5), rect(-10, 4.2, 3.4, 2.6), rect(10, 4.2, 3.4, 2.6))))
MODELS = dict(nation=nation, opera=opera, vahdat=vahdat, museum=museum, circus=circus, istiqlol=istiqlol, parliament=parliament, navruz=navruz, mosque=mosque, somoni=somoni, rudaki=rudaki, library=library, station=station, ismaili=ismaili, borbad=borbad, borbad2=borbad2)
if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True); IDX = os.path.join(OUT, 'index.json'); idx = json.load(open(IDX)) if os.path.exists(IDX) else {}
    for k in sys.argv[1:] or MODELS:
        b, c = MODELS[k](); f = os.path.join(OUT, k + '.glb'); n = b.finish(f); idx[k] = dict(x=round(c[0], 1), z=round(c[1], 1), **({'own': [[*centroid(FOOT[k]), 6]]} if k in FOOT else {}), **EXTRA.get(k, {})); print('МОДЕЛЬ', k, n, 'треугольников', os.path.getsize(f) // 1024, 'КБ')
    json.dump({**(json.load(open(IDX)) if os.path.exists(IDX) else {}), **{k: idx[k] for k in (sys.argv[1:] or MODELS)}}, open(IDX, 'w'), indent=0)
