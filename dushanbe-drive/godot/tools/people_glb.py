"""Люди: hero.json / usto.json + clips.json (map-preview/tools/poly/people.py) -> GLB со скелетом и движениями; кожа и одежда — отдельные WebP.
python people_glb.py <папка с моделью> <имя в папке> <имя в игре> <куда>"""
import base64, json, sys
from pathlib import Path
import numpy as np
from glb import Glb
src, name, out_name, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4]); D = Path(__file__).resolve().parents[2] / "map-preview/data/poly"
raw = lambda s, t: np.frombuffer(base64.b64decode(s), t); d = json.loads((src / f"{name}.json").read_text()); lib = json.loads((D / "clips.json").read_text())
KEEP = {"idle": 1, "idle2": 1, "walk": 1, "run": 1, "wave": 0, "sit": 1, "jump": 0, "shakeA": 0, "shakeB": 0}; HAND = {"shakeA": "shake", "shakeB": "shake", "sit": "grip"}
g = Glb(); B = d["bones"]; n = len(B); clean = [b.replace(" ", "_") for b in B]
pos = raw(d["pos"], "<i2").reshape(-1, 3) * 1e-4; nrm = raw(d["nrm"], "i1").reshape(-1, 3) / 127; nrm = nrm / np.linalg.norm(nrm, axis=1)[:, None]; uv = raw(d["uv"], "<f4").reshape(-1, 2).copy(); uv[:, 1] = 1 - uv[:, 1]
ji, jw, idx = raw(d["ji"], "u1").reshape(-1, 4), raw(d["jw"], "u1").reshape(-1, 4), raw(d["idx"], "<u2"); prims, at = [], 0
for part, k in zip(("body", "head", "hair"), d["parts"]):
    if k:
        i = idx[at:at + k]; u, inv = np.unique(i, return_inverse=True); prims.append(g.prim(f"{out_name}_{part}", pos[u], inv, nrm[u], uv[u], joints=ji[u], weights=jw[u])); at += k
mesh = g.mesh(out_name, prims); root = g.node(out_name); ids = []
for i in range(n): ids.append(g.node(clean[i], root if d["parent"][i] < 0 else ids[d["parent"][i]], rotation=d["q"][i], translation=d["p"][i]))
def world():
    W = []
    for i in range(n):
        x, y, z, w = np.array(d["q"][i]) / np.linalg.norm(d["q"][i]); m = np.eye(4); m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]; m[:3, 3] = d["p"][i]; W.append(m if d["parent"][i] < 0 else W[d["parent"][i]] @ m)
    return W
ibm = np.array([np.linalg.inv(m).T.ravel() for m in world()], np.float32); g.j["skins"] = [dict(joints=ids, inverseBindMatrices=g.acc(ibm), skeleton=ids[0])]; g.node("body", root, mesh=mesh, skin=0)
fl, fr = B.index("L Finger0"), B.index("R Finger0"); finger = {b: k for k, b in enumerate([*range(fl, fl + 15), *range(fr, fr + 15)])}; g.j["animations"] = []
for c, loop in KEEP.items():
    a = lib["clips"][c]; N = a["n"]; q = raw(a["q"], "<i2").reshape(N, n, 4) / 32767; p = raw(a["p"], "<f4").reshape(N, 3) * d["leg"] / a["leg"]; t = g.acc((np.arange(N) * a["dt"]).astype(np.float32), bounds=True); t0 = g.acc(np.zeros(1, np.float32), bounds=True); S, C = [], []; pose = lib["hands"][HAND.get(c, "relax")]
    def add(tm, v, node, path): S.append(dict(input=tm, output=g.acc(v.astype(np.float32)), interpolation="LINEAR")); C.append(dict(sampler=len(S) - 1, target=dict(node=node, path=path)))
    for b in range(n):
        if b in finger: add(t0, np.array([pose[finger[b]]]), ids[b], "rotation")
        else: add(t, q[:, b] / np.linalg.norm(q[:, b], axis=1)[:, None], ids[b], "rotation")
    add(t, p, ids[0], "translation"); g.j["animations"].append(dict(name=c + ("-loop" if loop else ""), samplers=S, channels=C))
out.mkdir(parents=True, exist_ok=True); g.save(out / f"{out_name}.glb")
for a, b in (("body", "body"), ("head", "head"), ("opacity", "hair"), ("body_n", "body_n"), ("head_n", "head_n")):
    f = src / f"{name}_{a}.webp"
    if f.exists(): (out / f"{out_name}_{b}.webp").write_bytes(f.read_bytes())
print(out_name, len(pos), "вершин", len(idx) // 3, "треугольников", {c: round((lib["clips"][c]["n"] - 1) * lib["clips"][c]["dt"], 2) for c in KEEP})
