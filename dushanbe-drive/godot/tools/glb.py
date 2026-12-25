"""Запись GLB: сетки, кости, движения. Материалы только по именам, настоящие назначает игра."""
import json, struct
import numpy as np
TYPES = {1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4", 16: "MAT4"}; COMP = {"f": 5126, "I": 5125, "H": 5123, "B": 5121}

class Glb:
    def __init__(s): s.j = dict(asset=dict(version="2.0", generator="dushanbe-drive"), scene=0, scenes=[dict(nodes=[])], nodes=[], meshes=[], materials=[], accessors=[], bufferViews=[]); s.b = bytearray(); s.m = {}
    def acc(s, a, target=None, norm=False, bounds=False):
        a = np.ascontiguousarray(a); n = 1 if a.ndim == 1 else a.shape[1]
        while len(s.b) % 4: s.b.append(0)
        v = dict(buffer=0, byteOffset=len(s.b), byteLength=a.nbytes)
        if target: v["target"] = target
        s.b += a.tobytes(); s.j["bufferViews"].append(v); c = dict(bufferView=len(s.j["bufferViews"]) - 1, componentType=COMP[a.dtype.char if a.dtype.char != "L" else "I"], count=len(a), type=TYPES[n])
        if norm: c["normalized"] = True
        if bounds: c["min"] = np.atleast_1d(a.min(0)).tolist(); c["max"] = np.atleast_1d(a.max(0)).tolist()
        s.j["accessors"].append(c); return len(s.j["accessors"]) - 1
    def mat(s, name, **k):
        if name not in s.m: s.m[name] = len(s.j["materials"]); s.j["materials"].append(dict(name=name, pbrMetallicRoughness=dict(metallicFactor=0), **k))
        return s.m[name]
    def prim(s, mat, pos, idx, nrm=None, uv=None, uv2=None, color=None, joints=None, weights=None, tan=None, uv3=None, uv4=None):
        f = lambda a: np.asarray(a, np.float32); at = dict(POSITION=s.acc(f(pos), 34962, bounds=True))
        if nrm is not None: at["NORMAL"] = s.acc(f(nrm), 34962)
        if tan is not None: at["TANGENT"] = s.acc(f(tan), 34962)
        if uv is not None: at["TEXCOORD_0"] = s.acc(f(uv), 34962)
        if uv2 is not None: at["TEXCOORD_1"] = s.acc(f(uv2), 34962)
        if uv3 is not None: at["TEXCOORD_2"] = s.acc(f(uv3), 34962); at["TEXCOORD_3"] = s.acc(f(uv4), 34962)
        if color is not None: at["COLOR_0"] = s.acc(np.clip(np.asarray(color) * 255, 0, 255).astype(np.uint8), 34962, True)
        if joints is not None: at["JOINTS_0"] = s.acc(joints.astype(np.uint8), 34962); at["WEIGHTS_0"] = s.acc(weights.astype(np.uint8), 34962, True)
        i = np.asarray(idx).ravel(); return dict(attributes=at, indices=s.acc(i.astype(np.uint32 if len(pos) > 65535 else np.uint16), 34963), material=s.mat(mat))
    def mesh(s, name, prims): s.j["meshes"].append(dict(name=name, primitives=prims)); return len(s.j["meshes"]) - 1
    def node(s, name, parent=None, **k):
        s.j["nodes"].append(dict(name=name, **k)); n = len(s.j["nodes"]) - 1
        (s.j["scenes"][0]["nodes"] if parent is None else s.j["nodes"][parent].setdefault("children", [])).append(n); return n
    def save(s, path):
        while len(s.b) % 4: s.b.append(0)
        s.j["buffers"] = [dict(byteLength=len(s.b))]; h = json.dumps(s.j, ensure_ascii=False, separators=(",", ":")).encode(); h += b" " * (-len(h) % 4)
        open(path, "wb").write(struct.pack("<III", 0x46546C67, 2, 28 + len(h) + len(s.b)) + struct.pack("<II", len(h), 0x4E4F534A) + h + struct.pack("<II", len(s.b), 0x004E4942) + s.b)

def read(path):
    """узлы файла: имя, место, доп. сведения и куски сетки (атрибуты уже числами с плавающей точкой)"""
    b = open(path, "rb").read(); n = struct.unpack_from("<I", b, 12)[0]; j = json.loads(b[20:20 + n]); base = 28 + n; T = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}; W = {v: k for k, v in TYPES.items()}
    def acc(i):
        a = j["accessors"][i]; v = j["bufferViews"][a["bufferView"]]; t = np.dtype(T[a["componentType"]]); w = W[a["type"]]; st = v.get("byteStride", t.itemsize * w); r = np.lib.stride_tricks.as_strided(np.frombuffer(b, np.uint8, offset=base + v.get("byteOffset", 0) + a.get("byteOffset", 0), count=st * (a["count"] - 1) + t.itemsize * w), (a["count"], t.itemsize * w), (st, 1)).copy().view(t).reshape(a["count"], w)
        return np.maximum(r / np.iinfo(t).max, -1) if a.get("normalized") else r
    out = {}
    for x in j["nodes"]:
        if "mesh" in x: out[x["name"]] = dict(at=np.array(x.get("translation", [0, 0, 0.])), scale=np.array(x.get("scale", [1, 1, 1.])), extras=x.get("extras", {}), prims=[({k: acc(i) for k, i in p["attributes"].items()}, acc(p["indices"]).ravel().astype(int), j["materials"][p["material"]]["name"] if "material" in p else "") for p in j["meshes"][x["mesh"]]["primitives"]])
    return out, j["scenes"][0].get("extras") or {}
