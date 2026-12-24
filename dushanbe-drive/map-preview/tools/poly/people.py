"""Люди тестовой сцены: полная сетка, все пальцы, кожа и одежда 2048, и движения.

Люди и часть движений — Microsoft Rocketbox (MIT). Рукопожатие, бокс, прыжок, падение, подъём с земли и работа ключом —
записи живых людей из базы захвата движений Университета Карнеги — Меллона (mocap.cs.cmu.edu, свободное использование).
Запуск: python people.py <папка Rocketbox> <папка data с BVH> <куда> clips | hero | usto
Оси: y вверх, человек смотрит в −z, метры."""
import base64, glob, json, os, sys
import bpy, numpy as np
from mathutils import Matrix
from PIL import Image
ROOT, BVH, OUT, WHAT = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
PEOPLE = {'hero': 'Adults/Male_Adult_07', 'usto': os.environ.get('USTO', 'Adults/Male_Adult_08')}
FING = [f'Finger{i}{j}' for i in range(5) for j in ('', '1', '2')]; LEG = ['Thigh', 'Calf', 'Foot', 'Toe0']
BONES = ['Pelvis', 'Spine', 'Spine1', 'Spine2', 'Neck', 'Head']; PARENT = [-1, 0, 1, 2, 3, 4]
for s in 'LR':
    b = len(BONES); BONES += [f'{s} {n}' for n in ('Clavicle', 'UpperArm', 'Forearm', 'Hand')] + [f'{s} {n}' for n in FING]; PARENT += [4, b, b + 1, b + 2]
    for i in range(5): PARENT += [b + 3, b + 4 + i * 3, b + 5 + i * 3]
for s in 'LR': b = len(BONES); BONES += [f'{s} {n}' for n in LEG]; PARENT += [0, b, b + 1, b + 2]
I = {n: i for i, n in enumerate(BONES)}; C = np.array([[-1, 0, 0], [0, 0, 1], [0, 1, 0]], float)
b64 = lambda a: base64.b64encode(a.tobytes()).decode()
quat = lambda r: (lambda q: [q.x, q.y, q.z, q.w])(Matrix(r.tolist()).to_quaternion())
rot = lambda m: m[:3, :3] / np.linalg.norm(m[:3, :3], axis=0)


def bone_of(name):
    n = name.replace('Bip01 ', ''); return I[n] if n in I else None if 'Nub' in n or n == 'Footsteps' else I['Head']


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.fbx(filepath=path); return next(o for o in bpy.data.objects if o.type == 'ARMATURE')


def bind(arm): return [(C @ rot(m), C @ m[:3, 3]) for m in (np.array(arm.matrix_world @ arm.data.bones['Bip01 ' + b].matrix_local) for b in BONES)]


def locals_of(w):
    q, p = [], []
    for i, (r, t) in enumerate(w):
        if PARENT[i] < 0: q.append(quat(r)); p.append(t)
        else: pr, pt = w[PARENT[i]]; q.append(quat(pr.T @ r)); p.append(pr.T @ (t - pt))
    return q, p


leg_len = lambda w: float(sum(np.linalg.norm(w[I['L ' + a]][1] - w[I['L ' + b]][1]) for a, b in (('Thigh', 'Calf'), ('Calf', 'Foot'))))


def pack(Q, P, dt, leg, **k):
    for i in range(1, len(Q)): Q[i][np.sum(Q[i] * Q[i - 1], axis=1) < 0] *= -1
    return {'n': len(Q), 'dt': round(dt, 5), 'leg': round(leg, 4), 'q': b64(np.round(Q * 32767).astype('<i2')), 'p': b64(P.astype('<f4')), **k}


def close(Q, P, n):  # конец плавно переходит в начало
    for k in range(n):
        t = (k + 1) / n; i = len(Q) - n + k; q0 = Q[0] * np.where(np.sum(Q[i] * Q[0], axis=1) < 0, -1, 1)[:, None]; Q[i] = Q[i] * (1 - t) + q0 * t; Q[i] /= np.linalg.norm(Q[i], axis=1)[:, None]; P[i] = P[i] * (1 - t) + P[0] * t


def rocket(path, step, limit):
    arm = load(f'{ROOT}/Assets/Animations/all_animations_max_motextr_{path}.max.fbx'); sc = bpy.context.scene; f0, f1 = map(int, next(a for a in bpy.data.actions if a.name.startswith('Bip01|')).frame_range); f1 = min(f1, f0 + (limit or 9999)); Q, P = [], []
    for fr in range(f0, f1 + 1, step):
        sc.frame_set(fr); w = [(C @ rot(m), C @ m[:3, 3]) for m in (np.array(arm.matrix_world @ arm.pose.bones['Bip01 ' + b].matrix) for b in BONES)]; q, p = locals_of(w); Q.append(q); P.append(p[0])
    Q, P = np.array(Q), np.array(P); dt = step / 30; speed = 0
    if limit is None: d = P[-1] - P[0]; d[1] = 0; speed = float(np.linalg.norm(d) / (len(P) - 1) / dt); P = P - np.linspace(0, 1, len(P))[:, None] * d; P[:, [0, 2]] -= P[:, [0, 2]].mean(0)
    else: P[:, [0, 2]] -= P[0, [0, 2]]; close(Q, P, min(10, len(Q) // 3))
    return pack(Q, P, dt, leg_len(w), speed=round(speed, 3))


# ---------- записи CMU -> скелет Rocketbox ----------
def bvh(sub, take, a, b, step=4):
    head, mot = open(f'{BVH}/{sub:03d}/{sub:02d}_{take:02d}.bvh').read().split('MOTION'); J, st, last = [], [], None
    for ln in head.split('\n'):
        t = ln.split()
        if not t: continue
        if t[0] in ('ROOT', 'JOINT'): last = dict(n=t[1], p=st[-1] if st else -1, c=[]); J.append(last); cur = len(J) - 1
        elif t[0] == 'End': last = dict(n=J[cur]['n'] + '_end', p=cur, c=[]); J.append(last); cur = len(J) - 1
        elif t[0] == '{': st.append(cur)
        elif t[0] == '}': st.pop(); cur = st[-1] if st else 0
        elif t[0] == 'OFFSET': last['o'] = np.array(t[1:4], float)
        elif t[0] == 'CHANNELS': last['c'] = t[2:]
    rows = mot.strip().split('\n'); ft = float(rows[1].split()[-1]); data = rows[3:]; i0, i1 = int(a / ft), min(int(b / ft), len(data) - 1)
    D = np.array([r.split() for r in [rows[2]] + data[i0:i1 + 1:step]], float); n = len(D); R, P, k = np.zeros((n, len(J), 3, 3)), np.zeros((n, len(J), 3)), 0
    for i, j in enumerate(J):
        L = np.tile(np.eye(3), (n, 1, 1)); o = np.tile(j['o'], (n, 1))
        for c in j['c']:
            v = D[:, k]; k += 1; x = 'XYZ'.index(c[0])
            if c.endswith('position'): o[:, x] += v
            else: r = np.radians(v); u, w = [(1, 2), (2, 0), (0, 1)][x]; m = np.tile(np.eye(3), (n, 1, 1)); m[:, u, u] = m[:, w, w] = np.cos(r); m[:, w, u] = np.sin(r); m[:, u, w] = -np.sin(r); L = L @ m
        if j['p'] < 0: R[:, i], P[:, i] = L, o
        else: q = j['p']; R[:, i] = R[:, q] @ L; P[:, i] = P[:, q] + np.einsum('nij,nj->ni', R[:, q], o)
    N = {j['n']: i for i, j in enumerate(J)}; T = np.diag([-1., 1., -1.])  # разворот лицом в −z
    return N, T @ R @ T, P @ T, ft * step


MAP = {'Pelvis': ('Hips', None), 'Spine': ('LowerBack', None), 'Spine1': ('Spine', None), 'Spine2': ('Spine1', None), 'Neck': ('Neck1', None), 'Head': ('Head', None)}
for s, S in (('L', 'Left'), ('R', 'Right')): MAP.update({f'{s} Clavicle': (S + 'Shoulder', None), f'{s} UpperArm': (S + 'Arm', S + 'ForeArm'), f'{s} Forearm': (S + 'ForeArm', S + 'Hand'), f'{s} Hand': (S + 'Hand', None), f'{s} Thigh': (S + 'UpLeg', S + 'Leg'), f'{s} Calf': (S + 'Leg', S + 'Foot'), f'{s} Foot': (S + 'Foot', None), f'{s} Toe0': (S + 'ToeBase', None)})
NEXT = {'UpperArm': 'Forearm', 'Forearm': 'Hand', 'Thigh': 'Calf', 'Calf': 'Foot'}


def turn(a, b):  # поворот от направления a к b
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b); v, c = np.cross(a, b), a @ b; k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]); return np.eye(3) + k + k @ k / (1 + c)


def cmu(B, sub, take, a, b, mode='ground', loop=0, pair=None):
    """mode: ground — тело всё время касается земли, air — высота как в записи; pair — общие оси для двоих"""
    N, R, P, dt = bvh(sub, take, a, b); n = len(R) - 1; leg_s = sum(np.linalg.norm(P[0, N[x]] - P[0, N[y]]) for x, y in (('LeftUpLeg', 'LeftLeg'), ('LeftLeg', 'LeftFoot'))); leg = leg_len(B); k = leg / leg_s; A = {}
    for t, (s, e) in MAP.items():
        A[t] = np.eye(3)
        if e: q = t[:2] + NEXT[t[2:]]; A[t] = turn(B[I[q]][1] - B[I[t]][1], P[0, N[e]] - P[0, N[s]])
    W = np.zeros((n, len(BONES), 3, 3)); X = np.zeros((n, len(BONES), 3)); rel = [None if p < 0 else B[p][0].T @ (B[i][1] - B[p][1]) for i, p in enumerate(PARENT)]; lr = [None if p < 0 else B[p][0].T @ B[i][0] for i, p in enumerate(PARENT)]
    for i, name in enumerate(BONES):
        p = PARENT[i]; s = MAP.get(name)
        W[:, i] = (R[1:, N[s[0]]] @ R[0, N[s[0]]].T) @ A[name] @ B[i][0] if s else W[:, p] @ lr[i]
        X[:, i] = P[1:, N['Hips']] * k if p < 0 else X[:, p] + np.einsum('nij,j->ni', W[:, p], rel[i])
    # земля: самая низкая точка тела с учётом толщины
    pad = {'Pelvis': .115, 'Spine1': .12, 'Spine2': .13, 'Head': .06, 'L Calf': .055, 'R Calf': .055, 'L Forearm': .045, 'R Forearm': .045, 'L Hand': .03, 'R Hand': .03, 'L Foot': B[I['L Foot']][1][1], 'R Foot': B[I['R Foot']][1][1], 'L Toe0': B[I['L Toe0']][1][1], 'R Toe0': B[I['R Toe0']][1][1], 'L UpperArm': .07, 'R UpperArm': .07}
    low = np.min([X[:, I[b_]] [:, 1] - r for b_, r in pad.items()], axis=0)
    if mode == 'ground': w = 7; g = np.convolve(np.pad(low, w // 2, 'edge'), np.ones(w) / w, 'valid')
    else: g = np.percentile(low, 20)
    X[:, :, 1] -= np.asarray(g).reshape(-1, 1)
    if pair is None:  # начало: таз в нуле, лицом в −z
        f = np.cross([0, 1, 0], X[0, I['L Thigh']] - X[0, I['R Thigh']]); f = -f / np.linalg.norm(f); y = np.arctan2(f[0], -f[2]); o = X[0, 0] * [1, 0, 1]
    else: y, o = pair(X) if callable(pair) else pair
    c, s = np.cos(y), np.sin(y); T = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]); W = T @ W; X = (X - o) @ T.T
    Q = np.array([locals_of([(W[f, i], X[f, i]) for i in range(len(BONES))])[0] for f in range(n)]); PP = X[:, 0].copy()
    if loop: d = PP[-1] - PP[0]; d[1] = 0; PP -= np.linspace(0, 1, n)[:, None] * d; close(Q, PP, loop)
    hand = np.round(X[:, I['R Finger2']], 3); out = pack(Q, PP, dt, leg, speed=0); out['_x'] = X; out['_f'] = (y, o); print(sub, take, 'кадров', n, 'таз', PP[[0, -1]].round(2).tolist()); return out


def hands(B):  # кисть: расслабленная, кулак, пожатие, хват
    q0 = np.array(locals_of(B)[0]); out = {}
    for name, curl in {'open': 4, 'relax': 22, 'fist': 82, 'shake': 34, 'grip': 62}.items():
        Q = q0.copy()
        for s in 'LR':
            palm = B[I[s + ' Hand']][1]; mid = B[I[s + ' Finger2']][1]; d = mid - palm; d /= np.linalg.norm(d); side = B[I[s + ' Finger1']][1] - B[I[s + ' Finger4']][1]; nrm = np.cross(d, side) * (1 if s == 'L' else -1); nrm /= np.linalg.norm(nrm); nrm *= np.sign(-nrm[1]) or 1
            for i in range(5):
                for j, seg in enumerate(('', '1', '2')):
                    b = I[f'{s} Finger{i}{seg}']; r = B[b][0]; ang = curl * (1, 1.12, .7)[j] * (1 if i else (.12, .42, .75)[j]); ax = np.cross(d, nrm)
                    if i == 0: t = B[I[f'{s} Finger01']][1] - B[I[f'{s} Finger0']][1]; ax = np.cross(t, nrm * .55 - side / np.linalg.norm(side) * .8)
                    ax = r.T @ (ax / np.linalg.norm(ax)); q = np.array(Matrix.Rotation(np.radians(ang), 3, ax)); m = np.array(__import__('mathutils').Quaternion([q0[b][3], *q0[b][:3]]).to_matrix()) @ q; Q[b] = quat(m)
        out[name] = [[round(float(v), 5) for v in Q[I[f'{s} {f}']]] for s in 'LR' for f in FING]
    return out


def person(pid):
    base = f'{ROOT}/Assets/Avatars/{PEOPLE[pid]}'; arm = load(f'{base}/Export/{PEOPLE[pid].split("/")[1]}.fbx'); ob = max((o for o in bpy.data.objects if o.type == 'MESH'), key=lambda o: len(o.data.vertices)); me = ob.data; me.calc_loop_triangles()
    M = np.array(ob.matrix_world); Nm = np.linalg.inv(M[:3, :3]).T; co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get('co', co); co = (co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]) @ C.T
    nl = np.array([c.vector for c in me.corner_normals]) @ Nm.T @ C.T; nl /= np.linalg.norm(nl, axis=1)[:, None]; uv = np.empty(len(me.loops) * 2); me.uv_layers.active.data.foreach_get('uv', uv); uv = uv.reshape(-1, 2)
    W = np.zeros((len(me.vertices), len(BONES))); gm = {g.index: bone_of(g.name) for g in ob.vertex_groups}
    for v in me.vertices:
        for g in v.groups:
            if gm[g.group] is not None: W[v.index, gm[g.group]] += g.weight
    top = np.argsort(-W, axis=1)[:, :4]; w4 = np.take_along_axis(W, top, 1); w4 /= np.maximum(w4.sum(1), 1e-9)[:, None]; wi = np.round(w4 * 255).astype(int); wi[:, 0] += 255 - wi.sum(1)
    lv = np.empty(len(me.loops), int); me.loops.foreach_get('vertex_index', lv); tl = np.array([t.loops for t in me.loop_triangles]); part = np.array([['body', 'head', 'opacity'].index('head' if 'head' in me.materials[t.material_index].name else 'opacity' if 'opacity' in me.materials[t.material_index].name else 'body') for t in me.loop_triangles]); o = np.argsort(part, kind='stable'); tl, part = tl[o], part[o]
    key = np.concatenate([lv[:, None], np.round(nl * 60).astype(int), np.round(uv * 8192).astype(int)], 1); used = np.unique(tl); _, first, inv = np.unique(key[used], axis=0, return_index=True, return_inverse=True); remap = np.full(len(lv), -1); remap[used] = inv.ravel(); L = used[first]; V = lv[L]; B = bind(arm); q, p = locals_of(B)
    # гладкая нормаль по положению — чтобы на швах текстуры не было излома
    for name, size, sfx in (('body', 2048, 'color'), ('head', 2048, 'color'), ('opacity', 512, 'color'), ('body', 1024, 'normal'), ('head', 1024, 'normal')):
        f = next(iter(glob.glob(f'{base}/Textures/*_{name}_{sfx}.tga')), None)
        if f: im = Image.open(f).convert('RGBA' if name == 'opacity' else 'RGB'); im.resize((min(size, im.width),) * 2, Image.LANCZOS).save(f"{OUT}/{pid}_{name}{'_n' if sfx == 'normal' else ''}.webp", quality=84, method=5)
    json.dump({'pos': b64(np.round(co[V] * 10000).astype('<i2')), 'nrm': b64(np.round(nl[L] * 127).astype('i1')), 'uv': b64(uv[L].astype('<f4')), 'ji': b64(top[V].astype('u1')), 'jw': b64(wi[V].astype('u1')), 'idx': b64(remap[tl].ravel().astype('<u2')), 'parts': [int((part == k).sum() * 3) for k in range(3)],
               'bones': BONES, 'parent': PARENT, 'q': [[round(float(a), 6) for a in r] for r in q], 'p': [[round(float(a), 5) for a in r] for r in p], 'leg': round(leg_len(B), 4)}, open(f'{OUT}/{pid}.json', 'w'), separators=(',', ':'))
    print(pid, 'вершин', len(V), 'треугольников', len(tl), 'рост', round(np.ptp(co[:, 1]), 2), 'нога', round(leg_len(B), 3), sum(os.path.getsize(f) for f in glob.glob(f'{OUT}/{pid}*')) // 1024, 'КБ')


for w in WHAT:
    if w != 'clips': person(w); continue
    B = bind(load(f'{ROOT}/Assets/Avatars/{PEOPLE["hero"]}/Export/{PEOPLE["hero"].split("/")[1]}.fbx')); out = {}
    for n, a in {'idle': ('static/m_idle_neutral_01', 3, 350), 'idle2': ('static/m_idle_neutral_02', 3, 350), 'walk': ('xy/m_walk_neutral', 1, None), 'run': ('xy/m_run_neutral', 1, None), 'hurt': ('xy/m_run_injured', 1, None), 'wave': ('static/m_wave_01', 2, 400), 'sit': ('static/m_sit_chair_idle_neutral_01', 3, 300)}.items(): out[n] = rocket(*a); print(n, out[n]['n'], out[n]['speed'])
    out['guard'] = cmu(B, 14, 1, 9.0, 10.7, loop=12); out['jab'] = cmu(B, 14, 1, 2.05, 2.62); out['cross'] = cmu(B, 14, 1, 28.95, 29.95); out['duck'] = cmu(B, 14, 2, 11.85, 12.95)
    out['jump'] = cmu(B, 118, 1, 2.9, 4.7, 'air'); out['fall'] = cmu(B, 90, 18, .45, 2.0); out['rise'] = cmu(B, 111, 8, .6, 10.9); out['lie'] = cmu(B, 111, 12, .4, 13.4); out['wrench'] = cmu(B, 62, 1, 2.6, 6.4, loop=14)
    # двое жмут руки: общие оси по середине между тазами, первый смотрит на второго в −z
    box = {}
    def mid(X): box['a'] = X; return (0, np.zeros(3))
    a = cmu(B, 18, 1, .05, 2.5, pair=mid); b = cmu(B, 19, 1, .05, 2.5, pair=(0, np.zeros(3))); k = len(a['_x']) // 2; pa, pb = a['_x'][k, 0], b['_x'][min(k, len(b['_x']) - 1), 0]; d = pb - pa; y = np.arctan2(d[0], -d[2]); o = (pa + pb) / 2 * [1, 0, 1]
    out['shakeA'] = cmu(B, 18, 1, .05, 2.5, pair=(y, o)); out['shakeB'] = cmu(B, 19, 1, .05, 2.5, pair=(y, o)); xa, xb = (out[n]['_x'] for n in ('shakeA', 'shakeB')); n = min(len(xa), len(xb)); dist = np.linalg.norm(xa[:n, I['R Finger2']] - xb[:n, I['R Finger2']], axis=1)
    print('кисти сошлись', dist.round(2)[::4].tolist(), 'между людьми', np.linalg.norm(d * [1, 0, 1]).round(2))
    for c in out.values(): c.pop('_x', None); c.pop('_f', None)
    json.dump({'bones': BONES, 'clips': out, 'hands': hands(B)}, open(f'{OUT}/clips.json', 'w'), separators=(',', ':')); print('движения', os.path.getsize(f'{OUT}/clips.json') // 1024, 'КБ')
