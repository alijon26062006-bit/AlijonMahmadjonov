"""Собирает весь Душанбе для 3D-просмотра: кварталы 1×1 км, рельеф, обзорную карту и список мест.

Вход:
  <src>/*.parquet — слои Overture Maps (данные OpenStreetMap), см. extract_overture.py
  <dem...>        — тайлы Copernicus DEM GLO-30 (N38 E068 и N38 E069)
Выход (папка ../data):
  index.json      — размеры, список кварталов, палитра, подписи об источниках
  terrain.json    — рельеф в base64: fine — город, сетка 50 м, Int16 в дециметрах;
                    outer — окрестности с горами, сетка 250 м, Int16 по 0,5 м
  overview.jpg    — плоская карта всего города (дальний план и мини-карта)
  pois.json       — места: больницы, аптеки, гостиницы, рынки и т. д.
  packs/<I>_<J>.json — пакеты кварталов 3×3 км: {квартал: base64 двоичного блока 1×1 км}

Запуск: python build_tiles.py <папка_со_слоями> <dem1.tif> [<dem2.tif>]
"""
from __future__ import annotations

import base64
import hashlib
import heapq
import json
import math
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import rasterio
import shapely
import shapely.ops
from PIL import Image
from rasterio import features
from rasterio.merge import merge
from rasterio.transform import from_origin
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import factorized
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import substring
from shapely.strtree import STRtree

REG = json.loads((Path(__file__).resolve().parents[2] / "race/tools/regions.json").read_text())[os.environ.get("REG", "dushanbe")]  # город: REG=khujand
BBOX = tuple(REG["bbox"])  # запад, юг, восток, север
LON0, LAT0 = REG["lon0"], REG["lat0"]  # начало координат (Душанбе — у Дворца нации)
KX = math.cos(math.radians(LAT0)) * 111_320.0
KZ = 110_574.0
TILE = 1000  # квартал, м
PACK = 3  # кварталов в стороне пакета
STEP = 50  # шаг сетки рельефа города, м
CSTEP = 250  # шаг сетки окрестностей, м
OUTER = 26_000  # сколько окрестностей вокруг города, м
BASE_ALT = float(REG["alt"])  # от этой высоты над морем считаем y = 0
X0 = math.floor((BBOX[0] - LON0) * KX / TILE) * TILE
X1 = math.ceil((BBOX[2] - LON0) * KX / TILE) * TILE
Z0 = math.floor((LAT0 - BBOX[3]) * KZ / TILE) * TILE
Z1 = math.ceil((LAT0 - BBOX[1]) * KZ / TILE) * TILE
NTX, NTZ = (X1 - X0) // TILE, (Z1 - Z0) // TILE

# ---- палитра: одна и та же для обзорной карты и для кварталов ----
GROUND = "#b7ae9d"
WATER = "#4f8496"
GROUND_TYPES = ["#6f9950", "#84a85a", "#9aa860", "#5f9a56", "#8f9a72", "#6b8f52", "#9aa172",
                "#b5b277", "#bfae8c", "#a8ab78", "#9c9a94", "#a9a59c", "#b59f80"]
PARK, GRASS, FLOWER, PITCH, CEMETERY, FOREST, SHRUB, CROP, BARREN, DRYGRASS, PAVED, INDUSTRIAL, CONSTRUCTION = range(13)
ROAD_COL = ["#4a4b4d", "#4a4b4d", "#4f5052", "#4f5052", "#5a5b5c", "#636363", "#c9c2b4", "#c7bea9", "#8a7a60"]
ROOF_GRAY = ["#6f6c68", "#7d7a74", "#8a8580", "#5f5d5a", "#9b958c", "#6b665e"]
ROOF_METAL = ["#4f7f5a", "#8e3b2f", "#3d5f8c", "#a7adb3", "#6d2e35", "#2f6b6b", "#b8bcc0"]

LAND_COVER = {"forest": FOREST, "shrub": SHRUB, "crop": CROP, "barren": BARREN, "grass": DRYGRASS}
LAND_USE = {"park": PARK, "garden": PARK, "village_green": PARK, "grass": GRASS, "flowerbed": FLOWER,
            "pitch": PITCH, "playground": GRASS, "recreation_ground": GRASS, "meadow": DRYGRASS,
            "cemetery": CEMETERY, "grave_yard": CEMETERY, "farmland": CROP, "orchard": PARK,
            "allotments": PARK, "industrial": INDUSTRIAL, "construction": CONSTRUCTION,
            "greenfield": CONSTRUCTION, "plaza": PAVED, "quarry": BARREN}

VEHICLE = {"motorway": 0, "trunk": 0, "primary": 1, "secondary": 2, "tertiary": 3, "residential": 4,
           "unclassified": 4, "living_street": 4, "unknown": 4, "service": 5, "track": 8}
FOOT = {"footway": 2.5, "path": 2.0, "steps": 2.5, "cycleway": 2.5, "bridleway": 2.0}
CLEAR = 5.6  # от нижней дороги до верха настила: 4,5 м просвета и 1,1 м балки
LIFT = [0.30, 0.30, 0.26, 0.24, 0.20, 0.16, 0.14, 0.12, 0.12, 0.12]
# виды разметки: 0 без линий, 1/2/3 — две стороны по 2/4/6 полос, 4/5/6 — одностороннее 1/2/3 полосы,
# 7 грунт, 8 плитка (пешеходная улица, надземный переход), 9 рельсы
PLAIN, DIRT, PAVING, RAIL = 0, 7, 8, 9

LANDMARKS = {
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
CIVIC = {"government", "civic", "hospital", "school", "university", "college", "kindergarten", "public",
         "train_station", "church", "mosque", "cathedral", "library", "museum"}
CIVIC_SUB = {"civic", "medical", "education", "religious"}
# категории мест: 0 достопримечательности, 1 больницы, 2 аптеки, 3 гостиницы, 4 учёба, 5 еда,
# 6 магазины и рынки, 7 банки, 8 заправки, 9 мечети и храмы, 10 транспорт, 11 госучреждения, 12 отдых
PLACE_CAT = {
    "hospital": 1, "health_care": 1, "dental_clinic": 1, "outpatient_care_facility": 1, "walk_in_clinic": 1,
    "specialized_health_care": 1, "diagnostics_imaging_or_lab_service": 1, "pharmacy_and_drug_store": 2,
    "hotel": 3, "lodging": 3, "private_lodging": 3,
    "college_university": 4, "place_of_learning": 4, "education": 4, "middle_school": 4, "high_school": 4,
    "specialty_school": 4, "preschool": 4, "campus_building": 4, "library": 4,
    "restaurant": 5, "cafe": 5, "coffee_shop": 5, "fast_food_restaurant": 5, "casual_eatery": 5, "food_service": 5,
    "bar": 5, "lounge": 5,
    "shopping_mall": 6, "shopping": 6, "department_store": 6, "food_and_beverage_store": 6, "farmers_market": 6,
    "fashion_and_apparel_store": 6, "electronics_store": 6, "warehouse_club_store": 6, "convenience_store": 6,
    "bank_or_credit_union": 7, "gas_station": 8, "muslim_place_of_worship": 9, "christian_place_of_worship": 9,
    "airport": 10, "train_station": 10, "air_transport_facility_or_service": 10,
    "government_office": 11, "embassy": 11, "police_station": 11,
    "park": 12, "museum": 12, "theatre_venue": 12, "movie_theater": 12, "stadium_arena": 12, "zoo": 12,
    "monument": 12, "historic_site": 12, "amusement_park": 12, "performing_arts_venue": 12, "cultural_center": 12,
}
NAME_CAT = [  # по словам в названии зданий OSM (таджикский и русский)
    (("беморхон", "больниц", "госпитал", "клиник", "поликлиник", "таваллудхон", "роддом", "диспансер"), 1),
    (("дорухон", "аптек"), 2), (("меҳмонхон", "мехмонхон", "гостиниц", "hotel", "отель", "хостел"), 3),
    (("мактаб", "школ", "гимнази", "литсей", "лицей", "донишгоҳ", "донишгох", "университет", "донишкада",
      "институт", "коллеҷ", "колледж", "кӯдакистон", "детский сад"), 4),
    (("чойхон", "ресторан", "кафе", "ошхон", "тарабхон"), 5),
    (("бозор", "рынок", "супермаркет", "маркет", "магазин", "мағоза", "савдо", "молл", "универмаг"), 6),
    (("бонк", "банк"), 7), (("азс", "заправ", "нефть", "benzoil", "газпром"), 8),
    (("масҷид", "масчид", "мечеть", "калисо", "церковь", "собор"), 9),
    (("вокзал", "фурудгоҳ", "аэропорт", "автовокзал", "автостанци", "терминал"), 10),
    (("вазорат", "министерств", "хукумат", "ҳукумат", "суд", "сафорат", "посольств", "милитсия"), 11),
    (("боғ", "парк", "театр", "осорхона", "музей", "варзишгоҳ", "стадион", "кинотеатр", "сирк"), 12),
]


def to_xz(c: np.ndarray) -> np.ndarray:
    """Градусы -> метры: x на восток, z на юг (как в three.js)."""
    out = np.empty_like(c)
    out[:, 0] = (c[:, 0] - LON0) * KX
    out[:, 1] = (LAT0 - c[:, 1]) * KZ
    return out


def load(src: Path, name: str) -> list[dict]:
    rows = pq.read_table(src / f"{name}.parquet").to_pylist()
    geoms = shapely.transform(shapely.from_wkb([r["geometry"] for r in rows]), to_xz)
    for r, g in zip(rows, geoms):
        r["g"] = g
        r["name"] = (r.get("names") or {}).get("primary")
    return rows


def rnd_for(s: str) -> random.Random:
    return random.Random(int(hashlib.md5(s.encode()).hexdigest()[:8], 16))


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def clean(p: Polygon, tol: float) -> list[Polygon]:
    """Упрощает контур и чинит самопересечения."""
    q = p.simplify(tol)
    return polys_of(q if q.is_valid else q.buffer(0))


def polys_of(g) -> list[Polygon]:
    if g is None or g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    if g.geom_type in ("MultiPolygon", "GeometryCollection"):
        return [p for q in g.geoms for p in polys_of(q)]
    return []


def lines_of(g) -> list[LineString]:
    if g is None or g.is_empty:
        return []
    if g.geom_type == "LineString":
        return [g]
    if g.geom_type in ("MultiLineString", "GeometryCollection"):
        return [p for q in g.geoms for p in lines_of(q)]
    return []


# ---------- рельеф ----------

class Terrain:
    def __init__(self, dem_paths: list[Path]):
        cx0, cz0 = X0 - OUTER, Z0 - OUTER
        cnx, cnz = (X1 - X0 + 2 * OUTER) // CSTEP + 1, (Z1 - Z0 + 2 * OUTER) // CSTEP + 1
        lon_a, lon_b = LON0 + cx0 / KX - 0.02, LON0 + (cx0 + (cnx - 1) * CSTEP) / KX + 0.02
        lat_b, lat_a = LAT0 - cz0 / KZ + 0.02, LAT0 - (cz0 + (cnz - 1) * CSTEP) / KZ - 0.02
        srcs = [rasterio.open(p) for p in dem_paths]
        mosaic, tr = merge(srcs, bounds=(lon_a, lat_a, lon_b, lat_b))
        dem = mosaic[0].astype(np.float64)

        def sample(a, xs, zs):
            gx, gz = np.meshgrid(xs, zs)
            col = (LON0 + gx / KX - tr.c) / tr.a - 0.5
            row = (LAT0 - gz / KZ - tr.f) / tr.e - 0.5
            return map_coordinates(a, [row, col], order=1, mode="nearest") - BASE_ALT

        # окрестности: настоящие горы, сетка 250 м
        coarse = sample(gaussian_filter(dem, 4.0), cx0 + np.arange(cnx) * CSTEP, cz0 + np.arange(cnz) * CSTEP)
        self.coarse = np.round(coarse * 2).astype(np.int16)  # по 0,5 м
        self.cx0, self.cz0, self.cnx, self.cnz = cx0, cz0, cnx, cnz
        # город: Copernicus — это поверхность с домами и деревьями, сглаживаем до земли
        nx, nz = (X1 - X0) // STEP + 1, (Z1 - Z0) // STEP + 1
        xs, zs = X0 + np.arange(nx) * STEP, Z0 + np.arange(nz) * STEP
        fine = sample(gaussian_filter(dem, 3.0), xs, zs)
        gx, gz = np.meshgrid(xs, zs)
        cb = map_coordinates(self.coarse / 2.0, [(gz - cz0) / CSTEP, (gx - cx0) / CSTEP], order=1)
        edge = np.minimum(np.minimum(gx - X0, X1 - gx), np.minimum(gz - Z0, Z1 - gz))
        w = smooth(edge / 300.0)  # у края города сходимся к сетке окрестностей, чтобы не было щелей
        self.fine = np.round((cb * (1 - w) + fine * w) * 10).astype(np.int16)  # в дециметрах
        self.g = self.fine / 10.0
        self.nx, self.nz = nx, nz

    def h(self, x, z):
        """Высота земли: ровно как у треугольников рельефа на экране."""
        fx = np.clip((np.asarray(x, float) - X0) / STEP, 0, self.nx - 1.0001)
        fz = np.clip((np.asarray(z, float) - Z0) / STEP, 0, self.nz - 1.0001)
        j, i = fx.astype(int), fz.astype(int)
        u, v = fx - j, fz - i
        g = self.g
        h00, h10, h01, h11 = g[i, j], g[i, j + 1], g[i + 1, j], g[i + 1, j + 1]
        return np.where(u + v <= 1, h00 + u * (h10 - h00) + v * (h01 - h00),
                        h11 + (1 - u) * (h01 - h11) + (1 - v) * (h10 - h11))


# ---------- кварталы ----------

class Tiles:
    def __init__(self):
        self.t: dict[tuple[int, int], dict] = defaultdict(lambda: defaultdict(list))

    @staticmethod
    def key(x: float, z: float) -> tuple[int, int] | None:
        i, j = int((x - X0) // TILE), int((z - Z0) // TILE)
        return (i, j) if 0 <= i < NTX and 0 <= j < NTZ else None

    @staticmethod
    def origin(k) -> tuple[float, float]:
        return X0 + k[0] * TILE, Z0 + k[1] * TILE

    def rel(self, k, xy: np.ndarray) -> np.ndarray:
        ox, oz = self.origin(k)
        return np.clip(np.round((xy - (ox, oz)) * 10), -32000, 32000).astype(np.int16)


def dm(v) -> int:
    return int(round(float(v) * 10))


# ---------- дороги ----------

def oneway(r: dict) -> bool:
    for a in r.get("access_restrictions") or []:
        w = a.get("when") or {}
        if a.get("access_type") == "denied" and w.get("heading") == "backward" and not w.get("mode") and not w.get("using"):
            return True
    return False


def flag_ranges(r: dict, flag: str) -> list[tuple[float, float]]:
    out = []
    for fl in r.get("road_flags") or r.get("rail_flags") or []:
        if flag in (fl.get("values") or []):
            b = fl.get("between") or [0.0, 1.0]
            out.append((float(b[0]), float(b[1])))
    return out


def level_at(r: dict, frac: float) -> int:
    for lv in r.get("level_rules") or []:
        b = lv.get("between") or [0.0, 1.0]
        if b[0] - 1e-6 <= frac <= b[1] + 1e-6:
            return int(lv.get("value") or 0)
    return 0


def road_shape(cls: str, sub: str | None, one: bool, unpaved: bool) -> tuple[int, int, float]:
    """Класс дороги -> (код, вид разметки, ширина в метрах)."""
    code = VEHICLE[cls]
    if code <= 3:
        lanes = {0: (6, 3), 1: (4, 2), 2: (4, 2), 3: (2, 2)}[code][1 if one else 0]
        if sub == "link":
            lanes = 1 if one else 2
        mt = {2: 1, 4: 2, 6: 3}[lanes] if not one else {1: 4, 2: 5, 3: 6}[lanes]
        return code, mt, 4.6 if lanes == 1 else lanes * 3.5 + 0.6
    if code == 8 or unpaved:
        return code, DIRT, 3.2 if code == 8 else 5.0
    if code == 5:
        return code, PLAIN, 3.5 if sub in ("driveway", "parking_aisle", "alley") else 4.2
    return code, PLAIN, 5.2 if cls == "living_street" else 6.2


class Roads:
    def __init__(self, rows: list[dict], terrain: Terrain, water_geoms: list):
        self.terrain = terrain
        self.seg: list[dict] = []
        self.foot: list[dict] = []
        conn: dict[str, list[tuple[int, float]]] = defaultdict(list)
        self.links: dict[str, list[tuple[int, float]]] = defaultdict(list)  # то же, но со дворами и грунтовками
        for r in rows:
            g = r["g"]
            if g.geom_type != "LineString" or g.length < 1.0:
                continue
            cls = r.get("class") or "unknown"
            if r["subtype"] == "rail":
                self.seg.append({"g": g, "code": 9, "mt": RAIL, "w": 3.4, "one": False, "name": None,
                                 "bridges": flag_ranges(r, "is_bridge"), "r": r, "rail": True, "conn": []})
                continue
            if r["subtype"] != "road":
                continue
            if cls in FOOT or cls == "pedestrian":
                d = {"g": g, "w": FOOT.get(cls, 6.0), "cls": cls, "sub": r.get("subclass"), "r": r,
                     "tunnels": flag_ranges(r, "is_tunnel"), "bridges": flag_ranges(r, "is_bridge")}
                self.foot.append(d)
                continue
            if cls not in VEHICLE:
                continue
            one = oneway(r)
            unpaved = any((s.get("value") in ("unpaved", "gravel", "dirt")) and not s.get("between")
                          for s in r.get("road_surface") or [])
            code, mt, w = road_shape(cls, r.get("subclass"), one, unpaved)
            si = len(self.seg)
            cs = [(c["connector_id"], float(c["at"]) * g.length) for c in r.get("connectors") or []]
            self.seg.append({"g": g, "code": code, "mt": mt, "w": w, "one": one, "name": r["name"],
                             "bridges": flag_ranges(r, "is_bridge"), "r": r, "conn": cs})
            for cid, d in cs:
                self.links[cid].append((si, d))
                if code <= 4:
                    conn[cid].append((si, d))
        self.conn = conn
        self.veh_idx = [i for i, s in enumerate(self.seg) if s["code"] <= 4]
        self.veh_tree = STRtree([self.seg[i]["g"] for i in self.veh_idx])
        water_tree = STRtree(water_geoms) if water_geoms else None
        # перекрёстки: три и более «плеч» машинных дорог в одном узле
        for si in self.veh_idx:
            s = self.seg[si]
            L = s["g"].length
            s["junc"] = []
            for cid, d in s["conn"]:
                arms, wmax = 0, 0.0
                for sj, dj in conn[cid]:
                    o = self.seg[sj]
                    arms += 1 if dj < 0.5 or dj > o["g"].length - 0.5 else 2
                    if sj != si:
                        wmax = max(wmax, o["w"])
                if arms >= 3 and wmax > 0:
                    s["junc"].append((d, min(wmax / 2 + 2.0, 14.0), cid))
        # мосты: где настил начинается и кончается
        for si, s in enumerate(self.seg):
            L = s["g"].length
            s["br"] = [(a * L, b * L) for a, b in s["bridges"] if (b - a) * L >= 2]
            s["up"], s["deck"] = [], []
        self.profile(water_tree)

    def profile(self, water_tree) -> None:
        """Высота мостов и подходов к ним.

        В OpenStreetMap мостом отмечен только сам пролёт, поэтому подъём нужно начинать раньше, на подходах.
        Дороги вокруг мостов разбиты на точки; у настила есть наименьшая высота (вода, просвет над нижней
        дорогой), а дальше она спадает вдоль дорог с уклоном не круче GRADE и плавно переходит в землю.
        """
        LAW, STEP_M, REACH = {0: 0.05, 1: 0.055, 2: 0.06, 3: 0.065}, 4.0, 190.0
        segs = [i for i, s in enumerate(self.seg) if s["br"]]
        # какие дороги рядом: обход по узлам от мостов
        near, front = dict.fromkeys((i for i in segs), 0.0), list(segs)
        while front:
            nxt = []
            for si in front:
                for cid, _ in self.seg[si]["conn"]:
                    for sj, _ in self.links[cid]:
                        d = near[si] + (0 if self.seg[si]["br"] else self.seg[si]["g"].length)
                        if d < REACH and d < near.get(sj, 1e9):
                            near[sj] = d
                            nxt.append(sj)
            front = nxt
        node: dict = {}
        base, lift, deck, edges, line = [], [], [], [], {}
        grade = []
        for si in near:
            s = self.seg[si]
            g, L = s["g"], s["g"].length
            at = {round(min(max(d, 0.0), L), 3): c for c, d in s["conn"]}
            ds = sorted(set(at) | {0.0, round(L, 3)} | {round(v, 3) for r in s["br"] for v in r} | {round(v, 3) for v in np.arange(0, L, STEP_M)})
            xy = shapely.get_coordinates(shapely.line_interpolate_point(g, ds))
            hs = self.terrain.h(xy[:, 0], xy[:, 1])
            ids = []
            for d, h in zip(ds, hs):
                key = at.get(d, (si, d))
                if key not in node:
                    node[key] = len(base)
                    base.append(float(h)); deck.append(True); lift.append(0.0)
                n = node[key]
                if not any(a - 1e-3 <= d <= b + 1e-3 for a, b in s["br"]):
                    deck[n] = False
                ids.append(n)
            line[si] = (np.array(ds), ids, xy)
            for (d0, n0), (d1, n1) in zip(zip(ds, ids), zip(ds[1:], ids[1:])):
                if n0 != n1:
                    edges.append((n0, n1, max(d1 - d0, 0.05), LAW.get(s["code"], 0.07)))
        for cid in {c for si in near for c, _ in self.seg[si]["conn"]}:  # узел, куда подходит и обычная дорога, стоит на земле
            if cid in node and any(sj not in near for sj, _ in self.links[cid]):
                deck[node[cid]] = False
        for si in segs:  # концы настила стоят на берегу, если дальше не продолжается другой мост
            ds, ids, _ = line[si]
            for r in self.seg[si]["br"]:
                for v in r:
                    n = ids[int(np.argmin(np.abs(ds - v)))]
                    if 0.01 < v < self.seg[si]["g"].length - 0.01 or all(not self.seg[sj]["br"] or sj == si for c, d in self.seg[si]["conn"] if abs(d - v) < 0.01 for sj, _ in self.links[c]):
                        deck[n] = False
        base, deck = np.array(base), np.array(deck)
        e0, e1 = np.array([e[0] for e in edges]), np.array([e[1] for e in edges])
        el, eg = np.array([e[2] for e in edges]), np.array([e[3] for e in edges])
        ground = base.copy()

        def relax(y, n, free, k=1.0):  # усреднение соседей с весом 1/длина
            w = 1 / np.maximum(el, 1.0)
            tot = np.bincount(e0, w, len(y)) + np.bincount(e1, w, len(y))
            for _ in range(n):
                acc = np.bincount(e0, w * y[e1], len(y)) + np.bincount(e1, w * y[e0], len(y))
                m = np.where(tot > 0, acc / np.maximum(tot, 1e-9), y)
                y = np.where(free, y + (m - y) * k, y)
            return y
        base = relax(base, 6000, deck)  # между берегами настил прямой
        need = np.where(deck, np.maximum(base, ground + 0.45), base)
        order = sorted(segs, key=lambda i: level_at(self.seg[i]["r"], 0.5))
        everything = [i for i, s in enumerate(self.seg) if s["code"] <= 5 or s.get("rail")]
        tree = STRtree([self.seg[i]["g"] for i in everything])
        crossings = []
        for si in order:
            ds, ids, xy = line[si]
            s = self.seg[si]
            for da, db in s["br"]:
                part = substring(s["g"], da, db)
                lv = level_at(s["r"], (da + db) / 2 / s["g"].length)
                for k in tree.query(part, predicate="crosses"):
                    sj = everything[int(k)]
                    o = self.seg[sj]
                    if sj == si or {c for c, _ in s["conn"]} & {c for c, _ in o["conn"]}:
                        continue
                    for pt in shapely.get_parts(part.intersection(o["g"])):
                        pt = pt.centroid
                        dj, di = o["g"].project(pt), s["g"].project(pt)
                        if lv > level_at(o["r"], dj / o["g"].length):
                            crossings.append((si, di, sj, dj, o["w"] / 2 + 1.0))
        # съезд и улица, полотна которых перекрываются, лежат на одной высоте: иначе вдоль их края выходит ступенька
        ids_all = sorted(line)
        ntree = STRtree([self.seg[i]["g"] for i in ids_all])
        cross = {frozenset((c[0], c[2])) for c in crossings}
        pairs = []
        for si in ids_all:
            ds, ids, xy = line[si]
            a = self.seg[si]
            if a.get("rail") or a["code"] > 5:
                continue
            for k in ntree.query(a["g"], predicate="dwithin", distance=9.0):
                sj = ids_all[int(k)]
                b = self.seg[sj]
                if sj == si or b.get("rail") or b["code"] > 5 or (b["code"], -b["w"], sj) > (a["code"], -a["w"], si) or frozenset((si, sj)) in cross:
                    continue
                far = shapely.distance(shapely.points(xy), b["g"])
                for q in np.flatnonzero(far < b["w"] / 2 + a["w"] / 2):
                    d = float(b["g"].project(Point(xy[q])))
                    if level_at(a["r"], ds[q] / a["g"].length) != level_at(b["r"], d / b["g"].length):
                        continue
                    dj, ij = line[sj][0], line[sj][1]
                    j = int(np.clip(np.searchsorted(dj, d), 1, len(dj) - 1))
                    f = (d - dj[j - 1]) / max(dj[j] - dj[j - 1], 1e-6)
                    t = float(np.clip((far[q] - b["w"] / 2) / (a["w"] / 2), 0, 1))
                    for n1, share, off in ((ij[j - 1], 1 - f, d - dj[j - 1]), (ij[j], f, dj[j] - d)):
                        if ids[q] != n1 and share > 0.01:
                            pairs.append((ids[q], n1, t, float(share), float(abs(off))))
        adj = defaultdict(list)
        for n0, n1, t, _, off in pairs:
            if t < 0.5:
                adj[n0].append((n1, 0.06 * off)); adj[n1].append((n0, 0.06 * off))
        for n0, n1, l, g in edges:
            fall = float(base[n0] - base[n1])  # на склоне дорога спускается вместе с землёй, иначе подход повис бы в воздухе
            adj[n0].append((n1, max(l * g, fall + 0.045 * l))); adj[n1].append((n0, max(l * g, -fall + 0.045 * l)))

        def envelope(v):  # самая низкая линия выше v с уклоном не круче заданного (только вверх от моста)
            y = v.copy()
            heap = [(-y[n], n) for n in src]
            heapq.heapify(heap)
            while heap:
                h, n = heapq.heappop(heap)
                if -h < y[n] - 1e-9:
                    continue
                for m, drop in adj[n]:
                    if y[n] - drop > y[m] + 1e-6:
                        y[m] = y[n] - drop
                        heapq.heappush(heap, (-y[m], m))
            return y
        # сглаживание вдоль дорог на 10 м в обе стороны: шаг точек неровный, поэтому решаем уравнение теплопроводности
        m = len(base)
        mass = np.maximum((np.bincount(e0, el, m) + np.bincount(e1, el, m)) / 2, 0.05)

        def smoother(high):  # high — точки, поднятые над землёй: только там дороги связаны друг с другом
            on = [q for q in pairs if high[q[0]] or high[q[1]]]
            s0, s1 = np.r_[e0, [q[0] for q in on]].astype(int), np.r_[e1, [q[1] for q in on]].astype(int)
            w = np.r_[50.0 / el, [500.0 * (1 - q[2]) ** 2 * q[3] for q in on]]
            lap = diags(mass + np.bincount(s0, w, m) + np.bincount(s1, w, m)) - coo_matrix((np.r_[w, w], (np.r_[s0, s1], np.r_[s1, s0])), (m, m))
            return factorized(lap.tocsc())
        under = need.copy()
        y = need.copy()
        for _ in range(4):  # высоты нижних дорог сами могут подняться — несколько проходов
            src = set(np.flatnonzero(under > base + 0.02).tolist())
            was, y = y, envelope(under)
            solve = smoother(np.maximum(was, y) - ground > 0.2)
            y = np.maximum(solve(mass * y), np.where(deck, ground + 0.2, ground))
            for si, di, sj, dj, half in crossings:
                o = self.seg[sj]
                if sj in line:
                    low = float(np.interp(dj, line[sj][0], y[line[sj][1]]))
                else:
                    q = o["g"].interpolate(dj)
                    low = float(self.terrain.h(q.x, q.y))
                ds, ids, _ = line[si]
                for d, n in zip(ds, ids):
                    if abs(d - di) <= half + 2:
                        under[n] = max(under[n], low + CLEAR + 0.25)
        self.crossings, self.lines = crossings, line
        for si in near:  # запоминаем только то, что изменилось
            ds, ids, xy = line[si]
            v = y[ids]
            if self.seg[si]["br"] or (v - ground[ids]).max() > 0.02:
                self.seg[si]["prof"] = (ds, v)
                over = v - ground[ids] > 0.45
                start = None
                for d, o in zip(list(ds) + [ds[-1]], list(over) + [False]):
                    if o and start is None:
                        start = d
                    if not o and start is not None:
                        if d - start > 6:
                            self.seg[si]["up"].append((float(start), float(d)))
                        start = None

    def y(self, si: int, dist, xy: np.ndarray) -> np.ndarray:
        s = self.seg[si]
        if "prof" in s:
            return np.interp(np.asarray(dist, float), *s["prof"]) + LIFT[s["code"]]
        return self.terrain.h(xy[:, 0], xy[:, 1]) + LIFT[s["code"]]

    def at(self, si: int, d: float):
        """Точка, направление и высота на дороге на расстоянии d от начала."""
        g = self.seg[si]["g"]
        d = min(max(d, 0.0), g.length)
        p, q = g.interpolate(max(d - 0.5, 0)), g.interpolate(min(d + 0.5, g.length))
        c = g.interpolate(d)
        tx, tz = q.x - p.x, q.y - p.y
        ln = math.hypot(tx, tz) or 1.0
        y = float(self.y(si, [d], np.array([[c.x, c.y]]))[0])
        return c.x, c.y, tx / ln, tz / ln, y

    def nearest(self, pt: Point, radius: float):
        k = self.veh_tree.query_nearest(pt, max_distance=radius)
        if len(k) == 0:
            return None
        si = self.veh_idx[int(k[0])]
        return si, self.seg[si]["g"].project(pt)

    def on_bridge(self, si: int, d: float) -> bool:
        return any(da <= d <= db for da, db in self.seg[si]["br"])

    def raised(self, si: int, d: float) -> bool:
        """Мост или насыпь подхода: рядом нет земли вровень с дорогой."""
        return self.on_bridge(si, d) or any(da <= d <= db for da, db in self.seg[si]["up"])


def build_roads(roads: Roads, tiles: Tiles, infra: list[dict]):
    """Режет дороги на куски с одинаковой разметкой и раскладывает по кварталам."""
    total = 0
    for si, s in enumerate(roads.seg):
        g = s["g"].simplify(0.3)
        L = s["g"].length
        cuts = {0.0, L}
        for da, db in s["br"] + s["up"]:
            cuts |= {da, db}
        trims = []
        if s["mt"] in (1, 2, 3, 4, 5, 6):
            for c, d, _ in s.get("junc", []):
                trims.append((max(0.0, c - d), min(L, c + d)))
                cuts |= {max(0.0, c - d), min(L, c + d)}
        cs = sorted(cuts)
        for a, b in zip(cs, cs[1:]):
            if b - a < 0.3:
                continue
            mid = (a + b) / 2
            mt = s["mt"]
            if any(ta <= mid <= tb for ta, tb in trims) or (mt in (1, 2, 3, 4, 5, 6) and b - a < 6):
                mt = PLAIN
            part = substring(s["g"], a, b).segmentize(8.0)
            xy = shapely.get_coordinates(part)
            dist = a + np.concatenate([[0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
            y = roads.y(si, dist, xy)
            br = roads.on_bridge(si, mid)
            high = br and float((y - roads.terrain.h(xy[:, 0], xy[:, 1])).max()) > 3.0
            # 2 — нет земли вровень с дорогой, 4 — эстакада на опорах, 8 — насыпь подхода со стенками до земли
            fl = (1 if s["one"] else 0) | (2 if roads.raised(si, mid) else 0) | (4 if high else 0) | (8 if not br and roads.raised(si, mid) else 0)
            emit_piece(tiles, xy, y, s["code"], mt, s["w"], fl, s["name"])
            total += 1
    return total


def emit_piece(tiles: Tiles, xy, y, code, mt, w, fl, name):
    """Кладёт кусок дороги в кварталы; на границе квартала режет и повторяет общую точку."""
    keys = [Tiles.key(px, pz) for px, pz in xy]
    n, start = len(xy), 0
    while start < n - 1:
        end = start + 1
        while end < n - 1 and keys[end] == keys[start]:
            end += 1
        k = keys[start]
        if k is not None:
            t = tiles.t[k]
            yy = np.round(y[start:end + 1] * 10).astype(np.int16)
            t["r_pts"].append(np.column_stack([tiles.rel(k, xy[start:end + 1]), yy]))
            t["r_meta"].append((code, mt, dm(w), fl, name))
        start = end


def build_marks(roads: Roads, tiles: Tiles, infra: list[dict]):
    """«Зебры», стоп-линии и светофоры — по настоящим точкам из OpenStreetMap."""
    seen: set[tuple[int, int]] = set()

    def mark(x, z, y, ang, length, width, kind):
        k = Tiles.key(x, z)
        if k is None:
            return
        ox, oz = Tiles.origin(k)
        tiles.t[k]["marks"].append((dm(x - ox), dm(z - oz), dm(y), int(round(ang * 10000)), dm(length), dm(width), kind))

    def zebra(si: int, d: float):
        s = roads.seg[si]
        if s["code"] > 4:
            return
        x, z, tx, tz, y = roads.at(si, d)
        cell = (int(x // 6), int(z // 6))
        if any((cell[0] + a, cell[1] + b) in seen for a in (-1, 0, 1) for b in (-1, 0, 1)):
            return
        seen.add(cell)
        mark(x, z, y + 0.05, math.atan2(tx, -tz), s["w"] - 0.5, 4.0, 0)

    n_z = 0
    for f in roads.foot:  # переходы, нарисованные линией через дорогу
        if f["sub"] != "crosswalk":
            continue
        for k in roads.veh_tree.query(f["g"], predicate="intersects"):
            si = roads.veh_idx[int(k)]
            p = f["g"].intersection(roads.seg[si]["g"])
            if p.is_empty:
                continue
            zebra(si, roads.seg[si]["g"].project(p.centroid))
            n_z += 1
    for r in infra:  # переходы, отмеченные точкой
        if r["class"] == "crossing" and r["g"].geom_type == "Point":
            hit = roads.nearest(r["g"], 7.0)
            if hit:
                zebra(*hit)
                n_z += 1

    lights: list[tuple[float, float, float]] = []

    def stop(si: int, d: float, sign: int):
        s = roads.seg[si]
        L = s["g"].length
        if s["code"] > 3 or d < 1 or d > L - 1 or (s["one"] and sign < 0) or roads.on_bridge(si, d):
            return
        x, z, tx, tz, y = roads.at(si, d)
        tx, tz = tx * sign, tz * sign
        rx, rz = -tz, tx  # правая сторона по ходу движения
        w = s["w"]
        off, length = (0.0, w - 0.7) if s["one"] else (w / 4, w / 2 - 0.5)
        px, pz = x + rx * (w / 2 + 1.5), z + rz * (w / 2 + 1.5)
        heading = math.atan2(tz, tx)
        if any(math.hypot(px - lx, pz - lz) < 5 and abs(math.remainder(heading - lh, math.tau)) < 0.8
               for lx, lz, lh in lights):
            return
        lights.append((px, pz, heading))
        mark(x + rx * off, z + rz * off, y + 0.05, math.atan2(rz, rx), length, 0.45, 1)
        k = Tiles.key(px, pz)
        if k is not None:
            ox, oz = Tiles.origin(k)
            phase = 0 if abs(math.sin(heading)) > 0.7071 else 1
            sx, sz = x + rx * off, z + rz * off
            tiles.t[k]["lights"].append((dm(px - ox), dm(pz - oz), int(round(heading * 10000)), phase,
                                         dm(sx - ox), dm(sz - oz), dm(length)))

    for r in infra:
        if r["class"] != "traffic_signals" or r["g"].geom_type != "Point":
            continue
        hit = roads.nearest(r["g"], 8.0)
        if not hit:
            continue
        si, ds = hit
        s = roads.seg[si]
        at_node = [j for j in s.get("junc", []) if abs(j[0] - ds) < 6]
        if at_node:  # светофор стоит на самом перекрёстке — ставим на каждое плечо
            cid = at_node[0][2]
            for sj, dj in roads.conn[cid]:
                o = roads.seg[sj]
                trim = next((t for c, t, cc in o.get("junc", []) if cc == cid), 6.0)
                stop(sj, dj - trim - 1.0, +1)
                stop(sj, dj + trim + 1.0, -1)
        else:
            juncs = [j[0] for j in s.get("junc", [])]
            if juncs:
                c = min(juncs, key=lambda v: abs(v - ds))
                stop(si, ds, +1 if c > ds else -1)
            else:
                stop(si, ds - 3.0, +1)
                stop(si, ds + 3.0, -1)
    return n_z, len(lights)


def prop(tiles: Tiles, x, z, ang, kind):
    k = Tiles.key(x, z)
    if k is None:
        return
    ox, oz = Tiles.origin(k)
    tiles.t[k]["props"].append((dm(x - ox), dm(z - oz), int(round(ang * 10000)), kind))


def build_props(roads: Roads, tiles: Tiles, infra: list[dict]):
    """Фонари вдоль улиц, остановки, входы в подземные переходы, фонтаны."""
    n = defaultdict(int)
    decks = STRtree(foot_decks(roads))
    for si in roads.veh_idx:  # фонари: тип 0
        s = roads.seg[si]
        if s["code"] > 3:
            continue
        L = s["g"].length
        k = 0
        d = 12.0
        while d < L - 6:
            if not roads.raised(si, d) and not any(abs(d - c) < t + 2 for c, t, _ in s.get("junc", [])):
                x, z, tx, tz, _ = roads.at(si, d)
                side = 1 if (k % 2 == 0 or s["one"]) else -1
                rx, rz = -tz * side, tx * side
                px, pz = x + rx * (s["w"] / 2 + 1.1), z + rz * (s["w"] / 2 + 1.1)
                if not len(decks.query(Point(px, pz), predicate="within")):
                    prop(tiles, px, pz, math.atan2(-rz, -rx), 0)
                    n["lamp"] += 1
            d += 36.0
            k += 1
    for r in infra:
        g = r["g"]
        if r["class"] == "bus_stop" and g.geom_type == "Point":  # остановки: тип 1
            hit = roads.nearest(g, 25.0)
            if not hit:
                continue
            si, d = hit
            s = roads.seg[si]
            x, z, tx, tz, _ = roads.at(si, d)
            side = 1 if (g.x - x) * -tz + (g.y - z) * tx >= 0 else -1
            rx, rz = -tz * side, tx * side
            prop(tiles, x + rx * (s["w"] / 2 + 2.4), z + rz * (s["w"] / 2 + 2.4), math.atan2(-rz, -rx), 1)
            n["bus"] += 1
        elif r["class"] == "fountain":  # фонтаны: тип 3
            c = g.centroid
            prop(tiles, c.x, c.y, 0.0, 3)
            n["fountain"] += 1
    for f in roads.foot:  # входы в подземные переходы: тип 2
        L = f["g"].length
        for a, b in f["tunnels"]:
            if (b - a) * L < 8:
                continue
            for d, sign in ((a * L, 1), (b * L, -1)):
                p, q = f["g"].interpolate(d), f["g"].interpolate(d + sign * 2.0)
                prop(tiles, p.x, p.y, math.atan2(q.y - p.y, q.x - p.x), 2)
                n["underpass"] += 1
    return dict(n)


def foot_decks(roads: Roads) -> list:
    """Полосы под надземными переходами: там не растут деревья и не стоят фонари."""
    out = []
    for f in roads.foot:
        L = f["g"].length
        for a, b in f["bridges"]:
            part = substring(f["g"], a * L, b * L)
            if part.length > 12 and len(roads.veh_tree.query(part, predicate="crosses")):
                out.append(part.buffer(2.6))
    return out


def build_foot(roads: Roads, tiles: Tiles):
    """Тротуары и дорожки рисуются краской на земле; надземные переходы — настилом."""
    for f in roads.foot:
        g, L = f["g"], f["g"].length
        if f["sub"] == "crosswalk":
            continue
        skip = [(a * L, b * L) for a, b in f["tunnels"]]
        over = []
        for a, b in f["bridges"]:
            part = substring(g, a * L, b * L)
            if part.length > 12 and len(roads.veh_tree.query(part, predicate="crosses")):
                over.append((a * L, b * L))
        cuts = sorted({0.0, L} | {v for r in skip + over for v in r})
        for a, b in zip(cuts, cuts[1:]):
            mid = (a + b) / 2
            if b - a < 0.5 or any(x <= mid <= y for x, y in skip):
                continue
            part = substring(g, a, b)
            if any(x <= mid <= y for x, y in over):  # надземный пешеходный переход
                part = part.segmentize(4.0)
                xy = shapely.get_coordinates(part)
                dd = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
                span = dd[-1]
                h = roads.terrain.h(xy[:, 0], xy[:, 1])
                top = h.max() + 5.7
                for k in roads.veh_tree.query(part, predicate="crosses"):  # выше любой дороги под ним, даже поднятой на насыпь
                    si = roads.veh_idx[int(k)]
                    for c in shapely.get_parts(part.intersection(roads.seg[si]["g"])):
                        top = max(top, roads.at(si, roads.seg[si]["g"].project(c.centroid))[4] + CLEAR - 0.3)
                y = h + 0.2 + (top - h - 0.2) * smooth(np.minimum(dd, span - dd) / min(0.3 * span, 10.0))
                emit_piece(tiles, xy, y, 6, PAVING, 3.0, 2 | 4, None)
                continue
            if f["cls"] == "pedestrian":
                part = part.segmentize(8.0)
                xy = shapely.get_coordinates(part)
                emit_piece(tiles, xy, roads.terrain.h(xy[:, 0], xy[:, 1]) + LIFT[6], 6, PAVING, 6.0, 0, f["r"]["name"])
                continue
            for k in tile_keys(part.bounds):
                for ln in lines_of(part.intersection(tile_box(k, 1.0))):
                    tiles.t[k]["f_pts"].append(tiles.rel(k, shapely.get_coordinates(ln.simplify(0.3))))
                    tiles.t[k]["f_w"].append(dm(f["w"]))


def tile_keys(bounds):
    xa, za, xb, zb = bounds
    for i in range(max(0, int((xa - X0) // TILE)), min(NTX - 1, int((xb - X0) // TILE)) + 1):
        for j in range(max(0, int((za - Z0) // TILE)), min(NTZ - 1, int((zb - Z0) // TILE)) + 1):
            yield (i, j)


def tile_box(k, pad: float = 0.0):
    ox, oz = Tiles.origin(k)
    return box(ox - pad, oz - pad, ox + TILE + pad, oz + TILE + pad)


# ---------- земля и вода ----------

def collect_ground(land_cover, land_use, infra):
    """Список (многоугольник, тип) в порядке рисования."""
    out = []
    for r in land_cover:
        t = LAND_COVER.get(r["subtype"])
        if t is not None:
            for p in polys_of(shapely.make_valid(r["g"])):
                out += [(q, t) for q in clean(p, 2.0) if q.area > 60]
    for order in (0, 1):  # сначала крупные фоны, потом парки и газоны поверх
        for r in land_use:
            t = LAND_USE.get(r["class"])
            if t is None or (t in (INDUSTRIAL, CONSTRUCTION, CROP, BARREN)) != (order == 0):
                continue
            for p in polys_of(shapely.make_valid(r["g"])):
                out += [(q, t) for q in clean(p, 0.6) if q.area > 20]
    for r in infra:
        if r["class"] == "parking" and r["g"].geom_type in ("Polygon", "MultiPolygon"):
            out += [(p, PAVED) for p in polys_of(shapely.make_valid(r["g"]))]
    return out


def put_polys(tiles: Tiles, items, prefix: str):
    tree = STRtree([p for p, _ in items])
    for i in range(NTX):
        for j in range(NTZ):
            k = (i, j)
            bx = tile_box(k, 1.0)
            for idx in sorted(tree.query(bx, predicate="intersects")):
                p, t = items[idx]
                ox, oz = Tiles.origin(k)
                for q in polys_of(shapely.clip_by_rect(p, ox - 1, oz - 1, ox + TILE + 1, oz + TILE + 1)):
                    if q.area < 4:
                        continue
                    rings = [q.exterior] + [h for h in q.interiors if Polygon(h).area > 8]
                    tiles.t[k][prefix + "_rings"].append([tiles.rel(k, shapely.get_coordinates(r)[:-1]) for r in rings])
                    tiles.t[k][prefix + "_t"].append(t)


def build_water(water, tiles: Tiles):
    polys, wlines = [], []
    for r in water:
        g = r["g"]
        for p in polys_of(shapely.make_valid(g)) if g.geom_type in ("Polygon", "MultiPolygon") else []:
            polys += [(q, 0) for q in clean(p, 0.5)]
        for ln in lines_of(g):
            w = {"river": 10, "canal": 5, "stream": 3}.get(r["subtype"] or "", 3)
            if r["class"] in ("ditch", "drain"):
                w = 2
            wlines.append((ln.simplify(0.5), w))
    put_polys(tiles, polys, "w")
    for ln, w in wlines:
        for k in tile_keys(ln.bounds):
            for part in lines_of(ln.intersection(tile_box(k, w))):
                tiles.t[k]["wl_pts"].append(tiles.rel(k, shapely.get_coordinates(part)))
                tiles.t[k]["wl_w"].append(dm(w))
    return polys, wlines


# ---------- здания ----------

def guess_height(r: dict, area: float, poly: Polygon, rnd: random.Random, long_block: bool) -> float:
    """Высота, если в данных её нет: по типу здания и площади пятна."""
    if r.get("height"):
        return float(r["height"])
    if r.get("num_floors"):
        return float(r["num_floors"]) * 3.1 + 1.2
    cls = r.get("class")
    if cls in ("house", "detached", "garage", "garages", "shed", "hut", "kiosk", "roof"):
        return rnd.choice([3.6, 4.2, 6.8]) if area > 90 else 3.2
    if area < 45:
        return 3.0
    if area < 170:
        return rnd.choice([3.6, 3.6, 4.0, 6.8])  # частный дом, 1–2 этажа
    if area < 450:
        return rnd.choice([4.2, 6.8, 6.8, 10.0, 13.2]) if not long_block else rnd.choice([6.8, 10.0, 13.2])
    if area < 1400:
        floors = rnd.choice([4, 5, 5, 5, 9]) if long_block else rnd.choice([2, 3, 4, 5])
        return floors * 3.0 + 1.0
    floors = rnd.choice([5, 9, 9, 12]) if long_block else rnd.choice([2, 3, 4, 5, 9])
    return floors * 3.0 + 1.0


def name_category(name: str) -> int | None:
    low = name.lower()
    for words, cat in NAME_CAT:
        if any(w in low for w in words):
            return cat
    return None


def build_buildings(rows, parts, land_use, tiles: Tiles, pois: list):
    ctx_polys, ctx_cls = [], []
    for r in land_use:
        if r["class"] in ("industrial", "commercial", "retail", "garages", "farmyard"):
            for p in polys_of(r["g"]):
                ctx_polys.append(p)
                ctx_cls.append(r["class"])
    ctx_tree = STRtree(ctx_polys)
    polys, flag, landmarks = [], None, set()
    n = 0
    for part, r in [(False, r) for r in rows] + [(True, r) for r in parts]:
        if r.get("is_underground"):
            continue
        for g in polys_of(r["g"]):
            if (r.get("height") or 0) >= 150 and g.area < 400:
                c = g.centroid  # флагшток: в данных он записан как «здание»
                flag = {"x": round(c.x, 1), "z": round(c.y, 1), "h": float(r["height"])}
                continue
            poly = Polygon(g.exterior).simplify(0.4)
            if poly.is_empty or poly.geom_type != "Polygon" or poly.area < 10:
                continue
            c = poly.centroid
            k = Tiles.key(c.x, c.y)
            if k is None:
                continue
            area = poly.area
            rnd = rnd_for(r["id"])
            ex = list(poly.minimum_rotated_rectangle.exterior.coords)
            sides = sorted([math.dist(ex[0], ex[1]), math.dist(ex[1], ex[2])])
            long_block = sides[0] > 7 and sides[1] / sides[0] > 2.6
            h = guess_height(r, area, poly, rnd, long_block)
            cls, sub, name = r.get("class"), r.get("subtype"), r.get("name") or ""
            ctx = [ctx_cls[i] for i in ctx_tree.query(c, predicate="within")]
            # виды: 0 обычное, 1 частный дом, 2 общественное, 3 промышленное, 4 дворец, 5 стекло,
            # 6 жилой дом советской постройки, 7 новая многоэтажка, 8 магазин
            if cls in CIVIC or sub in CIVIC_SUB:
                kind = 2
            elif cls in ("industrial", "warehouse", "garages", "garage", "hangar", "shed", "roof", "barn") or sub == "industrial":
                kind = 3
            elif cls in ("retail", "commercial", "supermarket") or (sub == "commercial" and cls not in ("hotel", "office")):
                kind = 8
            elif cls in ("hotel", "office"):
                kind = 5 if h >= 24 else 0
            elif cls in ("apartments", "dormitory", "residential") or (cls is None and long_block and area >= 300 and h >= 9):
                kind = 7 if h >= 31 else 6
            elif h <= 7.5 and area < 260:
                kind = 1
            elif "industrial" in ctx or "garages" in ctx or "farmyard" in ctx:
                kind = 3
            elif "commercial" in ctx or "retail" in ctx:
                kind = 8
            elif h >= 31:
                kind = 7
            else:
                kind = 0
            for key, (label, h_def, kk) in LANDMARKS.items():
                if key in name and area > 300:
                    kind = kk
                    if h_def and not r.get("height"):
                        h = max(h, float(h_def))
                    if label not in landmarks:
                        landmarks.add(label)
                        pois.append({"n": label, "c": 0, "x": round(c.x), "z": round(c.y), "h": round(h)})
            if (part or h >= 38) and kind in (0, 2, 8):
                kind = 5
            if name and not name[0].isdigit() and len(name) > 3 and area > 80:
                cat = {"hospital": 1, "school": 4, "university": 4, "college": 4, "kindergarten": 4, "hotel": 3,
                       "mosque": 9, "church": 9, "cathedral": 9, "train_station": 10, "government": 11}.get(cls)
                if cat is None and sub == "medical":
                    cat = 1
                if cat is None:
                    cat = name_category(name)
                if cat is not None:
                    pois.append({"n": name, "c": cat, "x": round(c.x), "z": round(c.y)})
            t = tiles.t[k]
            t["b_rings"].append(tiles.rel(k, np.array(poly.exterior.coords[:-1])))
            t["b_meta"].append((dm(h), dm(r.get("min_height") or 0), kind, rnd.randrange(16)))
            polys.append((poly, kind, t["b_meta"][-1][3], h))
            n += 1
    return polys, flag, n


# ---------- деревья ----------

# ---------- парковки ----------

STALL_W, STALL_L, AISLE = 2.5, 5.2, 6.0


def car_parks(roads: Roads, infra: list[dict], building_polys) -> list[Polygon]:
    """Настоящие контуры парковок из OpenStreetMap без домов и улиц внутри. Крытые и подземные не берём."""
    btree = STRtree(building_polys)
    out = []
    for r in infra:
        if r["class"] != "parking" or r["g"].geom_type not in ("Polygon", "MultiPolygon"):
            continue
        tags = dict(r.get("source_tags") or [])
        if "building" in tags or tags.get("parking") in ("underground", "multi-storey", "rooftop"):
            continue
        g = shapely.make_valid(r["g"])
        cut = [building_polys[k].buffer(0.6) for k in btree.query(g, predicate="intersects")]
        cut += [roads.seg[roads.veh_idx[k]]["g"].buffer(roads.seg[roads.veh_idx[k]]["w"] / 2 + 0.3, cap_style="flat")
                for k in roads.veh_tree.query(g.buffer(9), predicate="intersects")]
        if cut:
            g = g.difference(shapely.union_all(cut))
        out += [p for p in polys_of(g.buffer(-0.4).buffer(0.4)) if p.area > 90]
    return out


def stalls_of(lot: Polygon, inner: list) -> list[tuple[float, float, float]]:
    """Места 2,5 × 5,2 м рядами с проездом 6 м; из нескольких раскладок берётся та, где мест больше."""
    ring = shapely.get_coordinates(lot.minimum_rotated_rectangle)
    e = ring[1:3] - ring[:2]
    longest = int(np.argmax(np.hypot(e[:, 0], e[:, 1])))
    keep = lot.buffer(0.1).difference(shapely.union_all(inner)) if inner else lot.buffer(0.1)
    shapely.prepare(keep)
    c = lot.centroid
    best: list = []
    for turn in (0, 1):
        ax = e[(longest + turn) % 2]
        ax = ax / np.hypot(*ax)
        nx = np.array([-ax[1], ax[0]])
        xy = shapely.get_coordinates(lot) - (c.x, c.y)
        u, v = xy @ ax, xy @ nx
        wide = v.max() - v.min()
        rows = []  # (середина ряда, куда смотрит нос)
        module = 2 * STALL_L + AISLE
        if wide < STALL_L + 3:
            continue
        for shift in (0.0, STALL_L, STALL_L + AISLE, module / 2, module * 0.25):
            rows = []
            y = v.min() - shift + 0.15
            while y < v.max():
                rows += [(y + STALL_L / 2, -1), (y + STALL_L + AISLE + STALL_L / 2, 1)]
                y += module
            for du in (0.0, 1.2):
                us = np.arange(u.min() + STALL_W / 2 + du, u.max(), STALL_W)
                got = []
                for mid, side in rows:
                    p = np.array([ax * a + nx * mid for a in us]) + (c.x, c.y)
                    if not len(p):
                        continue
                    h, w = nx * (STALL_L / 2 - 0.15), ax * (STALL_W / 2 - 0.1)
                    boxes = shapely.polygons(np.stack([p - h - w, p - h + w, p + h + w, p + h - w], axis=1))
                    ok = shapely.contains(keep, boxes)
                    got += [(q[0], q[1], math.atan2(nx[1] * side, nx[0] * side)) for q in p[ok]]
                if len(got) > len(best):
                    best = got
    return best


def build_parking(roads: Roads, lots: list[Polygon], tiles: Tiles):
    service = [i for i, s in enumerate(roads.seg) if s["code"] == 5]
    tree = STRtree([roads.seg[i]["g"] for i in service])
    n = signs = 0
    for lot in lots:
        near = [roads.seg[service[k]] for k in tree.query(lot, predicate="intersects")]
        inner = [s["g"].buffer(s["w"] / 2 + 0.2, cap_style="flat") for s in near]
        for x, z, a in stalls_of(lot, inner):
            k = Tiles.key(x, z)
            if k is None:
                continue
            ox, oz = Tiles.origin(k)
            tiles.t[k]["stalls"].append((dm(x - ox), dm(z - oz), int(round(a * 10000))))
            n += 1
        # асфальт: треугольники с шагом 10 м, чтобы лежал по рельефу
        xa, za, xb, zb = lot.bounds
        for i in range(int(xa // 10), int(xb // 10) + 1):
            for j in range(int(za // 10), int(zb // 10) + 1):
                k = Tiles.key(i * 10 + 5, j * 10 + 5)
                if k is None:
                    continue
                for q in polys_of(shapely.clip_by_rect(lot, i * 10, j * 10, i * 10 + 10, j * 10 + 10)):
                    for t in shapely.get_parts(shapely.constrained_delaunay_triangles(q)):
                        if t.area > 0.05:
                            tiles.t[k]["lot"].append(tiles.rel(k, shapely.get_coordinates(t)[:3]))
        # знак 5.15 «Место стоянки» — у ближайшей к дороге стороны
        k = roads.veh_tree.query_nearest(lot, max_distance=40)
        hit = None
        if near:  # у въезда: где проезд пересекает край
            p = near[0]["g"].intersection(lot.exterior)
            hit = shapely.get_parts(p)[0].centroid if not p.is_empty else None
        if hit is None and len(k):
            hit = shapely.ops.nearest_points(lot.exterior, roads.seg[roads.veh_idx[int(k[0])]]["g"])[0]
        if hit is not None and len(k):
            g = roads.seg[roads.veh_idx[int(k[0])]]["g"]
            q = g.interpolate(g.project(hit))
            d = math.hypot(q.x - hit.x, q.y - hit.y)
            if d > 0.5:
                tx, tz = (q.x - hit.x) / d, (q.y - hit.y) / d
                x, z = hit.x - tz * 3.4, hit.y + tx * 3.4
                key = Tiles.key(x, z)
                if key is not None:
                    ox, oz = Tiles.origin(key)
                    tiles.t[key]["psign"].append((dm(x - ox), dm(z - oz), int(round(math.atan2(tz, tx) * 10000))))
                    signs += 1
    return len(lots), n, signs


def build_bushes(roads: Roads, ground, building_polys, water_polys, lots, tiles: Tiles):
    """Кусты: живая изгородь вдоль улиц там, где за тротуаром на карте зелень, и группы в парках и на газонах.

    Сами кусты на карте не отмечены: места рассчитаны по настоящим границам парков и газонов.
    """
    rnd = np.random.default_rng(11)
    green = [(p, t) for p, t in ground if t in (PARK, GRASS, FLOWER)]
    gtree = STRtree([p for p, _ in green])
    cx, cz, cs = [], [], []
    for si in roads.veh_idx:
        s = roads.seg[si]
        L = s["g"].length
        if L < 20:
            continue
        ds = np.arange(6.0, L - 6, 1.0)
        if not len(ds):
            continue
        p = shapely.get_coordinates(shapely.line_interpolate_point(s["g"], ds))
        q = shapely.get_coordinates(shapely.line_interpolate_point(s["g"], ds + 0.5))
        t = (q - p) * 2
        n = np.column_stack([-t[:, 1], t[:, 0]])
        flat = np.array([not roads.raised(si, d) for d in ds])
        flat &= np.array([(int(d) // 26 + si) % 3 != 0 and d % 26 < 21 for d in ds])  # изгородь с разрывами
        for side in (-1, 1):
            w = p + n * side * (s["w"] / 2 + (5.2 if s["code"] <= 3 else 1.9))
            hit = np.zeros(len(w), bool)
            hit[gtree.query(shapely.points(w), predicate="within")[0]] = True
            hit &= flat
            cx.append(w[hit][:, 0]); cz.append(w[hit][:, 1]); cs.append(rnd.uniform(0.72, 0.88, hit.sum()))
    hedge = sum(len(v) for v in cx)
    for poly, t in green:
        n = int(poly.area / {PARK: 260, GRASS: 420, FLOWER: 60}[t])
        if not n:
            continue
        xa, za, xb, zb = poly.bounds
        m = min(int(n * (xb - xa) * (zb - za) / max(poly.area, 1.0)) + 2, 60_000)
        x, z = rnd.uniform(xa, xb, m), rnd.uniform(za, zb, m)
        for _ in range(3):  # растут группами по три
            a, r = rnd.uniform(0, math.tau, m), rnd.uniform(0.5, 1.7, m)
            xx, zz = x + np.cos(a) * r, z + np.sin(a) * r
            shapely.prepare(poly)
            ok = shapely.contains_xy(poly, xx, zz)
            cx.append(xx[ok]); cz.append(zz[ok]); cs.append(rnd.uniform(0.65, 1.25, ok.sum()))
    x, z, s = np.concatenate(cx), np.concatenate(cz), np.concatenate(cs)
    pts = shapely.points(x, z)
    block = [p.buffer(0.9) for p in building_polys] + [p for p, _ in water_polys] + [p.buffer(0.5) for p in lots]
    block += [r["g"].buffer(r["w"] / 2 + (4.4 if r["code"] <= 3 else 1.0)) for r in roads.seg]
    block += [f["g"].buffer(f["w"] / 2 + 0.6) for f in roads.foot]
    block += [p for p, t in ground if t in (PITCH, PAVED)]
    bad = np.zeros(len(pts), bool)
    bad[STRtree(block).query(pts, predicate="within")[0]] = True
    order = np.flatnonzero(~bad)
    first = order[order < hedge]
    count: dict = defaultdict(int)
    for a in list(first) + list(rnd.permutation(order[order >= hedge])):
        k = Tiles.key(x[a], z[a])
        if k is None or count[k] >= 1400:
            continue
        count[k] += 1
        ox, oz = Tiles.origin(k)
        tiles.t[k]["bushes"].append((dm(x[a] - ox), dm(z[a] - oz), int(s[a] * 100)))
    return sum(count.values()), len(first)


def build_trees(roads: Roads, ground, building_polys, water_polys, lots, tiles: Tiles):
    """Чинары вдоль улиц, деревья в парках и там, где спутник видит кроны."""
    rnd = np.random.default_rng(7)
    cand_x, cand_z, cand_s = [], [], []
    for si in roads.veh_idx:
        s = roads.seg[si]
        g, L = s["g"], s["g"].length
        if s["code"] > 4 or L < 14:
            continue
        spacing = 9.0 if s["code"] <= 3 else 14.0
        ds = np.arange(spacing / 2, L - 2, spacing)
        if not len(ds):
            continue
        p = shapely.get_coordinates(shapely.line_interpolate_point(g, ds))
        q = shapely.get_coordinates(shapely.line_interpolate_point(g, np.minimum(ds + 1.0, L)))
        t = q - p
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-6)[:, None]
        nrm = np.column_stack([-t[:, 1], t[:, 0]])
        ok = np.array([not roads.raised(si, d) for d in ds])
        for side in (-1, 1):
            keep = ok & (rnd.random(len(ds)) < (1.0 if s["code"] <= 3 else 0.5))
            pts = p[keep] + nrm[keep] * side * (s["w"] / 2 + 3.2)
            cand_x.append(pts[:, 0])
            cand_z.append(pts[:, 1])
            cand_s.append(rnd.uniform(0.85, 1.25, keep.sum()) * (1.15 if s["code"] <= 2 else 1.0))
    density = {PARK: 1 / 120, GRASS: 1 / 600, CEMETERY: 1 / 170, FOREST: 1 / 95, SHRUB: 1 / 900}
    for poly, t in ground:
        dens = density.get(t)
        if not dens:
            continue
        n = int(poly.area * dens)
        if n <= 0:
            continue
        xa, za, xb, zb = poly.bounds
        m = min(int(n * (xb - xa) * (zb - za) / max(poly.area, 1.0) * 1.05) + 4, 400_000)
        xs, zs = rnd.uniform(xa, xb, m), rnd.uniform(za, zb, m)
        shapely.prepare(poly)
        inside = shapely.contains_xy(poly, xs, zs)
        cand_x.append(xs[inside])
        cand_z.append(zs[inside])
        cand_s.append(rnd.uniform(0.75, 1.3, inside.sum()) * (0.7 if t == SHRUB else 1.0))
    x, z, s = np.concatenate(cand_x), np.concatenate(cand_z), np.concatenate(cand_s)
    pts = shapely.points(x, z)
    bad = np.zeros(len(pts), bool)
    blockers = [p.buffer(1.0) for p in building_polys] + [p for p, _ in water_polys] + [p.buffer(0.6) for p in lots] + foot_decks(roads)
    blockers += [roads.seg[i]["g"].buffer(roads.seg[i]["w"] / 2 + 1.2) for i in range(len(roads.seg)) if roads.seg[i]["code"] <= 9]
    hit = STRtree(blockers).query(pts, predicate="within")
    bad[hit[0]] = True
    x, z, s = x[~bad], z[~bad], s[~bad]
    ti, tj = ((x - X0) // TILE).astype(int), ((z - Z0) // TILE).astype(int)
    ok = (ti >= 0) & (ti < NTX) & (tj >= 0) & (tj < NTZ)
    order = rnd.permutation(len(x))
    count: dict[tuple[int, int], int] = defaultdict(int)
    for a in order:
        if not ok[a]:
            continue
        k = (int(ti[a]), int(tj[a]))
        if count[k] >= 5000:
            continue
        count[k] += 1
        ox, oz = Tiles.origin(k)
        tiles.t[k]["trees"].append((dm(x[a] - ox), dm(z[a] - oz), int(s[a] * 100)))
    return sum(count.values())


# ---------- места ----------

def build_pois(places, land_use, infra, pois: list):
    for r in places:
        if (r.get("confidence") or 0) < 0.5 or not r["name"] or r["g"].geom_type != "Point":
            continue
        cat = PLACE_CAT.get(r.get("basic_category"))
        if cat is None:
            cat = name_category(r["name"])
        if cat is None:
            continue
        pois.append({"n": r["name"].strip(), "c": cat, "x": round(r["g"].x), "z": round(r["g"].y)})
    for r in land_use:
        if r["name"] and r["class"] in ("hospital", "university", "college", "park", "stadium", "zoo"):
            c = r["g"].centroid
            pois.append({"n": r["name"], "c": {"hospital": 1, "university": 4, "college": 4}.get(r["class"], 12),
                         "x": round(c.x), "z": round(c.y)})
    for r in infra:
        if r["name"] and r["class"] in ("bus_station", "railway_station"):
            c = r["g"].centroid
            pois.append({"n": r["name"], "c": 10, "x": round(c.x), "z": round(c.y)})
    out, seen = [], defaultdict(list)
    for p in sorted(pois, key=lambda p: (p["c"] != 0, p["n"])):
        if not (X0 < p["x"] < X1 and Z0 < p["z"] < Z1):
            continue
        key = p["n"].lower()[:24]
        if any(math.hypot(p["x"] - q["x"], p["z"] - q["z"]) < 250 for q in seen[key]):
            continue
        seen[key].append(p)
        out.append(p)
    return out


# ---------- обзорная карта ----------

def hex_rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def build_overview(out: Path, ground, water_polys, water_lines, roads: Roads, buildings, height_px=8192):
    scale = height_px / (Z1 - Z0)
    w, hgt = int(round((X1 - X0) * scale)), height_px
    tr = from_origin(X0, Z0, 1 / scale, -1 / scale)  # z растёт вниз, как строки картинки
    palette = [hex_rgb(GROUND)] + [hex_rgb(c) for c in GROUND_TYPES] + [hex_rgb(WATER)]
    wcode = len(palette) - 1
    shapes = [(p, t + 1) for p, t in ground] + [(p, wcode) for p, _ in water_polys]
    shapes += [(ln.buffer(wd / 2), wcode) for ln, wd in water_lines]
    for code in (8, 5, 4, 3, 2, 1, 0):  # дороги: сначала мелкие
        col = len(palette)
        palette.append(hex_rgb(ROAD_COL[code]))
        geoms = [s["g"].buffer(max(s["w"], 3.0) / 2, cap_style="flat") for s in roads.seg if s["code"] == code]
        shapes += [(g, col) for g in geoms]
    base = len(palette)
    palette += [hex_rgb(c) for c in ROOF_GRAY] + [hex_rgb(c) for c in ROOF_METAL]
    for poly, kind, ci, _ in buildings:
        shapes.append((poly, base + (len(ROOF_GRAY) + ci % len(ROOF_METAL) if kind == 1 else ci % len(ROOF_GRAY))))
    img = features.rasterize(shapes, out_shape=(hgt, w), transform=tr, fill=0, dtype="uint8")
    rgb = np.array(palette, dtype=np.uint8)[img]
    im = Image.fromarray(rgb).resize((w // 2, hgt // 2), Image.LANCZOS)
    im.save(out / "overview.jpg", quality=86, optimize=True)
    return w // 2, hgt // 2


# ---------- запись ----------

def pack(arrays: dict[str, np.ndarray], meta: dict) -> bytes:
    """Файл квартала: длина заголовка, заголовок JSON с описанием массивов, сами массивы."""
    body, desc, off = [], {}, 0
    for name, a in arrays.items():
        a = np.ascontiguousarray(a)
        pad = (-off) % a.dtype.itemsize if a.dtype.itemsize > 1 else 0
        if pad:
            body.append(b"\0" * pad)
            off += pad
        desc[name] = [a.dtype.name, off, int(a.size)]
        body.append(a.tobytes())
        off += a.nbytes
    head = json.dumps({"a": desc, **meta}, ensure_ascii=False, separators=(",", ":")).encode()
    head += b" " * ((-(4 + len(head))) % 8)
    return len(head).to_bytes(4, "little") + head + b"".join(body)


def offsets(parts: list[np.ndarray]) -> np.ndarray:
    return np.concatenate([[0], np.cumsum([len(p) for p in parts])]).astype(np.uint32)


def cat(parts: list[np.ndarray], cols: int, dtype=np.int16) -> np.ndarray:
    return np.concatenate(parts).astype(dtype) if parts else np.zeros((0, cols), dtype)


def write_tiles(tiles: Tiles, out: Path) -> dict[str, int]:
    (out / "packs").mkdir(parents=True, exist_ok=True)
    for f in (out / "packs").glob("*.json"):
        f.unlink()
    sizes = {}
    packs: dict[tuple[int, int], list[tuple[str, bytes]]] = {}
    for k, t in sorted(tiles.t.items()):
        a: dict[str, np.ndarray] = {}
        names: list[str] = []
        if t["b_rings"]:
            meta = np.array(t["b_meta"])
            a["b_off"] = offsets(t["b_rings"])
            a["b_xy"] = cat(t["b_rings"], 2)
            a["b_h"] = meta[:, 0].astype(np.uint16)
            a["b_m"] = meta[:, 1].astype(np.uint16)
            a["b_k"] = meta[:, 2].astype(np.uint8)
            a["b_c"] = meta[:, 3].astype(np.uint8)
        if t["r_pts"]:
            a["r_off"] = offsets(t["r_pts"])
            a["r_xyz"] = cat(t["r_pts"], 3)
            idx = []
            for *_, name in t["r_meta"]:
                if name and name not in names:
                    names.append(name)
                idx.append(names.index(name) + 1 if name else 0)
            a["r_code"] = np.array([m[0] for m in t["r_meta"]], np.uint8)
            a["r_mt"] = np.array([m[1] for m in t["r_meta"]], np.uint8)
            a["r_w"] = np.array([min(m[2], 255) for m in t["r_meta"]], np.uint8)
            a["r_fl"] = np.array([m[3] for m in t["r_meta"]], np.uint8)
            a["r_nm"] = np.array(idx, np.uint16)
        if t["f_pts"]:
            a["f_off"] = offsets(t["f_pts"])
            a["f_xy"] = cat(t["f_pts"], 2)
            a["f_w"] = np.array(t["f_w"], np.uint8)
        for pre in ("g", "w"):
            if t[pre + "_rings"]:
                rings = [r for poly in t[pre + "_rings"] for r in poly]
                a[pre + "_pr"] = offsets(t[pre + "_rings"])
                a[pre + "_ro"] = offsets(rings)
                a[pre + "_xy"] = cat(rings, 2)
                a[pre + "_t"] = np.array(t[pre + "_t"], np.uint8)
        if t["wl_pts"]:
            a["wl_off"] = offsets(t["wl_pts"])
            a["wl_xy"] = cat(t["wl_pts"], 2)
            a["wl_w"] = np.array(t["wl_w"], np.uint8)
        if t["trees"]:
            tr = np.array(t["trees"])
            a["t_xz"] = tr[:, :2].astype(np.int16)
            a["t_s"] = tr[:, 2].astype(np.uint8)
        if t["bushes"]:
            tr = np.array(t["bushes"])
            a["h_xz"] = tr[:, :2].astype(np.int16)
            a["h_s"] = tr[:, 2].astype(np.uint8)
        if t["lot"]:
            a["k_xy"] = cat(t["lot"], 2)
        if t["stalls"]:
            a["k_s"] = np.array(t["stalls"]).astype(np.int16)
        if t["psign"]:
            a["k_p"] = np.array(t["psign"]).astype(np.int16)
        if t["marks"]:
            a["m"] = np.array(t["marks"]).astype(np.int16)
        if t["lights"]:
            a["l"] = np.array(t["lights"]).astype(np.int16)
        if t["props"]:
            a["p"] = np.array(t["props"]).astype(np.int16)
        if not a:
            continue
        data = pack(a, {"names": names})
        name = f"{k[0]}_{k[1]}"
        packs.setdefault((k[0] // PACK, k[1] // PACK), []).append((name, data))
        sizes[name] = len(data)
    # пакет — JSON {квартал: base64}, по записи на строку: двоичные файлы хостинг страницы не отдаёт
    for (pi, pj), items in sorted(packs.items()):
        lines = ",\n".join(f'"{name}":"{base64.b64encode(data).decode()}"' for name, data in items)
        (out / "packs" / f"{pi}_{pj}.json").write_text("{" + lines + "}")
    return sizes


def main() -> None:
    src = Path(sys.argv[1])
    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    print(f"город: x {X0}..{X1}, z {Z0}..{Z1}, кварталов {NTX}×{NTZ}", flush=True)
    terrain = Terrain([Path(p) for p in sys.argv[2:]])
    (out / "terrain.json").write_text('{"fine":"%s",\n"outer":"%s"}' % (
        base64.b64encode(terrain.fine.tobytes()).decode(), base64.b64encode(terrain.coarse.tobytes()).decode()))
    print("рельеф:", terrain.fine.shape, terrain.coarse.shape, flush=True)

    tiles = Tiles()
    infra, land_use, land_cover = load(src, "infrastructure"), load(src, "land_use"), load(src, "land_cover")
    water = [r for r in load(src, "water")]
    water_polys, water_lines = build_water(water, tiles)
    roads = Roads(load(src, "segment"), terrain, [p for p, _ in water_polys] + [ln for ln, _ in water_lines])
    print("дороги:", build_roads(roads, tiles, infra), "кусков", flush=True)
    build_foot(roads, tiles)
    print("зебры и светофоры:", build_marks(roads, tiles, infra), flush=True)
    print("уличная мебель:", build_props(roads, tiles, infra), flush=True)
    ground = collect_ground(land_cover, land_use, infra)
    put_polys(tiles, ground, "g")
    pois: list[dict] = []
    buildings, flag, n = build_buildings(load(src, "building"), load(src, "building_part"), land_use, tiles, pois)
    print("здания:", n, "флагшток:", flag, flush=True)
    lots = car_parks(roads, infra, [b[0] for b in buildings])
    print("парковки, места, знаки:", build_parking(roads, lots, tiles), flush=True)
    print("деревья:", build_trees(roads, ground, [b[0] for b in buildings], water_polys, lots, tiles), flush=True)
    print("кусты, из них изгородь:", build_bushes(roads, ground, [b[0] for b in buildings], water_polys, lots, tiles), flush=True)
    pois = build_pois(load(src, "place"), land_use, infra, pois)
    drivable = [i for i, s in enumerate(roads.seg) if s["code"] <= 5]
    drive_tree = STRtree([roads.seg[i]["g"] for i in drivable])
    for p in pois:  # точка подъезда: ближайшее место на дороге, куда может подъехать такси
        pt = Point(p["x"], p["z"])
        k = drive_tree.query_nearest(pt, max_distance=800)
        if len(k):
            g = roads.seg[drivable[int(k[0])]]["g"]
            q = g.interpolate(g.project(pt))
            p["rx"], p["rz"] = round(q.x), round(q.y)
    (out / "pois.json").write_text(json.dumps(pois, ensure_ascii=False, separators=(",", ":")))
    print("места:", len(pois), flush=True)
    ow, oh = build_overview(out, ground, water_polys, water_lines, roads, buildings)
    sizes = write_tiles(tiles, out)
    index = {
        "origin": {"lon0": LON0, "lat0": LAT0, "kx": KX, "kz": KZ, "baseAlt": BASE_ALT},
        "rect": {"x0": X0, "z0": Z0, "x1": X1, "z1": Z1, "tile": TILE, "pack": PACK},
        "terrain": {"step": STEP, "nx": terrain.nx, "nz": terrain.nz},
        "outer": {"x0": terrain.cx0, "z0": terrain.cz0, "step": CSTEP, "nx": terrain.cnx, "nz": terrain.cnz, "unit": 0.5},
        "overview": {"w": ow, "h": oh},
        "palette": {"ground": GROUND, "water": WATER, "types": GROUND_TYPES},
        "flag": flag,
        "tiles": sizes,
        "credits": "© OpenStreetMap contributors (ODbL), Overture Maps Foundation, Microsoft ML Buildings (ODbL); "
                   "рельеф: Copernicus DEM GLO-30 © DLR e.V., © Airbus Defence and Space GmbH, ESA/EU",
    }
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    print(f"кварталов с данными: {len(sizes)}, всего {sum(sizes.values()) / 1e6:.1f} МБ", flush=True)


if __name__ == "__main__":
    main()
