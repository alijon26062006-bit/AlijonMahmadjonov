"""Круги уличных гонок: настоящие улицы, путь по графу через точки. python circuits.py ../web/data/city.json"""
import json, sys, os, heapq, math
from collections import defaultdict
f = sys.argv[1]; d = json.load(open(f)); N, E = d["nodes"][:d.get("base", [None, None])[0]], d["edges"][:d.get("base", [None, None])[1]]; adj = defaultdict(list)
for i, (a, b, c, w, one, nm, p) in enumerate(E):
    L = sum(math.dist(p[k:k + 2], p[k + 2:k + 4]) for k in range(0, len(p) - 2, 2)); q = {0: 1, 1: 1, 2: 1, 3: 1.1, 4: 1.7}[c]
    adj[a].append((b, i, 1, L * q)); adj[b].append((a, i, -1, L * q * (2.2 if one else 1)))
def path(a, b, ban):
    D, prev, h = {a: 0}, {}, [(0, a)]
    while h:
        x, u = heapq.heappop(h)
        if u == b: break
        if x > D[u]: continue
        for v, i, s, l in adj[u]:
            y = x + l + (4000 if i in ban else 0)
            if y < D.get(v, 1e18): D[v] = y; prev[v] = (u, i, s); heapq.heappush(h, (y, v))
    out = []
    while b != a: u, i, s = prev[b]; out.append((i, s)); b = u
    return out[::-1]
good = {n for e in E if e[2] <= 3 for n in e[:2]}
C = [("rudaki", "Проспект Рудаки", "Вниз по Рудаки к Айни и обратно через старые улицы", 1, [(790, 60), (1300, 700), (1770, 1295), (1200, 1310), (790, 1290), (540, 780), (480, 540)]),
     ("dvorets", "Дворец нации", "Сомони, Рудаки и парк вокруг дворца", 2, [(780, -900), (780, -400), (780, 30), (420, 30), (410, -500), (410, -890)]),
     ("tursunzoda", "Кварталы Турсунзода", "Длинные прямые и четыре прямых угла", 1, [(790, -430), (790, -1200), (795, -1980), (1410, -1980), (1410, -1000), (1400, -440)]),
     ("mosty", "Два моста", "Набережная Варзоба, мост Саади и мост Сомони", 1, [(-60, -500), (-200, 0), (-560, 800), (-480, 1550), (-800, 1660), (-670, 1450), (-1050, 760), (-800, 300), (-380, -650), (-200, -950)]),
     ("aini", "Круг Айни", "Короткий и быстрый, в центре", 2, [(1020, 360), (1390, 90), (1940, 620), (1940, 1290), (1770, 1295), (1420, 860)])]
if os.environ.get("REG") == "khujand":
    C = [("berega", "Два берега", "Проспект Сомонӣ, оба моста через Сырдарью и кольца правого берега", 1, [(-70, -430), (-360, -940), (-620, -1700), (300, -2020), (860, -2300), (1160, -1700), (1320, -1370), (1550, -900), (1570, -600), (1690, 300), (780, 220), (230, 450)]),
         ("kuhna", "Старый город", "Камоли Хуҷандӣ, набережная и центр", 1, [(230, 450), (-400, 590), (-1350, 1370), (-1580, 1040), (-1450, 750), (-1880, 0), (-1600, -510), (-600, -240), (-50, -330), (30, 60)]),
         ("shark", "Восточные кварталы", "Проспект Сомонӣ, улица Шарқ и проспект на рынок", 2, [(230, 450), (780, 220), (1690, 300), (1640, 900), (1000, 850), (680, 880)])]
if os.environ.get("REG") == "airport":
    C = [("aeroport", "Аэропорт и Айни", "Улица Ахмада Дониша, проспект Айни и дорога вдоль лётного поля", 1, [(3282, 1743), (3253, 1320), (3620, 1325), (4084, 1569), (4690, 1860), (4770, 2300), (4684, 2892), (3733, 2893), (3485, 2628), (3318, 2619)])]
out = []
for key, name, text, laps, pts in C:
    ns = [min(good, key=lambda n: math.dist(N[n], p)) for p in pts]; pl, used = [], set()
    for a, b in zip(ns, ns[1:] + ns[:1]):
        for i, s in path(a, b, used):
            used.add(i); q = E[i][6]; q = list(zip(q[::2], q[1::2]))[::s]; pl += [(x, z, E[i][3]) for x, z in q[(1 if pl else 0):]]
    # ровный шаг 6 м и сглаживание углов
    P = [pl[0]]; carry = 0
    for a, b in zip(pl, pl[1:] + pl[:1]):
        L = math.dist(a[:2], b[:2]); t = 6 - carry
        while t < L: P.append((a[0] + (b[0] - a[0]) * t / L, a[1] + (b[1] - a[1]) * t / L, a[2])); t += 6
        carry = L - (t - 6)
    P = P[:-1] if math.dist(P[0][:2], P[-1][:2]) < 3 else P
    for _ in range(3): P = [((P[i - 1][0] + 2 * p[0] + P[(i + 1) % len(P)][0]) / 4, (P[i - 1][1] + 2 * p[1] + P[(i + 1) % len(P)][1]) / 4, p[2]) for i, p in enumerate(P)]
    L = sum(math.dist(P[i - 1][:2], P[i][:2]) for i in range(len(P))); out.append(dict(key=key, name=name, text=text, laps=laps, len=round(L), pts=[round(v, 1) for p in P for v in p])); print(name, round(L), "м, кругов", laps)
d["circuits"] = out; json.dump(d, open(f, "w"), ensure_ascii=False, separators=(",", ":"))
