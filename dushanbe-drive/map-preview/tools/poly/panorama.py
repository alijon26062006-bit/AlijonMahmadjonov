"""Круговая панорама для тестовой сцены: настоящий Душанбе вокруг выбранной точки, день, ясное небо с облаками.

Дома и дороги — из кварталов игры, знаменитые здания — data/landmarks, горы — Copernicus DEM, деревья — те же модели, что в сцене.
Расположение окон на обычных домах условное. Всё ближе 62 м убрано: там настоящие 3D-объекты.
Запуск: python panorama.py <куда.exr> <ширина> <проб> <dem.tif> <x> <z>
"""
import base64, json, math, random, struct, sys
from pathlib import Path
import bpy, numpy as np, rasterio
OUT, WIDTH, SPP, DEM, CX, CZ = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], float(sys.argv[5]), float(sys.argv[6]); EYE, FREE = 2.6, 62
DATA = Path(__file__).resolve().parents[2] / 'data'; IDX = json.load(open(DATA / 'index.json')); R = IDX['rect']; T = IDX['terrain']; O = IDX['origin']; rnd = random.Random(7)
FINE = np.frombuffer(base64.b64decode(json.load(open(DATA / 'terrain.json'))['fine']), '<i2').reshape(T['nz'], T['nx']) * 0.1
def H(x, z):
    fx = min(max((x - R['x0']) / T['step'], 0), T['nx'] - 1.001); fz = min(max((z - R['z0']) / T['step'], 0), T['nz'] - 1.001); j, i = int(fx), int(fz); u, v = fx - j, fz - i
    h = float(FINE[i, j] * (1 - u) * (1 - v) + FINE[i, j + 1] * u * (1 - v) + FINE[i + 1, j] * (1 - u) * v + FINE[i + 1, j + 1] * u * v); d = math.hypot(x - CX, z - CZ); k = min(1, max(0, (d - 60) / 200)); return h * k + H0 * (1 - k)  # рядом ровно
H0 = 0; H0 = [H(CX + 400, CZ) * 0 + float(FINE[int((CZ - R['z0']) / T['step']), int((CX - R['x0']) / T['step'])])][0]
bpy.ops.wm.read_factory_settings(use_empty=True); S = bpy.context.scene
def nodes(name): m = bpy.data.materials.new(name); m.use_nodes = True; return m, m.node_tree.nodes, m.node_tree.links, m.node_tree.nodes['Principled BSDF']
def plain(name, col, rough=0.9): m, n, l, b = nodes(name); b.inputs['Base Color'].default_value = (*col, 1); b.inputs['Roughness'].default_value = rough; return m
def mesh(name, verts, faces, mat, uv=None, col=None):
    me = bpy.data.meshes.new(name); me.from_pydata(verts, [], faces); me.materials.append(mat)
    if uv is not None: me.uv_layers.new(name='UV').data.foreach_set('uv', np.array(uv, 'f').ravel())
    if col is not None: me.color_attributes.new('Col', 'FLOAT_COLOR', 'CORNER').data.foreach_set('color', np.array(col, 'f').ravel())
    o = bpy.data.objects.new(name, me); S.collection.objects.link(o); return o
def wall_mat():  # окна 3 × 3,1 м: рама, стекло, межэтажный шов
    m, n, l, b = nodes('wall'); uv = n.new('ShaderNodeUVMap'); uv.uv_map = 'UV'; sep = n.new('ShaderNodeSeparateXYZ'); l.new(uv.outputs[0], sep.inputs[0])
    def f(op, a, v=None):
        k = n.new('ShaderNodeMath'); k.operation = op; l.new(a, k.inputs[0])
        if v is not None: (l.new(v, k.inputs[1]) if hasattr(v, 'links') else setattr(k.inputs[1], 'default_value', v))
        return k.outputs[0]
    fu, fv = f('FRACT', sep.outputs[0]), f('FRACT', sep.outputs[1]); box = lambda a, b_, c, d: f('MULTIPLY', f('MULTIPLY', f('GREATER_THAN', fu, a), f('LESS_THAN', fu, b_)), f('MULTIPLY', f('GREATER_THAN', fv, c), f('LESS_THAN', fv, d)))
    frame, glass = box(.24, .76, .28, .82), box(.27, .73, .31, .79); vc = n.new('ShaderNodeVertexColor'); vc.layer_name = 'Col'
    seam = f('LESS_THAN', fv, .035)
    c = vc.outputs[0]
    for k, q in ((seam, (.32, .30, .27)), (frame, (.62, .60, .56)), (glass, (.05, .065, .08))):
        x = n.new('ShaderNodeMix'); x.data_type = 'RGBA'; l.new(k, x.inputs[0]); l.new(c, x.inputs[6]); x.inputs[7].default_value = (*q, 1); c = x.outputs[2]
    l.new(c, b.inputs['Base Color']); l.new(f('ADD', f('MULTIPLY', glass, -.62), .74), b.inputs['Roughness']); return m
PALE = [(0.56, 0.50, 0.42), (0.66, 0.62, 0.55), (0.50, 0.44, 0.37), (0.60, 0.53, 0.40), (0.68, 0.66, 0.62), (0.46, 0.34, 0.27)]
lm = json.load(open(DATA / 'landmarks/index.json')); skip = [(p[0], p[1], p[2] + 14) for v in lm.values() for p in v['own'] + v.get('drop', [])]
wv, wf, wuv, wc, rv, rf, roads, walks, trees = [], [], [], [], [], [], [[], []], [[], []], []
for f in sorted((DATA / 'packs').glob('*.json')):
    for key, b64 in json.load(open(f)).items():
        ti, tj = map(int, key.split('_')); ox, oz = R['x0'] + ti * 1000, R['z0'] + tj * 1000
        if math.hypot(ox + 500 - CX, oz + 500 - CZ) > 4200: continue
        buf = base64.b64decode(b64); n = struct.unpack('<I', buf[:4])[0]; head = json.loads(buf[4:4 + n])['a']; a = {k: np.frombuffer(buf, {'uint8': 'u1', 'int16': '<i2', 'uint16': '<u2', 'uint32': '<u4'}[t], c, 4 + n + o) for k, (t, o, c) in head.items()}
        for i in range(len(a.get('b_h', []))):
            p = a['b_xy'].reshape(-1, 2)[a['b_off'][i]:a['b_off'][i + 1]] * 0.1 + (ox, oz)
            if len(p) < 3: continue
            c = p.mean(0); far = min(math.hypot(q[0] - CX, q[1] - CZ) for q in p); h = a['b_h'][i] * 0.1
            if far < FREE or far > 2200 and h < 9 or any(math.hypot(c[0] - s[0], c[1] - s[1]) < s[2] for s in skip): continue
            g = min(H(*q) for q in p); tone = rnd.choice(PALE); k = 0.85 + rnd.random() * 0.3; tone = (*[t * k for t in tone], 1); s = len(rv); m = len(p)
            if sum(p[j][0] * p[(j + 1) % m][1] - p[(j + 1) % m][0] * p[j][1] for j in range(m)) > 0: p = p[::-1]
            for j in range(m):
                q, r = p[j], p[(j + 1) % m]; d = math.hypot(*(r - q)); w = max(1, round(d / 3)) if d > 2.2 else 0.2; v0 = len(wv); fl = max(1, round(h / 3.1))
                wv += [(q[0], -q[1], g - 1), (r[0], -r[1], g - 1), (r[0], -r[1], g + h), (q[0], -q[1], g + h)]; wf.append((v0, v0 + 1, v0 + 2, v0 + 3)); wuv += [(0, -0.3), (w, -0.3), (w, fl), (0, fl)]; wc += [tone] * 4
            rv += [(q[0], -q[1], g + h) for q in p]; rf.append(tuple(range(s, s + m)))
        for i in range(len(a.get('r_code', []))):
            p = a['r_xyz'].reshape(-1, 3)[a['r_off'][i]:a['r_off'][i + 1]]; w = a['r_w'][i] * 0.1
            q = [(ox + v[0] * 0.1, oz + v[1] * 0.1) for v in p]
            for u, v in zip(q, q[1:]):
                d = math.hypot(v[0] - u[0], v[1] - u[1])
                if d < 0.1 or math.hypot(u[0] - CX, u[1] - CZ) > 3000: continue
                nx, nz = -(v[1] - u[1]) / d, (v[0] - u[0]) / d
                for (V, F), hw, up in ((roads, w / 2, .16), (walks, w / 2 + 2.6, .1)):
                    s = len(V); V += [(e[0] + nx * k * hw, -(e[1] + nz * k * hw), H(*e) + up) for e, k in ((u, 1), (u, -1), (v, -1), (v, 1))]; F.append((s, s + 1, s + 2, s + 3))
        for (x, z), s in zip(a['t_xz'].reshape(-1, 2) * 0.1 if 't_xz' in a else [], a.get('t_s', [])):
            x, z = x + ox, z + oz; d = math.hypot(x - CX, z - CZ)
            if FREE - 6 < d < 2600: trees.append((x, -z, H(x, z), float(s), d))
print('домов', len(rf), 'деревьев', len(trees), flush=True)
mesh('walls', wv, wf, wall_mat(), wuv, wc); mesh('roofs', rv, rf, plain('roof', (0.30, 0.22, 0.18))); mesh('walks', *walks, plain('walk', (0.36, 0.34, 0.31))); mesh('roads', *roads, plain('road', (0.085, 0.085, 0.088), 0.8))

tex = {n: bpy.data.images.load(str(DATA / f'poly/{n}.webp')) for n in ('leaves', 'pine')}
def tree_mat(img):
    m, n, l, b = nodes('leaf_' + img); t = n.new('ShaderNodeTexImage'); t.image = tex[img]; v = n.new('ShaderNodeVertexColor'); x = n.new('ShaderNodeMix'); x.data_type = 'RGBA'; x.blend_type = 'MULTIPLY'; x.inputs[0].default_value = .3; l.new(t.outputs[0], x.inputs[6]); l.new(v.outputs[0], x.inputs[7])
    g_ = n.new('ShaderNodeVectorMath'); g_.operation = 'SCALE'; g_.inputs['Scale'].default_value = 1.7; l.new(x.outputs[2], g_.inputs[0]); l.new(g_.outputs[0], b.inputs['Base Color']); b.inputs['Roughness'].default_value = .7; tr = n.new('ShaderNodeBsdfTranslucent'); l.new(g_.outputs[0], tr.inputs[0]); ms = n.new('ShaderNodeMixShader'); ms.inputs[0].default_value = .35; tp = n.new('ShaderNodeBsdfTransparent'); m2 = n.new('ShaderNodeMixShader'); gt = n.new('ShaderNodeMath'); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = .4
    o = n['Material Output']; l.new(t.outputs[1], gt.inputs[0]); l.new(b.outputs[0], ms.inputs[1]); l.new(tr.outputs[0], ms.inputs[2]); l.new(gt.outputs[0], m2.inputs[0]); l.new(tp.outputs[0], m2.inputs[1]); l.new(ms.outputs[0], m2.inputs[2]); l.new(m2.outputs[0], o.inputs[0]); return m
lmats = {k: tree_mat(k) for k in tex}; bark = plain('bark', (.24, .21, .17)); protos = []
for k in ('chinar', 'chinar2', 'poplar', 'ash', 'pine'):
    was = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=str(DATA / f'poly/{k}.glb')); new = {o.name.split('.')[0]: o for o in set(bpy.data.objects) - was if o.type == 'MESH'}
    for i, o in new.items(): o.data.materials.clear(); o.data.materials.append(lmats['pine' if k == 'pine' else 'leaves'] if i.startswith('leaf') else bark)
    protos.append((k, new))
SHARE = [('chinar', .3), ('chinar2', .2), ('poplar', .14), ('ash', .22), ('pine', .14)]
groups = {}
for x, y, z, s, d in trees:
    r = rnd.random(); k = 0
    while k < 4 and r > SHARE[k][1]: r -= SHARE[k][1]; k += 1
    groups.setdefault((k, 0 if d < 260 else 1, rnd.randrange(5)), []).append((x, y, z))
for (k, lod, var), pts in groups.items():
    name, parts = protos[k]
    for q in ('bark', 'leaf'):
        me = bpy.data.meshes.new('p'); me.from_pydata(pts, [], []); par = bpy.data.objects.new('p', me); S.collection.objects.link(par); src = parts[f'{q}{lod}']; c = bpy.data.objects.new('i', src.data); S.collection.objects.link(c)
        c.rotation_euler = (math.pi / 2 if src.matrix_world.to_euler().x > 1 else 0, 0, var * 1.3); c.scale = [.62 + var * .11] * 3; c.parent = par; par.instance_type = 'VERTS'
for _, parts in protos:
    for o in parts.values(): o.hide_render = True

for name, v in lm.items():
    if math.hypot(v['x'] - CX, v['z'] - CZ) > 3500: continue
    was = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=str(DATA / f'landmarks/{name}.glb')); e = bpy.data.objects.new(name, None); S.collection.objects.link(e); e.location = (v['x'], -v['z'], H(v['x'], v['z']))
    for o in set(bpy.data.objects) - was:
        if o.parent is None and o is not e: o.parent = e
        for s in getattr(o, 'material_slots', []):
            b = s.material and s.material.node_tree and s.material.node_tree.nodes.get('Principled BSDF')
            if b: b.inputs['Emission Strength'].default_value = 0
F = IDX['flag']; g = H(F['x'], F['z']); bpy.ops.mesh.primitive_cylinder_add(radius=1.4, depth=F['h'], location=(F['x'], -F['z'], g + F['h'] / 2)); bpy.context.object.data.materials.append(plain('pole', (0.8, 0.8, 0.8), 0.3))
for k, (a, b, c) in enumerate(((0, 2, (0.02, 0.25, 0.05)), (2, 5, (0.8, 0.8, 0.8)), (5, 7, (0.6, 0.01, 0.01)))):
    mesh('flag', [(F['x'] + 1.5 + i * 3, -F['z'] + math.sin(i * 0.55) * 3.5, g + F['h'] - 32 + t / 7 * 30 - i * 0.35) for i in range(21) for t in (a, b)], [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(20)], plain(f'flag{k}', c, 0.8))

step = 40; xs = np.arange(CX - 5000, CX + 5001, step); zs = np.arange(CZ - 5000, CZ + 5001, step); nx = len(xs)
m, n, l, b = nodes('ground'); no = n.new('ShaderNodeTexNoise'); no.inputs['Scale'].default_value = .035; no.inputs['Detail'].default_value = 6; ge = n.new('ShaderNodeNewGeometry'); l.new(ge.outputs['Position'], no.inputs[0]); rr = n.new('ShaderNodeValToRGB'); rr.color_ramp.elements[0].position = .4; rr.color_ramp.elements[1].position = .62; rr.color_ramp.elements[0].color = (.055, .085, .025, 1); rr.color_ramp.elements[1].color = (.20, .175, .12, 1); l.new(no.outputs[0], rr.inputs[0]); l.new(rr.outputs[0], b.inputs['Base Color'])
mesh('ground', [(x, -z, H(x, z)) for z in zs for x in xs], [(i * nx + j, (i + 1) * nx + j, (i + 1) * nx + j + 1, i * nx + j + 1) for i in range(len(zs) - 1) for j in range(nx - 1)], m)
ds = rasterio.open(DEM); dem = ds.read(1); inv = ~ds.transform; step = 130; ax = np.arange(-42000, 42001, step); X, Y = np.meshgrid(ax, ax); lon = O['lon0'] + (X + CX) / O['kx']; lat = O['lat0'] + (Y - CZ) / O['kz']; c, r = inv * (lon, lat)
ok = (r >= 0) & (c >= 0) & (r < dem.shape[0]) & (c < dem.shape[1]); Z = np.where(ok, dem[np.clip(r, 0, dem.shape[0] - 1).astype(int), np.clip(c, 0, dem.shape[1] - 1).astype(int)] - O['baseAlt'], 0); nx = len(ax)
m, n, l, b = nodes('hill'); geo = n.new('ShaderNodeNewGeometry'); s = n.new('ShaderNodeSeparateXYZ'); l.new(geo.outputs['Position'], s.inputs[0]); noi = n.new('ShaderNodeTexNoise'); noi.inputs['Scale'].default_value = 0.0012; noi.inputs['Detail'].default_value = 9; l.new(geo.outputs['Position'], noi.inputs[0])
ad = n.new('ShaderNodeMath'); ad.operation = 'MULTIPLY_ADD'; l.new(noi.outputs[0], ad.inputs[0]); ad.inputs[1].default_value = 1500; l.new(s.outputs[2], ad.inputs[2]); mr = n.new('ShaderNodeMapRange'); mr.inputs['From Max'].default_value = 4200; l.new(ad.outputs[0], mr.inputs[0]); rr = n.new('ShaderNodeValToRGB'); e = rr.color_ramp.elements
while len(e) < 5: e.new(.5)
for q, (p, col) in zip(e, ((0, (.17, .16, .085)), (.3, (.20, .175, .10)), (.55, (.22, .18, .13)), (.82, (.26, .23, .20)), (.93, (.80, .82, .86)))): q.position = p; q.color = (*col, 1)
l.new(mr.outputs[0], rr.inputs[0]); l.new(rr.outputs[0], b.inputs['Base Color'])
keep = lambda i, j: X[i, j] ** 2 + Y[i, j] ** 2 > 4600 ** 2; hill = mesh('hills', [(float(x + CX), float(y - CZ), float(z) - 25) for x, y, z in zip(X.ravel(), Y.ravel(), Z.ravel())], [(i * nx + j, i * nx + j + 1, (i + 1) * nx + j + 1, (i + 1) * nx + j) for i in range(nx - 1) for j in range(nx - 1) if keep(i, j)], m)
for p in hill.data.polygons: p.use_smooth = True

SUN_EL, SUN_AZ = 41, 236  # после полудня, солнце на юго-западе; азимут от севера по часовой
w = bpy.data.worlds.new('w'); S.world = w; w.use_nodes = True; n, l = w.node_tree.nodes, w.node_tree.links; bg = n['Background']; sky = n.new('ShaderNodeTexSky')
sky.sky_type = 'MULTIPLE_SCATTERING' if 'MULTIPLE_SCATTERING' in sky.bl_rna.properties['sky_type'].enum_items else sky.bl_rna.properties['sky_type'].enum_items[0].identifier; sky.sun_disc = False; sky.sun_elevation = math.radians(SUN_EL); sky.sun_rotation = math.radians(SUN_AZ); sky.altitude = 800
for k, v in (('aerosol_density', 1.4), ('dust_density', 1.4)):
    if hasattr(sky, k): setattr(sky, k, v)
tc = n.new('ShaderNodeTexCoord'); sp = n.new('ShaderNodeSeparateXYZ'); l.new(tc.outputs[0], sp.inputs[0]); mx = n.new('ShaderNodeMath'); mx.operation = 'MAXIMUM'; mx.inputs[1].default_value = .03; l.new(sp.outputs[2], mx.inputs[0]); dv = n.new('ShaderNodeVectorMath'); dv.operation = 'DIVIDE'; cb = n.new('ShaderNodeCombineXYZ'); [l.new(mx.outputs[0], cb.inputs[i]) for i in range(3)]; l.new(tc.outputs[0], dv.inputs[0]); l.new(cb.outputs[0], dv.inputs[1])  # облака на плоском «потолке»
cl = n.new('ShaderNodeTexNoise'); cl.inputs['Scale'].default_value = .85; cl.inputs['Detail'].default_value = 11; cl.inputs['Roughness'].default_value = .58; cl.inputs['Distortion'].default_value = .35; l.new(dv.outputs[0], cl.inputs[0]); cr = n.new('ShaderNodeMapRange'); cr.interpolation_type = 'SMOOTHSTEP'; cr.inputs['From Min'].default_value = .52; cr.inputs['From Max'].default_value = .74; l.new(cl.outputs[0], cr.inputs[0])
fade = n.new('ShaderNodeMapRange'); fade.inputs['From Min'].default_value = .03; fade.inputs['From Max'].default_value = .2; l.new(sp.outputs[2], fade.inputs[0]); mu = n.new('ShaderNodeMath'); mu.operation = 'MULTIPLY'; l.new(cr.outputs[0], mu.inputs[0]); l.new(fade.outputs[0], mu.inputs[1]); mu2 = n.new('ShaderNodeMath'); mu2.operation = 'MULTIPLY'; mu2.inputs[1].default_value = .88; l.new(mu.outputs[0], mu2.inputs[0])
gain = n.new('ShaderNodeVectorMath'); gain.operation = 'SCALE'; gain.inputs['Scale'].default_value = float(sys.argv[7]) if len(sys.argv) > 7 else .12; l.new(sky.outputs[0], gain.inputs[0]); mix = n.new('ShaderNodeMix'); mix.data_type = 'RGBA'; l.new(mu2.outputs[0], mix.inputs[0]); l.new(gain.outputs[0], mix.inputs[6]); shade = n.new('ShaderNodeMapRange'); shade.inputs['From Min'].default_value = .55; shade.inputs['From Max'].default_value = .85; shade.inputs['To Min'].default_value = 1.5; shade.inputs['To Max'].default_value = .85; l.new(cl.outputs[0], shade.inputs[0]); cc = n.new('ShaderNodeCombineColor'); [l.new(shade.outputs[0], cc.inputs[i]) for i in range(3)]; l.new(cc.outputs[0], mix.inputs[7]); l.new(mix.outputs[2], bg.inputs[0])
sun = bpy.data.lights.new('sun', 'SUN'); sun.energy = 3.4; sun.angle = .01; sun.color = (1, .93, .82); so = bpy.data.objects.new('sun', sun); S.collection.objects.link(so)
from mathutils import Vector
el, az = math.radians(SUN_EL), math.radians(SUN_AZ); dirs = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el))); so.rotation_euler = dirs.to_track_quat('Z', 'Y').to_euler(); print('солнце (игра)', [round(v, 3) for v in (dirs.x, dirs.z, -dirs.y)], flush=True)
for m in list(bpy.data.materials):  # воздушная дымка
    if not m.node_tree: continue
    n, l = m.node_tree.nodes, m.node_tree.links; o = next((x for x in n if x.type == 'OUTPUT_MATERIAL'), None)
    if not o or not o.inputs[0].links or m.name.startswith('leaf_'): continue
    far = n.new('ShaderNodeCameraData'); d = n.new('ShaderNodeMath'); d.operation = 'MULTIPLY'; l.new(far.outputs['View Distance'], d.inputs[0]); d.inputs[1].default_value = -1 / 38000; e = n.new('ShaderNodeMath'); e.operation = 'EXPONENT'; l.new(d.outputs[0], e.inputs[0])
    em = n.new('ShaderNodeEmission'); em.inputs[0].default_value = (.50, .62, .80, 1); em.inputs[1].default_value = .95; ms = n.new('ShaderNodeMixShader'); l.new(e.outputs[0], ms.inputs[0]); l.new(em.outputs[0], ms.inputs[1]); l.new(o.inputs[0].links[0].from_socket, ms.inputs[2]); l.new(ms.outputs[0], o.inputs[0])
cam = bpy.data.cameras.new('c'); cam.type = 'PANO'; co = bpy.data.objects.new('c', cam); S.collection.objects.link(co); S.camera = co; co.location = (CX, -CZ, H(CX, CZ) + EYE); co.rotation_euler = (math.radians(90), 0, 0); cam.clip_end = 90000; cam.clip_start = 1
for t in (cam, getattr(cam, 'cycles', None)):
    if t is not None and hasattr(t, 'panorama_type'): t.panorama_type = 'EQUIRECTANGULAR'; break
S.render.engine = 'CYCLES'; S.cycles.samples = SPP; S.cycles.use_denoising = True; S.cycles.max_bounces = 4; S.cycles.transparent_max_bounces = 12; S.cycles.sample_clamp_indirect = 3
S.render.resolution_x = WIDTH; S.render.resolution_y = WIDTH // 2; S.render.resolution_percentage = 100; S.render.image_settings.file_format = 'OPEN_EXR'; S.render.image_settings.color_depth = '16'; S.render.filepath = OUT
if WIDTH > 2000: S.render.use_border = True; S.render.border_min_x, S.render.border_max_x, S.render.border_min_y, S.render.border_max_y = 0, 1, .4, 1  # низ закрыт настоящей землёй
bpy.ops.render.render(write_still=True); print('готово', flush=True)
