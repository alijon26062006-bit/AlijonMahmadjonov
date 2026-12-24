"""Вид из окна гаража на главном экране: вечерний Душанбе по настоящим данным.

Дома, дороги и деревья — из кварталов игры (data/packs), знаменитые здания — из data/landmarks,
горы — Copernicus DEM. Рендер — Cycles. Огни машин и какие окна горят — случайные.
Запуск: python backdrop.py <куда.exr> <ширина> <проб> <dem.tif> [x z высота]
"""
import base64, json, math, random, struct, sys
from pathlib import Path
import bpy, numpy as np, rasterio

OUT, WIDTH, SPP, DEM = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
CX, CZ, EYE = (float(v) for v in sys.argv[5:8]) if len(sys.argv) > 7 else (760, 330, 48)
DATA = Path(__file__).resolve().parents[2] / 'data'
IDX = json.load(open(DATA / 'index.json')); R = IDX['rect']; T = IDX['terrain']; O = IDX['origin']
rnd = random.Random(7)
FINE = np.frombuffer(base64.b64decode(json.load(open(DATA / 'terrain.json'))['fine']), '<i2').reshape(T['nz'], T['nx']) * 0.1


def H(x, z):
    fx = min(max((x - R['x0']) / T['step'], 0), T['nx'] - 1.001); fz = min(max((z - R['z0']) / T['step'], 0), T['nz'] - 1.001)
    j, i = int(fx), int(fz); u, v = fx - j, fz - i
    return float(FINE[i, j] * (1 - u) * (1 - v) + FINE[i, j + 1] * u * (1 - v) + FINE[i + 1, j] * (1 - u) * v + FINE[i + 1, j + 1] * u * v)


def seen(x, z, far):  # перед окном, в угле обзора с запасом
    dx, dz = x - CX, CZ - z
    return 5 < dz < far and abs(dx) < dz * 1.45 + 60


bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene


def nodes(name):
    m = bpy.data.materials.new(name); m.use_nodes = True; return m, m.node_tree.nodes, m.node_tree.links, m.node_tree.nodes['Principled BSDF']


def plain(name, col, rough=0.9, glow=None, power=1.0):
    m, n, l, b = nodes(name); b.inputs['Base Color'].default_value = (*col, 1); b.inputs['Roughness'].default_value = rough
    if glow: b.inputs['Emission Color'].default_value = (*glow, 1); b.inputs['Emission Strength'].default_value = power
    return m


def mesh(name, verts, faces, mat, uv=None, col=None):
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.materials.append(mat)
    if uv is not None: me.uv_layers.new(name='UV').data.foreach_set('uv', np.array(uv, 'f').ravel())
    if col is not None: a = me.color_attributes.new('Col', 'FLOAT_COLOR', 'CORNER'); a.data.foreach_set('color', np.array(col, 'f').ravel())
    o = bpy.data.objects.new(name, me); S.collection.objects.link(o); return o


# --- окна: сетка 3 × 3,1 м по стене, каждое горит или нет ---
def wall_mat():
    m, n, l, b = nodes('wall')
    uv = n.new('ShaderNodeUVMap'); uv.uv_map = 'UV'; sep = n.new('ShaderNodeSeparateXYZ'); l.new(uv.outputs[0], sep.inputs[0])
    def math_(op, a, v=None):
        k = n.new('ShaderNodeMath'); k.operation = op; l.new(a, k.inputs[0])
        if v is not None: (l.new(v, k.inputs[1]) if hasattr(v, 'links') else setattr(k.inputs[1], 'default_value', v))
        return k.outputs[0]
    fu, fv = math_('FRACT', sep.outputs[0]), math_('FRACT', sep.outputs[1])
    inside = lambda f, a, c: math_('MULTIPLY', math_('GREATER_THAN', f, a), math_('LESS_THAN', f, c))
    win = math_('MULTIPLY', inside(fu, 0.24, 0.78), inside(fv, 0.3, 0.8))
    com = n.new('ShaderNodeCombineXYZ'); l.new(math_('FLOOR', sep.outputs[0]), com.inputs[0]); l.new(math_('FLOOR', sep.outputs[1]), com.inputs[1])
    wn = n.new('ShaderNodeTexWhiteNoise'); wn.noise_dimensions = '3D'; l.new(com.outputs[0], wn.inputs[0])
    lit = math_('MULTIPLY', win, math_('GREATER_THAN', wn.outputs[0], 0.72))
    ramp = n.new('ShaderNodeValToRGB'); e = ramp.color_ramp.elements; e[0].color = (1, 0.42, 0.12, 1); e[1].color = (0.95, 0.75, 0.5, 1)
    sc = n.new('ShaderNodeSeparateColor'); l.new(wn.outputs[1], sc.inputs[0]); l.new(sc.outputs[1], ramp.inputs[0])
    l.new(ramp.outputs[0], b.inputs['Emission Color']); l.new(math_('MULTIPLY', lit, math_('ADD', math_('MULTIPLY', sc.outputs[2], 3.2), 0.7)), b.inputs['Emission Strength'])
    vc = n.new('ShaderNodeVertexColor'); vc.layer_name = 'Col'; mix = n.new('ShaderNodeMix'); mix.data_type = 'RGBA'
    l.new(win, mix.inputs[0]); l.new(vc.outputs[0], mix.inputs[6]); mix.inputs[7].default_value = (0.03, 0.04, 0.05, 1); l.new(mix.outputs[2], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = 0.6
    return m


PALE = [(0.52, 0.47, 0.40), (0.60, 0.56, 0.50), (0.45, 0.40, 0.34), (0.55, 0.50, 0.38), (0.62, 0.60, 0.57), (0.40, 0.30, 0.24)]
lm = json.load(open(DATA / 'landmarks/index.json')); skip = [(p[0], p[1], p[2] + 14) for v in lm.values() for p in v['own'] + v.get('drop', [])]
wv, wf, wuv, wc, rv, rf = [], [], [], [], [], []
roads, lamps, cars_w, cars_r, trees = [[], []], [], [], [], []
for f in sorted((DATA / 'packs').glob('*.json')):
    for key, b64 in json.load(open(f)).items():
        ti, tj = map(int, key.split('_')); ox, oz = R['x0'] + ti * 1000, R['z0'] + tj * 1000
        if oz > CZ or oz + 1000 < CZ - 6500 or abs(ox + 500 - CX) > 5500: continue
        buf = base64.b64decode(b64); n = struct.unpack('<I', buf[:4])[0]; head = json.loads(buf[4:4 + n])['a']
        a = {k: np.frombuffer(buf, {'uint8': 'u1', 'int16': '<i2', 'uint16': '<u2', 'uint32': '<u4'}[t], c, 4 + n + o) for k, (t, o, c) in head.items()}
        for i in range(len(a.get('b_h', []))):
            p = a['b_xy'].reshape(-1, 2)[a['b_off'][i]:a['b_off'][i + 1]] * 0.1 + (ox, oz); c = p.mean(0)
            if len(p) < 3 or not seen(*c, 6500) or any(math.hypot(c[0] - s[0], c[1] - s[1]) < s[2] for s in skip): continue
            h = a['b_h'][i] * 0.1; far = CZ - c[1]
            if far < 110 or h > EYE - 8 and far < 260: continue  # дом с гаражом и соседние: не загораживать вид
            if far > 3000 and h < 7: continue
            g = min(H(*q) for q in p); tone = rnd.choice(PALE); k = 0.8 + rnd.random() * 0.4; tone = (*[t * k for t in tone], 1); s = len(rv); m = len(p); cell = rnd.randrange(0, 9000) * 7
            area = sum(p[j][0] * p[(j + 1) % m][1] - p[(j + 1) % m][0] * p[j][1] for j in range(m))
            if area > 0: p = p[::-1]
            run = cell
            for j in range(m):
                q, r = p[j], p[(j + 1) % m]; d = math.hypot(*(r - q)); w = max(1, round(d / 3)) if d > 2.2 else 0.2; v0 = len(wv)
                wv += [(q[0], -q[1], g - 1), (r[0], -r[1], g - 1), (r[0], -r[1], g + h), (q[0], -q[1], g + h)]; wf.append((v0, v0 + 1, v0 + 2, v0 + 3))
                fl = max(1, round(h / 3.1)); wuv += [(run, -0.3), (run + w, -0.3), (run + w, fl), (run, fl)]; wc += [tone] * 4; run += int(w) + 1
            rv += [(q[0], -q[1], g + h) for q in p]; rf.append(tuple(range(s, s + m)))
        for i in range(len(a.get('r_code', []))):
            p = a['r_xyz'].reshape(-1, 3)[a['r_off'][i]:a['r_off'][i + 1]]; w = a['r_w'][i] * 0.1; code = a['r_code'][i]
            q = [(ox + v[0] * 0.1, oz + v[1] * 0.1) for v in p]; run = rnd.random() * 30
            for u, v in zip(q, q[1:]):
                if not seen(*u, 6000): continue
                d = math.hypot(v[0] - u[0], v[1] - u[1]); 
                if d < 0.1: continue
                nx, nz = -(v[1] - u[1]) / d, (v[0] - u[0]) / d; s = len(roads[0]); hw = w / 2
                roads[0] += [(u[0] + nx * hw, -(u[1] + nz * hw), H(*u) + .15), (u[0] - nx * hw, -(u[1] - nz * hw), H(*u) + .15), (v[0] - nx * hw, -(v[1] - nz * hw), H(*v) + .15), (v[0] + nx * hw, -(v[1] + nz * hw), H(*v) + .15)]
                roads[1].append((s, s + 1, s + 2, s + 3))
                if code > 5: continue
                t = run
                while t < d:
                    x, z = u[0] + (v[0] - u[0]) * t / d, u[1] + (v[1] - u[1]) * t / d; y = H(x, z)
                    lamps.append((x + nx * (hw + 1), -(z + nz * (hw + 1)), y + 9)); lamps.append((x - nx * (hw + 1), -(z - nz * (hw + 1)), y + 9))
                    if code <= 3 and rnd.random() < 0.75:
                        for side in (1, -1):
                            fwd = ((v[1] - u[1]) * side) > 0; off = hw * (0.25 + 0.4 * rnd.random()) * side; jx = rnd.random() * 14
                            (cars_w if fwd else cars_r).append((x + nx * off + (v[0] - u[0]) / d * jx, -(z + nz * off + (v[1] - u[1]) / d * jx), y + 0.8))
                    t += 32
                run = t - d
        for (x, z), s in zip(a['t_xz'].reshape(-1, 2) * 0.1 if 't_xz' in a else [], a.get('t_s', [])):
            x, z = x + ox, z + oz
            if seen(x, z, 3200): trees.append((x, -z, H(x, z), float(s)))
print('стен', len(wf), 'домов', len(rf), 'фонарей', len(lamps), 'машин', len(cars_w) + len(cars_r), 'деревьев', len(trees), 'размеры', sorted({t[3] for t in trees})[:12], flush=True)
mesh('walls', wv, wf, wall_mat(), wuv, wc); mesh('roofs', rv, rf, plain('roof', (0.16, 0.13, 0.12))); mesh('roads', *roads, plain('road', (0.035, 0.036, 0.04), 0.45))


def dots(name, pts, r, col, power):
    v, f = [], []
    for x, y, z in pts:
        s = len(v); v += [(x + r, y, z), (x - r, y, z), (x, y + r, z), (x, y - r, z), (x, y, z + r), (x, y, z - r)]
        f += [(s + i, s + j, s + k) for i, j, k in ((0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5))]
    mesh(name, v, f, plain(name, (0, 0, 0), 1, col, power))


dots('lamps', lamps, 0.42, (1, 0.60, 0.26), 190); dots('front', cars_w, 0.42, (1, 0.9, 0.75), 60); dots('tail', cars_r, 0.36, (1, 0.05, 0.02), 34)

# --- деревья: четыре кроны из сглаженных комков ---
leaf = plain('leaf', (0.035, 0.075, 0.02), 0.8); 
for k in range(4):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1); t = bpy.context.object; t.data.materials.append(leaf)
    for v in t.data.vertices:
        d = v.co.normalized(); w = 1 + 0.28 * math.sin(d.x * 7 + k * 3) * math.sin(d.y * 6 + k) * math.cos(d.z * 8 + k * 2) + rnd.uniform(-0.09, 0.09)
        v.co = (d.x * w * 0.42, d.y * w * 0.42, d.z * w * (0.5 if k < 3 else 0.62) + 0.62)
    for size in range(4):
        pts = [p for i, p in enumerate(trees) if i % 4 == k and (i // 4) % 4 == size]
        me = bpy.data.meshes.new('t'); me.from_pydata([(p[0], p[1], p[2]) for p in pts], [], []); par = bpy.data.objects.new('t', me); S.collection.objects.link(par)
        c = t.copy(); S.collection.objects.link(c); c.scale = [6.5 + size * 1.9] * 3; c.parent = par; par.instance_type = 'VERTS'
    t.hide_render = True

# --- знаменитые здания ---
for name, v in lm.items():
    if not seen(v['x'], v['z'], 6000): continue
    was = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=str(DATA / f'landmarks/{name}.glb'))
    e = bpy.data.objects.new(name, None); S.collection.objects.link(e); e.location = (v['x'], -v['z'], H(v['x'], v['z']))
    for o in set(bpy.data.objects) - was:
        if o.parent is None and o is not e: o.parent = e
    for o in set(bpy.data.objects) - was:
        for s in getattr(o, 'material_slots', []):
            b = s.material and s.material.node_tree and s.material.node_tree.nodes.get('Principled BSDF')
            if b and b.inputs['Emission Strength'].default_value > 0: b.inputs['Emission Strength'].default_value *= 2.5
    p = bpy.data.lights.new(name, 'AREA'); p.energy = 90000; p.size = 40; p.color = (1, 0.78, 0.5); o = bpy.data.objects.new('l', p); S.collection.objects.link(o)  # подсветка фасада
    o.location = (v['x'], -v['z'] - 75, H(v['x'], v['z']) + 4); o.rotation_euler = (math.radians(105), 0, 0)
F = IDX['flag']; g = H(F['x'], F['z']); bpy.ops.mesh.primitive_cylinder_add(radius=1.4, depth=F['h'], location=(F['x'], -F['z'], g + F['h'] / 2)); bpy.context.object.data.materials.append(plain('pole', (0.8, 0.8, 0.8), 0.3))

fv, ff = [], []  # флаг 60 × 30 м, полосы 2:3:2
for k, (a, b, c) in enumerate(((0, 2, (0.02, 0.25, 0.05)), (2, 5, (0.8, 0.8, 0.8)), (5, 7, (0.6, 0.01, 0.01)))):
    v = [(F['x'] + 1.5 + i * 3, -F['z'] + math.sin(i * 0.55) * 3.5, g + F['h'] - 2 - 30 + t / 7 * 30 - i * 0.35) for i in range(21) for t in (a, b)]
    mesh('flag', v, [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(20)], plain(f'flag{k}', c, 0.8, c, 0.35))

em = lambda a, b: (F['x'] + 31.5 + a, -F['z'] + math.sin(10 * 0.55) * 3.5 - 0.6, g + F['h'] - 2 - 15 - 3.5 + b); ev, ef = [], []  # корона и семь звёзд — золотыми ромбами
for a_, b_, r_ in [(math.cos(math.pi * k / 6) * 4.6, 1.2 + math.sin(math.pi * k / 6) * 4.2, .75) for k in range(7)] + [(-1.6, -.6, 1.0), (0, .2, 1.3), (1.6, -.6, 1.0), (0, -1.6, 1.5), (-1.3, -1.7, 1.0), (1.3, -1.7, 1.0)]:
    n0 = len(ev); ev += [em(a_ - r_, b_), em(a_, b_ - r_), em(a_ + r_, b_), em(a_, b_ + r_)]; ef.append((n0, n0 + 1, n0 + 2, n0 + 3))
mesh('emblem', ev, ef, plain('gold', (0.9, 0.55, 0.05), 0.6, (0.9, 0.5, 0.04), 0.5))

# --- земля и горы ---
step = 50; xs = np.arange(CX - 5000, CX + 5001, step); zs = np.arange(CZ - 6500, CZ + 101, step)
v = [(x, -z, H(x, z)) for z in zs for x in xs]; nx = len(xs); mesh('ground', v, [(i * nx + j, i * nx + j + 1, (i + 1) * nx + j + 1, (i + 1) * nx + j) for i in range(len(zs) - 1) for j in range(nx - 1)], plain('ground', (0.10, 0.10, 0.07)))
ds = rasterio.open(DEM); dem = ds.read(1); inv = ~ds.transform; step = 120; ys = np.arange(5800, 45000, step); xs = np.arange(-38000, 38001, step)
X, Y = np.meshgrid(xs, ys); lon = O['lon0'] + (X + CX) / O['kx']; lat = O['lat0'] + (Y - CZ) / O['kz']; c, r = inv * (lon, lat)
ok = (r >= 0) & (c >= 0) & (r < dem.shape[0]) & (c < dem.shape[1]); Z = np.where(ok, dem[np.clip(r, 0, dem.shape[0] - 1).astype(int), np.clip(c, 0, dem.shape[1] - 1).astype(int)] - O['baseAlt'], 0); nx = len(xs)
print('горы до', Z.max(), flush=True)
m, n, l, b = nodes('hill'); geo = n.new('ShaderNodeNewGeometry'); s = n.new('ShaderNodeSeparateXYZ'); l.new(geo.outputs['Position'], s.inputs[0]); rr = n.new('ShaderNodeMapRange'); rr.inputs['From Min'].default_value = 1500; rr.inputs['From Max'].default_value = 2300
noi = n.new('ShaderNodeTexNoise'); noi.inputs['Scale'].default_value = 0.0016; noi.inputs['Detail'].default_value = 8; ad = n.new('ShaderNodeMath'); ad.operation = 'MULTIPLY_ADD'; l.new(noi.outputs[0], ad.inputs[0]); ad.inputs[1].default_value = 900; l.new(s.outputs[2], ad.inputs[2]); sub = n.new('ShaderNodeMath'); sub.operation = 'SUBTRACT'; l.new(ad.outputs[0], sub.inputs[0]); sub.inputs[1].default_value = 450
l.new(sub.outputs[0], rr.inputs[0]); mix = n.new('ShaderNodeMix'); mix.data_type = 'RGBA'; l.new(rr.outputs[0], mix.inputs[0]); mix.inputs[6].default_value = (0.10, 0.085, 0.06, 1); mix.inputs[7].default_value = (0.75, 0.78, 0.84, 1); l.new(mix.outputs[2], b.inputs['Base Color'])
hill = mesh('hills', [(float(x + CX), float(y - CZ), float(z) - 25) for x, y, z in zip(X.ravel(), Y.ravel(), Z.ravel())], [(i * nx + j, i * nx + j + 1, (i + 1) * nx + j + 1, (i + 1) * nx + j) for i in range(len(ys) - 1) for j in range(nx - 1)], m)
for p in hill.data.polygons: p.use_smooth = True

# --- небо через несколько минут после заката и воздушная дымка ---
w = bpy.data.worlds.new('w'); S.world = w; w.use_nodes = True; n, l = w.node_tree.nodes, w.node_tree.links; bg = n['Background']
tc = n.new('ShaderNodeTexCoord'); s = n.new('ShaderNodeSeparateXYZ'); l.new(tc.outputs[0], s.inputs[0])
def ramp(stops):
    r = n.new('ShaderNodeValToRGB'); r.color_ramp.interpolation = 'EASE'; e = r.color_ramp.elements
    while len(e) < len(stops): e.new(0.5)
    for el, (p, c) in zip(e, stops): el.position = p; el.color = (*c, 1)
    return r
hot = ramp([(0, (1.0, 0.30, 0.09)), (0.05, (0.95, 0.36, 0.17)), (0.14, (0.50, 0.32, 0.36)), (0.32, (0.12, 0.17, 0.34)), (1, (0.02, 0.045, 0.13))])
cold = ramp([(0, (0.42, 0.25, 0.27)), (0.06, (0.30, 0.24, 0.33)), (0.18, (0.12, 0.17, 0.32)), (0.4, (0.05, 0.09, 0.22)), (1, (0.02, 0.04, 0.12))])
for r in (hot, cold): l.new(s.outputs[2], r.inputs[0])
mr = n.new('ShaderNodeMapRange'); mr.interpolation_type = 'SMOOTHSTEP'; mr.inputs['From Min'].default_value = 0.35; mr.inputs['From Max'].default_value = -0.95; l.new(s.outputs[0], mr.inputs[0])  # запад — слева
mix = n.new('ShaderNodeMix'); mix.data_type = 'RGBA'; l.new(mr.outputs[0], mix.inputs[0]); l.new(cold.outputs[0], mix.inputs[6]); l.new(hot.outputs[0], mix.inputs[7])
cl = n.new('ShaderNodeTexNoise'); cl.inputs['Scale'].default_value = 2.2; cl.inputs['Detail'].default_value = 9; cl.inputs['Roughness'].default_value = 0.62; mp = n.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (0.8, 0.8, 7); l.new(tc.outputs[0], mp.inputs[0]); l.new(mp.outputs[0], cl.inputs[0])
cr = n.new('ShaderNodeMapRange'); cr.inputs['From Min'].default_value = 0.5; cr.inputs['From Max'].default_value = 0.78; cr.inputs['To Max'].default_value = 0.6; l.new(cl.outputs[0], cr.inputs[0])
cc = n.new('ShaderNodeMix'); cc.data_type = 'RGBA'; l.new(cr.outputs[0], cc.inputs[0]); l.new(mix.outputs[2], cc.inputs[6]); lit = n.new('ShaderNodeMix'); lit.data_type = 'RGBA'; l.new(mr.outputs[0], lit.inputs[0]); lit.inputs[6].default_value = (0.30, 0.22, 0.30, 1); lit.inputs[7].default_value = (1.1, 0.42, 0.24, 1); l.new(lit.outputs[2], cc.inputs[7])
l.new(cc.outputs[2], bg.inputs[0]); bg.inputs[1].default_value = 1.0
sun = bpy.data.lights.new('sun', 'SUN'); sun.energy = 0.5; sun.angle = 0.3; sun.color = (1, 0.5, 0.3); so = bpy.data.objects.new('sun', sun); S.collection.objects.link(so); so.rotation_euler = (math.radians(80), 0, math.radians(-62))

for m in bpy.data.materials:  # дымка: чем дальше, тем ближе цвет к цвету неба у горизонта
    if not m.node_tree: continue
    n, l = m.node_tree.nodes, m.node_tree.links; o = next((x for x in n if x.type == 'OUTPUT_MATERIAL'), None)
    if not o or not o.inputs[0].links: continue
    far = n.new('ShaderNodeCameraData'); d = n.new('ShaderNodeMath'); d.operation = 'MULTIPLY'; l.new(far.outputs['View Distance'], d.inputs[0]); d.inputs[1].default_value = -1 / 15000
    e = n.new('ShaderNodeMath'); e.operation = 'EXPONENT'; l.new(d.outputs[0], e.inputs[0]); vx = n.new('ShaderNodeSeparateXYZ'); l.new(far.outputs['View Vector'], vx.inputs[0])
    r = n.new('ShaderNodeMapRange'); r.inputs['From Min'].default_value = 0.75; r.inputs['From Max'].default_value = -0.75; l.new(vx.outputs[0], r.inputs[0])
    c = n.new('ShaderNodeMix'); c.data_type = 'RGBA'; l.new(r.outputs[0], c.inputs[0]); c.inputs[6].default_value = (0.21, 0.18, 0.27, 1); c.inputs[7].default_value = (0.50, 0.25, 0.18, 1)
    em = n.new('ShaderNodeEmission'); l.new(c.outputs[2], em.inputs[0]); em.inputs[1].default_value = 0.8; ms = n.new('ShaderNodeMixShader'); l.new(e.outputs[0], ms.inputs[0]); l.new(em.outputs[0], ms.inputs[1]); l.new(o.inputs[0].links[0].from_socket, ms.inputs[2]); l.new(ms.outputs[0], o.inputs[0])

cam = bpy.data.cameras.new('c'); co = bpy.data.objects.new('c', cam); S.collection.objects.link(co); S.camera = co
co.location = (CX, -CZ, H(CX, CZ) + EYE); co.rotation_euler = (math.radians(90), 0, 0); cam.angle = math.radians(100); cam.clip_end = 90000; cam.clip_start = 1
cam.dof.use_dof = True; cam.dof.focus_distance = 9; cam.dof.aperture_fstop = 0.75; cam.shift_y = 0.045
S.render.engine = 'CYCLES'; S.cycles.device = 'CPU'; S.cycles.samples = SPP; S.cycles.use_denoising = True; S.cycles.max_bounces = 3; S.cycles.sample_clamp_indirect = 3
S.render.resolution_x = WIDTH; S.render.resolution_y = round(WIDTH * 0.42); S.render.resolution_percentage = 100; S.render.threads_mode = 'FIXED'; S.render.threads = 4
S.render.image_settings.file_format = 'OPEN_EXR'; S.render.image_settings.color_depth = '16'; S.render.filepath = OUT
bpy.ops.render.render(write_still=True); print('готово', flush=True)
