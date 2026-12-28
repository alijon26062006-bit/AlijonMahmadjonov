"""Проверка карты города: пустыри, дома, улицы, деревья и фонари, масштаб.
    python audit.py <папка map: city.json + city.bin.gz> [--src <папка parquet Overture>] [--json отчёт.json] [--top 15] [--png пустыри.png]
Без --src сверка с Overture пропускается. Ничего не меняет, только читает. Координаты игры: x на восток, z на юг, метры."""
import argparse, ast, collections, gzip, json, math, re, sys, time
from pathlib import Path
import numpy as np, shapely
from shapely import STRtree
from shapely.geometry import LineString, Point, Polygon, box
from rasterio import features
from rasterio.transform import from_origin
from scipy import ndimage as nd
HERE = Path(__file__).resolve(); sys.path.insert(0, str(HERE.parents[2] / "map-preview" / "tools"))
from pack import unsqueeze  # online/tools/pack.py: земля в файле переставлена для сжатия
UP, FLOOR, TILE, YARD = .15, 3.2, 12.8, 3  # как в world.js и race/tools/lib.py
LAYER = ["асфальт", "тротуар", "трава", "двор", "бордюр", "вода", "камень", "разметка", "жёлтая", "грунт", "скала", "поле",
         "сухая земля", "участок, стоянка", "бетон", "сад", "площадка", "резина", "насыпь", "двор: газон", "песок", "рельсы", "пустота", "цветник"]  # 12–23 — race/tools/land.py; 40 и дальше — боковые стенки и заборы, их строит игра
USED = (11, 13, 14, 16, 17, 18, 20, 21, 23)  # слои, пустые по делу: поле, стоянка, бетон, спорт, рельсы, песок, цветы
STYLE_OLD = ["сталинка", "кирпич", "панель", "новостройка", "стекло", "учреждение", "частный дом", "глухая"]
TREE_H, KIND = [16, 21, 12, 10, 11, 1.25], ["чинар", "тополь", "сосна", "ясень", "чинар-2", "куст"]  # TREE_H из world.js
STYLE = ast.literal_eval(re.search(r"^NAMES = (\[.*?\])", (HERE.parents[2] / "race/tools/houses.py").read_text(), re.M | re.S)[1])  # 22 вида домов
PROP = "скамейка урна остановка баки ларёк щит качели горка песочница сушилка гараж виноградник топчан турник ограждение лежачий_полицейский фонтан вазон прилавок ворота_поля кольцо валун шпала лазалка тандыр блок могила стол вагон зонт".split()  # yards.js, K
KINDS = {False: dict(st=STYLE_OLD, priv={6}, civ={5}, blank={7}, glass={4}, flat={0, 1, 2, 3}), True: dict(st=STYLE, priv={15, 16, 17}, civ={8, 9, 10, 20, 21}, blank={13, 14, 17}, glass={7}, flat=set(range(7)))}
GRADE = (-1474, 590, 100, 45)  # экзаменационная площадка: пустота там нарочно
R1 = lambda v: round(float(v), 1)


def jsrng(s):  # тот же датчик, что rng() в world.js
    s &= 0xFFFFFFFF; im = lambda a, b: (a * b) & 0xFFFFFFFF
    while True: s = (s + 0x6D2B79F5) & 0xFFFFFFFF; t = im(s ^ s >> 15, 1 | s); t = ((t + im(t ^ t >> 7, 61 | t)) & 0xFFFFFFFF) ^ t; yield ((t ^ t >> 14) & 0xFFFFFFFF) / 4294967296


class City:
    def __init__(s, d):
        s.dir = d = Path(d).resolve(); s.m = m = json.loads((d / "city.json").read_text()); s.buf = unsqueeze(m, gzip.decompress((d / "city.bin.gz").read_bytes())); s.new = bool(m.get("flt")); s.K = KINDS[s.new]; assert len(s.buf) == m["bytes"], "файл карты не того размера"
        s.x0, s.z0, s.x1, s.z1 = m["x0"], m["z0"], m["x1"], m["z1"]; s.W, s.H = s.x1 - s.x0, s.z1 - s.z0; s.T = from_origin(s.x0, -s.z0, 1, 1); g = m["grid"]; s.g = s.V("<i2", g["at"]).reshape(g["nz"], g["nx"]) / 20
        q = s.V("u1", m["surf"]["at"]).reshape(s.H, -1); s.surf = np.stack([q >> (2 * k) & 3 for k in range(4)], -1).reshape(s.H, s.W); s.B, s.trees, s.all_trees, s.lamps, tri = [], [], [], [], collections.defaultdict(list); s.props, s.fences, s.cars = [], [], []; s.low, s.high = 9e9, -9e9
        for c in m["chunks"]:
            x, z = s.x0 + c["i"] * m["chunk"], s.z0 + c["j"] * m["chunk"]
            if c["n"]:
                a = s.V("u1", c["v"]).view(np.dtype([("x", "<i2"), ("z", "<i2"), ("d", "i1"), ("l", "u1")])); ix = s.V("<u4" if c["i32"] else "<u2", c["ix"]).reshape(-1, 3); lay = a["l"][ix[:, 0]]; d = a["d"][ix]; flat = d.max(1) == d.min(1); P = np.stack([a["x"] / 64 + x, a["z"] / 64 + z], 1)
                for l in np.unique(lay): t = ix[(lay == l) & flat]; len(t) and tri[int(l)].append(P[t])
            if "bm" in c:
                M, R, SH, q, k = s.V("<u2", c["bm"]).reshape(-1, 4), s.V("<i2", c["bp"]).reshape(-1, 2) / 32 + (x, z), s.V("u1", c["bs"]), 0, 0
                for n, h, st, t in M: s.B.append(dict(r=R[q:q + n], h=h / 10, st=int(st), t=int(t), shop=SH[q:q + n].copy())); q += n
            if "t" in c:
                r = jsrng(c["i"] * 97 + c["j"])
                for a, b, kd, sc in s.V("<i2", c["t"]).reshape(-1, 4): e = (a / 32 + x, b / 32 + z, int(kd), sc / 100); s.all_trees.append(e); (s.new or next(r) > .36) and s.trees.append(e)  # прежняя игра прятала треть деревьев, новая ставит все (на лёгкой графике — часть)
            if "l" in c: s.lamps += [(a / 32 + x, b / 32 + z, r / 1000, int(big)) for a, b, r, big in s.V("<i2", c["l"]).reshape(-1, 4)]
            if "p" in c: s.props += [(a / 32 + x, b / 32 + z, r / 1000, int(k) & 63) for a, b, r, k in s.V("<i2", c["p"]).reshape(-1, 4)]
            for f, w in (("fe", 0), ("f", 1)): f in c and s.fences.extend([(q[0] / 32 + x, q[1] / 32 + z, q[2] / 32 + x, q[3] / 32 + z, int(q[4]), w) for q in s.V("<i2", c[f]).reshape(-1, 5)])
            if "k" in c: s.cars += [(a / 32 + x, b / 32 + z, r / 1000) for a, b, r in s.V("<i2", c["k"]).reshape(-1, 3)]
        s.tri = {l: np.concatenate(v) for l, v in tri.items()}
        for b in s.B: p = Polygon(b["r"]); b["p"] = p if p.is_valid else p.buffer(0); b["c"] = p.centroid.coords[0]; b["a"] = p.area; e = np.array(shapely.minimum_rotated_rectangle(p).exterior.coords); b["w"], b["L"] = sorted([math.dist(e[0], e[1]), math.dist(e[1], e[2])]); hs = [s.h(*q) for q in b["r"]]; b["y"], b["dy"] = min(hs), max(hs) - min(hs)
        s.bt = STRtree([b["p"] for b in s.B]); f = s.dir.parent / "data/marks/solid.json"; s.marks = json.loads(f.read_text()) if f.exists() else {}
    def V(s, t, at): return np.frombuffer(s.buf, t, at[1], at[0])
    def h(s, x, z):
        m = s.m["grid"]; fx, fz = min(max((x - s.x0) / m["step"], 0), m["nx"] - 1.001), min(max((z - s.z0) / m["step"], 0), m["nz"] - 1.001); j, i = int(fx), int(fz); u, v = fx - j, fz - i; a, b, c, d = s.g[i, j], s.g[i, j + 1], s.g[i + 1, j], s.g[i + 1, j + 1]; return float(a + u * (b - a) + v * (c - a) if u + v <= 1 else d + (1 - u) * (c - d) + (1 - v) * (b - d))
    def at(s, x, z): i, j = int(math.floor(x - s.x0)), int(math.floor(z - s.z0)); return int(s.surf[j, i]) if 0 <= i < s.W and 0 <= j < s.H else 2
    def burn(s, gs, out=None, v=1):
        gs = [g for g in gs if not g.is_empty]; fl = [(shapely.transform(g, lambda c: c * [1, -1]), v) for g in gs]; return features.rasterize(fl, (s.H, s.W), fill=0, transform=s.T, dtype=np.uint8) if fl else np.zeros((s.H, s.W), np.uint8)
    def layer(s, l):
        t = s.tri.get(l)
        if t is None: return np.zeros((s.H, s.W), bool)
        out = np.zeros((s.H, s.W), bool)
        for k in range(0, len(t), 60000): out |= s.burn([shapely.multipolygons(shapely.polygons(t[k:k + 60000]))]) > 0
        return out


def near_index(pts): return STRtree(shapely.points(np.array(pts, float).reshape(-1, len(pts[0]) if pts else 2)[:, :2])) if len(pts) else None


def empties(C, OV, top, png):  # двор без деревьев и домов
    yard = C.layer(YARD); house = C.burn([b["p"] for b in C.B]) > 0; stop = house.copy(); big = C.burn([LineString(np.array(e[6]).reshape(-1, 2)).buffer(e[3] / 2) for e in C.m["edges"]]) > 0; grass = C.surf == 2; stop |= big | grass | (C.surf == 3)
    for t in C.trees: stop[min(C.H - 1, max(0, int(t[1] - C.z0))), min(C.W - 1, max(0, int(t[0] - C.x0)))] = 1
    for k, x, z, _ in C.m["marks"]: q = (OV or {}).get("clear", {}).get(k, 0); q and stop.__ior__(C.burn([Point(x, z).buffer(q)]) > 0)
    bare = bare_land(C, house, big); D = nd.distance_transform_edt(~stop).astype(np.float32); land = yard & ~house; core = D >= 15; lab, n = nd.label(core); near = nd.distance_transform_edt(~core, return_distances=False, return_indices=True); reg = lab[near[0], near[1]] * (nd.distance_transform_edt(~core) < 15); cnt = np.bincount(reg.ravel(), minlength=n + 1); out = []
    for k in np.argsort(-cnt[1:])[:min(top, 60)] + 1:  # сверка с Overture небыстрая
        jj, ii = np.nonzero(reg == k); pk = np.argmax(np.where(lab[jj, ii] == k, D[jj, ii], 0)); x, z = ii[pk] + C.x0, jj[pk] + C.z0; q = dict(x=int(x), z=int(z), area=int(cnt[k]), free_r=int(D[jj[pk], ii[pk]]), box=[int(ii.min() + C.x0), int(jj.min() + C.z0), int(ii.max() + C.x0), int(jj.max() + C.z0)], yard=round(float(yard[jj, ii].mean()), 2)); q["exam"] = round(float(((abs(ii + C.x0 - GRADE[0]) < GRADE[2]) & (abs(jj + C.z0 - GRADE[1]) < GRADE[3])).mean()), 2)
        if OV: q["is"] = what(C, OV, reg == k, q["box"], cnt[k])
        out.append(q)
    if png:
        from PIL import Image; im = np.zeros((C.H, C.W, 3), np.uint8); im[:] = (150, 140, 120); im[grass] = (70, 130, 50); im[C.surf == 3] = (50, 100, 170); im[C.surf == 0] = (60, 60, 60); im[house] = (230, 225, 210); im[(reg > 0)] = (im[(reg > 0)] * .45 + np.array([230, 40, 40]) * .55).astype(np.uint8); Image.fromarray(im).resize((C.W // 2, C.H // 2)).save(png)
    return dict(yard_ha=R1(land.sum() / 1e4), yard_share=round(float(land.sum() / (C.W * C.H)), 3), far15_ha=R1((land & core).sum() / 1e4), far30_ha=R1((land & (D >= 30)).sum() / 1e4), regions=int((cnt[1:] > 2000).sum()), regions_ha=R1(cnt[1:][cnt[1:] > 2000].sum() / 1e4), top=out, **bare)


def bare_land(C, house, big):
    """Одна мера для старой и новой карты: земля (трава и сады тоже), где дальше 15 и 30 м нет ни дома, ни улицы, ни дерева, ни забора, ни предмета, ни машины"""
    stop = house | big | (C.surf == 0) | (C.surf == 3); put = lambda l: [stop.__setitem__((min(C.H - 1, max(0, int(q[1] - C.z0))), min(C.W - 1, max(0, int(q[0] - C.x0)))), True) for q in l]; put(C.trees); put(C.lamps); put(C.props); put(C.cars)
    if C.fences: stop |= C.burn([LineString([f[:2], f[2:4]]).buffer(.7) for f in C.fences]) > 0
    if w := [q for q in marks_in(C).values() if not q.is_empty]: stop |= C.burn(w) > 0  # внутри знаменитого здания пусто по делу
    use = np.zeros((C.H, C.W), bool); area = {}
    for l, t in sorted(C.tri.items()):
        q = t.reshape(-1, 3, 2); area[LAYER[l] if l < len(LAYER) else str(l)] = R1(abs((q[:, 1, 0] - q[:, 0, 0]) * (q[:, 2, 1] - q[:, 0, 1]) - (q[:, 1, 1] - q[:, 0, 1]) * (q[:, 2, 0] - q[:, 0, 0])).sum() / 2e4)
        if l in USED: use |= C.layer(l)
    D = nd.distance_transform_edt(~stop); core = (D >= 15) & ~use; lab, n = nd.label(core); cnt = np.bincount(lab.ravel(), minlength=n + 1); top = []
    for k in np.argsort(-cnt[1:])[:12] + 1: jj, ii = np.nonzero(lab == k); q = np.argmax(D[jj, ii]); top.append(dict(x=int(ii[q] + C.x0), z=int(jj[q] + C.z0), r=int(D[jj[q], ii[q]]), m2=int(cnt[k]), layer=LAYER[max(range(24), key=lambda l: point_in(C, l, ii[q] + C.x0, jj[q] + C.z0))]))
    return dict(layers=area, bare15_ha=R1(core.sum() / 1e4), bare30_ha=R1((core & (D >= 30)).sum() / 1e4), bare_top=top)


def point_in(C, l, x, z):
    t = C.tri.get(l)
    if t is None: return False
    q = t.reshape(-1, 3, 2) - (x + .5, z + .5); a = q[:, [1, 2, 0]] - q; w = a[..., 0] * -q[..., 1] + a[..., 1] * q[..., 0]; return bool(((w <= 0).all(1) | (w >= 0).all(1)).any())


def what(C, OV, mask, bx, area):  # что на этом месте по Overture
    x0, z0, x1, z1 = bx; b = box(*bx); sub = mask[z0 - C.z0:z1 - C.z0 + 1, x0 - C.x0:x1 - C.x0 + 1]; T = from_origin(x0, -z0, 1, 1); res, shp = [], sub.shape
    share = lambda g: float((features.rasterize([(shapely.transform(g, lambda c: c * [1, -1]), 1)], shp, transform=T, dtype=np.uint8) & sub).sum() / area)
    for n in ("land_use", "land_cover", "infrastructure", "water"):
        for r in OV[n]:
            if "Polygon" not in r["g"].geom_type or not r["g"].intersects(b) or r.get("class") == "bridge" or r.get("subtype") == "urban": continue
            f = share(r["g"])
            if f > .04: res.append([round(f, 2), n, r.get("class") or r.get("subtype"), r["name"] or ""])
    f = lambda g: x0 <= g.x < x1 and z0 <= g.y < z1 and sub[int(g.y - z0), int(g.x - x0)]
    pl = [r["name"] for r in OV["place"] if r["g"].geom_type == "Point" and f(r["g"]) and r["name"]]; raw = [r for r in OV["building"] if r["g"].centroid.within(b) and f(r["g"].centroid) and not C.bt.query(r["g"].centroid, predicate="within").size]
    foot = sum(r["g"].intersection(b).length for r in OV["segment"] if r.get("class") in ("footway", "path", "steps", "pedestrian") and r["g"].intersects(b)); return dict(land=sorted(res, reverse=True)[:5], places=pl[:8], lost_buildings=len(raw), footways_m=int(foot))


def walls(b):  # стены дома так, как их режет _houses()
    r = b["r"]; n = len(r); A = sum(r[i][0] * r[(i + 1) % n][1] - r[(i + 1) % n][0] * r[i][1] for i in range(n)); sh = list(b["shop"])
    if A > 0: r = r[::-1]; sh = sh[::-1]; sh.append(sh.pop(0))
    for i in range(n): L = math.dist(r[i], r[(i + 1) % n]); yield L, sh[i], r[i], r[(i + 1) % n]


def houses(C, OV, top):
    K, STYLE = C.K, C.K["st"]
    o, B = {}, C.B; bad = collections.defaultdict(list); add = lambda k, b, **kw: bad[k].append(dict(x=R1(b["c"][0]), z=R1(b["c"][1]), area=int(b["a"]), h=b["h"], st=STYLE[b["st"]], **kw))
    o["count"] = len(B); o["styles"] = {STYLE[k]: v for k, v in sorted(collections.Counter(b["st"] for b in B).items())}; fl = lambda b: max(1, round(b["h"] / FLOOR)); o["floors"] = {str(k): v for k, v in sorted(collections.Counter(fl(b) for b in B).items())}
    ras = C.burn([b["p"] for b in B]); lab = np.zeros((C.H, C.W), np.int32); lab = features.rasterize([(shapely.transform(b["p"], lambda c: c * [1, -1]), i + 1) for i, b in enumerate(B)], (C.H, C.W), transform=C.T, dtype=np.int32); road = np.bincount(lab[C.surf == 0], minlength=len(B) + 1); wat = np.bincount(lab[C.surf == 3], minlength=len(B) + 1); walk = np.bincount(lab[C.layer(1)], minlength=len(B) + 1)
    for i, b in enumerate(B):
        f = fl(b)
        if road[i + 1] > 3: add("дом стоит на асфальте", b, m2=int(road[i + 1]))
        if wat[i + 1] > 3: add("дом в воде", b, m2=int(wat[i + 1]))
        if walk[i + 1] > max(12, .1 * b["a"]): add("тротуар проходит сквозь дом", b, m2=int(walk[i + 1]))
        if b["h"] >= 18 and b["h"] > 4.2 * b["w"]: add("слишком тонкая башня", b, side=R1(b["w"]))
        if b["h"] >= 20 and b["a"] < 220: add("высотка на пятачке", b)
        if b["a"] > 3000 and b["h"] > 20 and b["w"] > 32: add("толстый высокий корпус (глубже 32 м)", b, side=R1(b["w"]))
        if b["a"] > 9000: add("огромное пятно", b)
        if b["a"] < 22: add("меньше 22 м²", b)
        if b["w"] < 3: add("тоньше 3 м", b, side=R1(b["w"]))
        if not C.new and b["dy"] > b["h"] - .5: add("одна сторона целиком под землёй: перепад больше высоты дома", b, dy=R1(b["dy"]))
        if C.new and b["dy"] > 3.25: add("цоколь выше 3 м: дом на крутом склоне", b, dy=R1(b["dy"]))
        if not C.new and b["dy"] > 1.6: add("стоит на склоне: пол на уровне нижнего угла, верхний зарыт", b, dy=R1(b["dy"]))
    a, c = C.bt.query([b["p"] for b in B], predicate="intersects")
    for i, j in zip(a, c):
        if i < j and (s := B[i]["p"].intersection(B[j]["p"]).area) > 2: add("дома врезаны друг в друга", B[i], m2=R1(s), other=[R1(v) for v in B[j]["c"]])
    # повторы: рядом (до 90 м) такой же контур, стиль, этажность и окраска
    npal = [7 if C.new else v for v in ([7] * 22 if C.new else [8, 4, 4, 4, 1, 1, 8, 1])]; look = [(b["st"], b["t"] % npal[b["st"]], fl(b)) for b in B]; e = [tuple(sorted(round(math.dist(b["r"][k], b["r"][k - 1]) / 1.5) for k in range(len(b["r"])))) for b in B]; pt = STRtree([Point(b["c"]) for b in B]); i, j = pt.query([Point(b["c"]) for b in B], predicate="dwithin", distance=90); k = i != j; i, j = i[k], j[k]; same = np.zeros(len(B), int); near = np.bincount(i, minlength=len(B)); L = np.array([hash(v) for v in look]); np.add.at(same, i, L[i] == L[j]); twin = np.zeros(len(B), int); E_ = np.array([hash((v, w)) for v, w in zip(e, look)]); np.add.at(twin, i, E_[i] == E_[j]); o["twins"] = int((twin > 0).sum()); o["same_look_near"] = round(float(np.mean(same[near > 0] / near[near > 0])), 3); order = np.argsort(-twin)[:400]
    for q in order: twin[q] > 2 and add("близнецы: тот же контур и отделка до 90 м", B[q], n=int(twin[q]))
    if C.new: rooms(C, o, add)
    else: walls_old(C, o, add)
    for k, x, z, _ in C.m["marks"]:  # обычные дома, задевающие знаменитые здания
        v = np.array(C.marks.get(k) or []).reshape(-1, 2, 2) + (x, z); q = C.bt.query([LineString(s) for s in v], predicate="intersects")[1] if len(v) else []
        for j in sorted(set(q)): add("дом задевает контур знаменитого здания", B[j], mark=k)
    if OV: match(C, OV, o, bad, add)
    o["problems"] = {k: dict(n=len(v), top=sorted(v, key=lambda q: -(q.get("m2") or q.get("n") or q.get("dy") or q.get("wall") or q["area"] or 0))[:top]) for k, v in sorted(bad.items(), key=lambda q: -len(q[1]))}; return o


def rooms(C, o, add):
    """Размеры новых фасадов по правилам arch.js: первый этаж g1, ярусы (h − g1) / n, пролёт L / n"""
    w, H = collections.Counter(), []
    for b in C.B:
        st, h, any_ = b["st"], b["h"], any(int(f) & 1 for f in b["shop"]); priv = st in (15, 16, 17); g1 = min(4.27, h) if any_ or st in (11, 12, 18) else min(3.75, h) if st <= 6 else h if st == 14 else 0; n = max(1, round((h - g1) / FLOOR)); fh = min(3.2, h / 2) if st == 16 else h if priv else (h - g1) / n if h - g1 > 1 else None
        if fh and st not in (12, 13, 14, 17, 21): H.append(fh); (fh < 2.5 or fh > 4.5) and add("этаж ниже 2,5 или выше 4,5 м", b, wall=R1(fh))
        if 0 < h - g1 < 2 and st <= 6: add("над первым этажом меньше 2 м стены", b, wall=R1(h - g1))
        for L, sh, p, q in walls(b):
            if L < .05: continue
            w["стен всего"] += 1
            if int(sh) & 16: w["стена вплотную к соседу, глухая"] += 1; continue
            if L < 2.2: w["стена короче 2,2 м, без окон"] += 1; continue
            k = L / max(1, round(L / FLOOR)) / FLOOR; w["окна сжаты или растянуты по ширине больше чем на 20 %"] += k < .8 or k > 1.25; sh = int(sh); w["магазинных стен"] += sh & 1; w["стен со входом"] += (sh & 4) > 0
        if not priv and st not in (12, 13, 14, 21) and not any(int(f) & 7 for f in b["shop"]): add("дом без входа и витрины", b)
    o["walls"] = {k: int(v) for k, v in w.items()}; o["floor_height"] = dict(zip(("min", "p5", "median", "p95", "max"), [round(float(v), 2) for v in np.percentile(H, [0, 5, 50, 95, 100])])); o["private_flat_roof"] = "крыши считает arch.js"


def walls_old(C, o, add):
    B = C.B; fl = lambda b: max(1, round(b["h"] / FLOOR))
    # отделка: то, что получается при натяжении фасада
    w = collections.Counter(); LW = collections.Counter(); fh = []; worst = []
    for b in B:
        f, st = fl(b), b["st"]; tops = {}
        for L, sh, p, q in walls(b):
            if L < .05: continue
            w["стен всего"] += 1; LW["всего"] += L; bays = max(1, round(L / FLOOR)); base = 0; blank = L < 2.3
            if blank: w["стена короче 2,3 м, без окон"] += 1; continue
            if sh and f > 1: base = min(4.27, b["h"] - 2.6); w["магазинных стен"] += 1; k = L / TILE if L < 8 else L / TILE / max(1, round(L / TILE)); (L >= 8 and not .72 < k < 1.4) and w.update(["витрина растянута или сжата больше чем на 28 %"])
            elif st < 6 and f > 2 and st != 4:
                base = min(4.27, b["h"] - 2.6); k = L / TILE / max(1, round(L / TILE)); w["стен с первым этажом «подъезд»"] += 1; LW["подъезд"] += L
                if k < .6: w["«подъезд» сжат: дверь уже 1,2 м вместо 2"] += 1; worst.append((round(k, 2), b, L))
            t = b["h"] - base; n = max(1, round(t / FLOOR)); fh.append((t / n, st))
            if st < 7: k = L / bays / FLOOR; (k < .8 or k > 1.25) and w.update(["окна сжаты или растянуты по ширине больше чем на 20 %"])
            if st == 6: a = b["t"] % 4; cut = (a % 2) + ((a + bays) % 2); cut and w.update(["частный дом: окно разрезано углом стены"]); LW["частные"] += L; w["стен у частных домов"] += 1; (bays == 1) and w.update(["частный дом: стена в один пролёт, видна половина окна"])
            if st == 5 and n % 2: w["учреждение: арка обрезана крышей (нечётное число ярусов)"] += 1
            if st == 5: w["стен у учреждений"] += 1
            if st == 7: w["стен у глухих"] += 1; n < 2 and w.update(["глухая: ни одного окна"])
            if L > 9 and st == 7 and n < 2: add("глухая стена длиннее 9 м", b, wall=R1(L))
    o["walls"] = dict(w); o["entrance_share"] = round(LW["подъезд"] / LW["всего"], 3); H = np.array([v for v, _ in fh]); o["floor_height"] = dict(zip(("min", "p5", "median", "p95", "max"), [round(float(v), 2) for v in np.percentile(H, [0, 5, 50, 95, 100])])); o["floor_out"] = int(((H < 2.6) | (H > 4)).sum())
    for k, b, L in sorted(worst, key=lambda q: q[0])[:40]: add("«подъезд» сжат по ширине", b, squeeze=k, wall=R1(L))
    flat6 = [b for b in B if b["st"] == 6 and len(b["r"]) != 4]; o["private_flat_roof"] = [len(flat6), sum(b["st"] == 6 for b in B)]


SCHOOL = {"school", "university", "college", "kindergarten", "hospital", "library", "museum", "government", "public", "civic", "train_station", "church", "mosque"}; WARE = {"industrial", "warehouse", "garages", "garage", "hangar", "shed", "roof", "barn"}; SHOPS = {"retail", "commercial", "supermarket", "kiosk", "mall"}
def match(C, OV, o, bad, add):  # отделка против класса из Overture
    raw = [(r, p) for r in OV["building"] for p in [r["g"]] if not r.get("is_underground")]; t = STRtree([p for _, p in raw]); tab = collections.defaultdict(collections.Counter); src = collections.Counter(); lu = [r for r in OV["land_use"] if r["class"] in SCHOOL | {"industrial", "commercial", "retail"} and "Polygon" in r["g"].geom_type]; lt = STRtree([r["g"] for r in lu]); park = [r["g"] for r in OV["land_use"] if r["class"] in ("park", "garden", "theme_park", "zoo", "cemetery", "plaza") and "Polygon" in r["g"].geom_type]; pt = STRtree(park); import build_tiles as bt; hs = collections.Counter(); seen = set()
    for b in C.B:
        c = Point(b["c"]); q = t.query(b["p"], predicate="intersects"); q = max(q, key=lambda i: raw[i][1].intersection(b["p"]).area, default=None)
        if q is None: src["нет в Overture"] += 1; continue
        r = raw[q][0]; seen.add(r["id"]); cls, sub = r.get("class"), r.get("subtype"); hs["высота из данных" if r.get("height") else "этажность из данных" if r.get("num_floors") else "высота угадана"] += 1; src["Microsoft ML" if r["sources"][0]["dataset"].startswith("Micro") else r["sources"][0]["dataset"]] += 1; key = cls or sub or "—"; tab[key][C.K["st"][b["st"]]] += 1; name = r["name"] or ""; cat = bt.name_category(name) if name else None; land = [lu[i]["class"] for i in lt.query(c, predicate="within")]; b["cls"] = key
        if cls is None and b["st"] in C.K["priv"] - {17} and len(pt.query(c, predicate="within")): add("безымянная постройка в парке нарисована жилым домиком", b)
        if b["st"] != 21 and cls == "stadium" or b["st"] not in C.K["civ"] and sub == "entertainment" and b["a"] > 2000: add("стадион или зрелищное здание с обычным фасадом", b, name=name)
        if not r.get("num_floors") and not r.get("height") and b["w"] > 24 and b["h"] > 13 and cls not in ("apartments", "hotel", "office"): add("высота угадана, а корпус глубже 24 м: скорее цех, рынок или торговый центр", b, side=R1(b["w"]), name=name)
        if cls in SHOPS and b["st"] in C.K["priv"]: add("магазин (Overture) нарисован частным домом", b, cls=key, name=name)
        if not C.new and cls in SHOPS and b["st"] != 6 and not any(b["shop"]) and b["h"] < 13: add("магазин (Overture) без витрины", b, cls=key, name=name)
        if (cls in SCHOOL or sub in ("education", "medical", "religious")) and b["st"] not in C.K["civ"]: add("школа, больница или учреждение не в стиле «учреждение»", b, cls=key, name=name)
        if cls is None and sub is None and cat in (1, 4, 9, 11) and b["st"] not in C.K["civ"]: add("по названию учреждение, отделка обычная", b, name=name)
        if cls is None and sub is None and cat is None and b["a"] > 200 and b["st"] not in C.K["civ"] and (set(land) & SCHOOL): add("на участке школы или больницы, отделка жилая", b, land=land[0])
        if cls is None and "industrial" in land and b["st"] in (C.K["flat"] | C.K["priv"]) - {17}: add("на промышленном участке, отделка жилая", b)
        if cls in ("apartments", "residential", "dormitory") and b["st"] in C.K["civ"] | C.K["priv"] | C.K["blank"] and b["h"] > 9: add("жилой дом не в жилом стиле", b, cls=key)
        if cls in ("house", "detached") and b["st"] in C.K["flat"]: add("частный дом (Overture) в стиле многоэтажки", b, cls=key)
        if cls in ("house", "detached") and b["h"] > 10: add("частный дом выше 10 м", b)
        if cls is None and not r.get("num_floors") and not r.get("height") and not C.new and b["st"] == 5 and sub is None: add("обычный дом случайно получил отделку «учреждение»", b)
    o["source"] = dict(src); o["height_from"] = dict(hs); o["by_class"] = {k: dict(v) for k, v in sorted(tab.items(), key=lambda q: -sum(q[1].values()))}; A = box(C.x0, C.z0, C.x1, C.z1); lost = []
    for r in OV["building"]:
        g = r["g"]
        if r["id"] in seen or r.get("is_underground") or g.area < 60 or not A.contains(g.centroid) or C.bt.query(g.centroid, predicate="within").size: continue
        if any(math.hypot(g.centroid.x - x, g.centroid.y - z) < OV["clear"].get(k, 0) + 40 for k, x, z, _ in C.m["marks"]): continue
        lost.append(dict(x=R1(g.centroid.x), z=R1(g.centroid.y), area=int(g.area), cls=r.get("class") or "", name=r["name"] or ""))
    o["lost"] = dict(n=len(lost), top=sorted(lost, key=lambda q: -q["area"])[:15])


def roads(C, OV, top):
    m, o = C.m, {}; N, E = m["nodes"], m["edges"]; deg = collections.Counter(); par = list(range(len(N))); L = [LineString(np.array(e[6]).reshape(-1, 2)) for e in E]
    def f(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    for e in E: deg[e[0]] += 1; deg[e[1]] += 1; par[f(e[0])] = f(e[1])
    used = {i for e in E for i in e[:2]}; comp = collections.defaultdict(list)
    for k, e in enumerate(E): comp[f(e[0])].append(k)
    cs = sorted(comp.values(), key=lambda v: -sum(L[k].length for k in v)); o["nodes"], o["edges"], o["km"] = len(used), len(E), R1(sum(l.length for l in L) / 1000); o["orphan_nodes"] = len(N) - len(used); o["components"] = len(cs); o["main_km"] = R1(sum(L[k].length for k in cs[0]) / 1000); o["islands"] = [dict(edges=len(v), m=int(sum(L[k].length for k in v)), x=R1(L[v[0]].centroid.x), z=R1(L[v[0]].centroid.y), name=m["names"][E[v[0]][5]]) for v in cs[1:]][:top]
    g = collections.defaultdict(list); gr = collections.defaultdict(list)
    for a, b, _, _, one, *_ in E:
        g[a].append(b); gr[b].append(a)
        if not one: g[b].append(a); gr[a].append(b)
    root = E[cs[0][0]][0]; best = set()
    for st in sorted(used, key=lambda i: -deg[i])[:6]:
        def reach(G): S, q = {st}, [st]; [(S.add(v), q.append(v)) for u in q for v in G[u] if v not in S]; return S
        r = reach(g) & reach(gr); best = max(best, r, key=len)
    trap = [k for k, e in enumerate(E) if f(e[0]) == f(E[cs[0][0]][0]) and (e[0] not in best or e[1] not in best)]; o["one_way_traps"] = dict(edges=len(trap), m=int(sum(L[k].length for k in trap)), top=[dict(x=R1(L[k].centroid.x), z=R1(L[k].centroid.y), name=m["names"][E[k][5]], m=int(L[k].length)) for k in sorted(trap, key=lambda k: -L[k].length)[:top]])
    # тупики
    edge = lambda x, z: min(x - C.x0, C.x1 - x, z - C.z0, C.z1 - z); dead, border = [], []
    for k, e in enumerate(E):
        for i, (p, q) in ((e[0], (0, 1)), (e[1], (-1, -2))):
            if deg[i] != 1: continue
            c = L[k].coords; x, z = c[p]; dx, dz = x - c[q][0], z - c[q][1]; n = math.hypot(dx, dz) or 1; ray = LineString([(x, z), (x + dx / n * 30, z + dz / n * 30)]); hit = [Point(x, z).distance(ray.intersection(C.B[j]["p"])) for j in C.bt.query(ray, predicate="intersects")]; d = dict(x=R1(x), z=R1(z), code=e[2], name=m["names"][e[5]], house=R1(min(hit)) if hit else None); (border if edge(x, z) < 90 else dead).append(d)
    o["dead_ends"] = dict(n=len(dead), into_house=sum(d["house"] is not None and d["house"] < 12 for d in dead), big=[d for d in dead if d["code"] <= 3][:top], top=sorted([d for d in dead if d["house"] is not None], key=lambda d: d["house"])[:top]); o["border_ends"] = dict(n=len(border), big=[d for d in border if d["code"] <= 3])
    thru = []
    for k, l in enumerate(L):
        for j in C.bt.query(l.buffer(max(.5, E[k][3] / 2 - .4)), predicate="intersects"):
            s = l.buffer(E[k][3] / 2 - .4, cap_style="flat").intersection(C.B[j]["p"]).area
            if s > 1: thru.append(dict(x=R1(C.B[j]["c"][0]), z=R1(C.B[j]["c"][1]), m2=R1(s), name=m["names"][E[k][5]]))
    o["through_house"] = dict(n=len(thru), top=sorted(thru, key=lambda q: -q["m2"])[:top])
    # асфальт у границы карты без ребра графа: дорога есть, а блоков поперёк неё нет
    lt = STRtree(L); ed = []
    for a, b, n in (((C.x0 + 5, C.z0), (0, 1), C.H), ((C.x1 - 5, C.z0), (0, 1), C.H), ((C.x0, C.z0 + 5), (1, 0), C.W), ((C.x0, C.z1 - 5), (1, 0), C.W)):
        run = None
        for k in range(n + 1):
            x, z = a[0] + b[0] * k, a[1] + b[1] * k; on = k < n and C.at(x, z) == 0 and not len(lt.query(Point(x, z), predicate="dwithin", distance=5))
            if on and run is None: run = k
            if not on and run is not None: (k - run > 3) and ed.append(dict(x=R1(a[0] + b[0] * (run + k) / 2), z=R1(a[1] + b[1] * (run + k) / 2), width=k - run)); run = None
    o["open_border"] = dict(n=len(ed), top=sorted(ed, key=lambda q: -q["width"])[:top]); lane = collections.Counter()
    for e in E: w = e[3]; n = max(1, round((w - .6) / 3.5)) if e[2] <= 3 else 2; lane[f"код {e[2]}: {w} м, полос {n}, полоса {(w - .6) / n if e[2] <= 3 else w / 2:.2f} м"] += 1
    o["lanes"] = dict(lane.most_common()); sl = []
    for k, l in enumerate(L):
        c = list(l.coords)
        for a, b in zip(c, c[1:]):
            d = math.dist(a, b)
            if d > 12 and (q := abs(C.h(*a) - C.h(*b)) / d) > .1: sl.append(dict(x=R1(a[0]), z=R1(a[1]), slope=round(q, 3), name=m["names"][E[k][5]]))
    o["steep"] = dict(n=len(sl), top=sorted(sl, key=lambda q: -q["slope"])[:top])
    if OV: compare(C, OV, o, L, lt, top)
    return o


def compare(C, OV, o, L, lt, top):  # чего нет по сравнению с Overture
    import build_tiles as bt; A = box(C.x0, C.z0, C.x1, C.z1); cov = lambda g: sum(any(L[i].distance(p) < 3 for i in lt.query(p, predicate="dwithin", distance=3)) for p in (g.interpolate(d) for d in np.arange(1, max(2, g.length), 6))) / max(1, len(np.arange(1, max(2, g.length), 6))); tab, miss, br, tun = {}, [], [], []; veh = []
    for r in OV["segment"]:
        g = r["g"].intersection(A)
        if g.is_empty or g.length < 2 or r["g"].geom_type != "LineString": continue
        cls = r.get("class") or "unknown"; key = "рельсы" if r["subtype"] == "rail" else cls; t = tab.setdefault(key, [0, 0]); t[0] += g.length
        for l in ([g] if g.geom_type == "LineString" else list(g.geoms)):
            if key != "рельсы" and (cls in bt.VEHICLE and bt.VEHICLE[cls] <= 4):
                q = cov(l); t[1] += q * l.length
                if q < .5 and l.length > 25: p = l.interpolate(.5, normalized=True); miss.append(dict(x=R1(p.x), z=R1(p.y), m=int(l.length), cls=cls, name=r["name"] or "", why="под землёй" if any(bt.level_at(r, f) < 0 for f in (.3, .5, .7)) else "выходит за край" if not A.contains(r["g"]) else "?"))
        fl = lambda n: sum((b - a) for a, b in bt.flag_ranges(r, n)); lv = [x.get("value") or 0 for x in r.get("level_rules") or []]; p = g.interpolate(.5, normalized=True) if g.geom_type == "LineString" else g.centroid
        if fl("is_bridge") > 0 or max(lv, default=0) > 0: br.append(dict(x=R1(p.x), z=R1(p.y), m=int(r["g"].length * max(fl("is_bridge"), .01)), cls=key, level=max(lv, default=0), name=r["name"] or ""))
        if fl("is_tunnel") > 0 or min(lv, default=0) < 0: tun.append(dict(x=R1(p.x), z=R1(p.y), m=int(g.length), cls=key, level=min(lv, default=0), name=r["name"] or ""))
        if r["subtype"] == "road" and cls in bt.VEHICLE and bt.VEHICLE[cls] <= 4 or r["subtype"] == "rail": veh.append((r, g))
    o["classes"] = {k: [R1(a / 1000), R1(b / 1000)] for k, (a, b) in sorted(tab.items(), key=lambda q: -q[1][0])}; o["missing"] = dict(n=len(miss), km=R1(sum(q["m"] for q in miss) / 1000), top=sorted(miss, key=lambda q: -q["m"])[:top * 2]); o["bridges"] = dict(n=len(br), top=sorted([b for b in br if b["cls"] in bt.VEHICLE and bt.VEHICLE[b["cls"]] <= 4 or b["cls"] == "рельсы"], key=lambda q: -q["m"])[:40]); o["foot_bridges"] = [b for b in br if b["cls"] in ("footway", "steps", "path", "pedestrian")][:30]; o["tunnels"] = tun
    t = STRtree([g for _, g in veh]); fly = {}
    for i, (r, g) in enumerate(veh):
        for j in t.query(g, predicate="crosses"):
            if j <= i: continue
            q = veh[j][0]
            for p in (lambda s: [s] if s.geom_type == "Point" else [v for v in getattr(s, "geoms", []) if v.geom_type == "Point"])(g.intersection(veh[j][1])):
                a, b = bt.level_at(r, r["g"].project(p) / r["g"].length), bt.level_at(q, q["g"].project(p) / q["g"].length)
                if a != b: fly.setdefault((round(p.x / 40), round(p.y / 40)), dict(x=R1(p.x), z=R1(p.y), up=(r if a > b else q)["name"] or (r if a > b else q).get("class"), down=(q if a > b else r)["name"] or (q if a > b else r).get("class"), rail="rail" in (r["subtype"], q["subtype"])))
    o["flyovers"] = list(fly.values())


def marks_in(C):  # пятна знаменитых зданий: замкнутые контуры их стен (проёмы до 4 м закрыты)
    o = {}
    for k, x, z, _ in C.m["marks"]:
        v = np.array(C.marks.get(k) or []).reshape(-1, 2, 2) + (x, z)
        if len(v): u = shapely.union_all([LineString(q).buffer(2) for q in v]); o[k] = shapely.union_all([Polygon(p.exterior) for p in shapely.get_parts(u)]).buffer(-1.95)
    return o
def props(C, OV, top):
    o = {}; bad = collections.defaultdict(list); a = lambda k, x, z, **kw: bad[k].append(dict(x=R1(x), z=R1(z), **kw)); lk = STRtree([Point(l[0], l[1]) for l in C.lamps]); tt = STRtree([Point(t[0], t[1]) for t in C.trees]); o["trees_file"], o["trees_game"], o["lamps_file"] = len(C.all_trees), len(C.trees), len(C.lamps); o["tree_kinds"] = {KIND[k]: v for k, v in collections.Counter(t[2] for t in C.trees).items()}; hh = np.array([TREE_H[t[2]] * t[3] for t in C.trees]); o["tree_height"] = [R1(v) for v in np.percentile(hh, [0, 50, 100])]
    for x, z, kd, sc in C.trees:
        s = C.at(x, z); p = Point(x, z)
        if s == 0: a("дерево на асфальте", x, z)
        if s == 3: a("дерево в воде", x, z)
        q = C.bt.query(p, predicate="dwithin", distance=3.2)
        if len(q) and (d := min(C.B[i]["p"].distance(p) for i in q)) < .4: a("дерево в доме", x, z, d=R1(d))
        elif len(q) and TREE_H[kd] * sc > 9: a("ствол ближе 3,2 м к стене: крона в доме", x, z)
        if len(lk.query(p, predicate="dwithin", distance=.7)): a("фонарь в стволе дерева", x, z)
    for x, z, an, big in C.lamps:
        s = C.at(x, z); p = Point(x, z); hx, hz = x + math.cos(an) * 2.1, z + math.sin(an) * 2.1
        if s == 0: a("фонарь на асфальте", x, z)
        if s == 3: a("фонарь в воде", x, z)
        if len(C.bt.query(p, predicate="within")): a("фонарь внутри дома", x, z)
        elif len(C.bt.query(p, predicate="dwithin", distance=.35)): a("фонарь вплотную к стене", x, z)
        if C.at(hx, hz) != 0 and (not C.new or any(C.at(x + dx, z + dz) == 0 for dx, dz in ((3, 0), (-3, 0), (0, 3), (0, -3)))): a("консоль фонаря не над дорогой", x, z)  # парковые фонари у новой карты стоят вдали от улиц
        if len(q := tt.query(p, predicate="dwithin", distance=2)): a("фонарь в кроне дерева (ствол ближе 2 м)", x, z)
    for k, w in marks_in(C).items():  # предметы внутри моделей знаменитых зданий: их стены в solid.json, среди домов их нет
        shapely.prepare(w); hit = lambda L: [t for t, q in zip(L, shapely.intersects_xy(w, [t[0] for t in L], [t[1] for t in L])) if q] if L else []
        for n, L in (("дерево", C.trees), ("фонарь", C.lamps), ("предмет", getattr(C, "props", [])), ("машина", getattr(C, "cars", []))):
            for t in hit(L): a(n + " внутри знаменитого здания", t[0], t[1], mark=k)
        for q in C.bt.query(w.buffer(-1), predicate="intersects"): a("обычный дом внутри знаменитого здания", C.B[q]["p"].centroid.x, C.B[q]["p"].centroid.y, mark=k)
    if C.new:
        L = [LineString(np.array(e[6]).reshape(-1, 2)) for e in C.m["edges"]]; lt = STRtree(L); W = [e[3] / 2 for e in C.m["edges"]]; lane = lambda p, m: any(L[i].distance(p) < W[i] - m for i in lt.query(p, predicate="dwithin", distance=12)); ft = STRtree([LineString([f[:2], f[2:4]]) for f in C.fences]); o["props_file"] = {PROP[k]: v for k, v in sorted(collections.Counter(q[3] for q in C.props).items(), key=lambda q: -q[1])}; o["fences"], o["cars"] = len(C.fences), len(C.cars)
        for x, z, an, k in C.props:
            p, s = Point(x, z), C.at(x, z)
            if k in (15, 22): continue  # лежачие полицейские и шпалы лежат на дороге по делу
            if s == 0 and lane(p, .3): a("предмет на полосе", x, z, what=PROP[k])
            if s == 3 and k not in (16, 21): a("предмет в воде", x, z, what=PROP[k])
            if len(C.bt.query(p, predicate="within")): a("предмет внутри дома", x, z, what=PROP[k])
        for x, z, an in C.cars:
            q = box(-.9, -2.2, .9, 2.2); from_ = shapely.transform(q, lambda c: np.stack([c[:, 0] * math.cos(an) + c[:, 1] * math.sin(an), -c[:, 0] * math.sin(an) + c[:, 1] * math.cos(an)], 1) + (x, z))
            if len(C.bt.query(from_, predicate="intersects")): a("машина на стоянке задевает дом", x, z)
            if C.at(x, z) == 3: a("машина на стоянке в воде", x, z)
            if lane(Point(x, z), .9): a("машина на стоянке на полосе", x, z)
        for x, z, kd, sc in C.trees: (kd < 5 and lane(Point(x, z), 0)) and a("дерево на полосе", x, z)
        for x, z, an, big in C.lamps: lane(Point(x, z), 0) and a("фонарь на полосе", x, z)
        for i, f in enumerate(C.fences):
            l = LineString([f[:2], f[2:4]])
            if any((L[k].buffer(max(.1, W[k] - .3), cap_style="flat").intersection(l)).length > .3 for k in lt.query(l, predicate="dwithin", distance=11)): a("забор на полосе", *l.centroid.coords[0])
    o["problems"] = {k: dict(n=len(v), top=v[:top]) for k, v in sorted(bad.items(), key=lambda q: -len(q[1]))}
    E = [LineString(np.array(e[6]).reshape(-1, 2)) for e in C.m["edges"]]; le = collections.defaultdict(float); d_ = collections.defaultdict(float)
    for e, l in zip(C.m["edges"], E):
        for s in np.arange(10, l.length, 20): p = l.interpolate(s); le[e[2]] += 1; d_[e[2]] += len(tt.query(p, predicate="dwithin", distance=e[3] / 2 + 8)) == 0
    o["bare_streets"] = {f"код {k}": round(d_[k] / le[k], 2) for k in sorted(le)}; return o


def scale():  # размеры, снятые с facades.py и world.js; настоящие числа — ГОСТ/СНиП и обычная практика
    return [["этаж, FLOOR", "3,2 м", "2,8–3,3 м жильё, 3,3–4,5 учреждения"], ["первый этаж с витриной", "4,27 м", "3,3–4,5 м"], ["окно сталинки (f0)", "1,24 × 2,0 м", "1,2–1,5 × 1,8–2,1"], ["окно кирпичного дома (f1)", "1,44 × 1,5 м", "1,4–1,5 × 1,5"], ["окно панели (f2)", "1,5 × 1,55 м", "1,5 × 1,5"], ["окно частного дома (f6)", "1,4 × 1,4 м", "1,2–1,5 × 1,3–1,5"], ["арка учреждения (f5)", "1,8 × 4,7 м на два этажа", "1–1,8 × 2–4,5"], ["дверь магазина", "1,7 × 2,55 м", "0,9–1,8 × 2,1–2,4"], ["дверь подъезда", "2,0 × 2,55 м (две створки)", "1,3–1,6 × 2,1"], ["фонарь", "8,3 м большой, 6,6 м малый", "8–11 и 5–7"], ["полоса", "3,5 м (коды 0–3), 3,1 м (код 4)", "3,5–3,75 и 2,75–3,0"], ["бордюр", "0,15 м", "0,15"], ["деревья (полный размер)", "чинар 16, тополь 21, сосна 12, ясень 10 м", "чинар 15–25, тополь 20–30"]]


def main():
    a = argparse.ArgumentParser(); a.add_argument("map", type=Path); a.add_argument("--src", type=Path); a.add_argument("--json", type=Path); a.add_argument("--png", type=Path); a.add_argument("--top", type=int, default=15); a = a.parse_args(); t0 = time.time(); C = City(a.map); OV = None
    if a.src:
        import build_tiles as bt; A = box(C.x0, C.z0, C.x1, C.z1); OV = {n: [r for r in bt.load(a.src, n) if r["g"].intersects(A)] for n in ("building", "segment", "land_use", "land_cover", "infrastructure", "place", "water")}; ix = json.loads((HERE.parents[2] / "map-preview/data/landmarks/index.json").read_text()); OV["clear"] = {k: v.get("clear", 0) for k, v in ix.items()}
    R = dict(empty=empties(C, OV, a.top, a.png), houses=houses(C, OV, a.top), roads=roads(C, OV, a.top), props=props(C, OV, a.top), scale=scale()); e, h, r, p = R["empty"], R["houses"], R["roads"], R["props"]
    print(f"ПУСТЫРИ: голый двор {e['yard_ha']} га ({e['yard_share']:.0%} карты), дальше 15 м от дома/дерева/травы/улицы {e['far15_ha']} га, дальше 30 м {e['far30_ha']} га; участков больше 0,2 га: {e['regions']} на {e['regions_ha']} га")
    print(f"  без деревьев, домов, заборов и предметов дальше 15 м: {e['bare15_ha']} га, дальше 30 м: {e['bare30_ha']} га (мера одна для старой и новой карты)", "; ".join(f"({q['x']}, {q['z']}) {q['layer']} r={q['r']}" for q in e["bare_top"][:8])); print("  слои, га:", e["layers"])
    for q in e["top"]: w = q.get("is") or {}; print(f"  {q['x']:6} {q['z']:6}  {q['area'] / 1e4:5.2f} га  r={q['free_r']:3} м", f"[площадка экзамена {q['exam']:.0%}]" if q["exam"] > .02 else "", "; ".join(f"{l[2]} {l[3]} {l[0]:.0%}" for l in w.get("land", [])), "| места:", ", ".join(w.get("places", [])[:4]), "| дорожек", w.get("footways_m"), "м")
    print(f"\nДОМА: {h['count']}  {h['styles']}\n  откуда высота: {h.get('height_from')}  источник: {h.get('source')}\n  этаж на экране, м: {h['floor_height']}; с близнецом до 90 м: {h['twins']}; одинаковая отделка у соседей: {h['same_look_near']:.0%}; плоская цветная крыша у частных: {h.get('private_flat_roof')}"); [print(f"  {v:6}  {k}") for k, v in h["walls"].items()]
    for k, v in h["problems"].items(): print(f"  {v['n']:6}  {k}:", "; ".join(f"({q['x']:.0f}, {q['z']:.0f})" for q in v["top"][:5]))
    if "lost" in h: print("  пропали дома Overture:", h["lost"]["n"], [(q["x"], q["z"], q["area"], q["name"]) for q in h["lost"]["top"][:6]])
    print(f"\nУЛИЦЫ: {r['km']} км, узлов {r['nodes']}, отрезков {r['edges']}, кусков графа {r['components']} (главный {r['main_km']} км), узлов без улиц {r['orphan_nodes']}\n  тупиков {r['dead_ends']['n']}, из них в дом ближе 12 м {r['dead_ends']['into_house']}; обрывов у края {r['border_ends']['n']}; асфальт у края без блоков {r['open_border']['n']}; улица через дом {r['through_house']['n']}; круче 10 %: {r['steep']['n']}; ловушки одностороннего движения {r['one_way_traps']['edges']} отр., {r['one_way_traps']['m']} м")
    for k, v in r["lanes"].items(): print("   ", v, k)
    if OV: print("  Overture км / есть в графе:", r["classes"], "\n  нет в графе:", r["missing"]["n"], r["missing"]["km"], "км; мостов", r["bridges"]["n"], "тоннелей", len(r["tunnels"]), "развязок в два уровня", len(r["flyovers"]))
    print(f"\nДЕРЕВЬЯ И ФОНАРИ: в файле {p['trees_file']}, в игре {p['trees_game']}, фонарей в файле {p['lamps_file']}; высота деревьев {p['tree_height']}; улиц без деревьев рядом: {p['bare_streets']}; заборов {p.get('fences')}, машин {p.get('cars')}, предметы {p.get('props_file')}"); [print(f"  {v['n']:6}  {k}:", "; ".join(f"({q['x']:.0f}, {q['z']:.0f})" for q in v["top"][:4])) for k, v in p["problems"].items()]
    if a.json: a.json.write_text(json.dumps(R, ensure_ascii=False, indent=1, default=lambda v: v.item() if hasattr(v, "item") else str(v)))
    print(f"\n{time.time() - t0:.0f} с")


if __name__ == "__main__": main()
