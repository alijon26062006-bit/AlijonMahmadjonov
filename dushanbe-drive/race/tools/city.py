"""Центр Душанбе для гонок: 4,4 x 5,6 км по данным Overture/OpenStreetMap и рельефу Copernicus.
    python city.py <папка parquet> <dem.tif> ../web/data"""
import random, time, multiprocessing as mp; T0 = time.time(); _p = print; print = lambda *a: _p(f'{time.time() - T0:5.0f} с', *a, flush=True)
from collections import defaultdict
from lib import *
import build_tiles as bt
from scipy.ndimage import gaussian_filter
import rasterio
from scipy.ndimage import map_coordinates

SRC, DEM, OUT = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]); X0, Z0, X1, Z1, C, STEP = *bt.REG["box"], 400, 50
AREA = box(X0, Z0, X1, Z1); rnd = random.Random(7)
# ---- рельеф: сглаженный, без домов
ds = rasterio.open(DEM); dem, tr = ds.read(1).astype(float), ds.transform
def sample(a, X, Z): return map_coordinates(a, [(bt.LAT0 - Z / bt.KZ - tr.f) / tr.e - .5, (bt.LON0 + X / bt.KX - tr.c) / tr.a - .5], order=1, mode="nearest") - bt.BASE_ALT
gx, gz = np.meshgrid(np.arange(X0, X1 + 1, STEP), np.arange(Z0, Z1 + 1, STEP)); G = Grid(X0, Z0, STEP, sample(gaussian_filter(dem, 6.0), gx, gz)); print("высоты", G.g.min(), G.g.max())
AIR = None
if bt.REG.get("air"): from airfield import Airfield; AIR = Airfield(bt.load(SRC, "infrastructure"), AREA); G = AIR.flat(G)  # аэропорт: ровное лётное поле
ox, oz, on = -30000, -34000, 251; mx, mz = np.meshgrid(ox + np.arange(on) * 250, oz + np.arange(on) * 250); far = sample(gaussian_filter(dem, 3.0), mx, mz)
# ---- дороги
print('рельеф'); rows = [r for r in bt.load(SRC, "segment") if r["g"].intersects(AREA.buffer(60)) and r["g"].geom_type == "LineString" and not (AIR and r["g"].intersection(AIR.hard).length > 8)]; segs, foot, rail = [], [], []
for r in rows:
    cls = r.get("class") or "unknown"
    if r["subtype"] == "rail": rail.append(r["g"]); continue
    if r["subtype"] != "road": continue
    if any(bt.level_at(r, f) < 0 for f in (.3, .5, .7)): continue
    if cls in bt.FOOT or cls == "pedestrian": foot.append((r["g"], bt.FOOT.get(cls, 6.0))); continue
    if cls not in bt.VEHICLE: continue
    one = bt.oneway(r); code, mt, w = bt.road_shape(cls, r.get("subclass"), one, False)
    if code == 8: continue
    segs.append(dict(g=r["g"], code=code, w=w, one=one, name=r["name"] or "", conn=[(c["connector_id"], c["at"] * r["g"].length) for c in r["connectors"] or []]))
arms = defaultdict(list)
for i, s in enumerate(segs):
    for c, d in s["conn"]:
        if s["code"] <= 4: arms[c].append((i, d))
def pos(i, d): p = segs[i]["g"].interpolate(d); return p.x, p.y
junc = {}
for c, a in arms.items():
    k = sum(1 if d < .5 or d > segs[i]["g"].length - .5 else 2 for i, d in a)
    if k >= 3: junc[c] = (pos(*a[0]), k)
main = [s for s in segs if s["code"] <= 4]
A = unary_union([s["g"].buffer(s["w"] / 2, cap_style="round" if s["code"] <= 4 else "flat", quad_segs=4) for s in segs]).buffer(4, quad_segs=3).buffer(-4, quad_segs=3).simplify(.22)
holes = [Polygon(h) for p in polys(A) for h in p.interiors if Polygon(h).area < 60]; A = unary_union([A] + holes)
WW = unary_union([s["g"].buffer(s["w"] / 2 + (4.2 if s["code"] <= 2 else 3.2 if s["code"] == 3 else 1.9), cap_style="flat") for s in main] + [g.buffer(w / 2 + .3, cap_style="flat") for g, w in foot]).simplify(.35)
print('дороги'); infra = bt.load(SRC, "infrastructure"); land = bt.load(SRC, "land_use"); cover = bt.load(SRC, "land_cover")
water = unary_union([w["g"].buffer(0 if "Polygon" in w["g"].geom_type else 2.2) for w in bt.load(SRC, "water") if w["g"].intersects(AREA) and w["g"].geom_type != "Point" and not (w["g"].geom_type.endswith("LineString") and (w.get("subtype") not in ("river", "canal")))]).simplify(.6)
deck = unary_union([A, WW.intersection(A.buffer(5)), unary_union(rail).buffer(2.4, cap_style="flat").intersection(water.buffer(3))]); V = water.difference(deck.buffer(.05)).buffer(-.3).buffer(.3)
lm = json.loads((Path(__file__).resolve().parents[2] / bt.REG["marks"]).read_text()) if bt.REG["marks"] else {}
plaza = unary_union([Point(l["x"], l["z"]).buffer(l.get("clear", 0) + (14 if l.get("clear") else 0.1)) for l in lm.values()])
W = unary_union([WW, plaza]).difference(unary_union([A, V])); K = A.buffer(.28, quad_segs=2).difference(unary_union([A, V, water]))
W = W.difference(K)
green = unary_union([r["g"].buffer(0) for r in land if r["g"].intersects(AREA) and "Polygon" in r["g"].geom_type and (r["subtype"] in ("park", "horticulture", "golf", "cemetery") or r["class"] in ("grass", "garden", "flowerbed", "park", "meadow", "village_green"))] + [r["g"].buffer(0) for r in cover if r["g"].intersects(AREA) and r["subtype"] in ("forest", "grass", "shrub") and "Polygon" in r["g"].geom_type]).simplify(.8)
green = green.simplify(1.6); verge = unary_union([s["g"].buffer(s["w"] / 2 + 9, cap_style="flat") for s in main if s["code"] <= 2]); green = unary_union([green, verge])
# ---- дома
print('земля')
# внутри моделей знаменитых зданий ничего не растёт и не стоит: их стены — в solid.json, а не среди домов
sol = json.loads((Path(__file__).resolve().parents[2] / "online/web/data/marks/solid.json").read_text()); MK = []
for k, l in lm.items():
    v = sol.get(k) or []; u = unary_union([LineString([(v[i] + l["x"], v[i + 1] + l["z"]), (v[i + 2] + l["x"], v[i + 3] + l["z"])]).buffer(2) for i in range(0, len(v), 4)] + [Polygon(r) for r in l.get("solid", [])])
    if not u.is_empty: MK += [q for p in polys(u) for q in polys(Polygon(p.exterior).buffer(-1.6))]  # щели в стенах до 4 м закрыты
MK = unary_union(MK) if MK else Polygon();
own = [(p[0], p[1], p[2]) for l in lm.values() for p in l.get("own", []) + l.get("drop", [])]; MODELS = unary_union([Point(l["x"], l["z"]).buffer(l.get("clear", 4)) for l in lm.values()])
import houses; from collections import Counter
B, lost = houses.classify(houses.outlines(SRC, AREA, A.buffer(.6), own, MODELS, [*houses.marks(lm, sol), *polys(MK)]), SRC, segs, V); print("домов", len(B), "убрано (в воде, внутри других)", lost)
bp = [b["p"] for b in B]; bt_ = STRtree(bp); BU = unary_union([p.buffer(.05) for p in bp])
print('дома'); st_tree = STRtree([s["g"] for s in main]); houses.walls(B, main, A, WW)
FE = houses.fences(B, A, WW, V, unary_union([MODELS.buffer(12), *[box(*q) for q in bt.REG["keep"]]])); print("заборов", len(FE), "ворот", sum(1 for f in FE if 0 < f[4] < 4)); [print("  ", houses.NAMES[k], n, "по данным", sum(b["real"] for b in B if b["st"] == k)) for k, n in Counter(b["st"] for b in B).most_common()]
# ---- разметка
cutj = defaultdict(list)
for c, (p, k) in junc.items():
    for i, d in arms[c]: cutj[i].append((p, max([segs[j]["w"] for j, _ in arms[c] if j != i] or [6]) / 2 + (4.5 if segs[i]["code"] <= 3 else 2)))
white, yellow, zebra = [], [], []; sig = [r["g"] for r in infra if r["class"] == "traffic_signals" and r["g"].geom_type == "Point" and AREA.contains(r["g"])]; sigt = STRtree(sig)
for i, s in enumerate(segs):
    if s["code"] > 3: continue
    g = s["g"].intersection(AREA)
    if cutj[i]: g = g.difference(unary_union([Point(p).buffer(q, quad_segs=6) for p, q in cutj[i]]))
    w, one = s["w"], s["one"]; n = max(1, round((w - .6) / 3.5))
    for l in lines(g):
        if l.length < 5: continue
        off = lambda d: [q for q in lines(l.offset_curve(d)) if q.length > 2] if abs(d) > .01 else [l]
        lane = (w - .6) / n
        for k in range(1, n):
            d = -w / 2 + .3 + k * lane
            for q in off(d):
                if not one and k * 2 == n:
                    if n >= 4: yellow += [o.buffer(.06, cap_style="flat") for e in (-.14, .14) for o in lines(q.offset_curve(e))]
                    else: white += dashes(q, 3, 4.5, .13)
                else: white += dashes(q, 2.2, 5, .11)
        if s["code"] <= 2:
            for d in (-w / 2 + .32, w / 2 - .32): white += [q.buffer(.055, cap_style="flat") for q in off(d)]
        # «зебра» и стоп-линия у светофоров
        for end, back in ((0, 1), (l.length, -1)):
            p = l.interpolate(end)
            if l.length < 16 or not sig or p.distance(sig[int(sigt.nearest(p))]) > 34: continue
            mid = shapely.ops.substring(l, *sorted((end + back * .6, end + back * 4.4)))
            zebra += [q.buffer(.24, cap_style="flat") for m in range(int(w / 1)) for q in lines(mid.offset_curve(-w / 2 + .5 + m)) if q.length > 2]
            cr = shapely.ops.substring(l, *sorted((end + back * 5.6, end + back * 6.0))); inbound = back == -1
            side = cr.buffer(w / 2 - .35, cap_style="flat"); half = side if one else side.intersection(l.buffer(w, cap_style="flat", single_sided=True) if not inbound else l.buffer(-w, cap_style="flat", single_sided=True))
            zebra.append(half)
WH = unary_union([g for g in white + zebra if not g.is_empty]).intersection(A.buffer(-.05)); YE = unary_union(yellow).intersection(A.buffer(-.05))
# ---- деревья, фонари
print('разметка')
trees, lamps = [], []; bad = unary_union([A.buffer(.9), V.buffer(1), plaza]); badt = STRtree(polys(bad)); bq = polys(bad); greenp = polys(green); gt = STRtree(greenp); seen = set()
near = lambda x, z, r: any(True for _ in bt_.query(Point(x, z).buffer(r), predicate="intersects"))
def tree(x, z, kind, sc, gap=5):
    if not (X0 + 3 < x < X1 - 3 and Z0 + 3 < z < Z1 - 3): return
    c = (int(x // gap), int(z // gap))
    if any((c[0] + a, c[1] + b) in seen for a in (0,) for b in (0,)) or len(badt.query(Point(x, z), predicate="intersects")) or near(x, z, 2.6): return
    seen.add(c); trees.append((x, z, kind, sc))
for s in main:
    if s["code"] > 4 or s["g"].length < 20: continue
    big = s["code"] <= 2; k0 = 0 if big else rnd.choice([1, 2, 1, 0])
    for side in (-1, 1):
        for l in lines(s["g"].offset_curve(side * (s["w"] / 2 + (1.7 if big else 1.3)))):
            d = rnd.random() * 6
            while d < l.length: p = l.interpolate(d); tree(p.x, p.y, (0 if rnd.random() < .5 else 4) if k0 == 0 else k0, rnd.uniform(.8, 1.15)); d += (9 if big else 14) * rnd.uniform(.85, 1.3)
        if big:
            for l in lines(s["g"].offset_curve(side * (s["w"] / 2 + 6.8))):
                d = 4 + rnd.random() * 6
                while d < l.length: p = l.interpolate(d); tree(p.x, p.y, rnd.choice([0, 4, 1, 3]), rnd.uniform(.75, 1.1)); d += 11 * rnd.uniform(.9, 1.4)
for g in greenp:
    q = g.intersection(AREA)
    for _ in range(int(q.area / 210) if not q.is_empty else 0):
        x0, z0, x1, z1 = q.bounds; x, z = rnd.uniform(x0, x1), rnd.uniform(z0, z1)
        if q.contains(Point(x, z)) and not WW.contains(Point(x, z)): tree(x, z, rnd.choice([0, 4, 1, 1, 2, 3, 3]), rnd.uniform(.7, 1.15), 7)
print("деревьев", len(trees)); lseen = set()
for s in main:
    gap = 30 if s["code"] <= 2 else 36 if s["code"] == 3 else 48; both = s["w"] > 9; d, k = gap / 2, 0
    while d < s["g"].length:
        p, q = s["g"].interpolate(d), s["g"].interpolate(d + .5) if d + .5 < s["g"].length else s["g"].interpolate(d - .5); a = math.atan2(q.y - p.y, q.x - p.x)
        for side in ((-1, 1) if both else ((-1, 1)[k % 2],)):
            x, z = p.x - math.sin(a) * side * (s["w"] / 2 + .8), p.y + math.cos(a) * side * (s["w"] / 2 + .8); c = (int(x // 14), int(z // 14))
            if AREA.contains(Point(x, z)) and c not in lseen and not A.contains(Point(x, z)): lseen.add(c); lamps.append((x, z, math.atan2(p.y - z, p.x - x), 1 if s["code"] <= 3 else 0))
        d += gap; k += 1
lamps = [l for l in lamps if not near(l[0], l[1], .75)]; print("фонарей", len(lamps))
# ---- граф улиц
names, nid, nodes, edges = [], {}, [], []; node = lambda c, p: nid.setdefault(c, len(nid))
npos = {}
for s in main:
    cs = sorted((d, c) for c, d in s["conn"] if c in arms)
    for (d0, a), (d1, b) in zip(cs, cs[1:]):
        if d1 - d0 < .5: continue
        g = shapely.ops.substring(s["g"], d0, d1).simplify(.25)
        if not AREA.contains(g): continue
        npos[node(a, 0)] = g.coords[0]; npos[node(b, 0)] = g.coords[-1]
        if s["name"] not in names: names.append(s["name"])
        edges.append([nid[a], nid[b], s["code"], round(s["w"], 1), int(s["one"]), names.index(s["name"]), [round(v, 1) for p in g.coords for v in p]])
nodes = [[round(v, 1) for v in npos.get(i, (0, 0))] for i in range(len(nid))]; print("узлов", len(nodes), "отрезков", len(edges)); BASE = [len(nodes), len(edges)]
# улицы, что уходят за край карты: обрезаны в 9 м от границы и дописаны В КОНЕЦ списков, прежние номера не меняются
INN = AREA.buffer(-9, join_style="mitre")
def nd(key, p): nid[key] = len(nid); nodes.append([round(v, 1) for v in p]); return nid[key]
for si, s in enumerate(main):
    cs = sorted((d, c) for c, d in s["conn"] if c in arms)
    for (d0, a), (d1, b) in zip(cs, cs[1:]):
        if d1 - d0 < .5: continue
        g = shapely.ops.substring(s["g"], d0, d1).simplify(.25)
        if AREA.contains(g): continue
        for k, q in enumerate(l for l in lines(g.intersection(INN)) if l.length > 12):
            e0, e1 = Point(q.coords[0]).distance(Point(g.coords[0])) < .2, Point(q.coords[-1]).distance(Point(g.coords[-1])) < .2
            na = (nid[a] if a in nid else nd(a, q.coords[0])) if e0 else nd((si, d0, k, 0), q.coords[0]); nb = (nid[b] if b in nid else nd(b, q.coords[-1])) if e1 else nd((si, d0, k, 1), q.coords[-1])
            if s["name"] not in names: names.append(s["name"])
            edges.append([na, nb, s["code"], round(s["w"], 1), int(s["one"]), names.index(s["name"]), [round(v, 1) for p in q.coords for v in p]])
print("дописано узлов", len(nodes) - BASE[0], "отрезков", len(edges) - BASE[1])
# ---- земля по назначению, заборы, предметы, деревья (land.py)
from land import Land, STEEL, VOID, BALLAST, FLOWER, CONC
yel, stops = [], [(p["x"], p["z"]) for p in json.loads((Path(__file__).resolve().parents[2] / bt.REG["stops"]).read_text())] if "stops" in bt.REG else [(r["g"].centroid.x, r["g"].centroid.y) for r in infra if r.get("class") == "bus_stop"]
fuel = [(p[2], p[3]) for p in json.loads((Path(__file__).resolve().parents[2] / bt.REG["places"]).read_text()) if p[1] == 8]
LD = Land(X0, Z0, X1, Z1, C, A=A, W=W, K=K, V=V, water=water, deck=deck, plaza=plaza, green=green, B=B, main=main, foot=foot, rail=rail, junc=junc, infra=infra, land=land, cover=cover, old=trees, lamps=lamps, stops=stops, fuel=fuel, yellow=yel, FE=FE, yards=houses.fences.U)
m2, m3 = MK.buffer(1.6), MK.buffer(.4); shapely.prepare(m2); shapely.prepare(m3); drop = lambda L, m: [t for t, q in zip(L, shapely.intersects_xy(m, [t[0] for t in L], [t[1] for t in L])) if not q] if L else L
n0 = len(LD.trees), len(LD.lamps), len(LD.props), len(LD.cars); LD.trees, LD.lamps, LD.props, LD.cars = drop(LD.trees, m2), drop(LD.lamps, m3), drop(LD.props, m3), drop(LD.cars, m2); print("убрано внутри знаменитых зданий: деревьев, фонарей, предметов, машин", [a - len(b) for a, b in zip(n0, (LD.trees, LD.lamps, LD.props, LD.cars))])
trees = LD.trees; lamps = LD.lamps; YE = unary_union([YE, unary_union(yel).intersection(A.buffer(-.05))])
for k, v in LD.stat.items(): print("  ", k, v)
if AIR:  # на лётном поле ничего не растёт и не стоит, кроме заборов из данных
    LD.trees, LD.lamps, LD.props, LD.cars = (drop(q, AIR.zone.buffer(2)) for q in (LD.trees, LD.lamps, LD.props, LD.cars)); trees, lamps = LD.trees, LD.lamps; LD.FE = [f for f in LD.FE if not AIR.zone.contains(Point((f[0] + f[2]) / 2, (f[1] + f[3]) / 2))]; LD.paint.append(AIR.white()); LD.fences = [f for f in LD.fences if not AIR.hard.buffer(1).intersects(LineString([f[:2], f[2:4]]))]
# ---- поверхность по метрам: 0 дорога, 1 за бордюром, 2 трава, 3 вода
from rasterio import features; from rasterio.transform import from_origin
T = from_origin(X0, -Z0, 1, 1); fl = lambda g: shapely.transform(g, lambda c: c * [1, -1]); shp = (Z1 - Z0, X1 - X0)
sf = features.rasterize([(fl(g), v) for g, v in ((green, 2), (LD.park, 2), (LD.alley, 2), (W, 1), (V, 3), (LD.fp, 3), (A, 0)) if not g.is_empty], shp, fill=1, transform=T, dtype=np.uint8)
S = (sf[:, 0::4] | sf[:, 1::4] << 2 | sf[:, 2::4] << 4 | sf[:, 3::4] << 6).astype(np.uint8)
# ---- запись
P = Pack(); head = dict(name="city", x0=X0, z0=Z0, x1=X1, z1=Z1, chunk=C, grid=dict(step=STEP, nx=G.nx, nz=G.nz, at=P.add(np.round(G.g * 20).astype("<i2"))), far=dict(x0=ox, z0=oz, step=250, n=on, at=P.add(np.round(far * 2).astype("<i2"))), surf=dict(at=P.add(S), w=(X1 - X0) // 4), chunks=[], names=names, nodes=nodes, edges=edges, signals=[[round(p.x, 1), round(p.y, 1)] for p in sig], base=BASE, signs=[[round(v, 2) for v in q] for q in LD.signs], marks=[[k, v["x"], v["z"], v.get("solid", [])] for k, v in lm.items()] if not AIR else [])
W = W.difference(LD.fp); land_ = AREA.difference(unary_union([A, W, K, V, LD.fp])); print("  земля без дорог")
ZN = []  # слои земли по порядку, каждый порезан на кварталы
from land import tiles; from shapely.geometry import MultiPolygon
from land import LOT
for layer, dy, g in (AIR.layers(LOT, CONC, UP) if AIR else []) + LD.layers() + [(12, UP, AREA)]: t = {}; tiles(g.intersection(AREA), (X0, Z0, X1, Z1), C, t); ZN.append((layer, dy, t))
PRIM = unary_union([LD.Vp.buffer(.4, join_style="mitre").difference(unary_union([LD.Vp, A]))]); # бока мостов: тёмные пролёты между опорами
SPAN = MultiLineString([q for l in lines(shapely.ops.linemerge(LD.Vr.buffer(-.05).boundary.intersection(water.buffer(-1.2)))) if l.length > 7 for q in [shapely.ops.substring(l, d + .8, min(d + 11.4, l.length - .8)) for d in np.arange(0, l.length - 3, 12.2)] if q.length > 2])
nt = 0; Vr = LD.Vr; par = Vr.buffer(.35, join_style="mitre").difference(unary_union([Vr, A]))
AB = unary_union([LineString(r.coords) for p in polys(A) for r in (shapely.geometry.polygon.orient(p).exterior, *shapely.geometry.polygon.orient(p).interiors)]).difference(water.buffer(.2)) if 0 else MultiLineString([LineString(r.coords) for p in polys(A) for r in [shapely.geometry.polygon.orient(p).exterior, *shapely.geometry.polygon.orient(p).interiors]])
VB = MultiLineString([LineString(r.coords) for p in polys(Vr) for r in [shapely.geometry.polygon.orient(p).exterior, *shapely.geometry.polygon.orient(p).interiors]])
def rev(m): return MultiLineString([LineString(list(l.coords)[::-1]) for l in lines(m)]) if not m.is_empty else m
PO = [LineString(r.coords) for p in polys(par) for r in [shapely.geometry.polygon.orient(p).exterior, *shapely.geometry.polygon.orient(p).interiors]]; PB = MultiLineString(PO) if PO else V
order = defaultdict(list); chunk_of = lambda x, z: (int((x - X0) // C), int((z - Z0) // C))
for b in B: c = b["p"].centroid; order[chunk_of(c.x, c.y)].append(b)
tc, lc, fc = defaultdict(list), defaultdict(list), defaultdict(list)
for f in LD.FE: fc[chunk_of(min(max((f[0] + f[2]) / 2, X0), X1 - 1), min(max((f[1] + f[3]) / 2, Z0), Z1 - 1))].append(f)
for t in trees: tc[chunk_of(t[0], t[1])].append(t)
for t in lamps: lc[chunk_of(t[0], t[1])].append(t)
AB, PB = rev(AB), rev(PB)
def job(ij):
    x, z = X0 + ij[0] * C, Z0 + ij[1] * C; bx = box(x - 1, z - 1, x + C + 1, z + C + 1); cl = lambda g: shapely.intersection(g, bx); po = lambda g: MultiPolygon(polys(g)); rest, L = po(shapely.intersection(land_, box(x, z, x + C, z + C))), []
    for layer, dy, t in ZN:  # остаток земли достаётся первому подходящему назначению
        if (x, z) not in t: continue
        g = po(t[(x, z)]); q = po(shapely.intersection(rest, g, grid_size=.02))
        if not q.is_empty: L.append((layer, dy, q)); rest = po(shapely.difference(rest, g, grid_size=.02))
    ln = lambda g: MultiLineString(lines(g.boundary)) if not g.is_empty else MultiLineString()
    return cut_chunk(G, x, z, C, [(ASPHALT, 0, cl(A)), (WALK, UP, cl(W)), (GRANITE, UP, cl(K)), *L, (WATER, -3, cl(Vr)), (BALLAST, -2.45, cl(LD.BANK)), (STONE, .95, cl(par)), (WATER, .3, cl(LD.Vp)), (STONE, .5, cl(PRIM)), (PAINT, 0, cl(WH)), (YELLOW, 0, cl(YE)), (YELLOW, UP, cl(YU)), (PAINT, UP, cl(PT)), (STEEL, UP + .1, cl(LD.steel)), (STEEL, 0, cl(LD.steel_road))],
        [(GRANITE, 0, UP, cl(AB)), (STONE, -3.2, .95, cl(VB)), (STONE, 0, .95, cl(PB)), (CONC, -.15, UP, cl(ln(LD.ARIK))), (STONE, 0, .5, cl(ln(unary_union([PRIM, LD.Vp])))), (STONE, -3.2, -2.45, cl(ln(LD.BANK))), (VOID, -3, -.75, cl(SPAN))])
YU = AIR.yellow() if AIR else Polygon(); PT = unary_union(LD.paint); WH, YE = (Polygon(), Polygon()) if AIR else (WH, YE); wc, pc, kc = defaultdict(list), defaultdict(list), defaultdict(list)
for t in LD.fences: wc[chunk_of((t[0] + t[2]) / 2, (t[1] + t[3]) / 2)].append(t)
for t in LD.props: pc[chunk_of(t[0], t[1])].append(t)
for t in LD.cars: kc[chunk_of(t[0], t[1])].append(t)
print('режу кварталы'); IJ = [(i, j) for j in range((Z1 - Z0) // C) for i in range((X1 - X0) // C)]
with mp.get_context("fork").Pool(4) as pool: GOT = dict(zip(IJ, pool.imap(job, IJ)))
print('нарезано')
for j in range((Z1 - Z0) // C):
    for i in range((X1 - X0) // C):
        x, z = X0 + i * C, Z0 + j * C; c = dict(i=i, j=j); a, idx = GOT[(i, j)]; c["v"] = P.add(a.view(np.uint8)); c["n"] = len(a); c["i32"] = int(idx.dtype == np.uint32); c["ix"] = P.add(idx); nt += len(idx) // 3
        pts, meta, shop = [], [], []
        for b in order[(i, j)]:
            r = np.array(b["p"].exterior.coords[:-1]); pts.append(np.round((r - (x, z)) * 32).astype("<i2")); meta.append([len(r), round(b["h"] * 10), b["st"], b["t"]]); shop += b["wall"][:len(r)]
        if pts: c["bp"] = P.add(np.concatenate(pts)); c["bm"] = P.add(np.array(meta, "<u2")); c["bs"] = P.add(np.array(shop, np.uint8))
        if fc[(i, j)]: c["fe"] = P.add(np.array([[round((f[0] - x) * 32), round((f[1] - z) * 32), round((f[2] - x) * 32), round((f[3] - z) * 32), f[4]] for f in fc[(i, j)]], "<i2"))
        if tc[(i, j)]: c["t"] = P.add(np.array([[round((t[0] - x) * 32), round((t[1] - z) * 32), t[2], round(t[3] * 100)] for t in tc[(i, j)]], "<i2"))
        if lc[(i, j)]: c["l"] = P.add(np.array([[round((t[0] - x) * 32), round((t[1] - z) * 32), round(t[2] * 1000), t[3]] for t in lc[(i, j)]], "<i2"))
        i2 = lambda l: P.add(np.array(l, "<i2"))
        if wc[(i, j)]: c["f"] = i2([[*(round((v - o) * 32) for v, o in zip(t[:4], (x, z, x, z))), t[4] | round(t[5]) << 3 | t[6] << 8] for t in wc[(i, j)]])  # заборы: два конца, вид, высота дм, оттенок
        if pc[(i, j)]: c["p"] = i2([[round((t[0] - x) * 32), round((t[1] - z) * 32), round(t[2] * 1000), t[3] | t[4] << 6] for t in sorted(pc[(i, j)], key=lambda t: t[3])])  # предметы: место, поворот, вид, параметр
        if kc[(i, j)]: c["k"] = i2([[round((t[0] - x) * 32), round((t[1] - z) * 32), round(math.atan2(math.sin(t[2]), math.cos(t[2])) * 1000)] for t in kc[(i, j)]])
        head["chunks"].append(c)
print("треугольников земли", nt, "домов", len(B), "точек", sum(len(b["p"].exterior.coords) for b in B)); P.write(OUT, "city", head)
import pickle; pickle.dump(dict(LD={k: getattr(LD, k) for k in ('trees', 'props', 'fences', 'cars', 'lamps', 'PR', 'court', 'parkall', 'ARIK', 'RB', 'Vp', 'stat', 'FE', 'lane', 'lots', 'steel')}, A=A, W=W, WW=WW, green=green, V=V, B=B, segs=segs, edges=edges, nodes=nodes, names=names), open(OUT / "city.pkl", "wb"))
