"""Места города для игры: [название, вид, x, z] из Overture (places, участки, инфраструктура).
    REG=khujand python places.py <папка parquet> <куда.json>"""
import json, sys; from lib import *; import build_tiles as bt
src, out = Path(sys.argv[1]), Path(sys.argv[2]); x0, z0, x1, z1 = bt.REG["box"]; L, seen = [], set()
seed = []  # названия домов, которых нет среди мест
for r in bt.load(src, "building"):
    if r.get("name") and "Polygon" in r["g"].geom_type:
        c = r["g"].centroid; k = bt.name_category(r["name"])
        if k is not None: seed.append({"n": r["name"], "c": k, "x": round(c.x), "z": round(c.y)})
for p in bt.build_pois(bt.load(src, "place"), bt.load(src, "land_use"), bt.load(src, "infrastructure"), seed):
    if x0 + 50 < p["x"] < x1 - 50 and z0 + 50 < p["z"] < z1 - 50 and p["n"].lower() not in seen and any(c.isalpha() for c in p["n"]): seen.add(p["n"].lower()); L.append([p["n"], p["c"], p["x"], p["z"]])
out.write_text(json.dumps(L, ensure_ascii=False, separators=(",", ":"))); print(len(L), "мест")
# заправки дальше 45 м от любой улицы из списка убраны вручную (Худжанд: «Сеганч», 63 м): к ним не подъехать
