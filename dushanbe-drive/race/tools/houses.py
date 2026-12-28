"""Дома Душанбе: назначение, этажность, роль каждой стены и глухие заборы-дувалы частного сектора.
Назначение берётся из Overture (класс дома, участок, место внутри, название). Чего в данных нет — типовая застройка: src = 0."""
import math, re
from collections import Counter, defaultdict
import numpy as np, shapely
from shapely import STRtree
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union, linemerge
from lib import polys, lines
import build_tiles as bt

NAMES = ["сталинка", "кирпичный 2-5 эт.", "панельный 4-5 эт.", "панельный 9 эт.", "новостройка камень", "новостройка графит", "новостройка восточная", "стеклянный офис", "учреждение", "школа, детсад, вуз", "больница", "торговый центр", "рынок, торговый ряд", "склад, цех", "гаражи", "частный 1 эт.", "частный 2-3 эт.", "хозпостройка", "кафе, чайхана", "контора, магазин 2-3 эт.", "мечеть", "стадион"]
STAL, BRICK, PANEL, P9, NEWS, NEWG, NEWE, GLASS, CIVIC, SCHOOL, HOSP, MALL, MARKET, STORE, GARAGE, HOUSE, HOUSE2, SHED, CAFE, OFFICE, MOSQUE, STADIUM = range(22)
FLAT = (STAL, BRICK, PANEL, P9, NEWS, NEWG, NEWE); PRIV = (HOUSE, HOUSE2, SHED)
WORDS = [(r"маркази савдо|молл\b|\bтц\b|торговый центр", MALL), (r"гжк|текстилмаш", STORE), (r"варзишгоҳ|стадион", STADIUM), (r"мас[ҷчдж]+ид|мечет|mosque", MOSQUE), (r"мактаб|школ|лице|гимназ|school|боғча|богча|сад\b|садбарг|донишго|донишка|институт|мадраса", SCHOOL), (r"бемор|hospital|поликлин|корпус|диагност|тиббӣ|кораболо", HOSP), (r"хобго|общежит|хобгоҳ", PANEL), (r"рынок|бозор|маркет|ёвар|savdo|савдо", MARKET), (r"ресторан|тарабхона|тарбхона|ошхона|чойхона|кафе", CAFE), (r"вазорат|министер|ҳукумат|хукумат|агент|комитет|суд\b|прокурат|посольств|сафорат|раёсат|администрац|осорхон|китобхон|театр|дом культуры|бонк|банк", CIVIC), (r"автосервис|склад|завод|типограф|новопласт|тогмаш|котельн|трансформатор", STORE)]
CLS = dict(school=SCHOOL, kindergarten=SCHOOL, university=SCHOOL, college=SCHOOL, hospital=HOSP, government=CIVIC, civic=CIVIC, public=CIVIC, library=CIVIC, museum=CIVIC, train_station=CIVIC, stadium=STADIUM, mosque=MOSQUE, retail=MALL, supermarket=MALL, commercial=OFFICE, industrial=STORE, warehouse=STORE, hangar=STORE, garage=GARAGE, garages=GARAGE, shed=SHED, barn=SHED, roof=SHED, hut=SHED, service=SHED)
SUB = dict(education=SCHOOL, medical=HOSP, civic=CIVIC, religious=MOSQUE, entertainment=CIVIC, commercial=OFFICE, industrial=STORE, transportation=CIVIC)
PLACE = dict(restaurant=CAFE, cafe=CAFE, casual_eatery=CAFE, coffee_shop=CAFE, fast_food_restaurant=CAFE, hospital=HOSP, outpatient_care_facility=HOSP, middle_school=SCHOOL, high_school=SCHOOL, elementary_school=SCHOOL, college_university=SCHOOL, campus_building=SCHOOL, preschool=SCHOOL, government_office=CIVIC, courthouse=CIVIC, museum=CIVIC, theatre_venue=CIVIC, library=CIVIC, cultural_center=CIVIC, performing_arts_venue=CIVIC, shopping_mall=MALL, department_store=MALL, farmers_market=MARKET, warehouse_club_store=MARKET, manufacturer=STORE, muslim_place_of_worship=MOSQUE)
LAND = {"school": SCHOOL, "kindergarten": SCHOOL, "university": SCHOOL, "college": SCHOOL, "hospital": HOSP, "industrial": STORE, "military": STORE, "garages": GARAGE, "commercial": OFFICE, "retail": MARKET, "religious": MOSQUE}


def tiles(g, size=80):
    """большую фигуру режем на клетки: поиск рядом становится быстрым (делим пополам, пока не останется одна клетка)"""
    if g.is_empty: return np.array([], object)
    x0, z0, x1, z1 = g.bounds; out = []; todo = [(g, 0, max(1, math.ceil((x1 - x0) / size)), 0, max(1, math.ceil((z1 - z0) / size)))]
    while todo:
        q, a, b, c, d = todo.pop()
        if q.is_empty: continue
        if b - a == 1 and d - c == 1: out += polys(q); continue
        parts = [(a, (a + b) // 2, c, d), ((a + b) // 2, b, c, d)] if b - a >= d - c else [(a, b, c, (c + d) // 2), (a, b, (c + d) // 2, d)]
        todo += [(shapely.clip_by_rect(q, x0 + size * e[0], z0 + size * e[2], x0 + size * e[1], z0 + size * e[3]), *e) for e in parts]
    return np.array([p if p.is_valid else p.buffer(0) for p in out], object)
def minus(l, tree, parts):
    k = tree.query(l, predicate="intersects"); return l if not len(k) else l.difference(unary_union(parts[k]))


def outlines(src, area, keep, own, models, marks=()):
    """Контуры домов без дорог, моделей знаменитых зданий и подземного -> [(строка Overture, контур)]"""
    raw, out = [], []; mk = STRtree(list(marks))  # marks — стены моделей знаменитых зданий (data/marks/solid.json)
    for r in bt.load(src, "building"):
        if r.get("is_underground") or not r["g"].intersects(area): continue
        for g in bt.polys_of(r["g"]):
            p = Polygon(g.exterior).simplify(.55); yards = [Polygon(h).simplify(.55) for h in g.interiors if Polygon(h).area > 90]
            for y in yards:  # замкнутый двор: проезд во двор шириной 3,4 м, иначе двор залит крышей
                a, b = shapely.ops.nearest_points(p.exterior, y); L = max(.1, math.dist(a.coords[0], b.coords[0])); u = ((b.x - a.x) / L, (b.y - a.y) / L); q = p.difference(y).difference(LineString([(a.x - u[0] * 2, a.y - u[1] * 2), (b.x + u[0] * 2, b.y + u[1] * 2)]).buffer(1.7, cap_style="flat"))
                q = max(polys(q), key=lambda v: v.area, default=p); p = q if q.is_valid and not q.interiors and q.area > .4 * p.area else p
            if p.geom_type != "Polygon" or not p.is_valid or p.area < 14 or not area.contains(p.centroid) or (r.get("height") or 0) >= 150: continue
            c = p.centroid
            if any(math.hypot(c.x - a, c.y - b) < q for a, b, q in own): continue
            if len(marks) and len(mk.query(p.buffer(.6), predicate="intersects")): continue
            raw.append((r, p))
    kp = polys(keep); tk = STRtree(kp)
    for r, p in raw:
        hit = tk.query(p, predicate="intersects"); over = sum(p.intersection(kp[i]).area for i in hit)
        if over > .3 * p.area or p.intersects(models): continue
        if over > 0:
            q = bt.polys_of(p.difference(unary_union([kp[i] for i in hit])))
            if not q: continue
            p = Polygon(max(q, key=lambda x: x.area).exterior).simplify(.5)
            if p.area < 14 or p.geom_type != "Polygon" or not p.is_valid: continue
        out.append((r, p))
    return out


def trim(raw, V):
    """мелкое врезание в соседний дом или в воду срезается, чтобы стены не торчали одна из другой"""
    P = [p for _, p in raw]; tree = STRtree(P); wet = polys(V); wt = STRtree(wet)
    for i in sorted(range(len(P)), key=lambda i: P[i].area):  # уступает меньший
        p = P[i]; cut = [P[j] for j in tree.query(p, predicate="intersects") if j != i and (P[j].area, j) > (p.area, i) and .8 < p.intersection(P[j]).area < .35 * p.area] + [wet[k] for k in wt.query(p, predicate="intersects") if .8 < p.intersection(wet[k]).area < .4 * p.area]
        if not cut: continue
        q = max(polys(p.difference(unary_union(cut).buffer(.12, join_style="mitre"))), key=lambda v: v.area, default=None)
        if q is None: continue
        q = Polygon(q.exterior).simplify(.4)
        if q.geom_type == "Polygon" and q.is_valid and q.area > 14: P[i] = q
    return [(r, p) for (r, _), p in zip(raw, P)]


def marks(lm, solid):
    """отрезки стен знаменитых зданий в координатах карты"""
    out = []
    for k, l in lm.items(): v = solid.get(k) or []; out += [LineString([(v[i] + l["x"], v[i + 1] + l["z"]), (v[i + 2] + l["x"], v[i + 3] + l["z"])]) for i in range(0, len(v), 4)]
    return out


def classify(raw, src, segs, V):
    """raw: [(строка Overture, контур)] -> [dict(p, h, fl, st, t, name, real)]"""
    raw = trim(raw, V); P = [p for _, p in raw]; n = len(P); tree = STRtree(P); area = np.array([p.area for p in P]); cen = np.array([(p.centroid.x, p.centroid.y) for p in P]); per = np.array([p.length for p in P])
    drop = set(); wet = polys(V); wt = STRtree(wet)
    for i, p in enumerate(P):  # дома в воде и дома внутри других домов
        if any(p.intersection(wet[k]).area > .4 * p.area for k in wt.query(p, predicate="intersects")): drop.add(i); continue
        for j in tree.query(p, predicate="intersects"):
            if j != i and j not in drop and (area[j], j) > (area[i], i) and p.intersection(P[j]).area > .35 * area[i]: drop.add(i); break
    land = [(g, LAND[r["class"]]) for r in bt.load(src, "land_use") if r["class"] in LAND for g in bt.polys_of(r["g"])]; lt = STRtree([g for g, _ in land])
    inside = defaultdict(list); park = [g for r in bt.load(src, "land_use") if r["class"] in ("park", "theme_park", "zoo", "water_park", "garden") for g in bt.polys_of(r["g"])]; pt = STRtree(park)
    for r in bt.load(src, "place"):
        k = PLACE.get(r.get("basic_category"))
        if k is not None:
            for i in tree.query(r["g"], predicate="intersects"): inside[i].append(k)
    from scipy.spatial import cKDTree
    kd = cKDTree(cen); near = kd.query_ball_point(cen, 75); known = {i: float(r["num_floors"]) for i, (r, _) in enumerate(raw) if r.get("num_floors") and r["num_floors"] > 1}
    ki = np.array(sorted(known)); kk = cKDTree(cen[ki]); big = [s for s in segs if s["code"] <= 2]; bigt = STRtree([s["g"] for s in big]); out = []
    for i, (r, p) in enumerate(raw):
        if i in drop: out.append(None); continue
        R = bt.rnd_for(r["id"]); A = area[i]; e = list(p.minimum_rotated_rectangle.exterior.coords); a, b = sorted([math.dist(e[0], e[1]), math.dist(e[1], e[2])]); th = 2 * A / per[i] * 1.12  # средняя толщина корпуса
        cls, sub, name = r.get("class"), r.get("subtype"), (r["name"] or "").lower(); lu = Counter(land[k][1] for k in lt.query(Point(cen[i]), predicate="within")) if len(land) else {}
        small = np.mean([area[j] < 190 for j in near[i]]); xd = big[int(bigt.nearest(p))]["g"].distance(p) if big else 999
        home = cls in ("apartments", "residential", "dormitory", "house", "detached", "terrace"); st, real = None, 0
        for w, k in WORDS:
            if re.search(w, name): st, real = k, 1; break
        if st is None and cls in CLS: st, real = CLS[cls], 1
        if st is None and sub in SUB: st, real = SUB[sub], 1
        if st is None and not home:
            if inside.get(i):
                k = Counter(inside[i]).most_common(1)[0][0]
                if (k == CAFE and 50 < A < 700) or (k != CAFE and A > 260): st, real = k, 1
            if st is None and lu:
                k = max(lu, key=lu.get)
                if A > (150 if k in (STORE, MARKET, OFFICE, GARAGE) else 260): st, real = k, 1
                elif A < 90: st = SHED
        if (st == STADIUM or A > 20000 and st == CIVIC) and not (A > 9000 and p.area > .7 * p.convex_hull.area): st = CIVIC
        elif st in (STADIUM, CIVIC) and A > 15000: st = STADIUM
        deep = A > 1200 and not p.buffer(-16).is_empty; inpark = len(pt.query(Point(cen[i]), predicate="within")) > 0
        if deep and (home or st is None or st == PANEL) and not (home and r.get("num_floors")): st = STORE if lu.get(STORE) or xd > 260 else MARKET if xd > 90 else MALL; fl_max = 3  # глубже 32 м жильё не строят: окон внутри не будет
        elif deep: fl_max = 5 if st not in (STORE, MARKET) else 1
        else: fl_max = 99
        if inpark and st is None and not r.get("num_floors") and A < 420: st = SHED if A < 60 else CAFE  # постройка в парке — павильон, а не жилой дом
        # ---- этажность
        fl = r.get("num_floors"); h = r.get("height"); fl = float(fl) if fl else None
        if h and not fl: fl = max(1., round((h - .55) / 3.2))
        if deep and fl and not (r.get("num_floors") and st in (GLASS, CIVIC, OFFICE, MALL)): fl = min(fl, fl_max)
        slab = 8.5 <= th <= 19 and b > 1.55 * a; near5 = []
        if fl is None and len(ki): d, q = kk.query(cen[i], k=7, distance_upper_bound=230); near5 = [known[ki[j]] for j, x in zip(q, d) if np.isfinite(x)]
        tall = [f for f in near5 if f >= 4]
        if st == STADIUM: fl = fl or 3
        elif st in (SCHOOL, CIVIC, HOSP): fl = fl or (R.choice([1, 2, 2]) if A < 350 else R.choice([2, 3, 3]) if st == SCHOOL else R.choice([3, 3, 4]) if st == CIVIC else R.choice([2, 3, 4, 5]))
        elif st == OFFICE: fl = fl or R.choice([2, 2, 3])
        elif st == MALL: fl = fl or (1 if A < 350 else 2 if A < 1500 else 3)
        elif st in (MARKET, CAFE, MOSQUE, GARAGE, SHED, STORE): fl = fl or (2 if st == CAFE and R.random() < .3 else 1)
        if fl is None:  # в данных нет ничего: судим по пятну и соседям
            if A < 28: fl, st = 1, SHED
            elif A < 170 or (A < 330 and small > .55) or th < 6.5: fl = 1 if R.random() < (.86 if A < 60 else .72 if A < 170 else .5) else 2
            elif A < 450: fl = (R.choice([4, 4, 5]) if slab and small < .45 else R.choice([1, 2, 2, 3]))
            elif slab: fl = R.choice(tall) if tall and R.random() < .75 else R.choice([4, 4, 5, 5, 5, 9])
            elif th < 24 and b < 1.55 * a and A < 1100 and small < .5: fl = R.choice([x for x in tall if x >= 9] or [9]) if sum(x >= 9 for x in tall) >= 2 and R.random() < .8 else R.choice([2, 3, 3, 4])
            elif A < 1500: fl = R.choice([1, 2, 2, 3])
            else: fl = R.choice([1, 1, 2, 3]) if th > 22 else R.choice(tall or [4, 5])
        if st == PANEL and fl == 1: fl = R.choice([4, 5])
        # ---- вид дома
        cell = bt.rnd_for(f"q{int(cen[i][0] // 190)}_{int(cen[i][1] // 190)}"); S = cell if R.random() < .62 else R  # микрорайон строили сериями
        if st == OFFICE and fl >= 7 or cls in ("hotel", "office") and fl >= 7: st, real = GLASS, 1
        elif cls in ("hotel", "office"): st, real = (CIVIC if fl >= 4 else OFFICE), 1
        elif st in (SHED, STORE) and fl >= 3: st = None if not real else OFFICE
        if st is None or (st == PANEL and not real):
            if fl <= 3 and (A < 330 or home and A < 450): st = HOUSE if fl == 1 else HOUSE2
            elif fl == 1: st = (SHED if A < 60 else HOUSE if A < 420 else MARKET if xd < 60 or R.random() < .35 else STORE)
            elif fl <= 3: st = STAL if slab and xd < 260 and S.random() < .6 else BRICK if slab and S.random() < .6 else (MALL if A > 1300 and th > 22 else OFFICE)
            elif fl <= 6: q = S.random(); st = (STAL if q < .38 else BRICK if q < .68 else PANEL) if xd < 90 else (PANEL if q < .56 else BRICK if q < .95 else STAL)
            elif fl <= 10: q = S.random(); st = P9 if q < .7 else BRICK if q < .85 else PANEL
            else: q = S.random(); st = (NEWS, NEWG, NEWE, P9)[0 if q < .34 else 1 if q < .66 else 2 if q < .92 else 3] if not (fl >= 16 and b < 1.7 * a and R.random() < .12) else GLASS
        H = fl * 3.2 + .6
        if h and r.get("num_floors") is None and h > 3: H = float(h)
        elif st == HOUSE: H = R.choice([3.3, 3.5, 3.7, 3.9])
        elif st == HOUSE2: H = fl * 3.2 + R.choice([.2, .4, .6])
        elif st in (SHED, GARAGE): H = R.choice([2.5, 2.7, 2.9])
        elif st == STORE: H = max(fl * 3.4, (4.6 if A < 400 else 6.4 if A < 1500 else 8.4) + R.choice([0, .6]))
        elif st == MARKET: H = 4.27 if A < 900 else 5.4
        elif st == CAFE: H = 4.27 + (fl - 1) * 3.2
        elif st == MALL: H = 4.27 + (fl - 1) * 3.6 + .6
        elif st == MOSQUE: H = 6.4 if A < 500 else 8.4
        elif st == CIVIC and fl > 1: H = (fl + fl % 2) * 3.2 + .6 if fl != 3 else 2 * 3.2 + 3.75
        out.append(dict(p=shapely.geometry.polygon.orient(p, 1), h=H, fl=int(fl), st=st, t=R.randrange(65536), name=r["name"] or "", park=inpark, real=int(real or home or bool(r.get("num_floors") or r.get("height"))), slab=(a, b)))
    return [b for b in out if b], len(drop)


def walls(B, main, A, WW):
    """роль стен: 1 магазин, 2 к улице, 4 подъезд/вход, 8 торец, 16 закрыта соседом, 32 вплотную к дороге или тротуару"""
    bp = [b["p"] for b in B]; bt_ = STRtree(bp); mt = STRtree([s["g"] for s in main]); wy = unary_union([A, WW]).buffer(1.1); wp = tiles(wy); wt = STRtree(wp)
    for bi, b in enumerate(B):
        c = np.array(b["p"].exterior.coords); m = (c[1:] + c[:-1]) / 2; d = c[1:] - c[:-1]; L = np.hypot(*d.T); nrm = np.stack([d[:, 1], -d[:, 0]], 1) / np.maximum(L, 1e-6)[:, None]; F = [0] * len(m); st = b["st"]
        for k in range(len(m)):
            if L[k] < .3: continue
            hid = 0
            for f in (.15, .5, .85):
                q = c[k] + d[k] * f + nrm[k] * .9
                hid += any(j != bi for j in bt_.query(Point(q), predicate="intersects"))
            if hid == 3: F[k] |= 16; continue
            if len(wt.query(Point(m[k] + nrm[k] * .3), predicate="intersects")): F[k] |= 32
            if L[k] < 3: continue
            q = LineString([m[k] + nrm[k] * .3, m[k] + nrm[k] * 26]); hit = mt.query(q, predicate="intersects")
            if len(hit) and not any(i != bi for i in bt_.query(q, predicate="intersects")):
                F[k] |= 2; code = min(main[i]["code"] for i in hit)
                if L[k] > 5 and b["h"] > 5.5 and (st in FLAT + (OFFICE,)) and (code <= 3 or st in (NEWS, NEWG, NEWE)): F[k] |= 1
        # двор — сторона от ближайшей улицы; подъезды только там
        ce = np.array(b["p"].centroid.coords[0]); g = main[int(mt.nearest(b["p"]))]["g"]; s = np.array(g.interpolate(g.project(Point(ce))).coords[0]) - ce; s /= max(1e-6, np.hypot(*s)); fw = nrm @ s
        free = [k for k in range(len(m)) if not F[k] & 16 and L[k] > 2.2]
        if free:
            if st in FLAT:
                a, w = b["slab"]; end = [k for k in free if w > 1.7 * a and L[k] < 1.25 * a and L[k] > 6 and L[k] < 19 and len(m) <= 8]
                for k in end: F[k] |= 8 if len(end) < len(free) else 0
                yard = [k for k in free if L[k] > 8 and not F[k] & 9 and fw[k] < .25] or [max((k for k in free), key=lambda k: L[k] * (.3 if F[k] & 1 else 1) * (1.3 - fw[k]))]
                for k in yard: F[k] |= 4; F[k] &= ~1
            else:  # вход с улицы у общественных, со двора у частных
                k = max(free, key=lambda k: min(L[k], 14) * ((1.4 - fw[k]) if st in PRIV else (1.3 + fw[k])) * (.6 if st in PRIV and F[k] & 32 else 1)); F[k] |= 4
        b["wall"] = F


def fences(B, A, WW, V, stop):
    """Дувалы: общий двор каждой группы частных домов обнесён стеной, внутри — перегородки по границам участков, к улице — ворота.
    Границ участков в открытых данных нет: это типовая планировка по домам. -> [(x0, z0, x1, z1, вид)], вид 0 стена, 1-3 ворота, 4 перегородка"""
    I = [i for i, b in enumerate(B) if b["st"] in PRIV and not b["park"]]; H = [B[i]["p"] for i in I]
    U = unary_union([p.buffer(5 if p.area > 45 else 2.2, join_style="mitre", mitre_limit=1.6) for p in H]).buffer(-1.2, join_style="mitre").buffer(1.2, join_style="mitre", mitre_limit=1.6)
    other = unary_union([b["p"].buffer(2.4, join_style="mitre") for b in B if b["st"] not in PRIV or b["park"]]); no = unary_union([A.buffer(1.3), WW.buffer(.5), V.buffer(1.5), other, stop])
    U = unary_union([p for p in polys(U.difference(no)) if p.area > 60]).simplify(1.5); U = unary_union([Polygon(p.exterior, [h for h in p.interiors if Polygon(h).area > 90]) for p in polys(U)])
    fences.U = U  # общие дворы: внутри них land.py делает сады
    near = np.array([p.buffer(.55, join_style="mitre") for p in H], object); nt = STRtree(near); wp = tiles(unary_union([A, WW])); wt = STRtree(wp); out = []
    ht = STRtree(H); need = defaultdict(list); seg = []
    for l in lines(U.boundary):
        for a, b in zip(l.coords, l.coords[1:]):
            for q in lines(minus(LineString([a, b]), nt, near)):
                if q.length > .5: seg.append(q)
    st_ = STRtree(seg)
    street = [len(wt.query(s.buffer(3.2), predicate="intersects")) > 0 for s in seg]
    for i, p in enumerate(H):  # каждому дому — ворота в ближайшей стене, лучше к улице
        if p.area < 45: continue
        c = [(seg[k].distance(p) + (0 if street[k] else 5), k) for k in st_.query(p.buffer(11), predicate="intersects") if seg[k].length > 4.4]
        if c: need[min(c)[1]].append(i)
    for k, s in enumerate(seg):
        n = min(len(need[k]), int(s.length // 6) or (1 if s.length > 4.4 else 0)); (x0, z0), (x1, z1) = s.coords[0], s.coords[-1]; L = s.length; at = lambda d: (x0 + (x1 - x0) * d / L, z0 + (z1 - z0) * d / L); d = 0
        for g in range(n):
            c = L * (g + .5) / n; u = bt.rnd_for(f"{x0:.1f}{z0:.1f}{g}").random(); kind = 1 if u < .45 else 2 if u < .75 else 3; w = 3.5
            if c - w / 2 - d > .3: out.append((*at(d), *at(c - w / 2), 0))
            out.append((*at(c - w / 2), *at(c + w / 2), kind)); d = c + w / 2
        if L - d > .7: out.append((*at(d), x1, z1, 0))
    # перегородки: рёбра Вороного между соседними домами
    from scipy.spatial import Voronoi
    big = [i for i, p in enumerate(H) if p.area > 45]; pts, lab = [], []
    for i in big:
        r = H[i].exterior; m = max(8, int(r.length / 1.6))
        for q in range(m): c = r.interpolate(q / m, normalized=True); pts.append((round(c.x, 2), round(c.y, 2))); lab.append(i)
    pts, ix = np.unique(np.array(pts), axis=0, return_index=True); lab = np.array(lab)[ix]; vo = Voronoi(pts); rp = vo.ridge_points; ok = (lab[rp[:, 0]] != lab[rp[:, 1]]) & (np.hypot(*(pts[rp[:, 0]] - pts[rp[:, 1]]).T) < 13); by = defaultdict(list)
    for (a, b), rv in zip(rp[ok], np.array(vo.ridge_vertices, object)[ok]):
        if rv[0] >= 0 and rv[1] >= 0: by[tuple(sorted((int(lab[a]), int(lab[b]))))].append(LineString([vo.vertices[rv[0]], vo.vertices[rv[1]]]))
    part = []
    for ls in by.values():
        for l in lines(linemerge(ls) if len(ls) > 1 else ls[0]):
            if l.length > 2.5: part.append(l.simplify(1.3))
    part = np.array(part, object); ut = tiles(U.buffer(-.1)); utr = STRtree(ut); cut = [l.intersection(unary_union(ut[k])) for l in part for k in [utr.query(l, predicate="intersects")] if len(k)]
    for l in cut:
        for q in lines(l):
            for w in lines(minus(q, nt, near)):
                if w.length < 2.2: continue
                for a, b in zip(w.coords, w.coords[1:]):
                    if math.dist(a, b) > .7: out.append((*a, *b, 4))
    ln = np.array([LineString([f[:2], f[2:4]]) for f in out], object); ta = tiles(A); bad = set(STRtree(ta).query(ln, predicate="intersects")[0].tolist())  # упрощение линий могло задеть асфальт
    k = STRtree(wp).query(ln, predicate="intersects"); w = defaultdict(float)
    for a, b in k.T: w[a] += ln[a].intersection(wp[b]).length
    return [f for i, f in enumerate(out) if i not in bad and w[i] < 1.2]
