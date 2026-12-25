"""Участок проспекта Рудаки у парламента: земля, дороги, дома, памятники, расстановка деревьев и мелочей.
Контуры, оси дорог, этажность — с карты (OpenStreetMap, Overture); фасады, плитка, скамейки придуманы. python street.py <куда>"""
import json, math, struct, sys
from pathlib import Path
import numpy as np
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from build import Batch
from cut import cut, tile, Land, D, X0, Z0, TILE
from facade import PASTEL, Wall, classic, panel, shops, tower
from glb import Glb
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True); CX, CZ = 800, -40; R = (676, -340, 1046, 262); d = cut(*R); A = box(R[0] - CX, R[1] - CZ, R[2] - CX, R[3] - CZ); land = Land(); rnd = np.random.default_rng(7)
L = lambda p: [(q[0] - CX, q[1] - CZ) for q in p]
# наклон местности — одна плоскость: настоящий средний уклон без мелких бугров
gx, gz = np.meshgrid(np.linspace(R[0], R[2], 16), np.linspace(R[1], R[3], 24)); hh = np.array([land(x, z) for x, z in zip(gx.ravel(), gz.ravel())]); M = np.c_[gx.ravel() - CX, gz.ravel() - CZ, np.ones(gx.size)]; (ka, kb, k0), *_ = np.linalg.lstsq(M, hh, rcond=None); print("уклон", round(ka * 100, 2), round(kb * 100, 2), "% отклонение", np.abs(M @ [ka, kb, k0] - hh).max().round(2), "м"); lift = lambda x, z: ka * x + kb * z
B, F, O = Batch(), Batch(), Batch(12)  # земля и стены; мелочи домов (видны вблизи); невидимые препятствия
# ---------- дороги ----------
main = [r for r in d["roads"] if r["code"] < 5 and len(r["p"]) > 1]; yard = [r for r in d["roads"] if r["code"] >= 5 and len(r["p"]) > 1]
lines = [LineString(L(r["p"])) for r in main]; road = unary_union([l.buffer(r["w"] / 2 + .15, cap_style="flat", join_style="round") for l, r in zip(lines, main)] + [Point(l.coords[k]).buffer(r["w"] / 2, 12) for l, r in zip(lines, main) for k in (0, -1)]); road = road.buffer(5).buffer(-5).buffer(-.6).buffer(.6).simplify(.04).intersection(A)
drive = unary_union([LineString(L(r["p"])).buffer(r["w"] / 2, cap_style="round") for r in yard]).buffer(2).buffer(-2).simplify(.05).intersection(A)
houses = [Polygon(L(h["p"])).buffer(0) for h in d["houses"]]; LM = json.loads((D / "landmarks/index.json").read_text()); own = [(o[0] - CX, o[1] - CZ) for l in LM.values() for o in l.get("own", [])]
keep = [(p, h) for p, h in zip(houses, d["houses"]) if p.geom_type == "Polygon" and not any(p.contains(Point(o)) for o in own)]; parl = next(p for p in houses if any(p.contains(Point(o)) for o in own)); block = unary_union([parl.buffer(6)] + [p for p, _ in keep if p.area > 90])
keep = [(p, h) for p, h in keep if p.area > 45 and p.intersects(A) and not p.intersects(parl.buffer(22)) and not p.intersects(road)]; built = unary_union([p for p, _ in keep] + [parl])
drive = drive.difference(road).difference(built.buffer(.4))
walk = unary_union([LineString(L(f["p"])).buffer(f["w"] / 2 + .4) for f in d["foot"] if len(f["p"]) > 1]).intersection(A).difference(road).difference(built)
strip = road.buffer(6.2).intersection(A).difference(road).difference(built); som = Point(750 - CX, 103 - CZ).buffer(27, 32).difference(road)
green = unary_union([Polygon(L(g["p"][0]), [L(q) for q in g["p"][1:]]).buffer(0) for g in d["green"]]).intersection(A)
beds = green.difference(unary_union([walk, strip.buffer(.3), drive.buffer(.5), som, built.buffer(1.5), road.buffer(4.6)])).buffer(-.4).buffer(.4)
extra = A.difference(unary_union([road.buffer(9), walk.buffer(1.5), drive.buffer(2), built.buffer(5), som.buffer(2), green])).buffer(-3).buffer(3); beds = unary_union([beds, extra.intersection(box(-124, -300, 246, 300))]).buffer(0)
rest = A.difference(unary_union([road.buffer(.28), drive, beds])).difference(built.buffer(-.3)); slab = unary_union([strip, som]).buffer(.02).intersection(rest); brick = rest.difference(slab)
B.flat("asphalt", road, 0, (1, 1, 1), 1 / 6); B.flat("asphalt", drive, .13, (1.08, 1.06, 1.03), 1 / 6); B.flat("paving", slab, .15, (1, 1, 1), 1 / 3); B.flat("tile", brick, .15, (1, 1, 1), 1 / 1.6); B.flat("lawn", beds, .17, (.82, .8, .84), 1 / 2)
curb = road.buffer(.28).intersection(A).difference(road); B.flat("granite", curb, .155, (1.05, 1.04, 1.02)); B.edge("granite", road, 0, .155, (.95, .94, .92), out=False)
rim = beds.difference(beds.buffer(-.12)); B.flat("granite", rim, .27, (1.1, 1.08, 1.05)); B.edge("granite", beds, .1, .27, (1, 1, .98)); B.edge("granite", beds.buffer(-.12), .15, .27, (1, 1, .98), out=False)
# ---------- разметка ----------
LANES = {1: (2, 0), 2: (4, 0), 3: (6, 0), 4: (1, 1), 5: (2, 1), 6: (3, 1)}
def stripe(l, off, w, on=0, gap=0):
    q = l.parallel_offset(abs(off), "left" if off > 0 else "right") if off else l
    if q.is_empty or q.geom_type != "LineString": return
    q = [q] if not on else [LineString([q.interpolate(a), q.interpolate(min(a + on, q.length))]) for a in np.arange(gap / 2, q.length - 1, on + gap)]
    for s in q: B.flat("marking", s.buffer(w / 2, cap_style="flat").intersection(road), .012, (1, 1, 1), .5)
for l, r in zip(lines, main):
    n, one = LANES.get(r["mt"], (0, 0)); w = 3.5
    if not n: continue
    [stripe(l, (i - n / 2) * w, .12, 3, 6) for i in range(1, n) if one or i != n // 2]
    if not one: [stripe(l, k, .12) for k in ((-.13, .13) if n > 2 else (0,))]
    [stripe(l, k * (r["w"] / 2 - .45), .12) for k in (-1, 1)]
zebra, lights, lamps, stops = [], [], [], []
for i in range((R[0] - X0) // TILE, (R[2] - X0) // TILE + 1):
    for j in range((R[1] - Z0) // TILE, (R[3] - Z0) // TILE + 1):
        a, _ = tile(i, j); ox, oz = X0 + i * TILE - CX, Z0 + j * TILE - CZ; inside = lambda x, z: A.contains(Point(x, z))
        for m in a.get("m", np.zeros(0)).reshape(-1, 7): x, z = ox + m[0] * .1, oz + m[1] * .1; inside(x, z) and zebra.append((x, z, m[3] / 1e4, m[4] * .1, m[5] * .1, int(m[6])))
        for m in a.get("l", np.zeros(0)).reshape(-1, 7): x, z = ox + m[0] * .1, oz + m[1] * .1; inside(x, z) and lights.append((x, z, m[2] / 1e4, int(m[3]), ox + m[4] * .1, oz + m[5] * .1, m[6] * .1))
        for m in a.get("p", np.zeros(0)).reshape(-1, 4): x, z = ox + m[0] * .1, oz + m[1] * .1; inside(x, z) and (lamps if m[3] == 0 else stops if m[3] == 1 else []).append((x, z, m[2] / 1e4))
def band(x, z, ang, ln, wd): u, v = np.array([math.cos(ang), math.sin(ang)]), np.array([-math.sin(ang), math.cos(ang)]); c = np.array([x, z]); return Polygon([c - u * ln / 2 - v * wd / 2, c + u * ln / 2 - v * wd / 2, c + u * ln / 2 + v * wd / 2, c - u * ln / 2 + v * wd / 2])
def cross(x, z, ang, ln, wd):
    n = int(ln // 1.); u = np.array([math.cos(ang), math.sin(ang)])
    for k in range(n): c = np.array([x, z]) + u * (k + .5 - n / 2) * (ln / n); B.flat("marking", band(*c, ang, .5, wd).intersection(road), .014, (1, 1, 1), .5)
done = []
for x, z, ang, ln, wd, kind in zebra:
    if kind == 0 and all(math.hypot(x - q[0], z - q[1]) > 9 for q in done): cross(x, z, ang, ln, wd); done.append((x, z))
for x, z, ang, ln, wd, kind in zebra:
    if kind == 1:
        B.flat("marking", band(x, z, ang, ln, .4).intersection(road), .013, (1, 1, 1), .5); q = (x + math.sin(ang) * 3.4, z - math.cos(ang) * 3.4)
        if all(math.hypot(q[0] - p[0], q[1] - p[1]) > 9 for p in done): cross(*q, ang, ln, 4.); done.append(q)
# ---------- дома ----------
solid = []; NB = 0
def walls(p): q = np.array(orient(p.simplify(.25), -1).exterior.coords); return [(a, b) for a, b in zip(q[:-1], q[1:]) if np.hypot(*(b - a)) > .3]
def near_road(a, b): m = Point(*(a + b) / 2); return m.distance(road) < 34
for p, h in keep:
    w = walls(p); H, low = h["h"], h["low"]; big = p.area > 900; col = PASTEL[int(rnd.integers(0, len(PASTEL)))]; y0 = min(0, *(lift(np.array(v[0]), np.array(v[1])) - lift(p.centroid.x, p.centroid.y) for v in p.exterior.coords)); seed = int(rnd.integers(1e9)); tops = [H]; NB += 1; at = p.centroid
    if H > 24 or (low and H > 20):
        tw = [(.17, .25, .31), (.2, .3, .29), (.28, .26, .24)][NB % 3]; tops = [tower(Wall(B, F, a, b, 0), H, np.random.default_rng(seed + i), tw, base=max(low, 6)) for i, (a, b) in enumerate(w)]
    elif h["kind"] in (2, 6, 5) or near_road(*max(w, key=lambda e: np.hypot(*(e[1] - e[0])))):
        fl = max(2, round((H - 4.6) / 3.45)) if H > 9 else 3; tops = [classic(Wall(B, F, a, b, 0), fl, np.random.default_rng(seed + i), col, near_road(a, b)) if np.hypot(*(b - a)) > 2.5 else classic(Wall(B, F, a, b, 0), fl, np.random.default_rng(1), col, False) for i, (a, b) in enumerate(w)]
    else: fl = max(1, round(H / 3)); tops = [panel(Wall(B, F, a, b, 0), fl, np.random.default_rng(seed + i), tuple(.55 + c * .4 for c in col), near_road(a, b) and fl > 2) for i, (a, b) in enumerate(w)]
    top = min(tops) - .75; B.flat("roof", p, top, (.62, .61, .6), .25); B.edge("concrete", p, -4, 0, (.7, .7, .7)); solid.append((p, max(tops)))
    for _ in range(int(p.area / 160)):
        x0, z0, x1, z1 = p.bounds; q = Point(rnd.uniform(x0, x1), rnd.uniform(z0, z1))
        if p.buffer(-3).contains(q): F.box("metal", (q.x, top, q.y), (1, 0, 0), (0, 0, 1), rnd.uniform(1, 2.4), rnd.uniform(.8, 1.6), rnd.uniform(1, 2), (.6, .61, .62), skip="u")
# ---------- памятники ----------
def model(name, x, z, y, M):
    b = (D / f"landmarks/{name}.glb").read_bytes(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); base = 28 + n; T = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}; W = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    def acc(i):
        a = j["accessors"][i]; v = j["bufferViews"][a["bufferView"]]; t = np.dtype(T[a["componentType"]]); w = W[a["type"]]; st = v.get("byteStride", t.itemsize * w); o = base + v.get("byteOffset", 0) + a.get("byteOffset", 0); r = np.lib.stride_tricks.as_strided(np.frombuffer(b, np.uint8, offset=o, count=st * (a["count"] - 1) + t.itemsize * w), (a["count"], t.itemsize * w), (st, 1)).copy().view(t).reshape(a["count"], w); return np.maximum(r / np.iinfo(t).max, -1) if a.get("normalized") else r
    for node in j["nodes"]:
        if "mesh" not in node: continue
        for pr in j["meshes"][node["mesh"]]["primitives"]:
            at = pr["attributes"]; P = acc(at["POSITION"]) * node.get("scale", [1, 1, 1]) + node.get("translation", [0, 0, 0]) + [x, y, z]; N = acc(at["NORMAL"]).astype(float); C = acc(at["COLOR_0"])[:, :3] if "COLOR_0" in at else np.ones_like(P); I = acc(pr["indices"]).ravel().astype(int); mt = j["materials"][pr["material"]]["name"]; to, c = M.get(mt, ("plaster", (1, 1, 1))); ax = np.abs(N).argmax(1); U = np.where((ax == 1)[:, None], P[:, [0, 2]], np.where((ax == 0)[:, None], np.c_[P[:, 2], -P[:, 1]], np.c_[P[:, 0], -P[:, 1]])) * (1 if to in ("granite", "iron") else .25)
            tri = I.reshape(-1, 3); cen = P[tri].mean(1); key = (cen[:, 0] // 60).astype(int) * 1000 + (cen[:, 2] // 60).astype(int)
            for k in np.unique(key): u, inv = np.unique(tri[key == k], return_inverse=True); B.put(to, P[u], N[u], U[u], C[u] * np.array(c), inv.ravel(), at=cen[key == k][0])
PM = dict(white=("stone", (1.12, 1.12, 1.12)), trim=("plaster", (1, .99, .96)), step=("granite", (1.5, 1.46, 1.4)), roof=("roof", (.7, .7, .7)), glass=("curtain", (.2, .28, .34)), blue=("metal", (.1, .3, .62)), gold=("gold", (1, 1, 1)), wood=("wood", (1, 1, 1)))
SM = dict(stone=("stone", (1.1, 1.08, 1.02)), trim=("stone", (1.15, 1.12, 1.05)), granite=("granite", (1.3, 1.05, .98)), granited=("granite", (.6, .5, .48)), gold=("gold", (1, 1, 1)), bronze=("bronze", (1, 1, 1)), lightlamp=("lampglass", (1, 1, 1)))
model("parliament", 933.6 - CX, -138.1 - CZ, .1, PM); model("somoni", 750 - CX, 103 - CZ, .1, SM); solid.append((parl, 24)); O_S = Polygon([(q[0] - CX, q[1] - CZ) for q in LM["somoni"]["solid"][0]])
# ---------- деревья, кусты, мебель улицы ----------
bad = unary_union([road.buffer(1.1), built.buffer(2.6), drive.buffer(.6), som.buffer(-3)]); T = {k: [] for k in ("chinar", "chinar2", "poplar", "ash", "pine", "bush")}; got = []
def free(x, z, r): return all((x - a) ** 2 + (z - b) ** 2 > r * r for a, b in got)
row = [t for t in d["trees"] if Point(t[0] - CX, t[1] - CZ).distance(road) < 9]; park = [t for t in d["trees"] if Point(t[0] - CX, t[1] - CZ).distance(road) >= 9]
for n, t in enumerate(row + park):
    x, z = t[0] - CX, t[1] - CZ; s = n < len(row)
    if not A.contains(Point(x, z)) or bad.contains(Point(x, z)) or (not s and walk.contains(Point(x, z))) or not free(x, z, 6.5 if s else 5): continue
    k = ("chinar" if n % 2 else "chinar2") if s else ("ash", "chinar", "chinar2", "pine", "ash", "poplar", "ash")[int(rnd.integers(0, 7))]; got.append((x, z)); T[k].append([round(x, 2), round(float(lift(x, z)) + (.15), 2), round(z, 2), round(rnd.uniform(0, 6.28), 2), round((.9 if s else .82) + rnd.random() * .36, 2)])
for t in d["bushes"]:
    x, z = t[0] - CX, t[1] - CZ
    if beds.buffer(-.5).contains(Point(x, z)) and rnd.random() < .5: T["bush"].append([round(x, 2), round(float(lift(x, z)) + .15, 2), round(z, 2), round(rnd.uniform(0, 6.28), 2), round(.7 + rnd.random() * .5, 2)])
S = {"lamp": [], "bench": [], "bin": [], "bollard": [], "signal": [], "stop": []}; put = lambda k, x, z, yaw: S[k].append([round(x, 2), round(float(lift(x, z)) + .15, 2), round(z, 2), round(yaw, 3)])
edge_ = road.buffer(1.); rings = [LineString(r.coords) for g in getattr(edge_, "geoms", [edge_]) for r in (g.exterior, *g.interiors)]
def side(q): p = min(rings, key=lambda r: r.distance(q)); a = p.project(q); c, e = p.interpolate(a), p.interpolate((a + .5) % p.length); t = np.array([e.x - c.x, e.y - c.y]); t /= np.linalg.norm(t) or 1; n = np.array([t[1], -t[0]]); n = n if road.distance(Point(c.x + n[0] * 3, c.y + n[1] * 3)) < road.distance(Point(c.x - n[0] * 3, c.y - n[1] * 3)) else -n; return c, n  # точка у бордюра и направление на дорогу
at_l = []
for r in rings:
    for a in np.arange(9, r.length, 27):
        c = r.interpolate(a); q, n = side(c)
        if A.buffer(-2).contains(q) and all(math.hypot(q.x - b[0], q.y - b[1]) > 17 for b in at_l) and not built.buffer(1).contains(q): at_l.append((q.x, q.y)); put("lamp", q.x, q.y, math.atan2(n[0], n[1])); T_clear = [(k, v) for k in T for v in T[k] if (v[0] - q.x) ** 2 + (v[2] - q.y) ** 2 < 5]; [T[k].remove(v) for k, v in T_clear]
        b = r.interpolate(a + 13); q, n = side(b); o = (q.x - n[0] * 3.1, q.y - n[1] * 3.1)
        if A.buffer(-3).contains(Point(o)) and slab.contains(Point(o)) and free(*o, 1.7) and rnd.random() < .7: put("bench", *o, math.atan2(n[0], n[1])); put("bin", o[0] + n[1] * 1.6, o[1] - n[0] * 1.6, 0)
paths = [LineString(L(f["p"])) for f in d["foot"] if len(f["p"]) > 1]
for l in paths:
    if l.distance(road) < 6 or l.length < 24: continue
    for a in np.arange(12, l.length - 6, 24):
        c, e = l.interpolate(a), l.interpolate(a + .5); t = np.array([e.x - c.x, e.y - c.y]); t /= np.linalg.norm(t) or 1; o = (c.x - t[1] * 1.6, c.y + t[0] * 1.6)
        if A.buffer(-3).contains(Point(o)) and not bad.contains(Point(o)) and free(*o, 1.4) and all(math.hypot(o[0] - b[0], o[1] - b[2]) > 14 for b in S["bench"]): put("bench", *o, math.atan2(t[1], -t[0]))
seen = []
for x, z, hd, ph, sx, sz, ln in lights:
    q, n = side(Point(x, z))
    if all(math.hypot(q.x - a, q.y - b) > 4 for a, b in seen): seen.append((q.x, q.y)); S["signal"].append([round(q.x, 2), round(float(lift(q.x, q.y)) + .15, 2), round(q.y, 2), round(math.atan2(-math.cos(hd), -math.sin(hd)), 3), ph % 2])
for x, z, a in stops: q, n = side(Point(x, z)); put("stop", q.x - n[0] * 1.7, q.y - n[1] * 1.7, math.atan2(n[0], n[1]))
# ---------- припаркованные машины у бордюра на тихой стороне и полосы движения ----------
lanes = []
for l, r in zip(lines, main): lanes.append(dict(p=[[round(x, 2), round(z, 2)] for x, z in l.coords], w=r["w"], one=int(LANES.get(r["mt"], (0, r["fl"] & 1))[1]), n=LANES.get(r["mt"], (0, 0))[0], name=r["name"]))
cars = []; KIND = ["vaz2106", "w210", "sedan", "vaz2107", "suv", "w124", "hatch", "w212", "van"]; near_z = [q for q in zebra] + [q for q in lights]
for l, r in sorted(zip(lines, main), key=lambda q: -q[0].length):
    if r["code"] > 4 or l.length < 40: continue
    for a in np.arange(22, l.length - 22, 11.5):
        c, e = l.interpolate(a), l.interpolate(a + 1); t = np.array([e.x - c.x, e.y - c.y]); n = np.array([-t[1], t[0]]); q = np.array([c.x, c.y]) + n * (r["w"] / 2 - 1.15); f = Point(q)
        if road.buffer(-.7).contains(f) and not road.buffer(-2.2).contains(f) and all(math.hypot(q[0] - z[0], q[1] - z[1]) > 15 for z in near_z) and all(math.hypot(q[0] - z[0], q[1] - z[1]) > 7.5 for z in cars) and rnd.random() < .42: cars.append([round(q[0], 2), round(q[1], 2), round(math.atan2(-t[0], -t[1]), 3), KIND[len(cars) % len(KIND)]])
walks = []
for l in paths:
    if l.length > 25 and A.buffer(-6).contains(l) and l.distance(Point(-27.5, -14)) < 190 and l.intersection(built.buffer(.4)).length < .1: walks.append([[round(x, 2), round(z, 2)] for x, z in l.simplify(.3).coords])
print("дорожек", len(walks))
# ---------- затенение земли: сколько неба видно из точки (по домам и кронам) ----------
S2 = 2048; bx0, bz0, bx1, bz1 = A.bounds; W2 = max(bx1 - bx0, bz1 - bz0); px = W2 / S2; from PIL import Image, ImageDraw; from scipy.ndimage import gaussian_filter
im = Image.new("F", (S2, S2), 0); dr = ImageDraw.Draw(im); g2 = lambda p: [((x - bx0) / px, (z - bz0) / px) for x, z in p.exterior.coords]
for p, h in sorted(solid, key=lambda q: q[1]): dr.polygon(g2(p), fill=float(h))
hm = np.array(im); tr = Image.new("F", (S2, S2), 0); dt = ImageDraw.Draw(tr)
for k, v in T.items():
    for x, y, z, _, s in v: q = (.8 if k == "bush" else 1.3 if k == "poplar" else 2.9) * s; dt.ellipse([(x - q - bx0) / px, (z - q - bz0) / px, (x + q - bx0) / px, (z + q - bz0) / px], fill=1.)
occ = np.zeros_like(hm); N = 16
for a in range(N):
    dx, dz = math.cos(a / N * 6.283), math.sin(a / N * 6.283); best = np.zeros_like(hm)
    for r in (1, 2, 3, 5, 8, 12, 18, 27, 40, 60, 85): m = r / px; best = np.maximum(best, np.maximum(np.roll(hm, (int(round(dz * m)), int(round(dx * m))), (0, 1)) - 0, 0) / r)
    occ += best / np.sqrt(1 + best ** 2) / N
ao = (1 - occ * .72) * (1 - .3 * gaussian_filter(np.array(tr), 2.2)) * (1 - .1 * gaussian_filter(np.array(tr), 5)); ao = gaussian_filter(np.where(hm > 0, .5, ao), .8); gm = Image.new("L", (S2, S2), 0); dm = ImageDraw.Draw(gm)
for p in getattr(beds.buffer(-.3), "geoms", [beds.buffer(-.3)]): dm.polygon(g2(p), fill=255); [dm.polygon([((x - bx0) / px, (z - bz0) / px) for x, z in q.coords], fill=0) for q in p.interiors]
u = lambda a: Image.fromarray((np.clip(a, 0, 1) * 255).astype("u1")); Image.merge("RGB", (u(ao), gm, u(ao * 0))).save(OUT / "ao.png")  # R затенение, G газон
# ---------- запись ----------
g = Glb(); B.write(g, "", lift); F.write(g, "near_", lift); g.save(OUT / "street.glb")
for p, h in solid: O.edge("wall", p, -3, min(h, 40)); O.flat("wall", p, min(h, 40))
O.edge("wall", O_S, -1, 14); O.flat("wall", O_S, 14); [O.flat("ground", x, y) for x, y in ((road, 0), (A.difference(road), .15))]; O.edge("ground", road, 0, .15, out=False, step=8); bnd = A.buffer(-1.5); O.edge("bound", bnd, -8, 12, out=False, step=20); 
kinds = {}
for (m, _, _), b in O.d.items(): V3 = np.concatenate(b[0]); V3 = V3.copy(); V3[:, 1] += lift(V3[:, 0], V3[:, 2]); kinds.setdefault(m, []).append(V3[np.concatenate(b[4])])
import struct as st
with open(OUT / "solid.bin", "wb") as f:  # препятствия: имя, число точек, точки треугольников
    for m, v in kinds.items(): v = np.concatenate(v)[:, :].reshape(-1, 3, 3)[:, ::-1].reshape(-1, 3).astype("<f4"); f.write(st.pack("<8sI", m.encode(), len(v))); f.write(v.tobytes())
_in = A.buffer(-9); cars = [c for c in cars if _in.contains(Point(c[0], c[1]))]  # у самой границы участка машин нет
json.dump(dict(slope=[ka, kb], center=[CX, CZ], bounds=[round(v, 1) for v in A.bounds], ao=[bx0, bz0, W2], trees=T, props=S, lanes=lanes, cars=cars, spawn=[-29.0, -14], walks=walks, credits="© OpenStreetMap contributors (ODbL), Overture Maps Foundation; рельеф: Copernicus DEM GLO-30"), open(OUT / "street.json", "w"), ensure_ascii=False, separators=(",", ":"))
print("машин", len(cars), "домов", len(keep), "сетка", B.tris(), "мелочи", F.tris(), "кусков", len(B.d), len(F.d), {k: len(v) for k, v in T.items()}, {k: len(v) for k, v in S.items()}, "МБ", round((OUT / "street.glb").stat().st_size / 1e6, 1))
