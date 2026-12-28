"""Земля по назначению: парки, дворы, участки частных домов, заборы, арыки, стоянки, железная дорога, предметы и деревья.

Настоящее (Overture/OpenStreetMap): границы парков, школ, больниц, заводов, кладбищ, стоянок, полей, фонтанов; рельсы, остановки, часть заборов.
Построено по правилам: участки частных домов (внутри дувалов из houses.py), заборы учреждений, арыки, отмостки, проезды и площадки во дворах, скамейки, ларьки, породы и места деревьев.
"""
import math, random, time
from collections import defaultdict
from lib import *
from rasterio import features
from rasterio.transform import from_origin
from scipy.ndimage import distance_transform_edt

# слои земли сверх lib.py (рисует world.js, M.ground)
DRY, LOT, CONC, GARDEN, PITCH, RUBBER, BALLAST, COURT, SAND, STEEL, VOID, FLOWER = 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23
# заборы (yards.js): вид
F_CLAY, F_PLASTER, F_PANEL, F_SHEET, F_BRICK, F_GATE, F_HEDGE = range(7)
# предметы (yards.js): вид
(BENCH, BIN, STOP, DUMP, KIOSK, BOARD, SWING, SLIDE, SANDBOX, DRYER, GARAGE, VINE, TOPCHAN, BARS, RAILING, BUMP, JET, PLANTER, STALL, GOAL,
 HOOP, ROCK, SLEEPER, CLIMBER, TANDOOR, BLOCK, GRAVE, TABLE, WAGON, UMBRELLA) = range(30)
import build_tiles as bt
YARD_AT, MENU_AT = bt.REG.get("yard"), bt.REG.get("plaza")  # площадка экзамена и мощёная площадь меню: modes.js, game.js; в других городах их нет
edge = lambda g: LineString() if g.is_empty else g.boundary  # у пустой фигуры границы нет
def union(a):  # почти совпавшие точки сбивают точное сложение: тогда по сетке 1 мм
    try: return shapely.union_all(a)
    except shapely.errors.GEOSException: return shapely.union_all(shapely.make_valid(a), grid_size=.001)
yard_box = lambda: box(YARD_AT[0] - 87, YARD_AT[1] - 42, YARD_AT[0] + 87, YARD_AT[1] + 42) if YARD_AT else Polygon()
mitre = dict(join_style="mitre", cap_style="flat")


def tiles(g, b, size, out):
    """режет большую фигуру на квадраты: {(i, j): часть}"""
    x0, z0, x1, z1 = b
    if g.is_empty: return
    if x1 - x0 <= size and z1 - z0 <= size: out[(round(x0), round(z0))] = g; return
    nx, nz = math.ceil((x1 - x0) / size), math.ceil((z1 - z0) / size); mx, mz = x0 + max(1, nx // 2) * size if nx > 1 else x1, z0 + max(1, nz // 2) * size if nz > 1 else z1
    for a0, a1 in ((x0, mx), (mx, x1)):
        for c0, c1 in ((z0, mz), (mz, z1)):
            if a1 > a0 and c1 > c0: tiles(shapely.intersection(g, box(a0, c0, a1, c1)), (a0, c0, a1, c1), size, out)


def clean(g, a=0.0):
    """только многоугольники, без мелочи"""
    p = [q for q in polys(g) if q.area > a]; return MultiPolygon_(p)
def MultiPolygon_(p): return shapely.multipolygons(p) if len(p) else Polygon()


class Land:
    def __init__(s, X0, Z0, X1, Z1, SIZE, **k):
        s.X0, s.Z0, s.X1, s.Z1, s.C = X0, Z0, X1, Z1, SIZE; s.AREA = box(X0, Z0, X1, Z1); s.__dict__.update(k); s.r = random.Random(33); s.t0 = time.time()
        s.trees, s.props, s.fences, s.cars, s.signs, s.stat = [], [], [], [], [], defaultdict(int); s.T = from_origin(X0, -Z0, 1, 1); s.shp = (Z1 - Z0, X1 - X0)
        s.BU = [b["p"] for b in s.B]; s.bt = STRtree(s.BU); s.bu = unary_union(s.BU); s.pools(); s.railway(); s.zones(); s.walls(); s.arik(); s.parcels(); s.courts(); s.finish(); s.furnish(); s.plant()
    def say(s, *a): print(f"   земля {time.time() - s.t0:4.0f} с", *a, flush=True)
    def ras(s, *gs):
        fl = lambda g: shapely.transform(g, lambda c: c * [1, -1]); sh = [(fl(g), 1) for g in gs if g is not None and not g.is_empty]
        return features.rasterize(sh, s.shp, fill=0, transform=s.T, dtype=np.uint8, all_touched=False) > 0 if sh else np.zeros(s.shp, bool)
    def at(s, m, x, z): i, j = int(x - s.X0), int(z - s.Z0); return bool(m[j, i]) if 0 <= i < s.shp[1] and 0 <= j < s.shp[0] else True
    def disc(s, m, x, z, r):
        i0, i1, j0, j1 = int(x - r - s.X0), int(x + r - s.X0) + 1, int(z - r - s.Z0), int(z + r - s.Z0) + 1; i0, j0 = max(i0, 0), max(j0, 0); q = m[j0:j1, i0:i1]
        if not q.size: return q, None
        zz, xx = np.ogrid[j0:j0 + q.shape[0], i0:i0 + q.shape[1]]; return q, (xx + .5 + s.X0 - x) ** 2 + (zz + .5 + s.Z0 - z) ** 2 <= r * r
    def hit(s, m, x, z, r): q, d = s.disc(m, x, z, r); return d is None or bool((q & d).any())
    def mark(s, m, x, z, r):
        q, d = s.disc(m, x, z, r)
        if d is not None: q[d] = True
    def lu(s, *cls, key="class"): return [r for r in s.land if r[key] in cls and "Polygon" in r["g"].geom_type and r["g"].intersects(s.AREA)]
    def un(s, rows, simp=.6): return unary_union([r["g"].buffer(0) for r in rows]).intersection(s.AREA).simplify(simp) if rows else Polygon()

    # ---- вода: малые бассейны и фонтаны — почти вровень с бортом, а не в трёхметровой яме
    def pools(s):
        small = [p for p in polys(s.V) if p.area < 9000 and p.length ** 2 / p.area < 130 and not p.touches(s.AREA.boundary)]; river = [p for p in polys(s.V) if not any(p is q for q in small)]
        f = [q.simplify(.15) for r in s.infra if r["class"] == "fountain" and "Polygon" in r["g"].geom_type and r["g"].intersects(s.AREA) for q in polys(r["g"].buffer(0))]
        fp = clean(unary_union(f).difference(unary_union([s.V.buffer(.6), s.A.buffer(1), s.bu.buffer(.3)])), 1.5) if f else Polygon(); s.Vp = unary_union([MultiPolygon_(small), fp]); s.Vr = MultiPolygon_(river); s.fp = fp; s.stat["бассейнов и фонтанов"] = len(polys(s.Vp))
        s.jets = [r["g"] for r in s.infra if r["class"] == "fountain" and r["g"].geom_type == "Point" and s.AREA.contains(r["g"])]
    def railway(s):
        g = unary_union([q.intersection(s.AREA) for q in s.rail]); s.rails = [l for l in lines(shapely.ops.linemerge(g) if g.geom_type != "LineString" else g) if l.length > 2]; s.RB = clean(MultiLineString(s.rails).buffer(1.8, cap_style="flat").simplify(.12))
        both = [q for l in s.rails for d in (-.76, .76) for q in lines(l.simplify(.03).offset_curve(d))]; st = unary_union([q.buffer(.045, cap_style="flat") for q in both]); yard = yard_box(); st = st.difference(yard); s.steel_road = st.intersection(s.A); s.steel = st.difference(s.A.buffer(.02)); s.stat["рельсов, км"] = round(sum(l.length for l in s.rails) / 1000, 1)

    def zones(s):
        """участки из данных"""
        R = s.X0, s.Z0; s.yard = yard_box(); s.menu = Point(*MENU_AT[:2]).buffer(MENU_AT[2]) if MENU_AT else Polygon()
        pit = s.lu("pitch"); s.hippo = max((r["g"] for r in pit if r["g"].area >= 80000), key=lambda g: g.area, default=Polygon());  # ипподром; в других городах его может не быть
        s.pit = [r["g"].simplify(.3) for r in pit if r["g"].area < 80000]
        s.pitch = unary_union(s.pit); s.track = unary_union([r["g"].buffer(0 if "Poly" in r["g"].geom_type else 2.4) for r in s.land if r["class"] == "track" and r["g"].intersects(s.AREA)]).difference(s.pitch)
        s.ring = s.hippo.buffer(-2).difference(s.hippo.buffer(-17)); s.infield = s.hippo.buffer(-17)
        s.park = s.un(s.lu("theme_park", "zoo", "water_park", "recreation_ground", "playground"), .8); s.school = s.un(s.lu("school", "kindergarten")); s.campus = s.un(s.lu("university", "hospital", "religious", "military"))
        s.works = unary_union([s.un(s.lu("industrial", "commercial")), s.un([r for r in s.infra if r["class"] in ("plant", "substation") and "Poly" in r["g"].geom_type])]); s.build_ = s.un(s.lu("construction", "greenfield")); s.graves = s.un(s.lu("cemetery")); s.plazas = unary_union([s.un(s.lu("plaza")), s.un([r for r in s.infra if r["class"] in ("bus_station",) and "Poly" in r["g"].geom_type])])
        s.pk = [r["g"].buffer(0) for r in s.infra if r["class"] == "parking" and "Polygon" in r["g"].geom_type and r["g"].intersects(s.AREA)]; s.lots = unary_union([g.simplify(.4) for g in s.pk]); s.beds = s.un(s.lu("flowerbed"), .3)
        c = lambda k: s.un([r for r in s.cover if r["subtype"] == k and "Polygon" in r["g"].geom_type and r["g"].intersects(s.AREA)], 2); s.crop = unary_union([c("crop"), s.un(s.lu("farmland", "meadow"), 1)]); s.barren = c("barren")
        s.green = s.green.intersection(s.AREA); s.inst = unary_union([s.park, s.school, s.campus, s.works, s.build_, s.graves, s.plazas, s.lots, s.pitch, s.track, s.hippo, s.yard]); s.stat["га по данным Overture"] = round(unary_union([s.inst, s.crop, s.barren, s.green]).intersection(s.AREA).area / 1e4)
        # аллеи: где густо пешеходных дорожек на пустом месте — это парк или сквер, хотя в данных он не подписан
        far = 1 - s.ras(s.bu.buffer(1), s.A); walk = s.ras(*[g.buffer(1) for g, w in s.foot]).astype(np.float32); from scipy.ndimage import uniform_filter
        k = uniform_filter(walk, 90); d = distance_transform_edt(~s.ras(s.bu)); m = (k > .028) & (d > 9); m = uniform_filter(m.astype(np.float32), 25) > .5
        g = unary_union([shapely.geometry.shape(a) for a, v in features.shapes(m.astype(np.uint8), mask=m, transform=s.T)]) if m.any() else Polygon(); s.alley = clean(shapely.transform(g, lambda c: c * [1, -1]).simplify(3).buffer(4).buffer(-4).simplify(1.5), 900); s.stat["скверы по дорожкам, га"] = round(s.alley.area / 1e4)
        s.say("участки")

    def wb(s, r):
        """полоса вокруг дувалов; одна и та же нужна много раз"""
        s.wc = getattr(s, "wc", {}); r in s.wc or s.wc.__setitem__(r, unary_union(shapely.buffer(np.array(s.wl.geoms, object), r, quad_segs=1))); return s.wc[r]
    def walls(s):
        """дувалы ставит houses.py; здесь снимаются только те, что легли на рельсы, стоянки, поля, заправку и площадку экзамена"""
        ln = shapely.linestrings(np.array([[f[:2], f[2:4]] for f in s.FE])); no = unary_union([s.RB.buffer(.9), s.lots, s.pitch, s.track, s.yard, s.menu, s.Vp.buffer(.6)] + [Point(p).buffer(27) for p in s.fuel]); shapely.prepare(no); bad = shapely.intersects(no, ln); s.stat["дувалов снято (рельсы, стоянки, поля)"] = int(bad.sum())
        s.FE = [f for f, b in zip(s.FE, bad) if not b]; s.wl = MultiLineString([[f[:2], f[2:4]] for f in s.FE]); shapely.prepare(s.wl); s.gates = [((f[0] + f[2]) / 2, (f[1] + f[3]) / 2, f) for f in s.FE if 0 < f[4] < 4]

    def arik(s):
        """арык: бетонный лоток между тротуаром и газоном больших улиц"""
        out = []
        for q in s.main:
            w = {0: 4.2, 1: 4.2, 2: 4.2, 3: 3.2, 4: 1.9}[q["code"]]; wd = .35 if q["code"] <= 3 else .22
            if q["g"].length < 25: continue
            for side in ((1,) if q["one"] or q["code"] == 4 else (-1, 1)): out += [l.buffer(wd, cap_style="flat") for l in lines(q["g"].offset_curve(side * (q["w"] / 2 + w + wd + .16)))]  # «+» — справа по ходу
        no = unary_union([s.A.buffer(.7), s.W.buffer(.12), s.K, s.V.buffer(2), s.Vp.buffer(2), s.bu.buffer(.7), s.RB.buffer(1), s.yard, s.menu, s.plaza, s.wb(.5)] + [Point(x, z).buffer(2.6) for x, z, _ in s.gates]); a = shapely.difference(unary_union(out), no).simplify(.08); s.ARIK = clean(a.intersection(s.AREA.buffer(-7)), 3.2)
        s.RIM = clean(clean(s.ARIK, 0).intersection(unary_union([q["g"].buffer(q["w"] / 2 + 5.4) for q in s.main if q["code"] <= 3])).buffer(.15, **mitre).difference(unary_union([s.ARIK, s.A, s.W, s.K]))); s.stat["арыков, км"] = round(sum(p.length / 2 for p in polys(s.ARIK)) / 1000, 1); s.say("арыки")

    def parcels(s):
        """частный сектор: ячейка Вороного вокруг каждого дома, не дальше 11 м от стен"""
        big = [i for i, p in enumerate(s.BU) if p.area >= 38]; pts, own = [], []
        for i in big:
            for c in shapely.get_coordinates(shapely.segmentize(s.BU[i].exterior, 5))[:-1]: pts.append(c); own.append(i)
        pts = np.round(np.array(pts), 2); _, u = np.unique(pts, axis=0, return_index=True); pts, own = pts[u], np.array(own)[u]
        vc = np.array(shapely.get_parts(shapely.voronoi_polygons(shapely.multipoints(pts), extend_to=s.AREA, ordered=True)), object); order = np.argsort(own, kind="stable"); cut = np.flatnonzero(np.diff(own[order])) + 1; s.cell = {}
        for g in np.split(order, cut): s.cell[int(own[g[0]])] = union(vc[g])
        s.say("ячейки", len(s.cell)); cen = np.array([[p.centroid.x, p.centroid.y] for p in s.BU]); ip = s.inst; shapely.prepare(ip); inside = shapely.intersects_xy(ip, cen[:, 0], cen[:, 1]); shapely.prepare(s.green); s.inst_b = inside
        priv = [i for i in big if s.B[i]["st"] in (15, 16, 17) and not s.B[i]["park"]]; s.priv = {i for i, b in enumerate(s.B) if b["st"] in (15, 16, 17)}; s.yards = s.yards.intersection(s.AREA.buffer(-6)); shapely.prepare(s.yards)
        ob = unary_union([s.A.buffer(1.25), s.W.buffer(.12), s.K, s.V.buffer(1.2), s.Vp.buffer(1), s.ARIK.buffer(.2), s.RB.buffer(2.6), s.menu]); Tl = {}; tiles(ob.intersection(s.AREA), (s.X0, s.Z0, s.X1, s.Z1), 100, Tl); par = []
        for i in priv:
            q = s.cell[i].intersection(s.BU[i].minimum_rotated_rectangle.buffer(14, join_style="mitre")).intersection(s.yards); b = q.bounds
            if q.is_empty: continue
            near = [Tl[k] for k in ((s.X0 + a * 100, s.Z0 + c * 100) for a in range(int((b[0] - s.X0) // 100), int((b[2] - s.X0) // 100) + 1) for c in range(int((b[1] - s.Z0) // 100), int((b[3] - s.Z0) // 100) + 1)) if k in Tl]
            if near: q = q.difference(unary_union(near))
            q = [p for p in polys(q) if p.area > 30 and p.distance(s.BU[i]) < .5]
            if q: par.append((i, max(q, key=lambda p: p.area)))
        s.par = par; s.PR = clean(s.yards.difference(ob).simplify(.2), 4); s.stat["участков частных домов"] = len(par); s.say("участки частных домов", len(par))
    def wall(s, l, kind, h, tint=0, simp=.25):
        for q in lines(l):
            if q.length < .4: continue
            c = shapely.get_coordinates(shapely.segmentize(q.simplify(simp), 16 if kind != F_PANEL else 12)); s.fences += [(a[0], a[1], b[0], b[1], kind, h, tint) for a, b in zip(c, c[1:]) if math.dist(a, b) > .3]

    def courts(s):
        """дворы многоэтажек: газон, проезд вдоль дома, площадка"""
        ap = [i for i in s.cell if i not in s.priv and not s.inst_b[i]]; tall = [i for i in ap if s.B[i]["h"] > 9 and s.BU[i].area > 180]; cut = unary_union([s.A, s.W, s.K, s.V, s.Vp, s.PR, s.inst, s.RB, s.ARIK]); s.court = clean(unary_union([s.cell[i].intersection(s.BU[i].buffer(34, quad_segs=2)) for i in tall]).simplify(.8)); s.shopz = clean(unary_union([s.cell[i].intersection(s.BU[i].buffer(12, quad_segs=2)) for i in ap if i not in set(tall)]).simplify(.8))
        s.lane, s.court_cars = [], []; bub = s.bu.buffer(1.2); shapely.prepare(bub); shapely.prepare(cut)
        for i in tall:
            p = s.BU[i]
            if p.area < 320: continue
            c = np.array(p.minimum_rotated_rectangle.exterior.coords); e = [(math.dist(c[k], c[k + 1]), k) for k in range(4)]; L, k = max(e)
            if L < 24: continue
            m = np.array(p.centroid.coords[0]); u = (c[k + 1] - c[k]) / L; nn = np.array([-u[1], u[0]]); hw = sorted(e)[0][0] / 2; best = None
            for sd in (1, -1):
                q = m + nn * sd * (hw + 6); ln = LineString([q - u * (L / 2 + 1), q + u * (L / 2 + 1)])
                if ln.buffer(2.4).intersects(bub) or s.wl.intersects(ln.buffer(2.7)) or not s.AREA.buffer(-12).contains(ln): continue
                d = ln.distance(s.A)
                if d < 5: best = None; break  # проезд уже есть в данных
                if best is None or d < best[0]: best = (d, ln, sd, q)
            if not best or best[0] > 75: continue
            d, ln, sd, q = best; a, b = shapely.ops.nearest_points(ln, s.A); link = LineString([a, b])
            if link.length > .1: link = LineString([a, (b.x + (b.x - a.x) / link.length * 1.5, b.y + (b.y - a.y) / link.length * 1.5)])
            if link.buffer(2).intersects(bub) or s.wl.intersects(link.buffer(2.6)) or link.intersects(s.PR): continue
            s.lane.append(unary_union([ln.buffer(2.6, cap_style="flat"), link.buffer(2.5)])); x = 3
            while x < ln.length - 3:
                if s.r.random() < .3: t = ln.interpolate(x); yaw = math.atan2(-u[0], -u[1]); s.court_cars.append((t.x + nn[0] * sd * 1.5, t.y + nn[1] * sd * 1.5, yaw + (math.pi if s.r.random() < .5 else 0)))
                x += 6.2
        s.lane = unary_union(s.lane) if s.lane else Polygon(); s.stat["проездов во дворах (построено)"] = len(polys(s.lane)); s.apron = clean(unary_union([s.BU[i].buffer(1.3, join_style="mitre") for i in range(len(s.BU)) if i not in s.priv and s.BU[i].area > 130]).simplify(.35)); s.say("дворы")
        mk = [i for i in range(len(s.BU)) if s.market(i)]; s.mk = mk; s.bazaar = unary_union([s.BU[i].buffer(13, quad_segs=2) for i in mk]) if mk else Polygon()
    def market(s, i): c = s.BU[i].centroid; return s.BU[i].area > 100 and (s.B[i]["st"] == 12 or math.hypot(c.x - 1985, c.y + 1265) < 210 or math.hypot(c.x + 925, c.y - 800) < 75) and i not in s.priv

    def finish(s):
        """порядок слоёв: что выше в списке, то и видно"""
        s.pads, s.paint, s.flowers = [], [], [s.beds]; s.hard = s.ras(s.A.buffer(.7), s.bu.buffer(.4), s.V.buffer(.6), s.Vp.buffer(.6), s.ARIK.buffer(.1), s.RB.buffer(.8), s.yard, s.menu); s.hard[0:9] = s.hard[-9:] = True; s.hard[:, 0:9] = s.hard[:, -9:] = True
        for x, z in s.fuel: s.mark(s.hard, x, z, 30)
        for x0, z0, x1, z1, *_ in s.fences + s.FE:
            n = max(1, int(math.dist((x0, z0), (x1, z1)) / .7))
            for k in range(n + 1): i, j = int(x0 + (x1 - x0) * k / n - s.X0), int(z0 + (z1 - z0) * k / n - s.Z0); s.hard[min(max(j, 0), s.shp[0] - 1), min(max(i, 0), s.shp[1] - 1)] = True
        g_ = [s.mark(s.hard, x + (f[3] - f[1]) / 3.5 * e, z - (f[2] - f[0]) / 3.5 * e, 1.9) for x, z, f in s.gates for e in (-2, 0, 2)]; s.mark(s.hard, 340.3, -493.2, 14); s.used = s.hard.copy(); s.am = s.ras(s.A); s.free_ = s.ras(s.A.buffer(.7), s.bu.buffer(.5), s.wb(.7), *[Point(x, z).buffer(3) for x, z, _ in s.gates], s.V.buffer(.6), s.Vp.buffer(.6), s.RB.buffer(.8), s.yard, s.menu); s.free_[0:9] = s.free_[-9:] = True; s.free_[:, 0:9] = s.free_[:, -9:] = True; s.mw = s.ras(s.W); s.playgrounds(); s.parking(); s.pitches()

    def put(s, kind, x, z, yaw=0., par=0, r=.9, walk=True, mask=None):
        """ставит предмет, если место свободно"""
        if not (s.X0 + 9 < x < s.X1 - 9 and s.Z0 + 9 < z < s.Z1 - 9) or s.hit(s.used if mask is None else mask, x, z, r) or (not walk and s.hit(s.mw, x, z, r)): return False
        s.mark(s.used, x, z, r); s.props.append((x, z, math.atan2(math.sin(yaw), math.cos(yaw)), kind, par)); return True
    def rect(s, x, z, yaw, w, h): c, q = math.cos(yaw), math.sin(yaw); return Polygon([(x + a * c + b * q, z - a * q + b * c) for a, b in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))])
    def rel(s, x, z, yaw, a, b): c, q = math.cos(yaw), math.sin(yaw); return x + a * c + b * q, z - a * q + b * c

    def playgrounds(s):
        m = s.ras(s.court.buffer(-1), s.school.buffer(-2), s.park.buffer(-4)) & ~s.ras(s.lane.buffer(.6), s.W.buffer(.3), s.lots, s.pitch, s.track, s.bazaar); d = distance_transform_edt(m & ~s.used)
        cand = np.argwhere(d > 7.4); cand = cand[np.argsort(-np.minimum(d[cand[:, 0], cand[:, 1]], 15) + np.array([s.r.random() * 4 for _ in range(len(cand))]))]; seen = set(); n = 0
        for j, i in cand:
            c = (i // 90, j // 90)
            if any((c[0] + a, c[1] + b) in seen for a in (0,) for b in (0,)): continue
            x, z = i + s.X0 + .5, j + s.Z0 + .5
            if s.hit(s.used, x, z, 7.2) or any(math.hypot(x - a, z - b) < 88 for a, b in seen_at(seen, c)): continue
            k = s.bt.nearest(Point(x, z)); e = np.array(s.BU[int(k)].minimum_rotated_rectangle.exterior.coords); yaw = math.atan2(-(e[1] - e[0])[1], (e[1] - e[0])[0]); seen.add(c); PADS[c] = (x, z); n += 1; w, h = (12, 8) if d[j, i] < 9 else (15, 10)
            s.pads.append(s.rect(x, z, yaw, w, h)); P = [(SWING, -w * .3, -h * .15, 0), (SLIDE, w * .28, -h * .2, 0), (SANDBOX, -w * .08, h * .22, 0), (CLIMBER, w * .3, h * .24, 0)]
            for kd, a, b, y in P: q = s.rel(x, z, yaw, a, b); s.props.append((*q, yaw + y, kd, s.r.randrange(4)))
            s.mark(s.used, x, z, max(w, h) * .56)
            for a, b, y in ((-w * .25, h / 2 + .9, math.pi), (w * .25, h / 2 + .9, math.pi), (-w * .2, -h / 2 - .9, 0)): q = s.rel(x, z, yaw, a, b); s.props.append((*q, yaw + y, BENCH, 0))
            q = s.rel(x, z, yaw, 0, h / 2 + .9); s.props.append((*q, yaw, BIN, 0))
        s.stat["детских площадок (построено)"] = n; s.pads = unary_union(s.pads) if s.pads else Polygon()

    def parking(s):
        """стоянки из данных: размечаем места и ставим машины"""
        nb = 0; ln = []; ar = s.A.buffer(.25); shapely.prepare(ar); bb = s.bu.buffer(.4); shapely.prepare(bb)
        for g in s.pk:
            for p in polys(g):
                if p.area < 60: continue
                c = np.array(p.minimum_rotated_rectangle.exterior.coords); e = [math.dist(c[k], c[k + 1]) for k in range(2)]; k = 0 if e[0] >= e[1] else 1; L, H = e[k], e[1 - k]; u = (c[k + 1] - c[k]) / L; v = (c[k + 2] - c[k + 1]) / H; o = c[k]; q = p.buffer(-.15); shapely.prepare(q)
                rows, y = [], .4
                if H < 11: rows = [(.3, min(5, H - .6), 1)]
                else:
                    while y + 5 <= H - .2: rows.append((y, 5, 1)); y += 11; (y + 5 <= H - .2) and rows.append((y, 5, -1)); y += 5.15
                for y, dp, face in rows:
                    if dp < 3.8: continue
                    n = int((L - .6) / 2.65); prev = False
                    for i in range(n + 1):
                        a = o + u * (.3 + i * 2.65) + v * y; b = a + v * dp; slot = Polygon([a, a + u * 2.65, b + u * 2.65, b]); ok = i < n and q.contains(slot) and not ar.intersects(slot) and not bb.intersects(slot)
                        if ok or prev: ln.append(LineString([a, b]).buffer(.06, cap_style="flat"))
                        if ok:
                            nb += 1; x, z = (a + b) / 2 + u * 1.32
                            if s.r.random() < .42 and s.X0 + 12 < x < s.X1 - 12 and s.Z0 + 12 < z < s.Z1 - 12: d = v * face * (1 if s.r.random() < .8 else -1); s.cars.append((x, z, math.atan2(-d[0], -d[1])))
                        prev = ok
        s.paint += ln; s.stat["мест на стоянках"] = nb; used = s.ras(s.lots); s.used |= used
        for x, z, y in s.court_cars:
            if not s.hit(s.hard, x, z, 1.2): s.cars.append((x, z, y))
        s.used |= s.ras(s.lane.buffer(.2)); s.stat["машин на стоянках и во дворах"] = len(s.cars)

    def pitches(s):
        for p in s.pit:
            if p.area < 250: continue
            c = np.array(p.minimum_rotated_rectangle.exterior.coords); e = [math.dist(c[k], c[k + 1]) for k in range(2)]; k = 0 if e[0] >= e[1] else 1; L, H = e[k], e[1 - k]; u = (c[k + 1] - c[k]) / L; m = np.array(p.minimum_rotated_rectangle.centroid.coords[0]); yaw = math.atan2(-u[1], u[0]); inn = min(1.2, H * .05); w = LineString([(0, 0), (1, 0)])
            R = lambda a, b, w, h: s.rect(*s.rel(m[0], m[1], yaw, a, b), yaw, w, h).exterior.buffer(.055); s.paint += [g for g in (R(0, 0, L - 2 * inn, H - 2 * inn), LineString([s.rel(m[0], m[1], yaw, 0, -H / 2 + inn), s.rel(m[0], m[1], yaw, 0, H / 2 - inn)]).buffer(.055), Point(*m).buffer(min(9, H * .14)).exterior.buffer(.055))]
            if L > 30: s.paint += [R(sd * (L / 2 - inn - L * .075), 0, L * .15, H * .55) for sd in (-1, 1)]
            for sd in (-1, 1): q = s.rel(m[0], m[1], yaw, sd * (L / 2 - inn - .1), 0); s.hit(s.free_, *q, 1.5) or s.props.append((*q, yaw - sd * math.pi / 2, GOAL if L > 32 else HOOP, min(60, round(min(7.3, max(3, H * .11)) * 8))))
        s.used |= s.ras(s.pitch, s.track, s.hippo.buffer(1).difference(s.hippo.buffer(-18))); s.stat["спортивных площадок"] = len(s.pit)

    def furnish(s):
        r = s.r; side = lambda q, d, off: (q.interpolate(d), off)
        def along(l, d, off):  # точка сбоку от линии: «+» — справа по ходу; направление
            p, q = l.interpolate(max(0, d - .5)), l.interpolate(min(l.length, d + .5)); L = math.dist((p.x, p.y), (q.x, q.y)) or 1; dx, dz = (q.x - p.x) / L, (q.y - p.y) / L; c = l.interpolate(d); return c.x - dz * off, c.y + dx * off, dx, dz
        J = STRtree([Point(p) for p, k in s.junc.values()]) if s.junc else None; jp = [Point(p) for p, k in s.junc.values()]; jd = lambda x, z: jp[int(J.nearest(Point(x, z)))].distance(Point(x, z)); big = [q for q in s.main if q["code"] <= 3]; bt_ = STRtree([q["g"] for q in big]); foot_ = s.ras(*[g.buffer(w / 2 + .2) for g, w in s.foot])
        # остановки: настоящие места, подвинуты вдоль улицы от перекрёстков
        ns = 0; placed = []; pads = []
        for x, z in s.stops:
            if not s.AREA.buffer(-20).contains(Point(x, z)): continue
            for i in sorted(bt_.query(Point(x, z).buffer(45), predicate="intersects"), key=lambda i: big[i]["g"].distance(Point(x, z))):
                q = big[i]; g = q["g"]; d = g.project(Point(x, z)); _, _, dx, dz = along(g, d, 0); c = g.interpolate(d); sd = 1 if q["one"] or (x - c.x) * -dz + (z - c.y) * dx > 0 else -1; done = 0
                for sh in (0, 8, -8, 16, -16, 24, -24, 32, -32, 42, -42, 54, -54, 68, -68, 84, -84):
                    if not 14 < d + sh < g.length - 14: continue
                    ax, az, dx, dz = along(g, d + sh, sd * (q["w"] / 2 + (3.55 if q["code"] <= 2 else 2.75)))
                    if jd(ax, az) < 26 or any(math.hypot(ax - a, az - b) < 24 for a, b in placed): continue
                    fx, fz = dz * sd, -dx * sd; yaw = math.atan2(fx, fz)
                    if any(s.hit(s.free_, *s.rel(ax, az, yaw, t, 0), .9) for t in (-3, -1.5, 0, 1.5, 3)): continue
                    pads.append(s.rect(ax, az, yaw, 7.4, 2.6))
                    s.props.append((ax, az, yaw, STOP, r.randrange(4))); placed.append((ax, az)); [s.mark(s.used, *s.rel(ax, az, yaw, k, 0), 1.3) for k in (-1.8, 0, 1.8)]; b = s.rel(ax, az, yaw, 2.7, .2); s.hit(s.free_, *b, .3) or s.props.append((*b, yaw, BIN, 0)); s.mark(s.used, *b, .6); hx, hz = dx * sd, dz * sd; p = s.rel(ax, az, yaw, -3.1, .9); s.signs.append((p[0], p[1], math.atan2(-hx, -hz), 10)); done = 1; ns += 1
                    e = g.interpolate(d + sh); zz = [(e.x - dz * sd * (q["w"] / 2 - o) + dx * t, e.y + dx * sd * (q["w"] / 2 - o) + dz * t) for t, o in zip(np.arange(-12, 12.1, 2), [.5, 1.5] * 13)]; s.yellow.append(LineString(zz).buffer(.06, cap_style="flat"))
                    if r.random() < .4:
                        kx, kz = s.rel(ax, az, yaw, r.choice([-9, 9]), -1.6); s.put(KIOSK, kx, kz, yaw, r.randrange(8), 2.1)
                    break
                if done: break
        pads = unary_union(pads); s.stat["остановок"] = ns; s.placed = placed; s.plazas = unary_union([s.plazas, pads]); s.ARIK = clean(s.ARIK.difference(pads), 2); s.RIM = s.RIM.difference(pads); s.fences = [f for f in s.fences if not pads.intersects(LineString([f[:2], f[2:4]]))]
        s.bmask = s.ras(s.bu); shapely.prepare(s.AREA)
        # улицы: скамейки, урны, щиты, ограждения, лежачие полицейские
        for q in big:
            g, w, L = q["g"], q["w"], q["g"].length
            for sd in ((1,) if q["one"] else (1, -1)):
                if q["code"] <= 2:
                    d = 30 + r.random() * 30
                    while d < L - 25:
                        x, z, dx, dz = along(g, d, sd * (w / 2 + 3.7)); yaw = math.atan2(dz * sd, -dx * sd)
                        if jd(x, z) > 22 and s.put(BENCH, x, z, yaw, 0, .8): s.put(BIN, *s.rel(x, z, yaw, 1.5, 0), yaw, 0, .3)
                        d += r.uniform(70, 120)
                    d = 90 + r.random() * 120
                    while d < L - 70:
                        x, z, dx, dz = along(g, d, sd * (w / 2 + (5.7 if q["code"] <= 2 else 4.7))); a = math.atan2(-dx * sd, -dz * sd) - sd * .2
                        if jd(x, z) > 45 and not s.hit(s.bmask, x, z, 3.6) and s.put(BOARD, x, z, a, r.randrange(8), .8): s.stat["рекламных щитов"] += 1; d += r.uniform(330, 520)
                        else: d += 22
                    d = 12
                    while d < L - 30:  # живая изгородь между арыком и газоном
                        n = r.uniform(14, 34)
                        if r.random() < .5:
                            l = LineString([along(g, min(L, d + t), sd * (w / 2 + 6.1))[:2] for t in np.arange(0, n + .1, 4)]); 
                            if jd(*l.centroid.coords[0]) > 32 and not any(s.hit(s.used, x, z, .8) or s.hit(foot_, x, z, 1.2) for x, z in shapely.get_coordinates(shapely.segmentize(l, 1.2))): s.wall(l, F_HEDGE, r.choice([8, 9, 10]), r.randrange(8)); [s.mark(s.used, x, z, .7) for x, z in shapely.get_coordinates(shapely.segmentize(l, 1.2))]; s.stat["живых изгородей"] += 1
                        d += n + r.uniform(6, 24)
                if q["code"] == 0:
                    for base in (0, L):
                        for t in np.arange(16, 48, 2.5):
                            d = t if base == 0 else L - t
                            if not 14 < d < L - 14: continue
                            x, z, dx, dz = along(g, d, sd * (w / 2 + .62))
                            if any(s.hit(s.am, x + dx * t, z + dz * t, .45) for t in (-1.2, 0, 1.2)): continue
                            if jd(x, z) < 26 or any(math.hypot(x - a, z - b) < 16 for a, b in placed) or s.hit(foot_, x, z, 2.2): continue
                            s.props.append((x, z, math.atan2(-dz, dx), RAILING, 0)); s.stat["секций ограждений"] += 1
        kids = STRtree([p.buffer(0) for p in polys(s.school)] + [p.buffer(0) for p in polys(s.park)]); kp = polys(s.school) + polys(s.park); nb = 0
        for q in s.main:
            if q["code"] != 4 or q["g"].length < 70 or q["one"]: continue
            c = q["g"].interpolate(.5, normalized=True)
            if not s.AREA.buffer(-40).contains(c) or not (len(kids.query(c.buffer(45), predicate="intersects")) or r.random() < .12): continue
            x, z, dx, dz = along(q["g"], q["g"].length / 2, 0)
            if jd(x, z) < 20: continue
            s.props.append((x, z, math.atan2(-dz, dx) + math.pi / 2, BUMP, round(q["w"] * 8))); nb += 1
            for sd in (1, -1): p = along(q["g"], q["g"].length / 2 - sd * 14, sd * (q["w"] / 2 + .7)); s.signs.append((p[0], p[1], math.atan2(-dx * sd, -dz * sd), 13))
        s.stat["лежачих полицейских"] = nb
        # парки: скамейки, фонари, клумбы, изгороди вдоль дорожек
        s.parkall = unary_union([s.un([q for q in s.land if q["subtype"] in ("park", "horticulture") and "Poly" in q["g"].geom_type and q["g"].intersects(s.AREA)], 1), s.park, s.alley, s.hippo.buffer(-17)]).difference(unary_union([s.PR])); shapely.prepare(s.parkall); fl = []
        for g, w in s.foot:
            for l in lines(g.intersection(s.parkall)) if g.intersects(s.parkall) else []:
                d = r.uniform(5, 14); k = 0
                while d < l.length - 3:
                    sd = 1 if k % 2 else -1; x, z, dx, dz = along(l, d, sd * (w / 2 + .75)); yaw = math.atan2(dz * sd, -dx * sd)
                    if k % 5 == 2: s.hit(s.used, x, z, .5) or (s.lamps.append((x, z, math.atan2(-dx * sd, dz * sd), 0)), s.mark(s.used, x, z, .6))
                    elif r.random() < .22:
                        q = s.rel(x, z, yaw, 0, -.6); f = s.rect(*q, yaw, 5, 1.6)
                        if not s.hit(s.used, *q, 2.6) and not s.hit(s.mw, *q, .9): fl.append(f); s.mark(s.used, *q, 2.2)
                    elif s.put(BENCH, x, z, yaw, 0, .7): r.random() < .6 and s.put(BIN, *s.rel(x, z, yaw, 1.45, 0), yaw, 0, .3)
                    d += r.uniform(9, 14); k += 1
                if l.length > 26 and r.random() < .3:
                    for sd in (1, -1):
                        h = [along(l, t, sd * (w / 2 + 1.75))[:2] for t in np.arange(4, l.length - 3, 3)]
                        if len(h) > 3 and not any(s.hit(s.used, x, z, .8) or s.hit(s.mw, x, z, .5) for x, z in h): s.wall(LineString(h), F_HEDGE, r.choice([6, 7, 8]), r.randrange(8)); [s.mark(s.used, x, z, .7) for x, z in h]
        fl = unary_union(fl) if fl else Polygon(); s.stat["клумб (построено)"] = len(polys(fl)); s.flowers = unary_union([s.beds, fl])
        for p in polys(s.Vp):  # струи фонтанов
            js = [j for j in s.jets if p.buffer(1).contains(j)][:9] or ([p.representative_point()] if p.area < 900 and p.within(s.parkall.buffer(30)) else [])
            for j in js: s.bu.contains(j) or not s.AREA.buffer(-3).contains(j) or s.props.append((j.x, j.y, 0, JET, min(40, max(8, round(math.sqrt(p.area) * 3)))))
        s.say("улицы и парки")
        # дворы: мусорные баки, сушилки, гаражи, столы
        ct = s.ras(s.court.buffer(-.5)) & ~s.used & ~s.mw; dA = distance_transform_edt(~s.ras(s.A, s.lane)); free = distance_transform_edt(~s.used & ct); js, is_ = np.nonzero((free > 2.6)); idx = r.sample(range(len(js)), min(len(js), 150000)); last = defaultdict(list)
        want = [(GARAGE, 170, 0, 3.4), (DUMP, 135, 0, 2.6), (DRYER, 85, 1, 2.2), (TABLE, 80, 1, 1.8), (TOPCHAN, 150, 1, 1.7), (BENCH, 26, 1, .9)]; from collections import Counter; cn = Counter()
        for k in idx:
            i, j = is_[k], js[k]; x, z = i + s.X0 + .5, j + s.Z0 + .5; near = dA[j, i]
            for kd, gap, inn, rad in want:
                if (inn and near < 5) or (not inn and not 2.6 < near < 7): continue
                c = (x // gap, z // gap); 
                if any(math.hypot(x - a, z - b) < gap for u in (-1, 0, 1) for v in (-1, 0, 1) for a, b in last[(kd, c[0] + u, c[1] + v)]): continue
                bi = int(s.bt.nearest(Point(x, z)))
                if kd == DUMP and s.BU[bi].distance(Point(x, z)) < 10: continue  # баки — не у подъезда
                e = np.array(s.BU[bi].minimum_rotated_rectangle.exterior.coords); yaw = math.atan2(-(e[1] - e[0])[1], (e[1] - e[0])[0])
                if kd == GARAGE:  # ряд гаражей
                    n = 0
                    for t in range(7):
                        q = s.rel(x, z, yaw, t * 3.25, 0)
                        if s.hit(s.used, *q, 3.1 if t == 0 else 1.5) or not s.at(ct, *q) or not s.at(ct, *s.rel(*q, yaw, 0, 2.6)) or s.hit(s.used, *s.rel(*q, yaw, 0, 2.6), .9) or s.hit(s.used, *s.rel(*q, yaw, 0, -2.6), .9): break
                        n += 1
                    if n < 3: continue
                    for t in range(n): q = s.rel(x, z, yaw, t * 3.25, 0); s.props.append((*q, yaw, GARAGE, r.randrange(8)))
                    for t in range(n): [s.mark(s.used, *s.rel(x, z, yaw, t * 3.25, b), 1.9) for b in (-2, 0, 2)]
                    cn[kd] += n
                elif not s.put(kd, x, z, yaw + (math.pi if r.random() < .5 else 0), r.randrange(4), rad, walk=False): continue
                else: cn[kd] += 1
                last[(kd, *c)].append((x, z)); break
        s.stat.update({"гаражей (построено)": cn[GARAGE], "мусорных площадок (построено)": cn[DUMP], "сушилок (построено)": cn[DRYER]}); s.say("дворы обставлены")
        # участки: навес с виноградом, тапчан, тандыр
        s.pmask = s.ras(s.PR.buffer(-.7)) & ~s.used
        for i, p in s.par:
            b = p.bounds
            for kd, pr, rad in ((VINE, .55, 2.0), (TOPCHAN, .3, 1.5), (TANDOOR, .16, .8)):
                if r.random() > pr: continue
                for _ in range(7):
                    x, z = r.uniform(b[0], b[2]), r.uniform(b[1], b[3])
                    if s.at(s.pmask, x, z) and p.contains(Point(x, z)):
                        e = np.array(s.BU[i].minimum_rotated_rectangle.exterior.coords); yaw = math.atan2(-(e[1] - e[0])[1], (e[1] - e[0])[0])
                        if s.put(kd, x, z, yaw + r.randrange(4) * math.pi / 2, r.randrange(4), rad): s.stat[{VINE: "виноградных навесов", TOPCHAN: "тапчанов", TANDOOR: "тандыров"}[kd]] += 1; break
        # рынки: ряды под навесами
        for i in s.mk:
            e = np.array(shapely.geometry.polygon.orient(s.BU[i]).exterior.coords)
            for a, b in zip(e, e[1:]):
                L = math.dist(a, b)
                if L < 9: continue
                u = (b - a) / L; nn = np.array([u[1], -u[0]]); d = 3
                while d < L - 3:
                    for off in (3.6, 9.4):
                        x, z = a + u * d + nn * off; yaw = math.atan2(nn[0], nn[1]); r.random() < (.75 if math.hypot(a[0] - 1985, a[1] + 1265) < 260 or math.hypot(a[0] + 925, a[1] - 800) < 90 else .22) and s.put(STALL if r.random() < .85 else UMBRELLA, x, z, yaw if off < 5 else yaw + math.pi, r.randrange(8), 1.4, walk=False) and s.stat.__setitem__("прилавков (построено)", s.stat["прилавков (построено)"] + 1)
                    d += 3.4
        # кладбище
        gm = s.ras(s.graves.buffer(-3)) & ~s.used & ~s.mw; js, is_ = np.nonzero(gm)
        for _ in range(int(s.graves.area / 95)):
            k = r.randrange(len(js)); s.put(GRAVE, is_[k] + s.X0 + .5, js[k] + s.Z0 + .5, .35 + r.uniform(-.06, .06), r.randrange(4), .9, walk=False)
        # камни по берегу реки
        in9 = s.AREA.buffer(-9); a2 = s.A.buffer(2); shapely.prepare(a2); s.BANK = clean(unary_union([p for p in polys(s.Vr) if p.area > 6000 and p.buffer(-9).area > 0]).buffer(0)); inn = s.BANK.buffer(-3.4); 
        for l in lines(edge(s.BANK.buffer(-2.6))) + lines(edge(inn)):
            d = 0
            while d < l.length: p = l.interpolate(d); in9.contains(p) and not a2.contains(p) and s.props.append((p.x, p.y, r.uniform(-3, 3), ROCK, r.randrange(5, 22))); d += r.uniform(3.5, 9)
        s.BANK = clean(s.BANK.difference(inn).difference(s.deck.buffer(4)), 1)
        # железная дорога: шпалы кусками по 4 м, вагоны на тупиках
        ar = s.A.buffer(.6); shapely.prepare(ar); s.sleep = 0
        for l in s.rails:
            for k in range(int(l.length / 4)):
                p, q = l.interpolate(k * 4), l.interpolate(k * 4 + 4); m = ((p.x + q.x) / 2, (p.y + q.y) / 2)
                if not ar.intersects(LineString([p, q])) and not s.yard.buffer(2).contains(Point(m)) and s.AREA.buffer(-3).contains(Point(m)): s.props.append((*m, math.atan2(-(q.y - p.y), q.x - p.x), SLEEPER, 0)); s.sleep += 1
        near_st = [l for l in s.rails if 60 < l.length < 900 and l.distance(Point(1900, 2000)) < 900]
        for l in near_st[:9]:
            d = l.length * .3; n = 0
            while d < l.length - 20 and n < 5:
                p, q = l.interpolate(d - 5), l.interpolate(d + 5); m = ((p.x + q.x) / 2, (p.y + q.y) / 2)
                if not ar.intersects(Point(m).buffer(9)) and not s.bu.intersects(Point(m).buffer(1.6)) and s.AREA.buffer(-12).contains(Point(m)) and not any(k == WAGON and math.hypot(a - m[0], b - m[1]) < 4 for a, b, _, k, _ in s.props[-60:]): s.props.append((*m, math.atan2(-(q.y - p.y), q.x - p.x), WAGON, r.randrange(4))); s.mark(s.used, *m, 6); n += 1
                d += 14.6
        s.perimeters()

    def perimeters(s):
        """заборы: из данных (barrier) и по границам участков заводов, школ, больниц, кладбища, вдоль путей"""
        gap = unary_union([s.A.buffer(1), s.W.buffer(.4), s.bu.buffer(.3), s.V.buffer(.8), s.Vp.buffer(1), s.RB.buffer(.9), s.yard.buffer(1), s.menu, s.ARIK.buffer(.2)] + [g.buffer(w / 2 + .6) for g, w in s.foot]); Tl = {}; tiles(gap.intersection(s.AREA), (s.X0, s.Z0, s.X1, s.Z1), 100, Tl)
        def cut(g):  # вычесть проходы: только из соседних клеток, иначе долго
            if g.is_empty: return g
            b = g.bounds; return g.difference(unary_union([Tl[k] for k in ((s.X0 + a * 100, s.Z0 + c * 100) for a in range(int((b[0] - s.X0) // 100), int((b[2] - s.X0) // 100) + 1) for c in range(int((b[1] - s.Z0) // 100), int((b[3] - s.Z0) // 100) + 1)) if k in Tl]))
        def go(g, kind, h, own=1, minl=3):
            g = cut(g); g = shapely.ops.linemerge(g) if g.geom_type == "MultiLineString" else g
            for l in lines(g.intersection(s.AREA.buffer(-6)) if not g.is_empty else g):
                if l.length < minl: continue
                s.stat["заборов по данным, м" if own else "заборов построено по границам, м"] += round(l.length)
                if kind == BARS:
                    for q in lines(l.simplify(.4)):
                        n = max(1, round(q.length / 2.5))
                        for k in range(n):
                            a, b = q.interpolate(k / n, normalized=True), q.interpolate((k + 1) / n, normalized=True); m = ((a.x + b.x) / 2, (a.y + b.y) / 2); s.props.append((*m, math.atan2(-(b.y - a.y), b.x - a.x), BARS, 0))
                else: s.wall(l, kind, h, s.r.randrange(8), .4)
        bar = [q for q in s.infra if q["class"] in ("wall", "fence") and q["g"].intersects(s.AREA) and q["g"].geom_type != "Point"]
        for q in bar:
            for l in lines(q["g"] if "Line" in q["g"].geom_type else q["g"].boundary): go(l.difference(s.PR.buffer(.6)), F_PLASTER if q["class"] == "wall" else BARS, 20)
        nop = unary_union([s.PR.buffer(1.6), s.wb(1.4)] + [q["g"].buffer(3) if "Line" in q["g"].geom_type else q["g"].boundary.buffer(3) for q in bar])  # где забор уже есть
        for rows, kind, h in ((s.lu("industrial"), F_PANEL, 23), ([q for q in s.infra if q["class"] in ("plant", "substation") and "Poly" in q["g"].geom_type and q["g"].intersects(s.AREA)], F_PANEL, 23), (s.lu("military"), F_PANEL, 24), (s.lu("school", "kindergarten", "hospital"), BARS, 0), (s.lu("cemetery"), F_CLAY, 15), (s.lu("construction"), F_SHEET, 21), (s.lu("zoo"), F_PLASTER, 20)):
            for q in rows:
                for p in polys(q["g"].buffer(-.8)): go(p.exterior.simplify(.4).difference(nop), kind, h, 0)
        go(edge(unary_union([s.RB.buffer(5).buffer(2).buffer(-2)])).simplify(.6).difference(unary_union([nop, s.A.buffer(5), s.inst])), F_PANEL, 20, 0, 12)
        go(s.hippo.buffer(-17).exterior.simplify(.5), BARS, 0, 0); s.say("заборы участков", len(s.fences))
        ls = shapely.linestrings(np.array([[f[:2], f[2:4]] for f in s.fences])); shapely.prepare(s.A); s.fences = [f for f, q in zip(s.fences, shapely.intersects(s.A, ls)) if not q]; n = len(s.lamps); ain = s.A.buffer(-.15); shapely.prepare(ain); vv = s.V; fz = unary_union([s.wb(.45)] + [Point(x, z).buffer(2) for x, z, _ in s.gates]); shapely.prepare(fz); s.lamps = [l for l in s.lamps if not fz.contains(Point(l[:2]))]; s.lamps = [l for l in s.lamps if not s.at(s.free_, l[0], l[1]) or not any(g.distance(Point(l[:2])) < .7 for g in [s.BU[int(s.bt.nearest(Point(l[:2])))], s.V]) and not ain.contains(Point(l[:2]))]; s.stat["фонарей снято (стены, асфальт, вода)"] = n - len(s.lamps)
        b = s.AREA.buffer(-5, join_style="mitre").exterior; k0 = len(s.fences); s.wall(b.difference(unary_union([s.A.buffer(.6), s.V.buffer(.4), s.bu.buffer(.2), s.wb(.4)])), F_PANEL, 24, 0); s.stat["забор по краю карты, секций"] = len(s.fences) - k0

    def plant(s):
        """деревья: породы и густота по назначению земли"""
        r = s.r; block = s.used | s.ras(s.A.buffer(1.2), s.bu.buffer(2.3), s.lots, s.pitch, s.track, s.ring, s.lane.buffer(.5), s.pads.buffer(.8), s.RB.buffer(2.4), s.V.buffer(1), s.Vp.buffer(1.2), s.wb(.9), s.ARIK.buffer(.5), s.flowers); wk = s.mw; taken = {}
        def ok(x, z, gap):
            c = (int(x // 4), int(z // 4)); n = max(1, math.ceil(gap / 4))
            return not any(math.hypot(a - x, b - z) < gap for i in range(-n, n + 1) for j in range(-n, n + 1) for a, b in taken.get((c[0] + i, c[1] + j), ()))
        def add(x, z, kind, sc, gap): taken.setdefault((int(x // 4), int(z // 4)), []).append((x, z)); s.trees.append((x, z, kind, sc))
        hard = s.ras(s.A.buffer(.6), s.lots, s.pitch, s.track, s.ring, s.lane, s.pads, s.RB.buffer(1.5), s.ARIK, s.flowers, s.Vp.buffer(.5)); post = s.ras(*[Point(x, z).buffer(1.5) for x, z, *_ in s.lamps]); bd = distance_transform_edt(~s.ras(s.bu)); pr = np.zeros(s.shp, bool)
        rad = {STOP: 3.2, KIOSK: 2.8, BOARD: 4, GARAGE: 3.4, DUMP: 2.6, WAGON: 6, STALL: 1.8, VINE: 2.2, TOPCHAN: 1.6}
        for x, z, _, k, _ in s.props: k in rad and s.mark(pr, x, z, rad[k])
        n0 = len(s.old)
        zone = unary_union([s.yard.buffer(2)] + [Point(p).buffer(27) for p in s.fuel] + [s.wb(.75)] + [Point(x, z).buffer(2.4) for x, z, _ in s.gates] + ([Point(340.3, -493.2).buffer(12)] if bt.REG["name"] == "Душанбе" else [])); shapely.prepare(zone); far = lambda x, z, k: k not in (0, 4) or bd[min(s.shp[0] - 1, int(z - s.Z0)), min(s.shp[1] - 1, int(x - s.X0))] >= 3.6  # крупное дерево не ближе трёх метров к стене
        for x, z, k, sc in s.old:  # прежние деревья вдоль улиц и в парках остаются, кроме стоящих в стене, на стоянке, в фонаре
            if k == 2 and s.hit(s.mw, x, z, 2.6): k, sc = 1, sc * .62  # сосна у тротуара свисала ветвями на прохожих — там тополь
            if zone.contains(Point(x, z)) or not far(x, z, k) or s.at(hard, x, z) or s.at(post, x, z) or s.at(pr, x, z) or bd[min(s.shp[0] - 1, int(z - s.Z0)), min(s.shp[1] - 1, int(x - s.X0))] < (3.2 if k in (0, 4) else 2.4): continue
            add(x, z, k, sc, 4)
        s.stat["прежних деревьев осталось"] = len(s.trees); s.stat["прежних деревьев было"] = n0
        def fill(g, per, kinds, gap, mask=None, on_walk=False):
            m = s.ras(g) & ~block & ~post & ~pr
            if not on_walk: m &= ~wk
            js, is_ = np.nonzero(m)
            if not len(js): return
            for _ in range(int(len(js) / per)):
                k = r.randrange(len(js)); x, z = is_[k] + s.X0 + r.random(), js[k] + s.Z0 + r.random(); kd, lo, hi = r.choices([q[:3] for q in kinds], [q[3] for q in kinds])[0]
                if ok(x, z, gap if kd < 5 else 1.6) and far(x, z, kd): add(x, z, kd, r.uniform(lo, hi), gap)
        CH, CH2, PO, PI, MU, FR, TU, BS = (0, .7, 1.05, 3), (4, .7, 1.1, 3), (1, .6, 1.0, 1.2), (2, .55, 1.1, 1.6), (3, .6, .9, 3), (3, .36, .52, 3), (1, .2, .34, 2), (5, .7, 1.3, 2.5); w = lambda t, k: (*t[:3], k)
        for g, wd in s.foot:  # аллеи в парках: ряд чинар и туй по обе стороны дорожки
            for l in lines(g.intersection(s.parkall)) if g.intersects(s.parkall) else []:
                if l.length < 14: continue
                kd = r.choice([CH, CH2, MU, TU, PO]); st = 5 if kd is TU else 9.5
                for sd in (-1, 1):
                    for q in lines(l.offset_curve(sd * (wd / 2 + 2.7))):
                        d = r.random() * 4
                        while d < q.length:
                            p = q.interpolate(d); x, z = p.x, p.y; d += st * r.uniform(.85, 1.2)
                            if not s.at(block, x, z) and not s.at(wk, x, z) and not s.at(post, x, z) and not s.at(pr, x, z) and ok(x, z, 3.2 if kd is TU else 6) and far(x, z, kd[0]): add(x, z, kd[0], r.uniform(*kd[1:3]), 5)
        s.say("аллеи", len(s.trees))
        fill(s.parkall, 190, [CH, CH2, PO, PI, MU, w(TU, 1), w(FR, 1.2), BS], 6.5); fill(s.school, 170, [w(MU, 3), PO, PI, CH2, w(FR, 1.5), TU, BS], 6); fill(s.campus, 170, [CH, CH2, MU, PI, TU, BS], 6.5)
        fill(s.court, 125, [w(MU, 3), CH2, w(FR, 3), w(PO, .7), w(TU, 1), w(PI, .5), BS], 5.2); fill(s.shopz.difference(s.PR), 320, [MU, CH2, TU, BS], 6); fill(s.works, 520, [PO, MU, CH2], 7); fill(s.graves, 260, [TU, MU, PI, BS], 5)
        fill(s.infield, 1500, [MU, BS], 9)
        for i, p in s.par:
            b = p.bounds; n = 2 + (p.area > 110) + (p.area > 220) + (p.area > 360)
            for _ in range(n * 14):
                if n <= 0: break
                x, z = r.uniform(b[0], b[2]), r.uniform(b[1], b[3])
                if s.at(block, x, z) or s.at(pr, x, z) or not s.at(s.pmask, x, z) or not p.contains(Point(x, z)) or not ok(x, z, 2.7): continue
                kd = r.choices([FR, MU, PO, TU, PI], [64, 16, 6, 8, 3])[0]; add(x, z, kd[0], r.uniform(kd[1], kd[2]) * (.8 if kd is MU else 1), 3); n -= 1
                if r.random() < .3 and ok(x + 1.8, z, 1) and s.at(s.pmask, x + 1.8, z): add(x + 1.8, z, 5, r.uniform(.6, 1.1), 1)
        rest = s.AREA.buffer(-8).difference(unary_union([s.parkall, s.school, s.campus, s.court, s.works, s.graves, s.PR, s.hippo, s.menu, s.yard.buffer(3), s.green])); fill(rest, 700, [w(MU, 3), (3, .3, .55, 3), PO, (5, .8, 1.5, 6)], 7); fill(s.green.difference(s.parkall), 420, [CH2, MU, PO, BS], 8)
        near = clean(s.Vr.buffer(9).difference(s.Vr.buffer(1.5))); fill(near, 150, [(3, .4, .8, 3), PO, (5, .9, 1.6, 5)], 5); s.bd = bd; big = np.array([t[2] in (0, 4) for t in s.trees]); hit = np.zeros(len(s.trees), bool); bi = np.flatnonzero(big); hit[bi[s.bt.query(shapely.buffer(shapely.points([s.trees[i][:2] for i in bi]), 3), predicate="intersects")[0]]] = True; s.trees = [t for t, h in zip(s.trees, hit) if not h]
        wt, gt = STRtree(np.array(s.wl.geoms, object)), STRtree(shapely.points([g[:2] for g in s.gates]))  # последняя точная проверка: растр мог ошибиться на полметра
        def free(l, r, g, h=0):  # не в стене, не в воротах, не в доме, не на асфальте
            q = shapely.points([t[:2] for t in l]); bad = np.zeros(len(l), bool); bad[wt.query(shapely.buffer(q, r), predicate="intersects")[0]] = True; bad[gt.query(shapely.buffer(q, g), predicate="intersects")[0]] = True; bad[s.bt.query(shapely.buffer(q, h + .01), predicate="intersects")[0]] = True; bad |= shapely.intersects_xy(s.A, shapely.get_x(q), shapely.get_y(q)); return [t for t, b in zip(l, bad) if not b]
        s.trees, s.lamps, s.signs = free(s.trees, .5, 1.8, .4), free(s.lamps, .4, 1.8, .7), free(s.signs, .3, 1.6, .3); s.props = [q for k in range(30) for l in [[q for q in s.props if q[3] == k]] if l for q in (free(l, .3, 1.6) if k in (BENCH, BIN, STOP, KIOSK, TABLE, STALL) else l)]
        on = lambda q: shapely.intersects_xy(s.A, q[0], q[1]) or (q[3] == RAILING and any(shapely.intersects_xy(s.A, q[0] + math.cos(q[2]) * e, q[1] - math.sin(q[2]) * e) for e in (-1.2, 1.2))); shapely.prepare(s.A); s.props = [q for q in s.props if q[3] == BUMP or not on(q)]; s.stat["деревьев и кустов"] = len(s.trees); s.stat["из них кустов"] = sum(1 for t in s.trees if t[2] == 5); s.say("деревья", len(s.trees))

    def layers(s):
        """список (слой, высота, фигура): верхние закрывают нижние; остаток — сухая трава"""
        return [(LOT, UP, s.yard), (WATER, -.15, s.ARIK), (CONC, UP, s.RIM), (WALK, UP, s.menu.difference(s.green)), (BALLAST, UP, s.RB), (FLOWER, UP + .1, s.flowers), (RUBBER, UP, s.pads), (PITCH, UP, s.pitch), (RUBBER, UP, s.track), (LOT, UP, s.lots), (LOT, UP, s.lane), (CONC, UP, s.apron), (SAND, UP, s.ring), (WALK, UP, s.plazas), (LOT, UP, s.bazaar), (GRASS, UP, unary_union([s.green, s.park])), (CONC, UP, s.works), (DIRT, UP, s.build_), (WALK, UP, s.schoolpave()), (GRASS, UP, unary_union([s.infield, s.school, s.campus])), (DRY, UP, s.graves), (GARDEN, UP, s.PR), (GRASS, UP, s.alley), (COURT, UP, s.court), (LOT, UP, s.shopz), (FIELD, UP, s.crop)]
    def schoolpave(s): return clean(unary_union([p.buffer(6.5, quad_segs=2) for i, p in enumerate(s.BU) if s.inst_b[i] and p.area > 150]).intersection(unary_union([s.school, s.campus])))


PADS = {}
def seen_at(seen, c): return [PADS[k] for a in (-1, 0, 1) for b in (-1, 0, 1) for k in ((c[0] + a, c[1] + b),) if k in seen]
