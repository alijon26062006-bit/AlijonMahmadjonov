"""Трасса между городами: настоящий путь M34/РБ01 и всё, что рядом с ним.
    REG=varzob python road.py <папка с parquet, dem_*.tif, seg.pkl> <куда>
Из данных (Overture/OSM): ось дороги, соседние улицы, тоннели и галереи, мосты, река, дома, поля. Из Copernicus DEM: рельеф 30 м.
Условно: мелкая скала между точками рельефа, деревья, отбойники, фонари в сёлах, перегородки участков."""
import pickle, time, multiprocessing as mp; T0 = time.time(); _p = print; print = lambda *a: _p(f'{time.time() - T0:5.0f} с', *a, flush=True)
from collections import defaultdict
from lib import *
import build_tiles as bt, pyarrow as pa, pyarrow.parquet as pq, rasterio, os
from scipy.ndimage import map_coordinates, gaussian_filter, gaussian_filter1d, minimum_filter1d
from scipy.spatial import cKDTree
SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True); C, FINE, ROUGH, UPK = 400, 10, 50, 20; rnd = np.random.default_rng(5); ALT = bt.BASE_ALT
xy = lambda c: np.c_[(np.asarray(c)[:, 0] - bt.LON0) * bt.KX, (bt.LAT0 - np.asarray(c)[:, 1]) * bt.KZ]
# ---- путь от города до города и наш кусок
seg = pickle.load(open(SRC / "seg.pkl", "rb")); ALLR = json.loads((Path(__file__).parent / "regions.json").read_text())
def big_tunnels():
    out = []; cur = None
    for r, a, b, c, s, L in seg:
        for f in r["road_flags"] or []:
            if "is_tunnel" in f["values"]:
                u, w = f["between"] or (0, 1); lo, hi = max(u, min(a, b)), min(w, max(a, b))
                if hi <= lo: continue
                t0, t1 = sorted(((lo - a) / (b - a), (hi - a) / (b - a))); p = [s + L * t0, s + L * t1]
                if out and p[0] - out[-1][1] < .03: out[-1][1] = max(out[-1][1], p[1])
                else: out.append(p)
    return out
TUN = big_tunnels(); LONG = [t for t in TUN if t[1] - t[0] > 4]; pts, conn, brid, spd = [], [], [], []; hit = lambda c, k: (lambda R, x, z: R["box"][0] < x < R["box"][2] and R["box"][1] < z < R["box"][3])(ALLR[k], (c[0] - ALLR[k]["lon0"]) * math.cos(math.radians(ALLR[k]["lat0"])) * 111320, (ALLR[k]["lat0"] - c[1]) * bt.KZ)
key = os.environ["REG"]; I0 = {"varzob": (None, 0), "zarafshon": (0, 1), "istaravshan": (1, None)}[key]
def crossing(k, last):  # километр, где трасса пересекает край карты города
    c = np.array([p for q in seg for p in q[3]]); s = np.concatenate([q[4] + np.linspace(0, q[5], len(q[3])) for q in seg]); inn = np.array([hit(p, k) for p in c]); i = np.where(inn)[0]; return s[i[-1]] if last else s[i[0]]
S0 = crossing("dushanbe", 1) if I0[0] is None else LONG[I0[0]][1]; S1 = crossing("khujand", 0) if I0[1] is None else LONG[I0[1]][0]
TAIL = .11; A0, A1 = S0 - TAIL, S1 + TAIL; print("тоннели, км", [[round(v, 2) for v in t] for t in TUN if t[1] > S0 and t[0] < S1], "кусок", round(S0, 2), round(S1, 2))
raw, rs = [], []
for r, a, b, c, s, L in seg:
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(xy(c), axis=0).T))]; d = s + L * d / d[-1]
    for p, q in zip(xy(c), d):
        if not rs or q > rs[-1] + 1e-6: raw.append(p); rs.append(q)
raw, rs = np.array(raw), np.array(rs); n = int((A1 - A0) * 200); ss = np.linspace(A0, A1, n + 1); R = np.c_[np.interp(ss, rs, raw[:, 0]), np.interp(ss, rs, raw[:, 1])]; R = np.c_[gaussian_filter1d(R[:, 0], 1.7, mode="nearest"), gaussian_filter1d(R[:, 1], 1.7, mode="nearest")]
if I0[0] is not None: e = R[24] - R[30]; e /= np.hypot(*e); R[:24] = R[24] + e * (np.arange(24, 0, -1) * 5)[:, None]
if I0[1] is not None: e = R[-25] - R[-31]; e /= np.hypot(*e); R[-24:] = R[-25] + e * (np.arange(1, 25) * 5)[:, None]
sr = np.r_[0, np.cumsum(np.hypot(*np.diff(R, axis=0).T))]; line = LineString(R); print("дорога, км", round(line.length / 1000, 2)); at_km = lambda k: float(np.interp(k, ss, sr))
W0 = 8.6; D = np.gradient(R, axis=0); D /= np.hypot(*D.T)[:, None]; N = np.c_[-D[:, 1], D[:, 0]]  # N — вправо по ходу
tun = [[max(0, at_km(a)), min(sr[-1], at_km(b))] for a, b in TUN if b > A0 and a < A1]; tun = [[a if a > 1 else 0, b if b < sr[-1] - 1 else sr[-1]] for a, b in tun if b - a > 25]
M = 1600; X0, Z0 = [math.floor((v - M) / C) * C for v in line.bounds[:2]]; X1, Z1 = [math.ceil((v + M) / C) * C for v in line.bounds[2:]]; AREA = line.buffer(900)
# ---- исходники рядом с трассой: отдельная папка, её читают и дома (houses.py)
LS = OUT / "src"; LS.mkdir(exist_ok=True); near = line.buffer(560).simplify(10); shapely.prepare(near)
for k in ("segment", "building", "water", "land_use", "land_cover", "infrastructure", "place"):
    t = pq.read_table(SRC / "src" / f"{k}.parquet"); g = shapely.transform(shapely.from_wkb(t["geometry"].to_numpy(zero_copy_only=False)), lambda c: bt.to_xz(c)); pq.write_table(t.filter(pa.array(shapely.intersects(near, g))), LS / f"{k}.parquet")
print("исходники рядом", {k.stem: pq.read_metadata(k).num_rows for k in LS.glob("*.parquet")})
# ---- рельеф: мозаика градусных листов
W_ = [(f, rasterio.open(f)) for f in sorted(SRC.glob("dem_*.tif"))]; lonm, latm = min(d.bounds.left for _, d in W_), max(d.bounds.top for _, d in W_); px = W_[0][1].res[0]
c0 = [(X0 - 15000) / bt.KX + bt.LON0, bt.LAT0 - (Z1 + 15000) / bt.KZ, (X1 + 15000) / bt.KX + bt.LON0, bt.LAT0 - (Z0 - 15000) / bt.KZ]; w = round((c0[2] - c0[0]) / px); h = round((c0[3] - c0[1]) / px); dem = np.full((h, w), np.nan, np.float32)
for f, d in W_:
    a = d.read(1); i0, j0 = round((c0[3] - d.bounds.top) / px), round((d.bounds.left - c0[0]) / px); u0, u1, v0, v1 = max(0, i0), min(h, i0 + a.shape[0]), max(0, j0), min(w, j0 + a.shape[1])
    if u1 > u0 and v1 > v0: dem[u0:u1, v0:v1] = a[u0 - i0:u1 - i0, v0 - j0:v1 - j0]
if np.isnan(dem).any(): print("нет рельефа, доля", round(float(np.isnan(dem).mean()), 3)); dem = np.where(np.isnan(dem), np.nanmedian(dem), dem)
dem -= ALT; d1, d3 = gaussian_filter(dem, .8), gaussian_filter(dem, 3); sample = lambda a, x, z: map_coordinates(a, [(c0[3] - (bt.LAT0 - np.asarray(z) / bt.KZ)) / px - .5, (bt.LON0 + np.asarray(x) / bt.KX - c0[0]) / px - .5], order=1, mode="nearest")
# ---- высота дороги: сглажена, в тоннелях и на мостах — по прямой, круче 9 % не бывает
def level(s, y, flat, g=.09, k=16):
    y = y.copy()
    for a, b in flat:
        m = (s >= a) & (s <= b)
        if m.any(): y[m] = np.interp(s[m], [a, b], [np.interp(a - 6, s, y), np.interp(b + 6, s, y)] if a > 1 and b < s[-1] - 1 else [np.interp(b + 6, s, y)] * 2 if a <= 1 else [np.interp(a - 6, s, y)] * 2)
    y = gaussian_filter1d(y, k, mode="nearest"); ds = np.diff(s, prepend=s[0]); lo, hi = y.copy(), y.copy()
    for i in range(1, len(y)): lo[i] = min(lo[i], lo[i - 1] + g * ds[i]); hi[i] = max(hi[i], hi[i - 1] - g * ds[i])
    for i in range(len(y) - 2, -1, -1): lo[i] = min(lo[i], lo[i + 1] + g * ds[i + 1]); hi[i] = max(hi[i], hi[i + 1] - g * ds[i + 1])
    return gaussian_filter1d((lo + hi) / 2, 5, mode="nearest")
# петли серпантина: соседние ветки ближе 26 м не должны расходиться по высоте стеной
def hairpins(R, sr, y, rad=26):
    b = cKDTree(R).query_pairs(rad, output_type="ndarray"); b = b[np.abs(sr[b[:, 1]] - sr[b[:, 0]]) > 60]
    if not len(b): return y
    y = y.copy(); d = np.hypot(*(R[b[:, 0]] - R[b[:, 1]]).T); lim = np.maximum(0, d - 11) * .75
    for _ in range(400):
        q = y[b[:, 0]] - y[b[:, 1]]; ex = np.maximum(0, np.abs(q) - lim) * np.sign(q)
        if np.abs(ex).max() < .15: break
        a = np.zeros(len(y)); n = np.zeros(len(y)); np.add.at(a, b[:, 0], -ex / 2); np.add.at(a, b[:, 1], ex / 2); np.add.at(n, b[:, 0], ex != 0); np.add.at(n, b[:, 1], ex != 0); y += gaussian_filter1d(a / np.maximum(n, 1), 7) * 1.6
    return y
rows = bt.load(LS, "segment"); inrow = {q[0]["id"] for q in seg}
for r, a, b, c, s, L in seg:
    for f in r["road_flags"] or []:
        if "is_bridge" in f["values"]:
            u, w = f["between"] or (0, 1); lo, hi = max(u, min(a, b)), min(w, max(a, b))
            if hi > lo: t = sorted((s + L * (lo - a) / (b - a), s + L * (hi - a) / (b - a))); brid.append([at_km(t[0]), at_km(t[1])]) if t[0] > A0 and t[1] < A1 else None
brid = [b for b in brid if b[1] - b[0] > 5]; prof = level(sr, sample(d1, R[:, 0], R[:, 1]), tun + brid); prof = hairpins(R, sr, prof); print("высоты дороги", round(prof.min() + ALT), round(prof.max() + ALT), "уклон до, %", round(float(np.abs(np.gradient(prof, sr)).max() * 100), 1), "мостов", len(brid), "галерей и тоннелей", len(tun))
# ---- соседние улицы
near2, near4 = line.buffer(450), line.buffer(260); side, foot = [], []; skip = line.buffer(1.5)
for r in rows:
    g = r["g"]
    if r["subtype"] != "road" or g.geom_type != "LineString" or any(bt.level_at(r, f) < 0 for f in (.3, .5, .7)) or any("is_tunnel" in (f["values"] or []) for f in r["road_flags"] or []): continue
    cls = r.get("class") or "unknown"
    if cls not in bt.VEHICLE: continue
    one = bt.oneway(r); code, mt, w = bt.road_shape(cls, r.get("subclass"), one, False)
    if code > 4: continue
    if code <= 1 and not one: w = W0
    q = g.intersection(near2 if code <= 3 else near4)
    if r["id"] in inrow: q = q.difference(line.buffer(12))  # сама трасса уже есть; остаток — её продолжение в стороне
    for l in lines(shapely.line_merge(q) if q.geom_type == "MultiLineString" else q):
        if l.length < 14 or l.intersection(skip).length > .7 * l.length: continue
        dirt = any((x.get("value") if isinstance(x, dict) else x) in ("unpaved", "gravel", "dirt") for x in r.get("road_surface") or [])
        side.append(dict(g=l, code=max(code, 1), w=w if code <= 3 else 5.2, one=one, name=r["name"] or "", dirt=dirt, conn=[g.interpolate(c["at"], normalized=True) for c in r["connectors"] or []]))
print("соседних улиц", len(side), "км", round(sum(s["g"].length for s in side) / 1000, 1))
# ---- вода: русло ниже берегов
water = bt.load(LS, "water"); wp = [Polygon(p.exterior, p.interiors) for r in water if "Polygon" in r["g"].geom_type for p in polys(r["g"].intersection(AREA)) if p.area > 60]; WP = unary_union(wp) if wp else Polygon()
wl = [(l, 8.0 if r["class"] == "river" else 2.0) for r in water if "LineString" in r["g"].geom_type and r["class"] in ("river", "stream", "canal") for l in lines(r["g"].intersection(line.buffer(600))) if l.length > 60]
RP, RL, RW = [], [], []
for l, w in wl:
    q = max(4, int(l.length / 10)); p = np.array([l.interpolate(i / q, normalized=True).coords[0] for i in range(q + 1)]); y = gaussian_filter1d(minimum_filter1d(sample(d1, p[:, 0], p[:, 1]), 5), min(6, q / 6), mode="nearest") - (2.2 if w > 5 else .9); y = np.minimum.accumulate(y) if y[0] > y[-1] else np.minimum.accumulate(y[::-1])[::-1]; RP.append(p); RL.append(y); RW.append(np.full(len(p), w))
RP, RL, RW = (np.concatenate(v) if v else np.zeros((1, 2) if i == 0 else 1) + (1e7 if i == 0 else 0) for i, v in enumerate((RP, RL, RW))); WT = cKDTree(RP)
roadbed = unary_union([line.buffer(W0 / 2 + 3.2, cap_style="flat")] + [s["g"].buffer(s["w"] / 2 + 1.2, cap_style="flat") for s in side]); V = unary_union([WP] + [l.buffer(w) for l, w in wl]).intersection(AREA).difference(roadbed).buffer(-.5).buffer(.5); V = V.simplify(1); print("вода, га", round(V.area / 1e4, 1))
# ---- земля: трасса главнее соседних улиц, те главнее рельефа
PH = np.random.default_rng(3).random((256, 256)); vn = lambda x, z, f, o: map_coordinates(PH, [np.mod(z / f + o, 255), np.mod(x / f + o * 1.7, 255)], order=1, mode="wrap"); sm = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1)); MT = cKDTree(R); vprep = V.buffer(.01); VT = STRtree(polys(vprep))
def on_line(P, Y, i, x, z):  # точная точка на ломаной возле ближайшего замера
    bd, by = np.full(len(x), 1e9), np.zeros(len(x))
    for k in (-1, 0):
        a = np.clip(i + k, 0, len(P) - 2); p, q = P[a], P[a + 1]; d = q - p; L2 = np.maximum((d ** 2).sum(1), 1e-9); t = np.clip(((x - p[:, 0]) * d[:, 0] + (z - p[:, 1]) * d[:, 1]) / L2, 0, 1); e = np.hypot(p[:, 0] + d[:, 0] * t - x, p[:, 1] + d[:, 1] * t - z); m = e < bd; bd[m] = e[m]; by[m] = (Y[a] + (Y[a + 1] - Y[a]) * t)[m]
    return bd, by
def natural(x, z, sl=None):
    H = sample(d1, x, z); q = 15.0; g = np.hypot(sample(d1, x + q, z) - sample(d1, x - q, z), sample(d1, x, z + q) - sample(d1, x, z - q)) / (2 * q); d, _ = MT.query(np.c_[x, z]); rug = (1 - np.abs(vn(x, z, 130, 3) * 2 - 1)) * 15 + (1 - np.abs(vn(x, z, 52, 40) * 2 - 1)) * 7 + vn(x, z, 24, 90) * 3.2
    return H + (rug - 9) * np.clip(g * 1.7 - .25, 0, 1) * sm((d - 26) / 80)
def wet(x, z):  # расстояние до воды (0 — в воде) и её уровень
    d, i = WT.query(np.c_[x, z], distance_upper_bound=160); i = np.minimum(i, len(RL) - 1); dl = d - RW[i]; f = np.where(dl < 60)[0]; dv = np.full(len(x), 1e9); far_ = np.where(np.isfinite(d))[0]
    if len(far_): P = shapely.points(np.c_[x[far_], z[far_]]); k, dd = VT.query_nearest(P, max_distance=40, return_distance=True, all_matches=False); dv[far_[k[0]]] = dd
    return np.minimum(np.maximum(dl, 0), dv), RL[i], np.isfinite(d)
TU = np.any([(sr >= a - 1) & (sr <= b + 1) for a, b in tun], 0) if tun else np.zeros(len(sr), bool)
def with_main(H, x, z):
    d, i = MT.query(np.c_[x, z]); bd, y = on_line(R, prof, i, x, z); w = np.where(TU[i], sm((bd - 9) / 14), sm((bd - 15.5) / np.clip(np.abs(H - y) * 1.05, 14, 60)))  # у тоннеля склон начинается сразу за стеной
    return np.where(bd < 90, y * (1 - w) + H * w, H), bd
def base(x, z):
    H = natural(x, z); d, y, ok = wet(x, z); b = sm((d - 5) / 26); H = np.where(ok & (d < 40), np.minimum(y * (1 - b) + H * b, np.maximum(H, y)), H); return with_main(H, x, z)
SP, SY, SW = [], [], []
for s in side:
    g = s["g"]; q = max(2, int(g.length / 5)); p = np.array([g.interpolate(i / q, normalized=True).coords[0] for i in range(q + 1)])
    if q > 6: a, b = p[0].copy(), p[-1].copy(); p = np.c_[gaussian_filter1d(p[:, 0], .9, mode="nearest"), gaussian_filter1d(p[:, 1], .9, mode="nearest")]; p[0], p[-1] = a, b
    s["g"] = LineString(p); y, bd = base(p[:, 0], p[:, 1]); l = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]; y2 = level(l, y, [], .13, 5); k = sm((bd - 14) / 30); SP.append(np.r_[p, [[1e8, 1e8]]]); SY.append(np.r_[y * (1 - k) + y2 * k, 0]); SW.append(np.full(len(p) + 1, s["w"] / 2))
SP, SY, SW = (np.concatenate(v) for v in (SP, SY, SW)) if SP else (np.array([[1e8, 1e8], [1e8, 1e8]]), np.zeros(2), np.zeros(2)); ST = cKDTree(SP)
def height(x, z):
    x, z = np.asarray(x, float).ravel(), np.asarray(z, float).ravel(); H = natural(x, z); d, y, ok = wet(x, z); b = sm((d - 5) / 26); H = np.where(ok & (d < 40), np.minimum(y * (1 - b) + H * b, np.maximum(H, y)), H)
    _, i = ST.query(np.c_[x, z], distance_upper_bound=60); m = np.where(i < len(SP))[0]
    if len(m): bd, y = on_line(SP, SY, i[m], x[m], z[m]); w = sm((bd - SW[i[m]] - 8) / np.clip(np.abs(H[m] - y) * 1.1, 8, 34)); H[m] = np.where(bd < 60, y * (1 - w) + H[m] * w, H[m])
    return with_main(H, x, z)[0]
# ---- даль: сетка 400 м по углам кварталов
FX0, FZ0 = X0 - 14000, Z0 - 14000; FX0, FZ0 = X0 - math.ceil((X0 - FX0) / C) * C, Z0 - math.ceil((Z0 - FZ0) / C) * C; fn = max(int((X1 - X0 + 28000) / C), int((Z1 - Z0 + 28000) / C)) + 1; fx, fz = np.meshgrid(FX0 + np.arange(fn) * C, FZ0 + np.arange(fn) * C); FAR = np.clip(np.round(sample(d3, fx, fz) * 2), -32000, 32000); farh = lambda i, j: FAR[(Z0 - FZ0) // C + j, (X0 - FX0) // C + i] / 2
# ---- кварталы: у дороги сетка 10 м, дальше 50 м
nI, nJ = (X1 - X0) // C, (Z1 - Z0) // C; lp = shapely.prepare(line); CH = {}
for j in range(nJ):
    for i in range(nI):
        d = box(X0 + i * C, Z0 + j * C, X0 + (i + 1) * C, Z0 + (j + 1) * C).distance(line)
        if d < 1500: CH[(i, j)] = 0 if d < 130 else 1 if d < 420 else 2
print("кварталов", len(CH), "подробных", sum(v == 0 for v in CH.values()), "с мелкой сеткой", sum(v == 1 for v in CH.values()), "даль", fn)
def tile(ij):
    i, j = ij; k = CH[ij]; st = FINE if k < 2 else ROUGH; m = C // st; x0, z0 = X0 + i * C, Z0 + j * C; gx, gz = np.meshgrid(x0 + np.arange(m + 1) * st, z0 + np.arange(m + 1) * st); H = height(gx, gz).reshape(m + 1, m + 1)
    if k < 2:  # край к грубому соседу — по его точкам
        q = ROUGH // FINE
        for (a, b), sl in {(-1, 0): np.s_[:, 0], (1, 0): np.s_[:, -1], (0, -1): np.s_[0, :], (0, 1): np.s_[-1, :]}.items():
            if CH.get((i + a, j + b), 2) == 2: H[sl] = np.interp(np.arange(m + 1), np.arange(0, m + 1, q), H[sl][::q])
    for (a, b), sl, e0, e1 in (((-1, 0), np.s_[:, 0], (0, 0), (0, 1)), ((1, 0), np.s_[:, -1], (1, 0), (1, 1)), ((0, -1), np.s_[0, :], (0, 0), (1, 0)), ((0, 1), np.s_[-1, :], (0, 1), (1, 1))):
        if (i + a, j + b) not in CH: H[sl] = np.linspace(farh(i + e0[0], j + e0[1]), farh(i + e1[0], j + e1[1]), m + 1)
    for a, b in ((0, 0), (1, 0), (0, 1), (1, 1)):  # угол, которого касается пустой квартал
        if any((i + a - 1 + u, j + b - 1 + v) not in CH for u in (0, 1) for v in (0, 1)): H[-b, -a] = farh(i + a, j + b)
    return np.clip(np.round(H * UPK), -32000, 32000)
with mp.get_context("fork").Pool(4) as pool: TL = dict(zip(CH, pool.imap(tile, CH, chunksize=8)))
print("рельеф готов"); GR = {k: Grid(X0 + k[0] * C, Z0 + k[1] * C, C // (len(v) - 1), v / UPK) for k, v in TL.items()}
def hh(x, z):
    x, z = np.atleast_1d(np.asarray(x, float)), np.atleast_1d(np.asarray(z, float)); o = np.zeros(len(x)); ci, cj = ((x - X0) // C).astype(int), ((z - Z0) // C).astype(int)
    for k in set(zip(ci.tolist(), cj.tolist())): m = (ci == k[0]) & (cj == k[1]); o[m] = GR[k].h(x[m], z[m]) if k in GR else 0
    return o
err = np.abs(hh(R[:, 0], R[:, 1]) - prof); print("дорога на своей высоте, м: худшее", round(float(err.max()), 2), "обычно", round(float(np.median(err)), 3))
# ---- дома
import houses; DET = unary_union([box(X0 + i * C, Z0 + j * C, X0 + (i + 1) * C, Z0 + (j + 1) * C) for (i, j), k in CH.items() if k == 0]); corr = line.buffer(380).intersection(DET).simplify(5)
asph = unary_union([line.buffer(W0 / 2, cap_style="flat")] + [s["g"].buffer(s["w"] / 2, cap_style="round") for s in side if not s["dirt"]]); dirt = unary_union([s["g"].buffer(s["w"] / 2) for s in side if s["dirt"]] + [Point(0, 1e7).buffer(1)]).difference(asph); AR = unary_union([asph, dirt]); tl = unary_union([shapely.ops.substring(line, a, b).buffer(14) for a, b in tun]) if tun else Polygon()
main = [dict(g=line, code=1, w=W0, one=False, name="")] + side; raw_b = houses.outlines(LS, corr, AR.buffer(1.6), [], unary_union([line.buffer(W0 / 2 + 3.5), tl, V, Point(0, 1e7).buffer(1)]))
if raw_b:
    lv = []
    for r, p in raw_b: c = np.array(p.exterior.coords); y = hh(c[:, 0], c[:, 1]); lv.append(y.max() - y.min() < 5)
    raw_b = [b for b, k in zip(raw_b, lv) if k]
B, lost = houses.classify(raw_b, LS, main, V) if raw_b else ([], 0); print("домов", len(B), "на крутом склоне не поставлено", len(lv) - sum(lv) if raw_b else 0); houses.walls(B, main, AR, dirt) if B else 0; FE = houses.fences(B, AR, dirt, V, tl) if len(B) > 3 else []; YARD = houses.fences.U if len(B) > 3 else Polygon(); print("заборов", len(FE))
cent = np.array([[b["p"].centroid.x, b["p"].centroid.y] for b in B]) if B else np.array([[1e7, 1e7]]); BT = cKDTree(cent); vill = gaussian_filter1d(np.array([len(q) for q in BT.query_ball_point(R[::20], 130)], float), 1.5) >= 5; vill = np.repeat(vill, 20)[:len(R)]
# ---- граф улиц
names, nid, nodes, edges = [], {}, [], []; NKD = []
def nm(s):
    if s not in names: names.append(s)
    return names.index(s)
def nd(p):
    k = (round(p[0] / 1.5), round(p[1] / 1.5))
    for a in (0, -1, 1):
        for b in (0, -1, 1):
            if (k[0] + a, k[1] + b) in nid: return nid[(k[0] + a, k[1] + b)]
    nid[k] = len(nodes); nodes.append([round(float(p[0]), 1), round(float(p[1]), 1)]); return nid[k]
cuts = {0.0: 1, float(sr[-1]): 1}; vs = np.where(np.diff(vill.astype(int)) != 0)[0]
for i in vs: cuts[float(sr[i])] = 1
Rt = STRtree([line]); SPLIT = defaultdict(list); sg = [s["g"] for s in side]; stt = STRtree(sg) if sg else None
for si, s in enumerate(side):  # где улица примыкает к трассе
    for e in (0, -1):
        p = Point(s["g"].coords[e]); d = p.distance(line)
        if d < 13: t = line.project(p); t = min(cuts, key=lambda c: abs(c - t)) if min(abs(c - t) for c in cuts) < 9 else t; cuts[t] = 1; q = line.interpolate(t); c = list(s["g"].coords); c = ([q.coords[0]] + c) if e == 0 else (c + [q.coords[0]]); s["g"] = LineString([c[0]] + [v for v in c[1:-1] if math.dist(v, q.coords[0]) > 1] + [c[-1]])
    x = s["g"].intersection(line)
    for p in ([x] if x.geom_type == "Point" else [p for p in getattr(x, "geoms", []) if p.geom_type == "Point"]):
        t = line.project(p)
        if min(abs(c - t) for c in cuts) > 9: cuts[t] = 1
        SPLIT[si].append(s["g"].project(p))
for si, s in enumerate(side):
    for k in s["conn"]:
        t = s["g"].project(k)
        if k.distance(s["g"]) < 2 and 4 < t < s["g"].length - 4 and any(j != si and sg[j].distance(k) < 1.5 for j in stt.query(k.buffer(2))): SPLIT[si].append(t)
cl = sorted(cuts); limits = []
data_lim = []
for r, a, b, c, s, L in seg:
    for q in r.get("speed_limits") or []:
        v = (q.get("max_speed") or {}).get("value"); u, w = q.get("between") or (0, 1); lo, hi = max(u, min(a, b)), min(w, max(a, b))
        if v and v >= 40 and hi > lo: t = sorted((s + L * (lo - a) / (b - a), s + L * (hi - a) / (b - a))); data_lim.append((at_km(t[0]), at_km(t[1]), v))
def emit(g, code, w, one, name, lim):
    if g.length < 3: return
    c = list(g.simplify(.15).coords); a, b = nd(c[0]), nd(c[-1])
    if a == b and g.length < 30: return
    edges.append([a, b, code, round(w, 1), int(one), nm(name), [round(float(v), 1) for p in c for v in p], lim])
rname = lambda t: next((n for a, b, n in RN if a <= t <= b), "М34 Душанбе — Худжанд"); RN = []
for r, a, b, c, s, L in seg:
    n_ = (r["names"] or {}).get("primary")
    if n_ and "Tunnel" not in n_ and "road" not in n_ and "RB01" not in n_ and "РБ01" not in n_: RN.append((at_km(s), at_km(s + L), n_))
for a, b in zip(cl, cl[1:]):
    if b - a < 3: continue
    m = (a + b) / 2; i = min(int(np.searchsorted(sr, m)), len(vill) - 1); d = next((v for u, w, v in data_lim if u <= m <= w), None); emit(shapely.ops.substring(line, a, b), 1, W0, 0, rname(m), int(d or (60 if vill[i] else 90)))
NR = len(edges)
for si, s in enumerate(side):
    c = sorted({0.0, s["g"].length, *[round(t, 1) for t in SPLIT[si] if 5 < t < s["g"].length - 5]})
    for a, b in zip(c, c[1:]): emit(shapely.ops.substring(s["g"], a, b), s["code"], s["w"], s["one"], s["name"], 60 if s["code"] <= 2 else 40 if s["code"] == 3 else 20)
# только то, куда можно доехать от трассы
adj = defaultdict(set)
for e in edges: adj[e[0]].add(e[1]); adj[e[1]].add(e[0])
ok, st = {edges[0][0]}, [edges[0][0]]
while st:
    for v in adj[st.pop()]:
        if v not in ok: ok.add(v); st.append(v)
lost_e = sum(e[0] not in ok for e in edges); edges = [e for e in edges if e[0] in ok]; print("узлов", len(nodes), "отрезков", len(edges), "трассы", NR, "без связи с трассой убрано", lost_e, "сёла, км", round(vill.mean() * sr[-1] / 1000, 1))
# ---- покрытия
sh = unary_union([line.buffer(W0 / 2 + 1.8, cap_style="flat"), dirt, *[s["g"].buffer(s["w"] / 2 + .8) for s in side]]).difference(asph)
cov = [(r["subtype"], r["g"]) for r in bt.load(LS, "land_cover") if "Polygon" in r["g"].geom_type]; pick = lambda *k: unary_union([g.buffer(0) for t, g in cov if t in k] or [Polygon()]).intersection(DET).simplify(6)
CROP, TREE, GRASS_ = pick("crop"), pick("forest", "shrub"), pick("grass"); park = unary_union([r["g"].buffer(0) for r in bt.load(LS, "land_use") if "Polygon" in r["g"].geom_type and (r["subtype"] in ("park", "horticulture", "cemetery") or r["class"] in ("orchard", "vineyard", "grass", "garden"))] or [Polygon()]).intersection(DET); print("покрытия: поля, лес, трава, га", *[round(g.area / 1e4) for g in (CROP, TREE, GRASS_)])
white = []; free = unary_union([s["g"].buffer(s["w"] / 2 + 5) for s in side if s["code"] <= 3 or s["g"].distance(line) < 1] or [Polygon()])
for d in (-W0 / 2 + .4, W0 / 2 - .4): white += [q.buffer(.075, cap_style="flat") for l in lines(line.offset_curve(d)) for q in lines(l.difference(free))]
WH = unary_union(white)
# ---- отбойники, подпорные стенки, парапеты мостов
def runs(m, least):
    m = np.convolve(m, np.ones(7) / 7, "same") > .5; out, i = [], 0
    while i < len(m):
        j = i
        while j < len(m) and m[j] == m[i]: j += 1
        if m[i] and j - i >= least: out.append((i, j))
        i = j
    return out
inside = lambda L, pad=0: np.any([(sr >= a - pad) & (sr <= b + pad) for a, b in L], 0) if L else np.zeros(len(sr), bool)
def cut_rails(rails, side):  # отбойник не перегораживает съезд
    G = [s["g"].buffer(s["w"] / 2 + 1.2) for s in side]; t = STRtree(G); out = []
    for r in rails:
        l = LineString(np.array(r).reshape(-1, 2)) if len(r) > 3 else None
        if l is None: continue
        q = t.query(l, predicate="intersects"); l = l.difference(unary_union([G[i] for i in q])) if len(q) else l
        out += [np.round(np.array(k.coords), 1).ravel().tolist() for k in lines(l) if k.length > 4]
    return out
gap = np.array([free.contains(Point(p)) or free.distance(Point(p)) < 2 for p in R]); T_, BR = inside(tun, 4), inside(brid, 2); y0 = hh(R[:, 0], R[:, 1]); rails, curb = [], []; low, high = {}, {}
for sd in (-1, 1):
    p = R + N * sd * 32; d = hh(p[:, 0], p[:, 1]) - y0; low[sd] = d; o = R + N * sd * (W0 / 2 + 1.5)
    for a, b in runs((d < -2.6) & ~T_ & ~gap | BR & ~T_, 6): rails.append(np.round(o[a:b], 1).ravel().tolist())
    for a, b in runs((d > 11) & ~T_ & ~gap & ~BR, 8): curb.append(LineString((R + N * sd * (W0 / 2 + 2.1))[a:b]).buffer(.3, cap_style="flat"))
curb = unary_union(curb or [Polygon()]).difference(line.buffer(W0 / 2 + 1.3)).difference(free); par = unary_union([q.buffer(.22, cap_style="flat") for a, b in brid for d in (-W0 / 2 - 2, W0 / 2 + 2) for q in lines(shapely.ops.substring(line, a, b).offset_curve(d))] or [Polygon()]); par = par.difference(unary_union([s["g"].buffer(s["w"] / 2 + 1.2) for s in side if s["g"].distance(par) < 5] or [Polygon()]));  # перила моста не перекрывают съезд
rails = cut_rails(rails, side); wall = unary_union([curb, par]).difference(tl); print("отбойников", len(rails), "стенок, м", round(wall.area / .6))
# ---- галереи и тоннели: x, z, пол, влево/вправо 1 — открыто, высоты склона над кровлей
GAL = []
for a, b in tun:
    m = np.where((sr >= a) & (sr <= b))[0]; m = m[::1] if len(m) < 3 else np.unique(np.r_[m[0], m[::1], m[-1]]); full = (a == 0 and I0[0] is not None) or (b == sr[-1] and I0[1] is not None); t = []
    cap = {o: sample(d1, R[m, 0] + N[m, 0] * o, R[m, 1] + N[m, 1] * o) for o in (-26, -13, 0, 13, 26)}
    for q, i in enumerate(m): op = [0 if full else int(natural(*(np.array([v]) for v in (R[i] + N[i] * sd * 24)))[0] < prof[i] + 1.5) for sd in (-1, 1)]; t.append([round(float(R[i][0]), 1), round(float(R[i][1]), 1), round(float(y0[i]), 2), *op, *[round(float(max(c[q], prof[i] + (6.6 if abs(o) < 20 else -3))), 1) for o, c in cap.items()]])
    side_ = 1 if full and a == 0 else 2 if full else 0  # 1 — глухой конец в начале, 2 — в конце: добавляем точку за концом, чтобы закрыть склон
    if full:
        i = 0 if side_ == 1 else -1; q_ = R[i] - D[i] * 30 * (1 if side_ == 1 else -1); e = [round(float(q_[0]), 1), round(float(q_[1]), 1), t[i][2], 0, 0, *[round(float(max(sample(d1, *(np.array([v]) for v in (q_ + N[i] * o)))[0], prof[i] + (6.6 if abs(o) < 20 else -3))), 1) for o in (-26, -13, 0, 13, 26)]]; t = [e] + t if side_ == 1 else t + [e]
    GAL.append(dict(full=side_, p=t))
# ---- фонари, деревья
lamps, trees = [], []; ban = unary_union([line.buffer(W0 / 2 + 3.6), *[s["g"].buffer(s["w"] / 2 + 2) for s in side], V, tl, *[b["p"].buffer(1.6) for b in B]]); bp = [q for g_ in polys(ban) for q in houses.tiles(g_)]; bq = STRtree(bp)  # мелкие куски: проверка точек в десятки раз быстрее
for i in range(4, len(R) - 4, 7):
    if vill[i] and not T_[i] and not gap[i]: s = 1 if (i // 7) % 2 else -1; p = R[i] + N[i] * s * (W0 / 2 + 2.3); lamps.append((*p, math.atan2(-N[i][1] * s, -N[i][0] * s), 1))
T = []
for i in range(2, len(R) - 2, 2):
    for s in (-1, 1):
        if vill[i] and rnd.random() < .7: T.append((*(R[i] + N[i] * s * (W0 / 2 + 5.2 + rnd.random())), 2 if (i // 60) % 3 else 1))
        for _ in range(2): T.append((*(R[i] + N[i] * s * (W0 / 2 + 7 + rnd.random() ** 1.6 * 80) + rnd.normal(0, 2, 2)), [5, 5, 5, 5, 1, 3][rnd.integers(6)]))
rk = np.where(MT.query(RP)[0] < 330)[0]
for i in rk:
    for _ in range(2): a = rnd.random() * 6.28; T.append((*(RP[i] + np.array([math.cos(a), math.sin(a)]) * (RW[i] + 5 + rnd.random() * 24)), [2, 1, 1, 5][rnd.integers(4)]))
def scatter(g, per, kinds):
    for p in polys(g):
        x0, z0, x1, z1 = p.bounds; n = int(p.area / per); q = np.c_[rnd.uniform(x0, x1, n * 3), rnd.uniform(z0, z1, n * 3)]; q = q[shapely.contains_xy(p, q[:, 0], q[:, 1])][:n]; T.extend((x, z, kinds[rnd.integers(len(kinds))]) for x, z in q)
scatter(YARD, 130, [1, 3, 3, 0, 5]); scatter(TREE.intersection(line.buffer(300)), 420, [3, 3, 1, 5]); scatter(park, 260, [1, 3, 0]); scatter(line.buffer(260).intersection(DET), 1500, [5, 5, 5, 5, 3])
T = np.array(T); hit_ = np.zeros(len(T), bool); hit_[bq.query(shapely.points(T[:, :2]), predicate="intersects")[0]] = True; sl = np.abs(hh(T[:, 0] + 5, T[:, 1]) - hh(T[:, 0] - 5, T[:, 1])) / 10; sl = np.hypot(sl, (hh(T[:, 0], T[:, 1] + 5) - hh(T[:, 0], T[:, 1] - 5)) / 10); T = T[~hit_ & ((sl < .5) | ((T[:, 2] == 5) & (sl < .95)))]; seen = {}
for x, z, k in T:
    q = (int(x // 3), int(z // 3)); c = (int((x - X0) // C), int((z - Z0) // C))
    if q not in seen and CH.get(c, 9) == 0: seen[q] = 1; trees.append((x, z, int(k), .7 + rnd.random() * .5))
print("деревьев и кустов", len(trees), "фонарей", len(lamps)); props = []
for r in bt.load(LS, "infrastructure"):  # остановки из карты
    if r.get("class") == "bus_stop":
        p = r["g"].centroid; d = line.project(p)
        if p.distance(line) < 25 and 20 < d < sr[-1] - 20: i = int(np.searchsorted(sr, d)); s = 1 if np.dot(np.array([p.x, p.y]) - R[i], N[i]) > 0 else -1; q = R[i] + N[i] * s * (W0 / 2 + 3.4); props.append((*q, math.atan2(-N[i][0] * s, -N[i][1] * s) + math.pi, 2, 0)) if not T_[i] and not (len(bq.query(Point(*q).buffer(1), predicate="intersects")) and any(b["p"].distance(Point(*q)) < 2.5 for b in B)) else None
print("остановок", len(props))
# ---- нарезка
ps = lambda g: np.array(polys(g), object); LAY = [(ASPHALT, 0, ps(asph)), (DIRT, 0, ps(sh)), (WATER, 0, ps(V)), (STONE, .8, ps(wall)), "rock", (12, 0, ps(YARD)), (GRASS, 0, ps(park)), (15, 0, ps(TREE)), (FIELD, 0, ps(CROP)), (GRASS, 0, ps(GRASS_.intersection(YARD.buffer(60))) if B else np.array([], object)), (19, 0, None)]; TR = [STRtree(l[2]) if l != "rock" and l[2] is not None and len(l[2]) else None for l in LAY]
WL = [LineString(list(r.coords)[::-1]) for p in polys(wall) for r in [shapely.geometry.polygon.orient(p).exterior]]; PT = STRtree(polys(WH)); PW = np.array(polys(WH), object); WLT = STRtree(WL) if WL else None
def job(ij):
    from rasterio import features; from rasterio.transform import from_origin
    x, z = X0 + ij[0] * C, Z0 + ij[1] * C; bx = box(x, z, x + C, z + C); rest = bx; L = []; g = GR[ij]; g.x0, g.z0 = x, z; gy, gx = np.gradient(g.g, g.step); s = np.hypot(gx, gy); base_ = unary_union
    for l, t in zip(LAY, TR):
        if rest.is_empty: break
        if l == "rock":
            r = [shapely.geometry.shape(q) for q, v in features.shapes((s > .58).astype(np.uint8), transform=from_origin(x - 5, -(z - 5), 10, 10)) if v]; r = shapely.transform(unary_union([q.buffer(4).buffer(-4).simplify(4) for q in r if q.area > 500] or [Polygon()]), lambda c: c * [1, -1]).buffer(0); lay, dy = ROCK, 0
        elif l[2] is None: lay, dy, r = l[0], l[1], rest
        elif t is None: continue
        else: lay, dy = l[:2]; k = t.query(bx, predicate="intersects"); r = unary_union([shapely.intersection(q, bx) for q in l[2][k]]) if len(k) else Polygon()
        q = unary_union(polys(shapely.intersection(rest, r, grid_size=.02)) or [Polygon()])
        if not q.is_empty: L.append((lay, dy, q)); rest = unary_union(polys(shapely.difference(rest, q, grid_size=.02)) or [Polygon()])
    k = PT.query(bx, predicate="intersects"); L.append((PAINT, 0, unary_union(PW[k]) if len(k) else Polygon())); wq = [WL[i] for i in WLT.query(bx, predicate="intersects")] if WLT else []
    return cut_chunk(g, x, z, C, L, [(STONE, -.3, .8, MultiLineString(wq))])
DT = [k for k, v in CH.items() if v == 0]; print("режу", len(DT))
with mp.get_context("fork").Pool(4) as pool: GOT = dict(zip(DT, pool.imap(job, DT, chunksize=2)))
print("нарезано"); P = Pack(); off, G_ = [], []; tot = 0; IX = np.full(nI * nJ, -1, np.int32)
for (i, j), t in TL.items(): IX[j * nI + i] = tot; tot += t.size; G_.append(np.c_[np.r_[t[0, 0], np.diff(t[:, 0])], np.diff(t, axis=1)].ravel())
q = np.concatenate(G_).astype(np.int32); q = ((q << 1) ^ (q >> 31)).astype(np.uint32); assert q.max() < 65536; hb = np.r_[(q & 255).astype(np.uint8), (q >> 8).astype(np.uint8)]
crop_at = STRtree(ps(CROP)) if not CROP.is_empty else None; cov_t = [(t, g) for t, g in cov]; covs = STRtree([g for _, g in cov_t])
def ground(i, j):
    k = covs.query(Point(X0 + (i + .5) * C, Z0 + (j + .5) * C), predicate="within"); return FIELD if any(cov_t[a][0] == "crop" for a in k) else 19
LOW = {"varzob": -1e4, "zarafshon": -1e4, "istaravshan": 900 - ALT}[key]; E = [R[0], R[-1]]; yaw = lambda d: math.atan2(-d[0], -d[1]); ends = [[round(float(R[22][0]), 1), round(float(R[22][1]), 1), round(yaw(D[22]), 3)], [round(float(R[-23][0]), 1), round(float(R[-23][1]), 1), round(yaw(-D[-23]), 3)]]
head = dict(name="city", road=1, x0=X0, z0=Z0, x1=X1, z1=Z1, chunk=C, up=0, deep=1, alt=ALT, grid=dict(step=FINE, sp=P.add(IX), at=P.add(hb), n=int(tot)), far=dict(x0=FX0, z0=FZ0, step=C, n=fn, low=LOW, at=P.add(FAR.astype("<i2"))), chunks=[], names=names, nodes=nodes, edges=edges, signals=[], signs=[], marks=[], circuits=[], rails=rails, tun=GAL, ends=ends, km=[round(S0, 2), round(S1, 2)], len=round(float(sr[-1])))
by = {n_: defaultdict(list) for n_ in "tlbfp"}; co = lambda x, z: (int((x - X0) // C), int((z - Z0) // C)); nt = 0
for t in trees: by["t"][co(*t[:2])].append(t)
for t in lamps: by["l"][co(*t[:2])].append(t)
for b in B: by["b"][co(b["p"].centroid.x, b["p"].centroid.y)].append(b)
for f in FE: by["f"][co((f[0] + f[2]) / 2, (f[1] + f[3]) / 2)].append(f)
for t in props: by["p"][co(*t[:2])].append(t)
i2 = lambda l: P.add(np.array(l, "<i2"))
for (i, j), k in CH.items():
    x, z = X0 + i * C, Z0 + j * C; c = dict(i=i, j=j)
    if k == 0:
        a, idx = GOT[(i, j)]; c["v"] = P.add(a.view(np.uint8)); c["n"] = len(a); c["i32"] = int(idx.dtype == np.uint32); c["ix"] = P.add(idx); nt += len(idx) // 3; bb = by["b"][(i, j)]
        if bb: c["bp"] = P.add(np.concatenate([np.round((np.array(b["p"].exterior.coords[:-1]) - (x, z)) * 32).astype("<i2") for b in bb])); c["bm"] = P.add(np.array([[len(b["p"].exterior.coords) - 1, round(b["h"] * 10), b["st"], b["t"]] for b in bb], "<u2")); c["bs"] = P.add(np.array([v for b in bb for v in b["wall"][:len(b["p"].exterior.coords) - 1]], np.uint8))
        r_ = lambda v, o: round((v - o) * 32)
        if by["f"][(i, j)]: c["fe"] = i2([[r_(f[0], x), r_(f[1], z), r_(f[2], x), r_(f[3], z), f[4]] for f in by["f"][(i, j)]])
        if by["t"][(i, j)]: c["t"] = i2([[r_(t[0], x), r_(t[1], z), t[2], round(t[3] * 100)] for t in by["t"][(i, j)]])
        if by["l"][(i, j)]: c["l"] = i2([[r_(t[0], x), r_(t[1], z), round(t[2] * 1000), t[3]] for t in by["l"][(i, j)]])
        if by["p"][(i, j)]: c["p"] = i2([[r_(t[0], x), r_(t[1], z), round(math.atan2(math.sin(t[2]), math.cos(t[2])) * 1000), t[3] | t[4] << 6] for t in by["p"][(i, j)]])
    else: c["gl"] = ground(i, j)
    head["chunks"].append(c)
print("треугольников", nt, "точек рельефа", tot); P.write(OUT, "city", head); pickle.dump(dict(R=R, sr=sr, prof=prof, tun=tun, brid=brid, vill=vill, B=B, side=side, line=line, CH=CH, X0=X0, Z0=Z0), open(OUT / "road.pkl", "wb"))
