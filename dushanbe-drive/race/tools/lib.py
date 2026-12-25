"""Общее для карт гонок: рельеф-сетка, нарезка земли по треугольникам рельефа, запись файлов карты.

Файл карты: <имя>.json — заголовок и список кусков, <имя>_N.json — данные (base64) по ~1,5 МБ.
Точка земли: x, z (Int16, 1/64 м от угла квартала), dy (Int8, 5 см), слой (Uint8).
"""
import base64, json, math, sys
from pathlib import Path
import numpy as np, shapely
from shapely import STRtree
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box
from shapely.ops import unary_union
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "map-preview" / "tools"))

ASPHALT, WALK, GRASS, YARD, GRANITE, WATER, STONE, PAINT, YELLOW, DIRT, ROCK, FIELD = range(12)
UP = 0.15  # тротуар и всё за бордюром выше дороги


class Grid:
    """Рельеф: ровная сетка, клетка разбита диагональю (как на экране и в расчёте машины)."""
    def __init__(s, x0, z0, step, g): s.x0, s.z0, s.step, s.g = x0, z0, step, np.round(np.asarray(g, float) * 20) / 20; s.nz, s.nx = s.g.shape
    def h(s, x, z):
        fx = np.clip((np.asarray(x, float) - s.x0) / s.step, 0, s.nx - 1.0001); fz = np.clip((np.asarray(z, float) - s.z0) / s.step, 0, s.nz - 1.0001)
        j, i = fx.astype(int), fz.astype(int); u, v, g = fx - j, fz - i, s.g
        a, b, c, d = g[i, j], g[i, j + 1], g[i + 1, j], g[i + 1, j + 1]
        return np.where(u + v <= 1, a + u * (b - a) + v * (c - a), d + (1 - u) * (c - d) + (1 - v) * (b - d))
    def tris(s, x0, z0, size):
        n, q, out = int(size / s.step), s.step, []
        for i in range(n):
            for j in range(n):
                x, z = x0 + j * q, z0 + i * q; out += [[(x, z), (x + q, z), (x, z + q), (x, z)], [(x + q, z), (x + q, z + q), (x, z + q), (x + q, z)]]
        return shapely.polygons(np.array(out, float))


def polys(g):
    if g is None or g.is_empty: return []
    return [g] if g.geom_type == "Polygon" else [p for q in getattr(g, "geoms", []) for p in polys(q)]
def lines(g):
    if g is None or g.is_empty: return []
    if g.geom_type == "Polygon": return lines(g.boundary)
    if g.geom_type == "LinearRing": return [LineString(g.coords)]
    return [g] if g.geom_type == "LineString" else [p for q in getattr(g, "geoms", []) for p in lines(q)]


class Pack:
    """Собирает массивы в файлы"""
    def __init__(s): s.parts, s.n = [], 0
    def add(s, a):
        b = np.ascontiguousarray(a).tobytes(); b += b"\0" * (-len(b) % 4); at = [s.n, int(np.asarray(a).size)]; s.parts.append(b); s.n += len(b); return at
    def write(s, out: Path, name, head):
        raw, size = b"".join(s.parts), 1_350_000; n = max(1, math.ceil(len(raw) / size))
        for f in out.glob(f"{name}_*.json"): f.unlink()
        for i in range(n): (out / f"{name}_{i}.json").write_text(json.dumps([base64.b64encode(raw[i * size:(i + 1) * size]).decode()]))
        head["files"], head["bytes"], head["size"] = n, len(raw), size
        (out / f"{name}.json").write_text(json.dumps(head, ensure_ascii=False, separators=(",", ":")))
        print(f"{name}: {n} файлов, {len(raw) / 1e6:.1f} МБ, заголовок {(out / f'{name}.json').stat().st_size // 1024} КБ")


def cut_chunk(grid, x0, z0, size, layers, walls):
    """layers: [(слой, dy, геометрия)], walls: [(слой, dy_низ, dy_верх, линии)] -> вершины и индексы"""
    B = box(x0, z0, x0 + size, z0 + size); T = grid.tris(x0, z0, size); V, L, D, I, n = [], [], [], [], 0
    for layer, dy, g in layers:
        g = g if g.geom_type == "Polygon" else shapely.make_valid(g)
        g = shapely.intersection(g, B, grid_size=0.01) if not g.is_empty else g
        if g.is_empty: continue
        tree = STRtree(polys(g)); ps = np.array(polys(g), object)
        ti, pi = STRtree(ps).query(T, predicate="intersects")
        if not len(ti): continue
        got = shapely.intersection(T[ti], ps[pi], grid_size=0.01)
        parts = np.array([p for q in got for p in polys(q) if p.area > 0.004], object)
        if not len(parts): continue
        cd = shapely.constrained_delaunay_triangles(parts); tr = shapely.get_parts(cd)
        c = shapely.get_coordinates(tr).reshape(-1, 4, 2)[:, :3]
        ar = (c[:, 1, 0] - c[:, 0, 0]) * (c[:, 2, 1] - c[:, 0, 1]) - (c[:, 2, 0] - c[:, 0, 0]) * (c[:, 1, 1] - c[:, 0, 1])
        c = np.where(ar[:, None, None] > 0, c[:, ::-1], c); q = np.round((c.reshape(-1, 2) - (x0, z0)) * 64).astype(np.int32)  # лицом вверх
        u, inv = np.unique(q, axis=0, return_inverse=True); inv = inv.reshape(-1, 3); ok = (inv[:, 0] != inv[:, 1]) & (inv[:, 1] != inv[:, 2]) & (inv[:, 0] != inv[:, 2])
        V.append(u); L.append(np.full(len(u), layer)); D.append(np.full(len(u), round(dy * 20))); I.append((inv[ok] + n).reshape(-1)); n += len(u)
    for layer, lo, hi, g in walls:  # отвесные грани: лицом влево по ходу линии
        ls = np.array(lines(shapely.intersection(g, B)) if not g.is_empty else [], object)
        if not len(ls): continue
        ti, pi = STRtree(ls).query(T, predicate="intersects"); seg = [np.array(p.coords)[:, :2] for q in shapely.intersection(ls[pi], T[ti]) for p in lines(q) if p.length > 0.02]
        for c in seg:
            q = np.round((c - (x0, z0)) * 64).astype(np.int32); m = len(q); V.append(np.repeat(q, 2, 0)); L.append(np.full(2 * m, layer)); D.append(np.tile([round(lo * 20), round(hi * 20)], m))
            for k in range(m - 1): a = n + 2 * k; I.append(np.array([a, a + 2, a + 1, a + 1, a + 2, a + 3]))
            n += 2 * m
    if not n: return None
    V, L, D, I = np.concatenate(V), np.concatenate(L), np.concatenate(D), np.concatenate(I)
    a = np.zeros(n, dtype=[("x", "<i2"), ("z", "<i2"), ("d", "i1"), ("l", "u1")]); a["x"], a["z"], a["d"], a["l"] = V[:, 0], V[:, 1], D, L
    return a, I.astype(np.uint32 if n > 65535 else np.uint16)


def dashes(g, on, off, w, start=0.0):
    out, d = [], start
    while d < g.length - 0.4: out.append(shapely.ops.substring(g, d, min(d + on, g.length)).buffer(w / 2, cap_style="flat")); d += on + off
    return out
