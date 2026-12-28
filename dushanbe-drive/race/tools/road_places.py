"""Места вдоль трассы для игры и описание района для regions.json: REG=varzob python road_places.py <папка после road.py> <places.json> <division.parquet>
Только то, что есть в открытых данных и к чему можно подъехать: не дальше 60 м от улицы карты."""
import json, math, pickle, shapely, sys; from lib import *; import build_tiles as bt; from shapely.strtree import STRtree
src, out = Path(sys.argv[1]), Path(sys.argv[2]); m = json.loads((src / "city.json").read_text()); L, seen = [], set(); E = [LineString(np.array(e[6]).reshape(-1, 2)) for e in m["edges"]]; tr = STRtree(E); g = pickle.load(open(src / "road.pkl", "rb")); line, tun = g["line"], g["tun"]
seed = []
for r in bt.load(src / "src", "building"):
    if r.get("name") and "Polygon" in r["g"].geom_type:
        c = r["g"].centroid; k = bt.name_category(r["name"])
        if k is not None: seed.append({"n": r["name"], "c": k, "x": round(c.x), "z": round(c.y)})
far = 0
for p in bt.build_pois(bt.load(src / "src", "place"), bt.load(src / "src", "land_use"), bt.load(src / "src", "infrastructure"), seed):
    q = Point(p["x"], p["z"]); d = E[tr.nearest(q)].distance(q); s = line.project(q); n = p["n"].strip()
    if d > (36 if p["c"] == 8 else 60) or not 150 < s < line.length - 150 or any(a - 30 < s < b + 30 for a, b in tun): far += 1; continue
    if n.lower() in seen or not any(c.isalpha() for c in n): continue
    seen.add(n.lower()); L.append([n, p["c"], p["x"], p["z"]])
# сёла и города у дороги: точка — ближайшее место на улице карты, название — из открытых данных
R_ = json.loads((Path(__file__).parent / "regions.json").read_text())[__import__("os").environ["REG"]]; KX, KZ = math.cos(math.radians(R_["lat0"])) * 111320, 110574; towns = 0
for r in __import__("pyarrow.parquet", fromlist=["x"]).read_table(sys.argv[3]).to_pylist():
    if r["country"] != "TJ" or r["subtype"] != "locality" or not (r["names"] or {}).get("primary"): continue
    g_ = shapely.from_wkb(r["geometry"]); q = Point((g_.x - R_["lon0"]) * KX, (R_["lat0"] - g_.y) * KZ); e = E[tr.nearest(q)]
    if e.distance(q) > 900: continue
    q = e.interpolate(e.project(q)); s = line.project(q); n = r["names"]["primary"].strip()
    if not 150 < s < line.length - 150 or any(a - 60 < s < b + 60 for a, b in tun) or n.lower() in seen or any(math.hypot(p[2] - q.x, p[3] - q.y) < 60 for p in L): continue
    seen.add(n.lower()); towns += 1; L.append([n, 0, round(q.x), round(q.y)])
# улицы сёл с настоящими названиями: по ним заказывают такси и ищут на карте
ways = {}
for (a, b, code, w, one, nm, pts, *_), e in zip(m["edges"], E):
    n = m["names"][nm] if isinstance(nm, int) else nm
    if n and code >= 2 and not n.lower().startswith(("м34", "нақби")) and (n not in ways or e.length > ways[n].length): ways[n] = e
for n, e in ways.items():
    q = e.interpolate(e.length / 2)
    if e.length > 60 and n.lower() not in seen and not any(math.hypot(p[2] - q.x, p[3] - q.y) < 250 for p in L): seen.add(n.lower()); L.append([n, 0, round(q.x), round(q.y)])
streets = len(L)
cov = sorted(line.project(Point(p[2], p[3])) for p in L); print("самый длинный кусок без мест, км", round(max(np.diff([0, *cov, line.length])) / 1000, 1))
out.write_text(json.dumps(L, ensure_ascii=False, separators=(",", ":"))); from collections import Counter; print(len(L), "мест, из них сёл", towns, "; далеко от дороги", far, Counter(p[1] for p in L)); print([p[0] for p in L][-60:])
