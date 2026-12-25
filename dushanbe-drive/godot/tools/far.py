"""Дальние кварталы вокруг участка: простые дома по настоящим контурам, земля, дороги, ряды деревьев. python far.py <куда> <street.json>"""
import json, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Polygon, box, Point
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from build import Batch
from cut import cut
from glb import Glb
OUT = Path(sys.argv[1]); S = json.loads(Path(sys.argv[2]).read_text()); CX, CZ = S["center"]; ka, kb = S["slope"]; A = box(*S["bounds"]); R = 850; x0, z0, x1, z1 = A.bounds; d = cut(int(x0 + CX - R), int(z0 + CZ - R), int(x1 + CX + R), int(z1 + CZ + R)); r = np.random.default_rng(3)
def lift(x, z):  # за краем участка уклон постепенно выравнивается
    x, z = np.asarray(x, float), np.asarray(z, float); cx, cz = np.clip(x, x0, x1), np.clip(z, z0, z1); f = lambda v: np.sign(v) * 260 * (1 - np.exp(-np.abs(v) / 260)); return ka * (cx + f(x - cx)) + kb * (cz + f(z - cz))
B = Batch(400); L = lambda p: [(q[0] - CX, q[1] - CZ) for q in p]; n = 0
for h in d["houses"]:
    p = Polygon(L(h["p"])).buffer(0)
    if p.geom_type != "Polygon" or p.area < 60 or p.intersects(A.buffer(4)): continue
    dist = p.distance(A)
    if dist > 420 and h["h"] < 9: continue
    p = p.simplify(.6 + dist / 300); y = float(lift(p.centroid.x, p.centroid.y)); H = h["h"]; q = np.array(orient(p, -1).exterior.coords); c = np.array([[.86, .78, .66], [.80, .76, .70], [.88, .85, .78], [.74, .74, .73], [.83, .72, .62]][int(r.integers(0, 5))]) * (.85 + r.random() * .2); v = int(r.integers(0, 4)) if H < 30 else int(r.integers(2, 4)); n += 1
    for a, b in zip(q[:-1], q[1:]):
        w = np.hypot(*(b - a))
        if w < .4: continue
        cols, rows = max(1, round(w / 3.3)), max(1, round(H / 3.2)); B.quad("far", (a[0], y - 3, a[1]), (b[0], y - 3, b[1]), (b[0], y + H, b[1]), (a[0], y + H, a[1]), c, uv=[(0, rows * (1 + 3 / H) + v * 64), (cols, rows * (1 + 3 / H) + v * 64), (cols, v * 64), (0, v * 64)])
    B.flat("farroof", p, y + H, (.6, .58, .55))
G = []; step = 60
for i in range(int((x0 - R) // step), int((x1 + R) // step)):
    for j in range(int((z0 - R) // step), int((z1 + R) // step)):
        t = box(i * step, j * step, i * step + step, j * step + step).difference(A)
        if t.is_empty: continue
        for g in getattr(t, "geoms", [t]): B.flat("farground", g, 0)
roads = unary_union([LineString(L(q["p"])).buffer(q["w"] / 2) for q in d["roads"] if len(q["p"]) > 1 and q["code"] < 5]).difference(A)
im = Image.new("L", (2048, 2048), 0); dr = ImageDraw.Draw(im); bx, bz = x0 - R, z0 - R; W = max(x1 - x0, z1 - z0) + 2 * R; px = lambda P: [((a - bx) / W * 2048, (b - bz) / W * 2048) for a, b in P]
green = Image.new("L", (2048, 2048), 0); dg = ImageDraw.Draw(green); [dg.polygon(px(L(g["p"][0])), fill=255) for g in d["green"] if len(g["p"][0]) > 2]; [dg.line(px(L(f["p"])), fill=0, width=2) for f in d["foot"] if len(f["p"]) > 1]
for g in getattr(roads, "geoms", [roads]): dr.polygon(px(g.exterior.coords), fill=255); [dr.polygon(px(q.coords), fill=0) for q in g.interiors]
mask = Image.merge("RGB", (im, green, Image.new("L", (2048, 2048), 0))); mask.save(OUT / "far_mask.png")
T = []
for t in d["trees"]:
    x, z = t[0] - CX, t[1] - CZ; e = Point(x, z).distance(A)
    if e > 1 and (e < 260 or r.random() < .45) and e < 700 and not roads.contains(Point(x, z)): T.append([round(x, 1), round(float(lift(x, z)), 1), round(z, 1), round(float(r.uniform(.75, 1.15)), 2), int(r.integers(0, 6))])
g = Glb()
for (mat, i, j), b in B.d.items():
    P, N, U, C = (np.concatenate(v) for v in b[:4]); I = np.concatenate(b[4]); P = P.copy()
    if mat == "farground": P[:, 1] = lift(P[:, 0], P[:, 2]) - .03
    g.node(f"{mat}_{i}_{j}", mesh=g.mesh(f"{mat}_{i}_{j}", [g.prim(mat, P, I, N, U, color=C)]))
g.save(OUT / "far.glb"); json.dump(dict(trees=T, mask=[bx, bz, W]), open(OUT / "far.json", "w"), separators=(",", ":")); print("домов", n, "треугольников", B.tris(), "деревьев", len(T), "МБ", round((OUT / "far.glb").stat().st_size / 1e6, 1))
# окна дальних домов: 8 × 8 клеток, 4 вида
