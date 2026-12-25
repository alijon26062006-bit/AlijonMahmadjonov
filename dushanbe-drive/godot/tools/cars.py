"""Машины для Godot: детали со своими осями, свойства поверхности в UV3/UV4 (шероховатость, металл, краска, огонь).
python cars.py <папка cars> <распакованная vaz2106_mid.glb> <vaz2106_low.glb> <куда> <vaz2106_hi.glb>"""
import json, sys
from pathlib import Path
import numpy as np
from glb import Glb, read
SRC, MID, LOW, OUT, HI = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5]; info = {}
def bake(parts, off):  # куски → один на материал
    o = {}
    for n in parts:
        for a, idx, m in n["prims"]: o.setdefault("glass" if m == "glass" else "car", []).append((a["POSITION"][:, :3] * n["scale"] + n["at"] - off, a["NORMAL"][:, :3], a.get("TEXCOORD_0"), a["COLOR_0"], a["_MAT"], idx))
    pr = []
    for m, L in o.items():
        P, N = np.concatenate([q[0] for q in L]), np.concatenate([q[1] for q in L]).astype(float); N /= np.maximum(np.linalg.norm(N, axis=1), 1e-6)[:, None]; C = np.concatenate([np.c_[q[3], np.ones(len(q[3]))][:, :4] for q in L]); T = np.concatenate([q[4] for q in L]).astype(float); U = np.concatenate([q[2] if q[2] is not None else np.full((len(q[0]), 2), -1.) for q in L]); I, b = [], 0
        for q in L: I.append(q[5] + b); b += len(q[0])
        pr.append(g.prim(m, P, np.concatenate(I), N, U, color=C, uv3=np.c_[T[:, 0] / 255, T[:, 1] / 255], uv4=np.c_[T[:, 2] / 255, T[:, 3]]))
    return pr
def part(name, parts, off=(0, 0, 0)): off = np.array(off, float); g.node(name, translation=off.tolist(), mesh=g.mesh(name, bake(parts, off)))
N, x = read(MID); L, _ = read(LOW); H, _ = read(HI); N.update({k: H[k] for k in ("body", "bodyL", "doorFL", "doorFR", "doorRL", "doorRR", "hood", "trunk")})  # наружные панели — подробные, иначе видны вмятины
g = Glb(); MOVE = {k: [k] + [w for w, v in N.items() if v["extras"].get("parent") == k] for k in ("doorFL", "doorFR", "doorRL", "doorRR", "hood", "trunk", "steer", "wheelFL", "wheelFR", "wheelRL", "wheelRR", "needleSpeed", "needleTach")}; used = {q for v in MOVE.values() for q in v}
part("shell", [v for k, v in N.items() if k not in used]); [part(k, [N[q] for q in v], N[k]["at"]) for k, v in MOVE.items()]; g.save(OUT / "vaz2106.glb"); g = Glb(); part("body", [v for k, v in L.items()]); g.save(OUT / "vaz2106_far.glb")
info["vaz2106"] = dict(L=x["L"], w=x["w"], h=x["h"], r=.2845, wheels=[[.6825, -1.433], [.6605, .991]], seat=[-.335, .5, .02], open={k: N[k]["extras"]["open"] for k in MOVE if "open" in N[k]["extras"]}, axis={k: N[k]["extras"]["axis"] for k in MOVE if "axis" in N[k]["extras"]}, plates=[x["pf"], x["pr"]])
rims = {k: read(SRC / f"{k}.glb")[0]["wheel"] for k in ("alloy", "steel")}
for k in "sedan hatch suv w124 w210 w212 vaz2107 van bus".split():
    N, x = read(SRC / f"{k}.glb"); g = Glb(); part("shell", [N[q] for q in ("body", "cabin", "helm", "lever") if q in N]); r = x["r"]; w = dict(N["rim"] if "rim" in N else rims[x["wheel"]]); w["scale"] = w["scale"] * r
    for i, (wx, wz) in enumerate(x["wheels"]):
        for s, n in ((-1, "L"), (1, "R")):
            v = dict(w); v["prims"] = [({**a, "POSITION": a["POSITION"] * [s, 1, s], "NORMAL": a["NORMAL"] * [s, 1, s]}, idx, m) for a, idx, m in w["prims"]]; v["at"] = np.array([s * wx, r, -wz]); part("wheel" + "FR"[i] + n, [v], v["at"])
    g.save(OUT / f"{k}.glb"); info[k] = dict(L=x["L"], w=x["w"], h=x["h"], r=r, wheels=[[a, -b] for a, b in x["wheels"]], plates=[x["pf"], x["pr"]], **(dict(seat=[x["cab"]["eye"][0], round(x["cab"]["eye"][1] - .72, 3), round(-x["cab"]["eye"][2] + .1, 3)]) if "cab" in x else {}))
(OUT / "cars.json").write_text(json.dumps(info, separators=(",", ":"))); print({k: round((OUT / f"{k}.glb").stat().st_size / 1e6, 2) for k in info})
