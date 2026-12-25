"""Вырезает участок из карты игры (map-preview/data): дороги, дома, деревья, рельеф в метрах. python cut.py > слой.json"""
import base64, json, math, struct, sys
from pathlib import Path
import numpy as np
D = Path(__file__).resolve().parents[2] / "map-preview/data"; IDX = json.loads((D / "index.json").read_text()); R = IDX["rect"]; TILE, PACK, X0, Z0 = R["tile"], R["pack"], R["x0"], R["z0"]
T = {"uint8": np.uint8, "int16": np.int16, "uint16": np.uint16, "uint32": np.uint32}

def tile(i, j):
    f = D / f"packs/{i // PACK}_{j // PACK}.json"
    if not f.exists(): return None
    s = json.loads(f.read_text()).get(f"{i}_{j}")
    if not s: return None
    b = base64.b64decode(s); n = struct.unpack_from("<I", b)[0]; h = json.loads(b[4:4 + n]); return {k: np.frombuffer(b, T[t], c, 4 + n + o) for k, (t, o, c) in h["a"].items()}, h.get("names", [])

class Land:
    def __init__(s):
        r = json.loads((D / "terrain.json").read_text()); t = IDX["terrain"]; s.f = np.frombuffer(base64.b64decode(r["fine"]), np.int16).reshape(t["nz"], t["nx"]) * 0.1; s.step = t["step"]; s.x0, s.z0 = X0, Z0
    def __call__(s, x, z):
        fx, fz = (x - s.x0) / s.step, (z - s.z0) / s.step; j, i = int(fx), int(fz); u, v = fx - j, fz - i; a, b, c, d = s.f[i, j], s.f[i, j + 1], s.f[i + 1, j], s.f[i + 1, j + 1]
        return a + u * (b - a) + v * (c - a) if u + v <= 1 else d + (1 - u) * (c - d) + (1 - v) * (b - d)
def cut(x0, z0, x1, z1):
    """Все слои, которые касаются прямоугольника; метры, x — восток, z — юг."""
    out = dict(rect=[x0, z0, x1, z1], houses=[], roads=[], foot=[], green=[], trees=[], bushes=[], lights=[], props=[], marks=[]); hit = lambda p, m=0: p[:, 0].max() > x0 - m and p[:, 0].min() < x1 + m and p[:, 1].max() > z0 - m and p[:, 1].min() < z1 + m
    for i in range((x0 - 200 - X0) // TILE, (x1 + 200 - X0) // TILE + 1):
        for j in range((z0 - 200 - Z0) // TILE, (z1 + 200 - Z0) // TILE + 1):
            t = tile(i, j)
            if not t: continue
            a, names = t; o = np.array([X0 + i * TILE, Z0 + j * TILE]); xy = lambda k, n=2: a[k].reshape(-1, n) * 0.1
            if "b_off" in a:
                p = xy("b_xy") + o
                for b in range(len(a["b_h"])):
                    r = p[a["b_off"][b]:a["b_off"][b + 1]]
                    if hit(r): out["houses"].append(dict(p=r.round(2).tolist(), h=round(a["b_h"][b] * .1, 1), low=round(a["b_m"][b] * .1, 1), kind=int(a["b_k"][b]), color=int(a["b_c"][b])))
            if "r_off" in a:
                p = xy("r_xyz", 3)
                for b in range(len(a["r_code"])):
                    r = p[a["r_off"][b]:a["r_off"][b + 1]]; q = np.c_[r[:, 0] + o[0], r[:, 1] + o[1], r[:, 2]]
                    if hit(q, 20): out["roads"].append(dict(p=q.round(2).tolist(), w=round(a["r_w"][b] * .1, 1), code=int(a["r_code"][b]), mt=int(a["r_mt"][b]), fl=int(a["r_fl"][b]), name=names[a["r_nm"][b] - 1] if a["r_nm"][b] else ""))
            if "f_off" in a:
                p = xy("f_xy") + o
                for b in range(len(a["f_w"])):
                    r = p[a["f_off"][b]:a["f_off"][b + 1]]
                    if hit(r, 5): out["foot"].append(dict(p=r.round(2).tolist(), w=round(a["f_w"][b] * .1, 1)))
            if "g_pr" in a:
                p = xy("g_xy") + o
                for b in range(len(a["g_t"])):
                    rs = [p[a["g_ro"][k]:a["g_ro"][k + 1]] for k in range(a["g_pr"][b], a["g_pr"][b + 1])]
                    if hit(rs[0]): out["green"].append(dict(p=[r.round(2).tolist() for r in rs], t=int(a["g_t"][b])))
            for k, n, name in (("t_xz", "t_s", "trees"), ("h_xz", "h_s", "bushes")):
                if k in a:
                    p = xy(k) + o; q = (p[:, 0] > x0) & (p[:, 0] < x1) & (p[:, 1] > z0) & (p[:, 1] < z1); out[name] += np.c_[p[q].round(2), a[n][q]].tolist()
            for k, name in (("l", "lights"), ("p", "props"), ("m", "marks")):
                if k in a: out[name].append(dict(o=o.tolist(), n=len(a[k])))
    return out
if __name__ == "__main__":
    print(json.dumps(cut(*map(int, sys.argv[1:5])), ensure_ascii=False))
