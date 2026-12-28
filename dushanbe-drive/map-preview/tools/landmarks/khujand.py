"""Знаменитые места Худжанда: python khujand.py [имя ...] → ../../data/landmarks/<имя>.glb, khujand.json, границы в online/web/data/marks/solid.json

Место, размер и поворот — настоящие (контуры Overture/OSM ниже). Облик и высоты — ХУДОЖЕСТВЕННАЯ РЕКОНСТРУКЦИЯ по общеизвестным описаниям:
фотографии с Викисклада скачать не удалось, поэтому это не точные копии. Оси модели: x — восток, y — север.
"""
import build as D
from build import *

F = dict(
    # здание Исторического музея Согда на месте крепости
    khqala=[[-508, -9], [-513, -7], [-505, 21], [-510, 22], [-502, 47], [-496, 45], [-489, 71], [-485, 70], [-484, 74], [-472, 71], [-473, 67], [-469, 66], [-477, 40], [-473, 39], [-480, 12], [-484, 13], [-491, -13], [-496, -11], [-498, -16], [-509, -13]],
    # отдельный кусок крепостной стены (city_wall) и три круглые башни рядом
    khdevor=[[-365, -31], [-344, 39], [-337, 37], [-328, 68], [-322, 67], [-333, 30], [-341, 33], [-359, -26], [-361, -33]],
    khbozor=[[1030.2, 692.3], [882.8, 677.6], [881.6, 689.3], [886.8, 689.8], [878.6, 771.2], [873.9, 770.7], [872.8, 781.7], [889.4, 783.4], [890.9, 768.6], [1004.3, 779.9], [1002.8, 795.5], [1019.1, 797.1], [1020.3, 785.8], [1015.4, 785.4], [1023.7, 703.7], [1029.0, 704.2]],
    khmasjid=[[733.1, 751.5], [688.3, 762.4], [702.7, 820.7], [722.9, 815.8], [724.2, 820.8], [771.9, 809.1], [772.8, 812.7], [782.4, 810.4], [776.8, 787.8], [766.2, 790.4], [765.2, 786.6], [733.8, 794.2], [734.8, 798.0], [730.2, 799.1], [723.1, 770.3], [756.9, 762.0], [753.1, 746.7]])
D.FOOT.update(F); SOLID = {}


def crown(b, key, pts, z, w=.95, h=1.25, step=1.75, t=.55, rnd=True):
    """зубцы по верху стены"""
    def f(L, i):
        n = int(L / step)
        for k in range(n):
            x = (k - (n - 1) / 2) * step; b.box(key, x, t / 2 + .02, z, w, t, h * .72)
            if rnd: b.box(key, x, t / 2 + .02, z + h * .72, w * .62, t, h * .28)
    b.wall_rows(pts, f)


def batter(b, key, P, z, h, d):
    """стена с наклоном: внизу шире на d"""
    A = offset(P, d); a = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(P, P[1:] + P[:1])); B = P if a > 0 else P[::-1]; n = len(B)
    b.put(key, [(x, y, z) for x, y in A] + [(x, y, z + h) for x, y in B], [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [tuple(range(n, 2 * n))])


def tower(b, x, y, r, H, seg=28):
    b.lathe('clay', x, y, [(r * 1.16, 0), (r * 1.04, H * .5), (r, H - 1.6)], seg); b.lathe('band', x, y, [(r + .04, H - 1.6), (r + .28, H - 1.35), (r + .28, H - .9), (r + .1, H - .7)], seg); b.lathe('clay', x, y, [(r + .1, H - .7), (r + .1, H), (r - .5, H), (r - .5, H - .6), (0, H - .6)], seg, smooth=False)
    n = int(2 * PI * r / 1.7)
    for k in range(n):
        a = 2 * PI * k / n; b.box('clay', x + math.cos(a) * (r - .2), y + math.sin(a) * (r - .2), H, .55, .95, 1.15, a)
    for z in (H * .32, H * .6):
        for k in range(8): a = 2 * PI * (k + (z > H / 2) / 2) / 8; q = r * (1.16 - .16 * z / H); b.box('dark', x + math.cos(a) * q, y + math.sin(a) * q, z, .3, .26, 1.0, a)
    b.lathe('band', x, y, [(r * 1.09, H * .44), (r * 1.1, H * .445), (r * 1.09, H * .475)], seg)


def clay(b): b.material('clay', '#c6ae8c', .95); b.material('band', '#ab8d68', .92); b.material('dark', '#3a2c20', .9); b.material('wood', '#5b3a22', .7); b.material('tile', '#2f7f96', .4); b.material('roof', '#a58a66', .95); b.material('step', '#a89a84', .9); b.material('trim', '#e2d2b2', .85)


def gate(b, w, h, W, H, dep=3.2):
    """портал со стрельчатой аркой, лицо в плоскости y=0"""
    b.opening('clay', 'dark', w, h, dep, W=W, H=H, frame='trim', fw=.35); b.box('wood', 0, dep - .12, 0, w * .62, .2, h * .55); b.box('trim', 0, dep - .16, h * .55, w * .7, .2, .28)
    b.lattice('trim', 0, dep - .02, h * .6, w * .5, h * .2, .7, bar=.1, depth=.08)
    for s in (-1, 1):
        for z in (h * .18, h * .55): b.window('dark', 'trim', s * (w / 2 + (W - w) / 4), -.02, z, (W - w) * .24, h * .26, kind='point', sill=False)
    b.box('tile', 0, -.05, H - 1.3, W * .92, .1, .6, bottom=True); b.lattice('trim', 0, -.12, H - 1.3, W * .9, .6, .6, bar=.07, depth=.04)


def khqala():
    b = Build('khqala'); P, c = foot('khqala'); clay(b); H = 9.5; b.prism('step', offset(P, 2.2), 0, .35); batter(b, 'clay', P, 0, H, .55); b.prism('band', offset(P, .12), H - 1.1, .32, top=False); crown(b, 'clay', P, H)
    def f(L, i):
        if L < 9: return
        n = int((L - 3) / 4.6); g = L > 24 and abs(b.M.translation.y) < 12  # ворота — посередине длинных сторон
        for k in range(n):
            x = (k - (n - 1) / 2) * 4.6
            if g and abs(x) < 5.4: continue
            b.window('band', 'trim', x, -.32, 1.6, 2.4, 5.2, kind='point', sill=False); b.window('dark', 'trim', x, -.42, 3.0, .9, 2.1, kind='point', sill=False)
        if g:
            b.box('clay', 0, .6, 0, 10.4, 4.2, H + 2.2)
            with b.at(0, -1.56): gate(b, 4.6, 7.4, 10.4, H + 2.2, 1.3)
            for k in range(6): b.box('clay', (k - 2.5) * 1.75, -1.2, H + 2.2, .95, .55, 1.15)
    b.wall_rows(P, f); rot = math.atan2(80, 25)
    E = [(-510.5, -10), (-494, -14.5), (-486.5, 72), (-471, 68.6)]; T = [(x - c[0], c[1] - z) for x, z in E]
    for x, y in T: tower(b, x, y, 3.4, H + 3.4)
    SOLID['khqala'] = [offset(P, .5)] + [ring(x, y, 3.9, 10) for x, y in T]; return b, c


def khdevor():
    b = Build('khdevor'); P, c = foot('khdevor'); clay(b); H = 8.0; batter(b, 'clay', P, 0, H, .7); b.prism('band', offset(P, .1), H - .9, .3, top=False); crown(b, 'clay', P, H)
    def f(L, i):
        for k in range(int(L / 3.5)): x = (k - (int(L / 3.5) - 1) / 2) * 3.5; b.box('dark', x, -.18, H - 2.4, .28, .3, .95)
    b.wall_rows(P, f); T = [(x - c[0], c[1] - z) for x, z in ((-352.6, -19), (-348, -4.6), (-327.6, 35))]
    for x, y in T: tower(b, x, y, 4.0, H + 3.0)
    SOLID['khdevor'] = [offset(P, .6)] + [ring(x, y, 4.5, 10) for x, y in T]; return b, c


def khbozor():  # рынок Панҷшанбе, 1964: крытый зал с порталом к площади
    b = Build('khbozor'); P, c = foot('khbozor'); a = math.atan2(14.7, 147.4)  # длинная ось
    b.material('pink', '#e3a895', .85); b.material('white', '#f6efe2', .7); b.material('lime', '#a9c48a', .8); b.material('glass', '#33474c', .1, .45); b.material('roof', '#7d9a86', .7); b.material('step', '#c3b8a6', .9); b.material('dark', '#4a3a30', .8); b.material('tile', '#2f86a0', .4)
    H = 9.0; b.prism('step', offset(P, 2.4), 0, .45); b.prism('pink', P, .45, H - .45); b.prism('lime', offset(P, .1), .45, 1.1, top=False); b.cornice('white', P, H - .5, [(.25, .35), (.6, .3), (.8, .25)]); b.prism('pink', offset(P, .1), H + .4, .9)
    def f(L, i):
        if L < 9: return
        n = max(1, int((L - 1.6) / 4.6))
        for k in range(n):
            x = (k - (n - 1) / 2) * 4.6
            if 70 < L < 90 and abs(x) < 13: continue
            b.window('glass', 'white', x, 0, 1.9, 2.7, 5.0, bars=(1, 2), kind='point', sill=False)
        for k in range(n + 1): b.box('white', (k - n / 2) * 4.6, -.06, .45, .62, .4, H - 1.1)
        if 70 < L < 90:  # торцы: портал с большой стрельчатой аркой и колоннами; у площади — западный
            b.box('white', 0, 2.2, .45, 25, 7.4, 13.2); b.box('pink', 0, 2.2, 13.65, 25.8, 8.0, .9, bottom=True)
            with b.at(0, -1.52, .45): b.opening('white', 'glass', 9.6, 11.2, 1.2, W=14, H=13.2, frame='tile', fw=.5); b.lattice('white', 0, 1.18, 3.2, 8.6, 6.0, 1.45, bar=.16, depth=.1); b.box('dark', 0, 1.06, 0, 4.4, .14, 3.1); b.box('white', 0, 1.0, 3.1, 9, .3, .3, bottom=True)
            for s in (-1, 1):
                for q in (8.4, 11.2): b.column('white', s * q, -2.2, .45, 11.8, .5, seg=10)
                b.box('white', s * 9.8, -2.2, 12.25, 4.6, 1.9, 1.4, bottom=True); b.window('glass', 'tile', s * 9.8, -1.52, 2.2, 1.7, 7.2, bars=(0, 3), kind='point', sill=False)
            b.stairs('step', 0, -3.4, 0, 22, 3, step=.45, rise=.15)
    b.wall_rows(P, f)
    with b.at(0, 0, 0, -a):  # сводчатая крыша зала над серединой и ряды световых фонарей
        w, d, z = 118, 40, H + .9; n = 14; prof = [(-math.cos(PI * i / n) * d / 2, z + 1.8 + math.sin(PI * i / n) * 6.2) for i in range(n + 1)]
        b.prism('pink', rect(0, 0, w, d), z, 1.8, top=False); b.put('roof', [(s * w / 2, y, q) for s in (-1, 1) for y, q in prof], [(i, i + 1, n + 2 + i, n + 1 + i)[::-1] for i in range(n)]); b.put('white', [(-w / 2, y, q) for y, q in prof], [tuple(range(n + 1))]); b.put('white', [(w / 2, y, q) for y, q in prof], [tuple(range(n + 1))[::-1]])
        for s in (-1, 1): b.put('glass', [(s * (w / 2 + .05), y * .82, z + 1.9 + (q - z - 1.8) * .8) for y, q in prof], [tuple(range(n + 1))[::s and (1 if s < 0 else -1)]])
        for k in range(12): b.prism('white', rect((k - 5.5) * 9.6, 0, .5, d + .3), z + 1.5, .4)
        for k in range(9): x = (k - 4) * 12.4; b.box('glass', x, 0, z + 7.9, 6.4, 4.0, 1.0); b.box('white', x, 0, z + 8.9, 7.0, 4.6, .2, bottom=True)
        for s in (-1, 1):
            for k in range(20): b.window('glass', 'white', (k - 9.5) * 5.6, -d / 2 - .02, z + .4, 3.6, 1.1, sill=False) if s < 0 else None
        with b.at(0, 0, 0, PI):
            for k in range(20): b.window('glass', 'white', (k - 9.5) * 5.6, -d / 2 - .02, z + .4, 3.6, 1.1, sill=False)
    SOLID['khbozor'] = [offset(P, .3)]; return b, c


def khmasjid():  # мечеть и мавзолей шейха Муслихиддина: двор открыт на восток, к рынку
    b = Build('khmasjid'); P, c = foot('khmasjid'); at = lambda x, z: (x - c[0], c[1] - z); a = math.atan2(10.9, 44.8)
    b.material('brick', '#c79f72', .9); b.material('brickd', '#a87e55', .9); b.material('white', '#efe6d4', .75); b.material('tile', '#2f93a6', .35, .05); b.material('navy', '#254b85', .4); b.material('dark', '#40301f', .8); b.material('wood', '#6a4527', .7); b.material('step', '#b9ad98', .9); b.material('gold', '#dfae40', .3, .85)
    H = 7.6; b.prism('step', offset(P, 1.8), 0, .4); b.prism('brick', P, .4, H - .4); b.prism('brickd', offset(P, .08), .4, .9, top=False); b.prism('navy', offset(P, .1), H - 1.5, .5, top=False); b.cornice('brickd', P, H - .5, [(.2, .3), (.45, .3)]); b.prism('brick', offset(P, .1), H + .1, .7)
    def f(L, i):
        if L < 6: return
        n = max(1, int((L - 1.4) / 4.0))
        for k in range(n):
            x = (k - (n - 1) / 2) * 4.0; b.window('white', 'brickd', x, 0, .5, 2.7, 5.2, kind='point', sill=False); b.window('dark', 'wood', x, -.1, 1.3, 1.3, 2.9, bars=(1, 1), kind='point', sill=False)
    b.wall_rows(P, f)
    # большой купол над западным крылом (здание для молитвы) и мавзолей с порталом во двор
    x, y = at(709, 791); b.prism('brick', ring(x, y, 9.6, 8, PI / 8 + a), H, 4.2); b.prism('navy', ring(x, y, 9.7, 8, PI / 8 + a), H + 3.0, .6); b.lathe('brick', x, y, [(8.0, H + 4.2), (8.0, H + 7.4)], 40); b.lathe('navy', x, y, [(8.08, H + 5.8), (8.08, H + 6.8)], 40)
    for k in range(16): q = 2 * PI * k / 16; b.box('dark', x + math.cos(q) * 8, y + math.sin(q) * 8, H + 4.6, .16, .8, 1.0, q)
    b.dome('tile', x, y, H + 7.4, 8.0, 8.6, seg=48, rings=12, rib='tile', ribs=24, point=.35, bulge=.05); b.finial('gold', x, y, H + 15.6, 2.6)
    x, y = at(739, 757.5); b.box('brick', x, y, H, 9.4, 9.4, 2.6, -a); b.lathe('brick', x, y, [(4.1, H + 2.6), (4.1, H + 4.6)], 32); b.lathe('navy', x, y, [(4.16, H + 3.4), (4.16, H + 4.2)], 32); b.dome('tile', x, y, H + 4.6, 4.1, 4.8, seg=36, rings=10, rib='tile', ribs=18, point=.4, bulge=.05); b.finial('gold', x, y, H + 9.2, 1.7)
    p = at(740, 766); q = at(728, 785)
    for (px, py), r, w in ((p, PI - a, 9.0), (q, PI / 2 - a, 13.0)):  # порталы во двор: лицом на юг и на восток
        with b.at(px, py, 0, r):
            b.box('brick', 0, 1.4, 0, w, 3.0, H + 3.4)
            with b.at(0, -.14): b.opening('brick', 'white', w * .52, H + .6, .1, W=w, H=H + 3.4, frame='tile', fw=.35); b.window('wood', 'dark', 0, .06, .4, 2.2, 3.4, kind='point', sill=False); b.box('navy', 0, -.04, H + 1.9, w * .9, .08, .8, bottom=True); b.lattice('white', 0, -.09, H + 1.9, w * .88, .8, .8, bar=.08, depth=.04)
            for s in (-1, 1): b.lathe('brickd', s * (w / 2 - .1), -.1, [(.38, 0), (.36, H + 3.4), (.5, H + 3.6), (.5, H + 4.1), (0, H + 4.6)], 12)
    x, y = at(728.6, 803.5); m = 21.0  # минарет
    b.prism('brickd', ring(x, y, 2.7, 8, PI / 8), H, 1.6); b.lathe('brick', x, y, [(2.15, H + 1.6), (1.6, m - 3.4)], 28)
    for z, k in ((H + 3.2, 'tile'), (H + 5.6, 'brickd'), (m - 5.4, 'navy')): t = (z - H - 1.6) / (m - 5 - H); b.lathe(k, x, y, [(2.2 - .55 * t, z), (2.16 - .55 * t, z + .7)], 28)
    b.lathe('brickd', x, y, [(1.6, m - 3.4), (2.3, m - 2.8), (2.3, m - 2.5), (0, m - 2.5)], 28)
    for k in range(8): q = 2 * PI * k / 8; b.box('white', x + math.cos(q) * 1.7, y + math.sin(q) * 1.7, m - 2.5, .3, .3, 2.0, q)
    b.lathe('brickd', x, y, [(2.1, m - .5), (2.1, m - .1), (1.7, m)], 28); b.lathe('dark', x, y, [(.9, m - 2.5), (.9, m - .5)], 14); b.dome('tile', x, y, m - .1, 1.75, 2.1, seg=24, rings=8, point=.4); b.finial('gold', x, y, m + 1.9, 1.2)
    SOLID['khmasjid'] = [offset(P, .2)]; return b, c


M = dict(khqala=khqala, khdevor=khdevor, khbozor=khbozor, khmasjid=khmasjid)
if __name__ == '__main__':
    IDX = os.path.join(OUT, 'khujand.json'); idx = json.load(open(IDX)) if os.path.exists(IDX) else {}; SP = os.path.join(HERE, '..', '..', '..', 'online', 'web', 'data', 'marks', 'solid.json'); sol = json.load(open(SP))
    for k in sys.argv[1:] or M:
        b, c = M[k](); c = (round(c[0], 1), round(c[1], 1)); f = os.path.join(OUT, k + '.glb'); n = b.finish(f); idx[k] = dict(x=c[0], z=c[1], own=[[*centroid(F[k]), 6]]); print('МОДЕЛЬ', k, n, 'треугольников', os.path.getsize(f) // 1024, 'КБ')
        sol[k] = [round(v, 2) for L in SOLID[k] for p, q in zip(L, L[1:] + L[:1]) for v in (p[0], -p[1], q[0], -q[1])]
    json.dump(idx, open(IDX, 'w'), indent=0); json.dump(sol, open(SP, 'w'), separators=(',', ':'))
