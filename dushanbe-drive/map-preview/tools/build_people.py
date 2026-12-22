"""Готовит людей для игры из библиотеки Microsoft Rocketbox (MIT): data/people/*.json и *.webp.

Нужны модуль bpy (Blender) и Pillow:
  python build_people.py <папка Rocketbox> <выход> clips
  python build_people.py <папка Rocketbox> <выход> <id> [<id> …]

Оси на выходе как в игре: y — вверх, человек смотрит в -z, метры.
Кости лица сведены к голове, четыре пальца — к среднему: остаётся 30 костей.
"""
import base64, glob, json, os, sys
import bpy
import numpy as np
from PIL import Image

ROOT, OUT, WHAT = sys.argv[1], sys.argv[2], sys.argv[3:]
PEOPLE = {  # id: (папка, сторона текстуры, доля полигонов)
    'hero': ('Adults/Male_Adult_07', 1024, 1.0),
    'm1': ('Adults/Male_Adult_02', 512, 0.5), 'm2': ('Adults/Male_Adult_15', 512, 0.5),
    'm3': ('Adults/Male_Adult_20', 512, 0.5), 'm4': ('Adults/Male_Adult_08', 512, 0.5),
    'm5': ('Professions/Business_Male_06', 512, 0.5),
    'f1': ('Adults/Female_Adult_02', 512, 0.5), 'f2': ('Adults/Female_Adult_06', 512, 0.5),
    'f3': ('Adults/Female_Adult_08', 512, 0.5), 'f4': ('Adults/Female_Adult_05', 512, 0.5),
    'f5': ('Professions/Business_Female_04', 512, 0.5),
}
CLIPS = {  # имя: (файл, шаг кадров, предел кадров или None для шага/бега)
    'm_idle': ('static/m_idle_neutral_01', 3, 350), 'm_walk': ('xy/m_walk_neutral', 1, None), 'm_run': ('xy/m_run_neutral', 1, None),
    'm_phone': ('static/m_cell_phone_talk_01', 3, 360), 'm_talk': ('static/m_gestic_talk_neutral_01', 3, 360),
    'f_idle': ('static/f_idle_neutral_01', 3, 350), 'f_walk': ('xy/f_walk_neutral', 1, None), 'f_run': ('xy/f_run_neutral', 1, None), 'f_talk': ('static/f_gestic_talk_neutral_01', 3, 360),
}
SIDE = ['Clavicle', 'UpperArm', 'Forearm', 'Hand', 'Finger0', 'Finger01', 'Finger2', 'Finger21']
LEG = ['Thigh', 'Calf', 'Foot', 'Toe0']
BONES = ['Pelvis', 'Spine', 'Spine1', 'Spine2', 'Neck', 'Head']
PARENT = [-1, 0, 1, 2, 3, 4]
for s in 'LR':
    b = len(BONES); BONES += [f'{s} {n}' for n in SIDE]; PARENT += [4, b, b + 1, b + 2, b + 3, b + 4, b + 3, b + 6]
for s in 'LR':
    b = len(BONES); BONES += [f'{s} {n}' for n in LEG]; PARENT += [0, b, b + 1, b + 2]
INDEX = {n: i for i, n in enumerate(BONES)}
C = np.array([[-1, 0, 0], [0, 0, 1], [0, 1, 0]], float)  # Blender (смотрит в -y) -> игра (смотрит в -z)
b64 = lambda a: base64.b64encode(a.tobytes()).decode()


def bone_of(name):
    """Номер оставленной кости, к которой отходит вес кости name."""
    n = name.replace('Bip01 ', '')
    if n in INDEX: return INDEX[n]
    if ' Finger' in n:
        s, f = n.split(' Finger')
        if f[0] == '0': return INDEX[s + ' Finger01']
        return INDEX[s + (' Finger2' if len(f) == 1 else ' Finger21')]
    if 'Nub' in n or n in ('Footsteps',): return None
    return INDEX['Head']


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=path)
    return next(o for o in bpy.data.objects if o.type == 'ARMATURE')


def rot(m):
    r = np.array(m)[:3, :3]
    return r / np.linalg.norm(r, axis=0)


def quat(r):
    from mathutils import Matrix
    q = Matrix(r.tolist()).to_quaternion(); return [q.x, q.y, q.z, q.w]


def locals_of(world):
    """[(поворот 3×3, точка)] в осях игры -> местные повороты и сдвиги."""
    q, p = [], []
    for i, (r, t) in enumerate(world):
        if PARENT[i] < 0: q.append(quat(r)); p.append(t)
        else:
            pr, pt = world[PARENT[i]]; q.append(quat(pr.T @ r)); p.append(pr.T @ (t - pt))
    return q, p


def leg_len(world):
    a, b, c = (world[INDEX['L ' + n]][1] for n in ('Thigh', 'Calf', 'Foot'))
    return float(np.linalg.norm(a - b) + np.linalg.norm(b - c))


def clip(name):
    path, step, limit = CLIPS[name]
    arm = load(f'{ROOT}/Assets/Animations/all_animations_max_motextr_{path}.max.fbx')
    sc = bpy.context.scene
    f0, f1 = map(int, next(a for a in bpy.data.actions if a.name.startswith('Bip01|')).frame_range)
    if limit: f1 = min(f1, f0 + limit)
    Q, P, leg = [], [], 0
    for fr in range(f0, f1 + 1, step):
        sc.frame_set(fr); w = []
        for b in BONES:
            m = np.array(arm.matrix_world @ arm.pose.bones['Bip01 ' + b].matrix); w.append((C @ rot(m), C @ m[:3, 3]))
        q, p = locals_of(w); Q.append(q); P.append(p[0]); leg = leg_len(w)
    Q, P = np.array(Q), np.array(P)
    for i in range(1, len(Q)): Q[i][np.sum(Q[i] * Q[i - 1], axis=1) < 0] *= -1
    dur = (len(Q) - 1) * step / 30
    speed = 0.0
    if limit is None:  # убираем ход вперёд: его задаёт игра
        d = P[-1] - P[0]; d[1] = 0; speed = float(np.linalg.norm(d) / dur)
        P = P - np.linspace(0, 1, len(P))[:, None] * d
        P[:, [0, 2]] -= P[:, [0, 2]].mean(0)
    else:  # конец плавно переходит в начало
        P[:, [0, 2]] -= P[0, [0, 2]]
        n = min(10, len(Q) // 3)
        for k in range(n):
            t = (k + 1) / n; i = len(Q) - n + k; q0 = Q[0] * np.where(np.sum(Q[i] * Q[0], axis=1) < 0, -1, 1)[:, None]
            Q[i] = Q[i] * (1 - t) + q0 * t; Q[i] /= np.linalg.norm(Q[i], axis=1)[:, None]; P[i] = P[i] * (1 - t) + P[0] * t
    print(name, 'кадров', len(Q), 'длина', round(dur, 2), 'скорость', round(speed, 2), 'нога', round(leg, 3), 'таз', P.mean(0).round(3))
    return {'n': len(Q), 'dt': step / 30, 'speed': round(speed, 3), 'leg': round(leg, 4),
            'q': b64(np.round(Q * 32767).astype('<i2')), 'p': b64(P.astype('<f4'))}


def person(pid):
    folder, size, ratio = PEOPLE[pid]; base = f'{ROOT}/Assets/Avatars/{folder}'
    arm = load(f'{base}/Export/{folder.split("/")[1]}.fbx')
    ob = next(o for o in bpy.data.objects if o.type == 'MESH')
    if ratio < 1:
        ob.modifiers.clear(); bpy.context.view_layer.objects.active = ob; ob.select_set(True)
        d = ob.modifiers.new('d', 'DECIMATE'); d.ratio = ratio; bpy.ops.object.modifier_apply(modifier='d')
    me = ob.data; me.calc_loop_triangles()
    M = np.array(ob.matrix_world); N = np.linalg.inv(M[:3, :3]).T
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get('co', co); co = (co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]) @ C.T
    nl = np.array([c.vector for c in me.corner_normals]) @ N.T @ C.T; nl /= np.linalg.norm(nl, axis=1)[:, None]
    uv = np.empty(len(me.loops) * 2); me.uv_layers.active.data.foreach_get('uv', uv); uv = uv.reshape(-1, 2)
    slot = [('head' if 'head' in m.name else 'opacity' if 'opacity' in m.name else 'body') for m in me.materials]
    # атлас: тело слева, голова справа, волосы и ресницы — под ними, вдвое мельче
    S, Hh = size, size + size // 2
    place = {'body': (0, 0, S), 'head': (S, 0, S), 'opacity': (0, S, S // 2)}
    tris = me.loop_triangles; tl = np.array([t.loops for t in tris]); tm = np.array([t.material_index for t in tris])
    lv = np.empty(len(me.loops), int); me.loops.foreach_get('vertex_index', lv)
    ouv = np.zeros((len(me.loops), 2)); lm = np.zeros(len(me.loops), int)
    for k in range(len(slot)):
        l = tl[tm == k].ravel(); 
        if not len(l): continue
        x, y, s = place[slot[k]]; u = uv[l]; lo, hi = u.min(0), u.max(0)
        if lo.min() < -0.01 or hi.max() > 1.01: print(pid, slot[k], 'UV за краем', lo.round(2), hi.round(2)); u = u - np.floor(u)
        pad = 1.5 / s; u = np.clip(u, pad, 1 - pad)
        ouv[l, 0] = (x + u[:, 0] * s) / (2 * S); ouv[l, 1] = 1 - (y + (1 - u[:, 1]) * s) / Hh; lm[l] = k
    # веса на 30 костей, четыре самых сильных
    W = np.zeros((len(me.vertices), len(BONES))); gm = {g.index: bone_of(g.name) for g in ob.vertex_groups}
    for v in me.vertices:
        for g in v.groups:
            if gm[g.group] is not None: W[v.index, gm[g.group]] += g.weight
    top = np.argsort(-W, axis=1)[:, :4]; w4 = np.take_along_axis(W, top, 1); w4 /= np.maximum(w4.sum(1), 1e-9)[:, None]
    wi = np.round(w4 * 255).astype(int); wi[:, 0] += 255 - wi.sum(1)
    key = np.concatenate([lv[:, None], np.round(nl * 40).astype(int), np.round(ouv * 8192).astype(int)], 1)
    used = np.unique(tl); _, first, inv = np.unique(key[used], axis=0, return_index=True, return_inverse=True)
    remap = np.full(len(lv), -1); remap[used] = inv.ravel(); L = used[first]; V = lv[L]
    idx = remap[tl].ravel()
    world = [(C @ rot(m), C @ m[:3, 3]) for m in (np.array(arm.matrix_world @ arm.data.bones['Bip01 ' + b].matrix_local) for b in BONES)]
    q, p = locals_of(world); leg = leg_len(world)
    tex = lambda part, kind: next(iter(glob.glob(f'{base}/Textures/*_{part}_{kind}.tga')), None)
    atlas = Image.new('RGBA', (2 * S, Hh), (90, 70, 60, 255))
    for part, (x, y, s) in place.items():
        f = tex(part, 'color')
        if f:
            im = Image.open(f); im = im.convert('RGBA') if part == 'opacity' else im.convert('RGB').convert('RGBA')
            atlas.paste(im.resize((s, s), Image.LANCZOS), (x, y))
    atlas.save(f'{OUT}/{pid}.webp', quality=82, method=6)
    if pid == 'hero':
        nm = Image.new('RGB', (2 * S, Hh), (128, 128, 255))
        for part in ('body', 'head'):
            x, y, s = place[part]; nm.paste(Image.open(tex(part, 'normal')).convert('RGB').resize((s, s), Image.LANCZOS), (x, y))
        nm.save(f'{OUT}/{pid}_n.webp', quality=80, method=6)
    out = {'pos': b64(np.round(co[V] * 10000).astype('<i2')), 'nrm': b64(np.round(nl[L] * 127).astype('i1')), 'uv': b64(np.round(ouv[L] * 65535).astype('<u2')),
           'ji': b64(top[V].astype('u1')), 'jw': b64(wi[V].astype('u1')), 'idx': b64(idx.astype('<u2')),
           'parent': PARENT, 'q': [[round(float(a), 6) for a in r] for r in q], 'p': [[round(float(a), 5) for a in r] for r in p], 'leg': round(leg, 4)}
    json.dump(out, open(f'{OUT}/{pid}.json', 'w'), separators=(',', ':'))
    print(pid, 'вершин', len(V), 'треугольников', len(idx) // 3, 'рост', round(co[:, 1].max() - co[:, 1].min(), 2), 'низ', round(co[:, 1].min(), 3), 'нога', round(leg, 3),
          'без веса', int((W.sum(1) < 0.01).sum()), 'КБ', os.path.getsize(f'{OUT}/{pid}.json') // 1024, os.path.getsize(f'{OUT}/{pid}.webp') // 1024)


os.makedirs(OUT, exist_ok=True)
for w in WHAT:
    if w == 'clips': json.dump({'bones': BONES, 'clips': {n: clip(n) for n in CLIPS}}, open(f'{OUT}/clips.json', 'w'), separators=(',', ':')); print('clips КБ', os.path.getsize(f'{OUT}/clips.json') // 1024)
    else: person(w)
