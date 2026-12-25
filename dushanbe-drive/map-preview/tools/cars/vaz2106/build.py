"""ВАЗ-2106: сборка всех деталей, затенение и выгрузка.
   python build.py parts            собрать модель (быстро, для снимков)
   python build.py export hi|mid|low  выгрузить в raw/*.glb (дальше node pack.mjs)
   python build.py shot вид...      снимки в Cycles"""
import sys, os, time, struct, pickle
import kit
HERE = os.path.dirname(os.path.abspath(__file__)); RAW = os.environ.get('RAW', os.path.join(HERE, 'raw')); os.makedirs(RAW, exist_ok=True)
kit.TEX.update({k: tuple(v) for k, v in kit.json.load(open(os.path.join(HERE, 'atlas.json'))).items()})
from mech import *

def parts():
    R = build(); b = R['body']; fd, rd = R['doorFR'], R['doorRR']; moulding(b, 1.755, .792); moulding(fd, .788, -.133); moulding(rd, -.137, -.888); moulding(b, -.893, -1.166); moulding(b, -1.334, -1.80); handle(fd, 0, .822); handle(rd, -.775, .814); g = door_frames(fd, rd); drip(b); sill(b); repeater(b); badge_c(b); flap(b)
    out = [b, fd, rd] + g + [door_inside(fd, 'F'), door_inside(rd, 'R')]; jambs(b, R); lock(fd, -.055, .905)
    out += [p.mirror(p.name[:-1] + 'L' if p.name != 'body' else 'bodyL', {'turnR': 'turnL'}) for p in out]
    for p in out:
        if 'parent' in p.extra and p.name[-1] == 'L': p.extra = {**p.extra, 'parent': p.extra['parent'][:-1] + 'L'}
    m = next(p for p in out if p.name == 'doorFL'); t = Part('t'); wing_mirror(t); m.take(t.mirror()); filler(b); t = Part('t'); moulding(t, -1.166, -1.334); next(p for p in out if p.name == 'bodyL').take(t.mirror())
    c = Part('centre'); front_face(c); bumper(c); bumper(c, -1); cowl_bits(c); hood_vents(R['hood']); R['trunk'].take(rear_face(c))
    out += [c, R['hood'], R['trunk'], screen_glass(c, R, 'ws'), screen_glass(c, R, 'rs'), wiper('wiperL', -.245, 1), wiper('wiperR', .245, 1), plate('plateR', A(0, .690, rear_u(0, .69) - .004), (0, .03, -1)), plate('plateF', A(0, .405, 2.072), (0, -.02, 1))]
    cab = dashboard(); k = cab[0]; w, q = steering(); k.take(q); floor(k); front_seat(k, -.335); front_seat(k, .335); rear_bench(k); trims(k); r = Part('r'); liner(r, R); k.take(r); k.take(r.mirror()); out += cab + [w] + controls()
    e = Part('engine'); bay(e, R); f = radiator(e); engine(e); bay_items(e); hood_in(R['hood']); w = wheel(); w.turn(*[i for i, (m, _, _) in enumerate(w.M) if m in ('tyre', 'tread')]); bt = Part('boot'); trunk(bt, R, w); lid_in(R['trunk']); un = Part('under'); s = under(un); hubs(s); out += [e, f, bt, un] + s + axle()
    for n, x, u, tr in (('FL', -1, UF, TRF), ('FR', 1, UF, TRF), ('RL', -1, UR, TRR), ('RR', 1, UR, TRR)):
        q = w.mirror('wheel' + n) if x < 0 else w.mirror().mirror('wheel' + n); q.V = [v + A(x * tr, .2845, u) for v in q.V]; q.pivot = A(x * tr, .2845, u); out.append(q)
    return out
OPEN = {'hood': rot(62), 'trunk': rot(55), 'doorFR': rot(0, -62), 'doorRR': rot(0, -60), 'doorFL': rot(0, 62), 'doorRL': rot(0, 60)}
SLIDE = {'winFR': (.065, -.375, 0), 'winRR': (.065, -.36, .0), 'winFL': (-.065, -.375, 0), 'winRL': (-.065, -.36, 0)}
D = np.diag([1., 1, -1])
def quat(R):
    from mathutils import Matrix
    q = Matrix((D @ R @ D).tolist()).to_quaternion(); return [round(v, 6) for v in (q.x, q.y, q.z, q.w)]

# ---------- затенение: сколько неба видно каждой точке ----------
MOVE = ('door', 'hood', 'trunk', 'win', 'quart', 'glass', 'crank', 'plate', 'wheel')
def shade(L):
    import multiprocessing as mp
    static = tree([p for p in L if not p.name.startswith(MOVE)]); globals()['_L'] = L; globals()['_T'] = static
    order = sorted(range(len(L)), key=lambda i: -L[i].n); ch = [(i, a) for i in order for a in range(0, 1)]
    with mp.get_context('fork').Pool(4) as pool: return dict(pool.imap_unordered(_shade, [i for i, _ in ch], 1))
def _shade(i):
    p = _L[i]
    if p.name.startswith(('win', 'quart', 'glass', 'plate')): return i, np.ones(p.n)
    own = p.name.startswith(MOVE); far = p.name in ('cabin', 'engine', 'boot'); return i, occlusion(p, tree([p]) if own else _T, 20, .30 if own else .5 if far else .35, .34 if far else .42)

# ---------- выгрузка ----------
def weld(V, N, U, C, M, F):
    K = np.concatenate([np.round(V * 8192).astype(np.int64), np.round(N * 127).astype(np.int64), np.round(U * 65535).astype(np.int64), C.astype(np.int64), M.astype(np.int64)], 1); _, first, inv = np.unique(K, axis=0, return_index=True, return_inverse=True); F = inv.ravel()[F]; F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]; return V[first], N[first], U[first], C[first], M[first], F
def tables(p, ao):  # цвет (линейный, 16 бит) + затенение, шероховатость, металл, краска, номер огня
    C = np.zeros((p.n, 4)); T = np.zeros((p.n, 4)); g = []; k = 0
    for m, nv, nf in p.M: c, r, me, pt, lamp, t = MAT[m]; C[k:k + nv, :3] = c; T[k:k + nv] = (r * 255, me * 255, pt * 255, lamp); g.append(np.full(nf, m.startswith('glass'))); k += nv
    C[:, 3] = ao; return np.round(np.clip(C, 0, 1) * 65535), np.round(T), np.concatenate(g)
class Glb:
    def __init__(s): s.b = bytearray(); s.v = []; s.a = []; s.nodes = []; s.meshes = []
    def acc(s, arr, ct, ty, norm=False, target=34962, mm=False):
        while len(s.b) % 4: s.b.append(0)
        o = len(s.b); s.b += arr.tobytes(); s.v.append({'buffer': 0, 'byteOffset': o, 'byteLength': arr.nbytes, 'target': target, **({'byteStride': arr.dtype.itemsize * arr.shape[1]} if target == 34962 else {})}); q = {'bufferView': len(s.v) - 1, 'componentType': ct, 'count': len(arr) if target == 34962 else arr.size, 'type': ty}
        if norm: q['normalized'] = True
        if mm: q['min'] = arr[:, :3].min(0).tolist(); q['max'] = arr[:, :3].max(0).tolist()
        s.a.append(q); return len(s.a) - 1
    def mesh(s, name, V, N, U, C, T, prims):
        P = np.c_[np.round(V * 8192), np.zeros(len(V))].astype('<i2'); at = {'POSITION': s.acc(P, 5122, 'VEC3', mm=True), 'NORMAL': s.acc(np.c_[np.round(N * 127), np.zeros(len(N))].astype('i1'), 5120, 'VEC3', True), 'TEXCOORD_0': s.acc(np.round(U * 65535).astype('<u2'), 5123, 'VEC2', True), 'COLOR_0': s.acc(C.astype('<u2'), 5123, 'VEC4', True), '_MAT': s.acc(T.astype('u1'), 5121, 'VEC4')}
        s.meshes.append({'name': name, 'primitives': [{'attributes': at, 'indices': s.acc(f.astype('<u4').ravel(), 5125, 'SCALAR', target=34963), 'material': m} for f, m in prims if len(f)]}); return len(s.meshes) - 1
    def write(s, path, extras):
        while len(s.b) % 4: s.b.append(0)
        J = {'asset': {'version': '2.0', 'generator': 'vaz2106/build.py'}, 'extensionsUsed': ['KHR_mesh_quantization'], 'extensionsRequired': ['KHR_mesh_quantization'], 'scene': 0, 'scenes': [{'nodes': list(range(len(s.nodes))), 'extras': extras}], 'nodes': s.nodes, 'meshes': s.meshes, 'materials': [{'name': 'car'}, {'name': 'glass', 'alphaMode': 'BLEND'}], 'accessors': s.a, 'bufferViews': s.v, 'buffers': [{'byteLength': len(s.b)}]}
        j = kit.json.dumps(J, ensure_ascii=False, separators=(',', ':')).encode(); j += b' ' * (-len(j) % 4); open(path, 'wb').write(struct.pack('<III', 0x46546C67, 2, 28 + len(j) + len(s.b)) + struct.pack('<II', len(j), 0x4E4F534A) + j + struct.pack('<II', len(s.b), 0x004E4942) + bytes(s.b))
fl = lambda v: A(*v) * A(1, 1, -1)
def info():
    return dict(w=1.611, L=4.166 / 2, h=1.44, r=.2885, wheels=[[TRF, UF, .2885], [TRR, UR, .2885]], pf=[.405, 2.075], pr=[.690, 1.955], pivotCentre=0, cab=dict(eye=[DX, 1.150, -.13], wheel=[DX, .80, .395]))
def export(name, L, ao):
    g = Glb(); tot = 0
    for i, p in enumerate(L):
        if not p.n: continue
        V, N, U, F = p.arrays(); C, T, gl = tables(p, ao[i]); V, N, U, C, T, F2 = weld((V - p.pivot) * A(1, 1, -1), N * A(1, 1, -1), U, C, T, np.c_[F, np.arange(len(F))][:, :3]) if not gl.any() else (*((V - p.pivot) * A(1, 1, -1), N * A(1, 1, -1), U, C, T), F)
        F2 = F2[:, ::-1]; pr = [(F2, 0)] if not gl.any() else [(F2[~gl], 0), (F2[gl], 1)]; tot += len(F2); ex = {}
        if 'axis' in p.extra: ex['axis'] = [round(float(v), 6) for v in fl(p.extra['axis'])]
        for k in ('a0', 'a1', 'parent'):
            if k in p.extra: ex[k] = p.extra[k]
        if p.name in OPEN: ex['open'] = quat(OPEN[p.name])
        if p.name in SLIDE: ex['slide'] = fl(SLIDE[p.name]).tolist()
        if p.name.startswith(('win', 'quart')): ex['parent'] = 'door' + p.name[-2:]
        g.nodes.append({'name': p.name, 'mesh': g.mesh(p.name, V, N, U, C, T, pr), 'translation': [round(float(v), 5) for v in fl(p.pivot)], 'scale': [1 / 8192] * 3, 'extras': ex})
    f = os.path.join(RAW, f'vaz2106_{name}.glb'); g.write(f, {**info(), 'lod': name, 'tris': tot}); print(name, 'треугольников', tot, 'узлов', len(g.nodes), os.path.getsize(f) // 1024, 'КБ', flush=True)

if __name__ == '__main__':
    t = time.time(); c = sys.argv[1]; pk = lambda q: os.path.join(RAW, f'parts_{q}.pkl')
    if c == 'parts': L = parts(); pickle.dump(L, open(pk('hi'), 'wb')); print(sum(p.tris for p in L), {p.name: p.tris for p in L}, round(time.time() - t, 1))
    if c == 'export':
        for q in sys.argv[2:]: Q[0] = {'hi': 1, 'mid': float(os.environ.get('MID', .45)), 'low': .16}[q]; L = parts(); print(q, sum(p.tris for p in L), {p.name: p.tris for p in L if p.tris > 1500}, round(time.time() - t, 1), flush=True); ao = shade(L) if 'NOAO' not in os.environ else {i: np.ones(p.n) for i, p in enumerate(L)}; print('затенение', round(time.time() - t, 1), flush=True); pickle.dump((L, ao), open(pk(q), 'wb')); export(q, L, ao)
    if c == 'shot':
        import view; L = pickle.load(open(pk(os.environ.get('LOD', 'hi')), 'rb')); L = L[0] if isinstance(L, tuple) else L; M = {k: (v, 0) for k, v in OPEN.items()} if os.environ.get('OPEN') else {}
        for o in sys.argv[2:]: view.scene(L, tuple(filter(None, os.environ.get('HIDE', '').split(','))), M); view.shot(os.path.join(os.environ.get('OUT', RAW), f'{o}{os.environ.get("TAG", "")}.png'), dict(k='v', **view.VIEWS[o]), int(os.environ.get('W', 1300)), int(os.environ.get('H', 740)), int(os.environ.get('SPP', 14))); print(o, round(time.time() - t, 1))
