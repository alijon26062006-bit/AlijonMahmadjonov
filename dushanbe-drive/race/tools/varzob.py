"""Варзобская дорога: настоящая трасса M34 в ущелье к северу от Душанбе.
    python varzob.py <папка parquet> <dem.tif> ../web/data
Из карты: путь дороги, река, дома. Из Copernicus DEM: рельеф (30 м). Мелкие скалы между точками рельефа, деревья, отбойники — условные."""
import sys, json, math; from pathlib import Path
import numpy as np, shapely, rasterio, pyarrow.parquet as pq
from scipy.ndimage import map_coordinates, gaussian_filter, gaussian_filter1d, minimum_filter
from shapely.geometry import LineString, MultiLineString, Point, box, Polygon
from shapely.ops import unary_union
from lib import *
import build_tiles as bt
SRC, OUT = Path(sys.argv[1]), Path(sys.argv[3]); C, STEP = 400, 10; rnd = np.random.default_rng(5)
ds = rasterio.open(sys.argv[2]); dem = ds.read(1).astype(float); tr = ds.transform
def sample(X, Z): return map_coordinates(dem, [(bt.LAT0 - Z / bt.KZ - tr.f) / tr.e - .5, (bt.LON0 + X / bt.KX - tr.c) / tr.a - .5], order=1, mode="nearest") - bt.BASE_ALT
xy = lambda g: shapely.transform(g, lambda c: np.c_[(c[:, 0] - bt.LON0) * bt.KX, (bt.LAT0 - c[:, 1]) * bt.KZ])
load = lambda n: [(r, shapely.from_wkb(r["geometry"])) for r in pq.read_table(SRC / f"{n}.parquet").to_pylist()]
# ---- путь: куски trunk по порядку с юга на север
S = [(g, g.bounds) for r, g in load("segment") if r["class"] == "trunk" and g.bounds[1] >= 38.7319 and g.bounds[3] <= 38.8245]
S.sort(key=lambda s: s[1][1]); pts = []
for g, b in S:
    c = list(g.coords); c = c if c[0][1] < c[-1][1] else c[::-1]; pts += c if not pts else c[1:]
road = xy(LineString(pts)); n = int(road.length / 5); R = np.array([road.interpolate(i / n, normalized=True).coords[0] for i in range(n + 1)]); R = np.c_[gaussian_filter1d(R[:, 0], 1.6, mode="nearest"), gaussian_filter1d(R[:, 1], 1.6, mode="nearest")]
line = LineString(R); print("дорога", round(line.length), "м, кусков", len(S)); W0 = 8.6
M = 720; X0, Z0 = [math.floor((v - M) / C) * C for v in line.bounds[:2]]; X1, Z1 = [math.ceil((v + M) / C) * C for v in line.bounds[2:]]; print("область", X0, Z0, X1, Z1)
# ---- рельеф
gx = np.arange(X0, X1 + STEP, STEP); gz = np.arange(Z0, Z1 + STEP, STEP); XX, ZZ = np.meshgrid(gx, gz); H = sample(XX, ZZ); H = gaussian_filter(H, 1.2)
def noise(f, seed): r = np.random.default_rng(seed); a = r.random((int((Z1 - Z0) / f) + 4, int((X1 - X0) / f) + 4)); return map_coordinates(a, [(ZZ - Z0) / f + 1, (XX - X0) / f + 1], order=3, mode="nearest")
sl = np.hypot(*np.gradient(H, STEP)); rug = (1 - np.abs(noise(130, 1) * 2 - 1)) * 15 + (1 - np.abs(noise(52, 2) * 2 - 1)) * 7 + noise(24, 3) * 3.2
prof = sample(R[:, 0], R[:, 1]); prof = gaussian_filter1d(prof, 16, mode="nearest")
P0 = shapely.points(np.c_[XX.ravel(), ZZ.ravel()]); near = shapely.distance(P0, line); s_at = np.zeros(len(P0)); k = near < 260; s_at[k] = shapely.line_locate_point(line, P0[k]); hr = np.interp(s_at, np.linspace(0, line.length, len(prof)), prof).reshape(H.shape); near = near.reshape(H.shape)
sm = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1)); H += (rug - 9) * np.clip(sl * 1.7 - .25, 0, 1) * sm((near - 30) / 90)
# река: русло ниже берегов, ровное поперёк
riv = [xy(g) for r, g in load("water") if r["class"] == "river" and g.geom_type == "LineString"]; riv = [shapely.intersection(g, box(X0, Z0, X1, Z1)) for g in riv]; riv = unary_union([g for g in riv if not g.is_empty]); riv = shapely.line_merge(riv); parts = sorted(lines(riv), key=lambda l: -l.length); print("река", [round(p.length) for p in parts][:8])
RW = 9.5; main = [p for p in parts if p.length > 150 and p.distance(line) < 700]; rp_all, lv_all, sg = [], [], []
for p in main:
    q = max(4, int(p.length / 10)); rp = np.array([p.interpolate(i / q, normalized=True).coords[0] for i in range(q + 1)]); sm_ = min(6, q / 6); rp_all.append(rp); lv_all.append(gaussian_filter1d(minimum_filter(sample(rp[:, 0], rp[:, 1]), 5), sm_, mode="nearest") - 2.4)
river = unary_union(main); dr = shapely.distance(P0, river).reshape(H.shape); kk = np.where(dr.ravel() < 120)[0]; lr = np.zeros(len(P0)); bd = np.full(len(kk), 1e9)
for p, lv in zip(main, lv_all):
    d = shapely.distance(P0[kk], p); w = d < bd; bd[w] = d[w]; lr[kk[w]] = np.interp(shapely.line_locate_point(p, P0[kk[w]]), np.linspace(0, p.length, len(lv)), lv)
lr = lr.reshape(H.shape); rp = np.concatenate(rp_all)
bank = sm((dr - RW - 9) / 26); H = np.where(dr < 60, lr * (1 - bank) + H * bank, H)
wr = sm((near - 15.5) / np.clip(np.abs(H - hr) * 1.05, 14, 60)); H = np.where(near < 90, hr * (1 - wr) + H * wr, H)
G = Grid(X0, Z0, STEP, H); sl = np.hypot(*np.gradient(G.g, STEP))
# ---- участки
def off(l, d): return [o for o in lines(l.offset_curve(d)) if o.length > 2]
A = line.buffer(W0 / 2, cap_style="flat"); SH = line.buffer(W0 / 2 + 1.7, cap_style="flat").difference(A); V = river.buffer(RW + 6).difference(line.buffer(W0 / 2 + 5)); AREA = box(X0, Z0, X1, Z1)
from rasterio import features; from rasterio.transform import from_origin
rock = [shapely.geometry.shape(g) for g, v in features.shapes((sl > .56).astype(np.uint8), transform=from_origin(X0 - STEP / 2, -(Z0 - STEP / 2), STEP, STEP)) if v]; rock = shapely.transform(unary_union([g.buffer(4).buffer(-4).simplify(4) for g in rock if g.area > 700]), lambda c: c * [1, -1]).buffer(0)
base = unary_union([A, SH, V]); rock = rock.difference(base).buffer(0)
D = np.gradient(R, axis=0); D /= np.hypot(D[:, 0], D[:, 1])[:, None]; ang = np.unwrap(np.arctan2(D[:, 1], D[:, 0])); curv = np.abs(gaussian_filter1d(np.gradient(ang, 5), 2)); Rt = np.c_[-D[:, 1], D[:, 0]]
white = [q.buffer(.075, cap_style="flat") for d in (-W0 / 2 + .4, W0 / 2 - .4) for q in off(line, d)]; seg = 12
for a in np.arange(0, line.length - seg, seg):
    i = min(int(a / 5), len(curv) - 3); solid = curv[i:i + 3].max() > .0085; white.append(shapely.ops.substring(line, a, a + (seg if solid else 4)).buffer(.075, cap_style="flat"))
WH = unary_union(white)
# отбойник там, где сбоку вниз; каменный бортик там, где сбоку вверх
hs = {k: G.h(R[:, 0] + Rt[:, 0] * k, R[:, 1] + Rt[:, 1] * k) - G.h(R[:, 0], R[:, 1]) for k in (-34, 34)}; rails, wl = [], []
def runs(m, least):
    m = np.convolve(m, np.ones(7) / 7, "same") > .5; out, i = [], 0
    while i < len(m):
        j = i
        while j < len(m) and m[j] == m[i]: j += 1
        if m[i] and j - i >= least: out.append((i, j))
        i = j
    return out
for side, k in ((-1, -34), (1, 34)):
    o = R + Rt * side * (W0 / 2 + 1.55)
    for a, b in runs(hs[k] < -2.6, 8): rails.append(np.round(o[a:b], 1).ravel().tolist())
    for a, b in runs(hs[k] > 11, 8): wl.append(LineString((R + Rt * side * (W0 / 2 + 2.0))[a:b]).buffer(.3, cap_style="flat"))
wl = unary_union(wl).difference(line.buffer(W0 / 2 + 1.2)); print("отбойников", len(rails), "бортик", round(wl.area / .6), "м")
# ---- дома
B = []; keep = line.buffer(W0 / 2 + 5); corr = line.buffer(560)
for r, g in load("building"):
    g = xy(g); g = max(polys(g), key=lambda p: p.area, default=None)
    if g is None or g.area < 22 or not corr.contains(g.centroid) or g.intersects(keep) or g.intersects(V): continue
    c = g.centroid; x, z = c.x, c.y
    if float(G.h(x, z)) - min(G.h(*np.array(g.exterior.coords).T)) > 3.5: continue
    g = g.simplify(.5); g = g.minimum_rotated_rectangle if g.area / g.minimum_rotated_rectangle.area > .82 else g; g = shapely.geometry.polygon.orient(Polygon(g.exterior), 1); L = 2 if g.area > 170 and rnd.random() < .5 else 1; st = 7 if g.area > 700 else 6; B.append((g, 3.3 * L if st == 6 else 6.4, st, int(rnd.integers(16))))
print("домов", len(B)); BU = unary_union([b[0].buffer(1.5) for b in B]); cent = np.array([[b[0].centroid.x, b[0].centroid.y] for b in B])
# ---- фонари в кишлаках и деревья
lamps, trees = [], []
for i in range(4, len(R) - 4, 7):
    if (np.hypot(*(cent - R[i]).T) < 110).sum() >= 9: s = 1 if (i // 7) % 2 else -1; p = R[i] + Rt[i] * s * (W0 / 2 + 2.4); lamps.append((*p, math.atan2(-Rt[i][1] * s, -Rt[i][0] * s), 1))
ban = unary_union([line.buffer(W0 / 2 + 4), V, BU]); shapely.prepare(ban); T = []
for i in range(2, len(R) - 2, 2):  # вдоль дороги
    for s in (-1, 1):
        n9 = (np.hypot(*(cent - R[i]).T) < 160).sum()
        if n9 > 4 and rnd.random() < .7: T.append((*(R[i] + Rt[i] * s * (W0 / 2 + 5.5 + rnd.random() * 1.2)), 2 if (i // 60) % 3 else 1))
        for _ in range(3): T.append((*(R[i] + Rt[i] * s * (W0 / 2 + 7 + rnd.random() ** 1.6 * 70) + rnd.normal(0, 2, 2)), [5, 5, 5, 1, 2, 3][rnd.integers(6)]))
for i in range(0, len(rp), 1):
    for _ in range(2): a = rnd.random() * 6.28; T.append((*(rp[i] + np.array([math.cos(a), math.sin(a)]) * (RW + 9 + rnd.random() * 26)), [2, 1, 1, 5][rnd.integers(4)]))
for _ in range(9000): i = rnd.integers(len(R)); a = rnd.random() * 6.28; d = 40 + rnd.random() * 420; T.append((R[i][0] + math.cos(a) * d, R[i][1] + math.sin(a) * d, [3, 3, 1, 2, 5][rnd.integers(5)]))
T = np.array(T); ok = ~shapely.contains_xy(ban, T[:, 0], T[:, 1]); ii = np.clip(((T[:, 1] - Z0) / STEP).round().astype(int), 0, sl.shape[0] - 1); jj = np.clip(((T[:, 0] - X0) / STEP).round().astype(int), 0, sl.shape[1] - 1); st = sl[ii, jj]; ok &= (st < .5) | ((T[:, 2] == 5) & (st < .95)); seen = {}
for x, z, k in T[ok]:
    key = (int(x // 3), int(z // 3))
    if key in seen or not (X0 < x < X1 and Z0 < z < Z1): continue
    seen[key] = 1; trees.append((x, z, int(k), .7 + rnd.random() * .5))
print("деревьев", len(trees), "фонарей", len(lamps))
# ---- запись
head0 = json.load(open(OUT / "city.json")); raw = b"".join(__import__("base64").b64decode(json.load(open(OUT / f"city_{i}.json"))[0]) for i in range(head0["files"])); f = head0["far"]; far = np.frombuffer(raw, "<i2", f["at"][1], f["at"][0])
P = Pack(); tp = np.c_[R[::1], np.full(len(R), W0)]; tk = dict(key="varzob", name="Варзобская дорога", open=1, laps=1, len=round(line.length), pts=[round(float(v), 1) for p in tp for v in p])
head = dict(name="varzob", x0=X0, z0=Z0, x1=X1, z1=Z1, chunk=C, up=0, deep=1, limit=[17, 17, 17, 17, 17], grid=dict(step=STEP, nx=G.nx, nz=G.nz, at=P.add(np.round(G.g * 20).astype("<i2"))), far=dict(f, at=P.add(far)), chunks=[], names=["M34 Душанбе — Варзоб"], nodes=[[round(float(v), 1) for v in R[0]], [round(float(v), 1) for v in R[-1]]], edges=[[0, 1, 1, W0, 0, 0, [round(float(v), 1) for p in R[::2] for v in p]]], signals=[], marks=[], circuits=[], rails=rails, river=[[round(float(v)) for p in r[::3] for v in p] for r in rp_all], track=tk)
land = AREA.difference(unary_union([base, rock, wl])); tc, lc, bc = {}, {}, {}; ch = lambda x, z: (int((x - X0) // C), int((z - Z0) // C))
for t in trees: tc.setdefault(ch(t[0], t[1]), []).append(t)
for t in lamps: lc.setdefault(ch(t[0], t[1]), []).append(t)
for b in B: bc.setdefault(ch(b[0].centroid.x, b[0].centroid.y), []).append(b)
WLB = MultiLineString([LineString(list(r.coords)[::-1]) for p in polys(wl) for r in [shapely.geometry.polygon.orient(p).exterior]]) if not wl.is_empty else wl
def job(ij):
    x, z = X0 + ij[0] * C, Z0 + ij[1] * C; bx = box(x - 1, z - 1, x + C + 1, z + C + 1)
    if bx.distance(line) > 130 and not bx.intersects(V): return None
    cl = lambda g: shapely.intersection(g, bx); return cut_chunk(G, x, z, C, [(ASPHALT, 0, cl(A)), (DIRT, 0, cl(SH)), (WATER, 0, cl(V)), (ROCK, 0, cl(rock)), (FIELD, 0, cl(land)), (PAINT, 0, cl(WH)), (STONE, .8, cl(wl))], [(STONE, -.2, .8, cl(WLB))])
import multiprocessing as mp; IJ = [(i, j) for j in range((Z1 - Z0) // C) for i in range((X1 - X0) // C)]; nt = 0
with mp.get_context("fork").Pool(4) as pool: GOT = dict(zip(IJ, pool.imap(job, IJ)))
for ij in IJ:
    x, z = X0 + ij[0] * C, Z0 + ij[1] * C; c = dict(i=ij[0], j=ij[1])
    if GOT[ij]: a, idx = GOT[ij]; c["v"] = P.add(a.view(np.uint8)); c["n"] = len(a); c["i32"] = int(idx.dtype == np.uint32); c["ix"] = P.add(idx); nt += len(idx) // 3
    if ij in bc: c["bp"] = P.add(np.concatenate([np.round((np.array(b[0].exterior.coords[:-1]) - (x, z)) * 32).astype("<i2") for b in bc[ij]])); c["bm"] = P.add(np.array([[len(b[0].exterior.coords) - 1, round(b[1] * 10), b[2], b[3]] for b in bc[ij]], "<u2")); c["bs"] = P.add(np.zeros(sum(len(b[0].exterior.coords) - 1 for b in bc[ij]), np.uint8))
    if ij in tc: c["t"] = P.add(np.array([[round((t[0] - x) * 32), round((t[1] - z) * 32), t[2], round(t[3] * 100)] for t in tc[ij]], "<i2"))
    if ij in lc: c["l"] = P.add(np.array([[round((t[0] - x) * 32), round((t[1] - z) * 32), round(t[2] * 1000), t[3]] for t in lc[ij]], "<i2"))
    head["chunks"].append(c)
print("кварталов", len(IJ), "из них подробных", sum(1 for v in GOT.values() if v), "треугольников", nt, "высоты", G.g.min().round(), G.g.max().round(), "уклон дороги, %", round(float(np.abs(np.gradient(prof, 5)).max() * 100), 1)); P.write(OUT, "varzob", head)
