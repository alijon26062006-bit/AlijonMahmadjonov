"""Собирает city.json для 3D-просмотра центра Душанбе.

Вход:
  <src>/*.geojson  — слои Overture (данные OpenStreetMap), см. extract_overture.py
  <dem>            — тайл Copernicus DEM GLO-30 (N38 E068)
Выход:
  ../city.json     — здания, дороги, вода, зелень, деревья, рельеф в метрах

Запуск: python build_city.py <папка_со_слоями> <dem.tif>
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import from_bounds
from scipy.ndimage import gaussian_filter, map_coordinates
from shapely.geometry import LineString, Point, Polygon, shape
from shapely.strtree import STRtree

# Центр и прямоугольник города (запад, юг, восток, север)
BBOX = (68.755, 38.556, 68.800, 38.594)
LON0, LAT0 = (BBOX[0] + BBOX[2]) / 2, (BBOX[1] + BBOX[3]) / 2
KX = math.cos(math.radians(LAT0)) * 111_320.0
KZ = 110_574.0
TERRAIN_MARGIN = 2_600.0  # метров рельефа вокруг города
TERRAIN_STEP = 40.0
BASE_ALT = 800.0  # от этой высоты над морем считаем y = 0

ROAD_CLASSES = {
    # класс: (код, ширина в метрах)
    "motorway": (0, 24), "trunk": (0, 22), "primary": (1, 18), "secondary": (2, 15),
    "tertiary": (3, 11), "residential": (4, 7), "unclassified": (4, 7),
    "living_street": (4, 6), "service": (5, 4.5), "pedestrian": (6, 6),
    "footway": (7, 2.5), "path": (7, 2), "steps": (7, 2.5), "cycleway": (7, 2.5),
    "track": (8, 3), "unknown": (4, 6),
}
GREEN = {  # (подтип, класс) -> код зелени
    "park": 0, "garden": 0, "grass": 1, "flowerbed": 2, "pitch": 3, "playground": 1,
    "recreation_ground": 1, "meadow": 1, "cemetery": 4, "forest": 5, "shrub": 6,
}
LANDMARKS = {
    # подстрока имени -> (подпись, высота если в данных нет, вид)
    "Қасри Миллат": ("Қасри Миллат — Дворец нации", 38, 4),
    "Китобхонаи миллии": ("Национальная библиотека", 36, 2),
    "Кохи Навруз": ("Кохи Навруз", 30, 2),
    "Парламент": ("Маджлиси Оли", 24, 2),
    "Театри опера": ("Театр оперы и балета им. Айни", 22, 2),
    "Hyatt Regency": ("Hyatt Regency", None, 5),
    "Маркази Исмоилия": ("Исмаилитский центр", None, 2),
    "Кохи Борбад": ("Кохи Борбад", 20, 2),
    "Кохи Вахдат": ("Кохи Вахдат", None, 2),
    "Вокзали роҳи оҳан": ("Железнодорожный вокзал", 16, 2),
    "Цирк": ("Цирк", 20, 2),
}
CIVIC = {"government", "civic", "hospital", "school", "university", "college",
         "public", "train_station", "church", "mosque", "library", "museum"}


def xz(lon: float, lat: float) -> tuple[float, float]:
    """Градусы -> метры: x на восток, z на юг (как в three.js)."""
    return (lon - LON0) * KX, (LAT0 - lat) * KZ


def dm(v: float) -> int:
    return int(round(v * 10))  # в дециметрах, чтобы файл был меньше


def ring_xz(coords) -> list[tuple[float, float]]:
    return [xz(c[0], c[1]) for c in coords]


def flat(points) -> list[int]:
    out: list[int] = []
    for x, z in points:
        out += [dm(x), dm(z)]
    return out


def seed(s: str) -> random.Random:
    return random.Random(int(hashlib.md5(s.encode()).hexdigest()[:8], 16))


def load(src: Path, name: str) -> list[dict]:
    p = src / f"{name}.geojson"
    return json.loads(p.read_text())["features"] if p.exists() else []


def polygons(geom) -> list[Polygon]:
    g = shape(geom)
    if g.geom_type == "Polygon":
        return [g]
    if g.geom_type == "MultiPolygon":
        return list(g.geoms)
    return []


def lines(geom) -> list[LineString]:
    g = shape(geom)
    if g.geom_type == "LineString":
        return [g]
    if g.geom_type == "MultiLineString":
        return list(g.geoms)
    return []


# ---------- рельеф ----------

def build_terrain(dem_path: Path, xmin, zmin, xmax, zmax) -> dict:
    x0, z0 = xmin - TERRAIN_MARGIN, zmin - TERRAIN_MARGIN
    x1, z1 = xmax + TERRAIN_MARGIN, zmax + TERRAIN_MARGIN
    nx = int((x1 - x0) / TERRAIN_STEP) + 1
    nz = int((z1 - z0) / TERRAIN_STEP) + 1
    lon_a, lat_b = LON0 + x0 / KX, LAT0 - z1 / KZ
    lon_b, lat_a = LON0 + x1 / KX, LAT0 - z0 / KZ
    with rasterio.open(dem_path) as r:
        pad = 0.01
        win = from_bounds(lon_a - pad, lat_b - pad, lon_b + pad, lat_a + pad, r.transform)
        a = r.read(1, window=win).astype(np.float64)
        tr = r.window_transform(win)
    # Copernicus — это поверхность с домами и деревьями; сглаживаем до рельефа земли
    a = gaussian_filter(a, sigma=3.5)
    xs = x0 + np.arange(nx) * TERRAIN_STEP
    zs = z0 + np.arange(nz) * TERRAIN_STEP
    gx, gz = np.meshgrid(xs, zs)
    lon = LON0 + gx / KX
    lat = LAT0 - gz / KZ
    col = (lon - tr.c) / tr.a
    row = (lat - tr.f) / tr.e
    h = map_coordinates(a, [row, col], order=1, mode="nearest") - BASE_ALT
    return {"x0": round(x0, 1), "z0": round(z0, 1), "step": TERRAIN_STEP, "nx": nx, "nz": nz,
            "h": [dm(v) for v in h.ravel()],
            "_grid": (h, x0, z0)}


# ---------- здания ----------

def guess_height(p: dict, area: float, poly: Polygon, rnd: random.Random) -> float:
    """Высота, если в данных её нет: по типу здания и площади пятна."""
    if p.get("height"):
        return float(p["height"])
    if p.get("num_floors"):
        return float(p["num_floors"]) * 3.2 + 1.2
    cls = p.get("class")
    if cls in ("house", "detached", "garage", "shed", "hut", "kiosk"):
        return rnd.choice([3.6, 4.2, 6.8]) if area > 90 else 3.4
    if area < 50:
        return 3.2
    if area < 160:
        return rnd.choice([3.6, 4.0, 6.8])  # частный дом, 1–2 этажа
    mrr = poly.minimum_rotated_rectangle
    ex = list(mrr.exterior.coords)
    sides = sorted([math.dist(ex[0], ex[1]), math.dist(ex[1], ex[2])])
    long_block = sides[0] > 0 and sides[1] / sides[0] > 2.6  # вытянутые жилые «панельки»
    if area < 450:
        return rnd.choice([6.8, 10.0, 13.2])
    if area < 1400:
        floors = rnd.choice([4, 5, 5, 5, 9]) if long_block else rnd.choice([3, 4, 5])
        return floors * 3.0 + 1.0
    floors = rnd.choice([5, 9, 9, 12]) if long_block else rnd.choice([3, 4, 5, 9])
    return floors * 3.0 + 1.0


def build_buildings(src: Path):
    out_h, out_k, out_c, out_p = [], [], [], []
    polys: list[Polygon] = []
    landmarks, flag = [], None
    feats = load(src, "building") + [dict(f, _part=True) for f in load(src, "building_part")]
    for f in feats:
        p = f["properties"]
        if p.get("is_underground"):
            continue
        for g in polygons(f["geometry"]):
            ext = ring_xz(g.exterior.coords)
            if (p.get("height") or 0) >= 150 and Polygon(ext).area < 400:
                c = Polygon(ext).centroid  # флагшток: в данных он записан как «здание»
                flag = {"x": round(c.x, 1), "z": round(c.y, 1), "h": float(p["height"])}
                continue
            poly = Polygon(ext).simplify(0.4)
            if poly.is_empty or poly.area < 12 or poly.geom_type != "Polygon":
                continue
            area = poly.area
            rnd = seed(p.get("id", "") + str(len(out_h)))
            h = guess_height(p, area, poly, rnd)
            name = p.get("name") or ""
            kind = 0
            if p.get("class") in CIVIC:
                kind = 2
            elif p.get("class") in ("industrial", "warehouse", "garages"):
                kind = 3
            elif h <= 7.5 and area < 260:
                kind = 1  # частный дом — цветная металлическая крыша
            for key, (label, h_def, k) in LANDMARKS.items():
                if key in name and area > 300:
                    kind = k
                    if h_def and not p.get("height"):
                        h = max(h, float(h_def))
                    c = poly.centroid
                    if not any(lm["name"] == label for lm in landmarks):
                        landmarks.append({"name": label, "x": round(c.x, 1), "z": round(c.y, 1), "h": round(h, 1)})
            if f.get("_part") or h >= 38:
                kind = 5 if kind in (0, 2) and h >= 30 else kind  # стеклянные высотки
            ring = list(poly.exterior.coords)[:-1]
            out_h.append(dm(h))
            out_k.append(kind)
            out_c.append(rnd.randrange(16))
            out_p.append(flat(ring))
            polys.append(poly)
    return {"h": out_h, "k": out_k, "c": out_c, "p": out_p}, polys, landmarks, flag


# ---------- дороги, вода, зелень ----------

def bridge_ranges(p: dict) -> tuple[list, bool]:
    ranges, tunnel = [], False
    for fl in p.get("road_flags") or []:
        vals = fl.get("values") or []
        between = fl.get("between") or [0, 1]
        if "is_tunnel" in vals:
            tunnel = True
        if "is_bridge" in vals:
            ranges.append([round(between[0], 3), round(between[1], 3)])
    return ranges, tunnel


def build_roads(src: Path):
    roads = {"c": [], "b": [], "p": []}
    rails = []
    road_lines = []
    for f in load(src, "segment"):
        p = f["properties"]
        for ln in lines(f["geometry"]):
            pts = ring_xz(ln.coords)
            if p.get("subtype") == "rail":
                rails.append(flat(pts))
                continue
            if p.get("subtype") != "road":
                continue
            code, width = ROAD_CLASSES.get(p.get("class") or "unknown", ROAD_CLASSES["unknown"])
            br, tunnel = bridge_ranges(p)
            if tunnel:
                continue
            roads["c"].append(code)
            roads["b"].append(br)
            roads["p"].append(flat(LineString(pts).simplify(0.3).coords))
            road_lines.append((LineString(pts), width, code))
    return roads, rails, road_lines


def build_water(src: Path):
    polys, wlines = [], []
    for f in load(src, "water"):
        p = f["properties"]
        if p.get("class") == "swimming_pool":
            continue
        for g in polygons(f["geometry"]):
            polys.append(flat(Polygon(ring_xz(g.exterior.coords)).simplify(0.5).exterior.coords))
        for ln in lines(f["geometry"]):
            w = {"river": 14, "canal": 7, "stream": 4, "ditch": 2, "drain": 2}.get(p.get("subtype") or "", 4)
            wlines.append({"w": w, "p": flat(LineString(ring_xz(ln.coords)).simplify(0.5).coords)})
    return polys, wlines


def build_green(src: Path):
    out, shapes = [], []
    for f in load(src, "land_use") + load(src, "land_cover"):
        p = f["properties"]
        key = p.get("class") if p.get("class") in GREEN else p.get("subtype")
        if key not in GREEN:
            continue
        for g in polygons(f["geometry"]):
            poly = Polygon(ring_xz(g.exterior.coords)).simplify(0.6)
            if poly.is_empty or poly.geom_type != "Polygon" or poly.area < 30:
                continue
            out.append({"t": GREEN[key], "p": flat(poly.exterior.coords)})
            shapes.append((poly, GREEN[key]))
    return out, shapes


# ---------- деревья ----------

def build_trees(green_shapes, road_lines, building_polys, bounds):
    """Чинары вдоль больших улиц и деревья в парках — Душанбе очень зелёный город."""
    tree = STRtree(building_polys)
    road_area_lines = [(ln, w) for ln, w, code in road_lines if code <= 6]
    road_tree = STRtree([ln.buffer(w / 2 + 0.6) for ln, w in road_area_lines])
    road_polys = [ln.buffer(w / 2 + 0.6) for ln, w in road_area_lines]
    xmin, zmin, xmax, zmax = bounds
    out: list[int] = []
    rnd = random.Random(7)

    def free(x: float, z: float) -> bool:
        if not (xmin < x < xmax and zmin < z < zmax):
            return False
        pt = Point(x, z)
        if any(building_polys[i].contains(pt) for i in tree.query(pt)):
            return False
        return not any(road_polys[i].contains(pt) for i in road_tree.query(pt))

    def add(x: float, z: float, s: float) -> None:
        out.extend([dm(x), dm(z), int(s * 100)])

    for ln, w, code in road_lines:  # аллеи вдоль улиц
        if code > 4:
            continue
        spacing = 9.0 if code <= 3 else 13.0
        off = w / 2 + 2.2
        n = int(ln.length // spacing)
        for i in range(n):
            d = (i + 0.5) * spacing
            a, b = ln.interpolate(d), ln.interpolate(min(d + 1.0, ln.length))
            dx, dz = b.x - a.x, b.y - a.y
            ln_ = math.hypot(dx, dz) or 1.0
            nx, nz = -dz / ln_, dx / ln_
            for side in (-1, 1):
                if code == 4 and rnd.random() < 0.45:
                    continue
                x, z = a.x + nx * off * side, a.y + nz * off * side
                if free(x, z):
                    add(x, z, rnd.uniform(0.8, 1.25) * (1.15 if code <= 2 else 1.0))
    for poly, t in green_shapes:  # парки и газоны
        density = {0: 1 / 110, 1: 1 / 420, 2: 0, 3: 0, 4: 1 / 160, 5: 1 / 70, 6: 1 / 160}[t]
        n = min(int(poly.area * density), 4000)
        if n <= 0:
            continue
        x0, z0, x1, z1 = poly.bounds
        placed = tries = 0
        while placed < n and tries < n * 6:
            tries += 1
            x, z = rnd.uniform(x0, x1), rnd.uniform(z0, z1)
            if poly.contains(Point(x, z)) and free(x, z):
                add(x, z, rnd.uniform(0.7, 1.3))
                placed += 1
    return out


def main() -> None:
    src, dem = Path(sys.argv[1]), Path(sys.argv[2])
    xmin, zmax = xz(BBOX[0], BBOX[1])
    xmax, zmin = xz(BBOX[2], BBOX[3])
    bounds = (xmin, zmin, xmax, zmax)
    terrain = build_terrain(dem, *bounds)
    buildings, bpolys, landmarks, flag = build_buildings(src)
    roads, rails, road_lines = build_roads(src)
    water, wlines = build_water(src)
    green, gshapes = build_green(src)
    trees = build_trees(gshapes, road_lines, bpolys, bounds)
    if flag:
        landmarks.insert(0, {"name": "Флагшток, 165 м", "x": flag["x"], "z": flag["z"], "h": flag["h"]})
    terrain.pop("_grid")
    city = {
        "origin": [LON0, LAT0], "bounds": [round(v, 1) for v in bounds], "units": "dm",
        "terrain": terrain, "buildings": buildings, "roads": roads, "rails": rails,
        "water": water, "waterLines": wlines, "green": green, "trees": trees,
        "landmarks": landmarks, "flag": flag,
        "credits": "© OpenStreetMap contributors (ODbL), Overture Maps Foundation, "
                   "Microsoft ML Buildings (ODbL); рельеф: Copernicus DEM GLO-30 © DLR e.V., "
                   "© Airbus Defence and Space GmbH, ESA/EU",
    }
    out = Path(__file__).resolve().parent.parent / "city.json"
    out.write_text(json.dumps(city, ensure_ascii=False, separators=(",", ":")))
    print(f"зданий {len(buildings['h'])}, дорог {len(roads['p'])}, деревьев {len(trees) // 3}, "
          f"ориентиров {len(landmarks)}, файл {out.stat().st_size / 1e6:.1f} МБ")


if __name__ == "__main__":
    main()
