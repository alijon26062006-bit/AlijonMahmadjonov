"""Гараж главного экрана: геометрия, свет, запекание (Cycles).

Оси Blender: x — вправо, y — к окну (север), z — вверх; начало координат — под машиной.
Режимы: view — пробный кадр, env — круговая HDR-картинка для отражений, bake — запечённый свет, glb — сетки.
Запуск: python room.py <режим> <папка с city.npy и car_raw.glb> [проб] [ширина] [камера: land|port, для bake — какие части]
"""
import base64, json, math, sys
from pathlib import Path
import bpy, bmesh, numpy as np
from mathutils import Matrix, Vector, Quaternion

MODE, W = sys.argv[1], Path(sys.argv[2]); SPP = int(sys.argv[3]) if len(sys.argv) > 3 else 32; PX = int(sys.argv[4]) if len(sys.argv) > 4 else 1200; CAM = sys.argv[5] if len(sys.argv) > 5 else 'land'
DATA = Path(__file__).resolve().parents[2] / 'data'; LAY = json.load(open(Path(__file__).with_name('layout.json')))
X, Y0, Y1, HT = 7.0, -9.0, 5.0, 3.7  # стены по x = ±7, задняя стена y = -9, окно y = 5, потолок 3,7 м
bpy.ops.wm.read_factory_settings(use_empty=True); S = bpy.context.scene; D = bpy.data; col = S.collection


def mat(name, c, rough=0.8, metal=0.0, glow=None, power=1.0, noise=0.0, scale=2.0):
    m = D.materials.new(name); m.use_nodes = True; n, l = m.node_tree.nodes, m.node_tree.links; b = n['Principled BSDF']
    b.inputs['Base Color'].default_value = (*c, 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if glow: b.inputs['Emission Color'].default_value = (*glow, 1); b.inputs['Emission Strength'].default_value = power
    if noise:  # разводы и поры бетона
        g = n.new('ShaderNodeNewGeometry'); a = n.new('ShaderNodeTexNoise'); a.inputs['Scale'].default_value = scale; a.inputs['Detail'].default_value = 10; a.inputs['Roughness'].default_value = 0.62; l.new(g.outputs['Position'], a.inputs[0])
        r = n.new('ShaderNodeMapRange'); r.inputs['From Min'].default_value = 0.3; r.inputs['From Max'].default_value = 0.7; r.inputs['To Min'].default_value = 1 - noise; r.inputs['To Max'].default_value = 1 + noise; l.new(a.outputs[0], r.inputs[0])
        v = n.new('ShaderNodeVectorMath'); v.operation = 'SCALE'; v.inputs[0].default_value = c; l.new(r.outputs[0], v.inputs['Scale']); l.new(v.outputs[0], b.inputs['Base Color'])
    return m


M = {'floor': mat('floor', (0.075, 0.077, 0.082), 0.16, noise=0.35, scale=1.1), 'conc': mat('conc', (0.26, 0.255, 0.245), 0.85, noise=0.28, scale=2.6), 'ceil': mat('ceil', (0.10, 0.10, 0.105), 0.9, noise=0.2),
     'dark': mat('dark', (0.018, 0.019, 0.021), 0.45), 'steel': mat('steel', (0.035, 0.037, 0.04), 0.4), 'red': mat('red', (0.30, 0.012, 0.01), 0.35), 'rubber': mat('rubber', (0.014, 0.014, 0.014), 0.8), 'wood': mat('wood', (0.17, 0.085, 0.04), 0.5, noise=0.35, scale=9),
     'led': mat('led', (0, 0, 0), 1, 0, (0.86, 0.93, 1.0), 26), 'soft': mat('soft', (0, 0, 0), 1, 0, (0.93, 0.95, 1.0), 7), 'warm': mat('warm', (0, 0, 0), 1, 0, (1.0, 0.56, 0.24), 9), 'panel': mat('panel', (0.3, 0.25, 0.2), 0.8, 0, (1.0, 0.40, 0.12), 0.42), 'bronze': mat('bronze', (0.045, 0.03, 0.018), 0.38, 0.9)}
_n, _l = M['panel'].node_tree.nodes, M['panel'].node_tree.links  # ниша светится снизу вверх
_g = _n.new('ShaderNodeNewGeometry'); _s = _n.new('ShaderNodeSeparateXYZ'); _r = _n.new('ShaderNodeMapRange'); _r.interpolation_type = 'SMOOTHERSTEP'; _l.new(_g.outputs['Position'], _s.inputs[0]); _l.new(_s.outputs[2], _r.inputs[0])
for _k, _v in (('From Min', 0.2), ('From Max', 3.6), ('To Min', 0.95), ('To Max', 0.13)): _r.inputs[_k].default_value = _v
_l.new(_r.outputs[0], _n['Principled BSDF'].inputs['Emission Strength'])
O = {}


def box(key, m, x0, x1, y0, y1, z0, z1, bevel=0.0):
    bm = O.setdefault(key, {}).setdefault(m, bmesh.new()); t = bmesh.new(); bmesh.ops.create_cube(t, size=1)
    bmesh.ops.transform(t, matrix=Matrix.Translation(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)) @ Matrix.Diagonal((x1 - x0, y1 - y0, z1 - z0, 1)), verts=t.verts)
    if bevel: bmesh.ops.bevel(t, geom=t.edges[:], offset=bevel, segments=2, affect='EDGES')
    me = D.meshes.new('t'); t.to_mesh(me); bm.from_mesh(me); D.meshes.remove(me); t.free()


def quad(key, m, pts):
    bm = O.setdefault(key, {}).setdefault(m, bmesh.new()); bm.faces.new([bm.verts.new(p) for p in pts])


# --- коробка: пол, потолок с балками, бетонные панели со швами ---
quad('floor', 'floor', [(-X, Y0, 0), (X, Y0, 0), (X, Y1 + .3, 0), (-X, Y1 + .3, 0)])
quad('room', 'ceil', [(-X, Y0, HT), (-X, Y1 + .3, HT), (X, Y1 + .3, HT), (X, Y0, HT)])
for y in (-7.2, -4.6, -2.0, 0.6, 3.2): box('room', 'ceil', -X, X, y - .13, y + .13, HT - .32, HT)
for i in range(6):  # правая стена и стена за камерой
    y = Y0 + i * (Y1 - Y0) / 6
    for z0, z1 in ((0.0, 1.82), (1.84, HT)): box('room', 'conc', X - .02, X + .3, y + .01, y + (Y1 - Y0) / 6 - .01, z0, z1, .012)
for i in range(6):
    x = -X + i * 2 * X / 6; box('room', 'conc', x + .01, x + 2 * X / 6 - .01, Y0 - .3, Y0 + .02, 0, HT, .012)
quad('room', 'dark', [(X + .05, Y0, 0), (X + .05, Y1, 0), (X + .05, Y1, HT), (X + .05, Y0, HT)])
# левая стена: бетон, а в нише — светящаяся решётка с восьмиконечными звёздами
L0, L1, Z0, Z1 = -4.96, 3.72, 0.31, 3.41
box('room', 'conc', -X - .3, -X + .02, Y0, L0, 0, HT, .012); box('room', 'conc', -X - .3, -X + .02, L1, Y1 + .3, 0, HT, .012); box('room', 'conc', -X - .3, -X + .02, L0, L1, 0, Z0); box('room', 'conc', -X - .3, -X + .02, L0, L1, Z1, HT)
quad('panel', 'panel', [(-X - .16, L1, Z0), (-X - .16, L0, Z0), (-X - .16, L0, Z1), (-X - .16, L1, Z1)])
c = 0.62; R = c / 2; r = R * math.cos(math.pi / 4) / math.cos(math.pi / 8); bm = O.setdefault('lattice', {}).setdefault('bronze', bmesh.new())
for i in range(14):
    for j in range(5):
        cy, cz = L0 + c * (i + .5), Z0 + c * (j + .5); p = [(cy + math.cos(k * math.pi / 8) * (R if k % 2 == 0 else r), cz + math.sin(k * math.pi / 8) * (R if k % 2 == 0 else r)) for k in range(16)]
        for k in range(16):
            a, b = Vector(p[k]), Vector(p[(k + 1) % 16]); d = (b - a).normalized() * .006; n = Vector((-d.y, d.x)).normalized() * .0135; q = [a - d - n, b + d - n, b + d + n, a - d + n]
            v = [bm.verts.new((-X + dx, w.x, w.y)) for dx in (-.05, .0) for w in q]
            for f in ((4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6)): bm.faces.new([v[g] for g in f])
# окно: переплёт, порог с тёплой линией света
n = 6
for i in range(n + 1): x = -X + i * 2 * X / n; box('room', 'steel', x - .035, x + .035, Y1, Y1 + .12, 0, HT)
box('room', 'steel', -X, X, Y1 - .02, Y1 + .14, 0, .16); box('room', 'steel', -X, X, Y1, Y1 + .12, HT - .16, HT); box('led', 'warm', -X + .1, X - .1, Y1 - .035, Y1 - .02, .05, .075)
# светильники: рамка над машиной и две линии
Zl = HT - .42
for x0, x1, y0, y1 in ((-3.4, -3.35, -7.6, 4.2), (3.35, 3.4, -7.6, 4.2), (-.5, .5, -4.3, 2.9)):
    box('led', 'soft' if x1 - x0 > .5 else 'led', x0, x1, y0, y1, Zl, Zl + .03); box('room', 'steel', x0 - .02, x1 + .02, y0 - .02, y1 + .02, Zl + .031, Zl + .09)
# верстак с инструментом и стеллаж с шинами у правой стены
box('room', 'red', 6.3, 6.95, -1.7, -.2, .1, .92, .015); box('room', 'wood', 6.26, 6.97, -2.9, .1, .93, .98, .008); box('room', 'steel', 6.34, 6.92, -2.86, -1.76, .05, .9, .01)
for k in range(5): box('room', 'steel', 6.27, 6.3, -1.62, -.28, .16 + k * .15, .175 + k * .15)
box('room', 'steel', 6.55, 6.8, -2.5, -2.1, .98, 1.22, .02); box('room', 'steel', 6.5, 6.85, -1.0, -.5, .98, 1.1, .02)
for y in (1.0, 4.0): box('room', 'steel', 6.25, 6.95, y - .02, y + .02, 0, 2.35)
for z in (.35, 1.2, 2.05): box('room', 'steel', 6.3, 6.36, 1.0, 4.0, z, z + .05); box('room', 'steel', 6.84, 6.9, 1.0, 4.0, z, z + .05)
bmr = O.setdefault('room', {}).setdefault('rubber', bmesh.new())
for z in (.35, 1.2):
    for k in range(9):
        y = 1.22 + k * .32; prof = [(.20, -.11), (.31, -.12), (.335, -.09), (.34, 0), (.335, .09), (.31, .12), (.20, .11)]; N = 28; vs = [[bmr.verts.new((6.6 + math.cos(a) * r_, y + h, z + .35 + math.sin(a) * r_)) for r_, h in prof] for a in (i * 2 * math.pi / N for i in range(N))]
        for i in range(N):
            for j in range(len(prof) - 1): bmr.faces.new((vs[i][j], vs[i][j + 1], vs[(i + 1) % N][j + 1], vs[(i + 1) % N][j]))
objs = {}
for key, parts in O.items():
    me = D.meshes.new(key); full = bmesh.new()
    for k, (m, b) in enumerate(parts.items()):
        me.materials.append(M[m])
        for f in b.faces: f.material_index = k
        t = D.meshes.new('t'); b.to_mesh(t); full.from_mesh(t)
    if key not in ('floor', 'panel'): bmesh.ops.recalc_face_normals(full, faces=[f for f in full.faces if len(f.verts) == 4 and f.calc_area() < 30])
    full.to_mesh(me); objs[key] = D.objects.new(key, me); col.objects.link(objs[key])

# --- вид из окна ---
city = np.load(W / 'city.npy'); im = D.images.new('city', city.shape[1], city.shape[0], float_buffer=True, alpha=False); im.colorspace_settings.name = 'Linear Rec.709'
im.pixels.foreach_set(np.dstack([city[::-1], np.ones(city.shape[:2], 'f4')]).astype('f4').ravel()); im.update()
CY, DIST = LAY['eye']['y'], LAY['city']['dist']; w = 2 * DIST * math.tan(math.radians(50)); h = w * city.shape[0] / city.shape[1]; y = CY + DIST; zc = LAY['eye']['z'] + .045 * w
me = D.meshes.new('city'); me.from_pydata([(-w / 2, y, zc - h / 2), (w / 2, y, zc - h / 2), (w / 2, y, zc + h / 2), (-w / 2, y, zc + h / 2)], [], [(0, 1, 2, 3)]); me.uv_layers.new().data.foreach_set('uv', [0, 0, 1, 0, 1, 1, 0, 1])
mc = D.materials.new('city'); mc.use_nodes = True; nn, l = mc.node_tree.nodes, mc.node_tree.links; t = nn.new('ShaderNodeTexImage'); t.image = im; e = nn.new('ShaderNodeEmission'); l.new(t.outputs[0], e.inputs[0]); e.inputs[1].default_value = LAY['city']['power']; l.new(e.outputs[0], nn['Material Output'].inputs[0]); me.materials.append(mc)
oc = D.objects.new('city', me); col.objects.link(oc); wd = D.worlds.new('w'); S.world = wd; wd.use_nodes = True; wd.node_tree.nodes['Background'].inputs[0].default_value = (0.05, 0.06, 0.10, 1)
sky = D.lights.new('win', 'AREA'); sky.shape = 'RECTANGLE'; sky.size = 13.6; sky.size_y = 3.3; sky.energy = 150; sky.color = (0.62, 0.62, 0.95); so = D.objects.new('win', sky); col.objects.link(so); so.location = (0, Y1 + .4, 1.9); so.rotation_euler = (math.radians(-90), 0, 0); so.visible_camera = False; so.visible_glossy = False


# --- машина и герой ---
def car():
    was = set(D.objects); bpy.ops.import_scene.gltf(filepath=str(W / 'car_raw.glb')); e = D.objects.new('car', None); col.objects.link(e); new = set(D.objects) - was - {e}
    for o in new:
        if not o.parent: o.parent = e
    e.rotation_euler = (0, 0, math.radians(LAY['car']['yaw'])); e.location = (*LAY['car']['at'], 0); g = D.materials.get('Glass')
    if g: b = g.node_tree.nodes['Principled BSDF']; b.inputs['Transmission Weight'].default_value = 1; b.inputs['Base Color'].default_value = (.35, .38, .4, 1); b.inputs['IOR'].default_value = 1.05
    return new


def person():  # тот же герой и та же поза «стоит», что в игре: кости считаем сами
    dec = lambda s, t: np.frombuffer(base64.b64decode(s), t); d = json.load(open(DATA / 'people/hero.json')); cl = json.load(open(DATA / 'people/clips.json'))['clips']['m_idle']
    P = dec(d['pos'], '<i2').reshape(-1, 3) / 1e4; ji = dec(d['ji'], 'u1').reshape(-1, 4); jw = dec(d['jw'], 'u1').reshape(-1, 4) / 255; uv = dec(d['uv'], '<u2').reshape(-1, 2) / 65535; nb = len(d['parent'])
    q = dec(cl['q'], '<i2').reshape(-1, nb, 4)[0] / 32767; p0 = dec(cl['p'], '<f4').reshape(-1, 3)[0] if 'p' in cl else None; T = lambda q, p: Matrix.Translation(p) @ Quaternion((q[3], q[0], q[1], q[2])).normalized().to_matrix().to_4x4()
    rest, pose = [], []
    for i, pr in enumerate(d['parent']):
        a, b = T(d['q'][i], d['p'][i]), T(q[i], d['p'][i] if i or p0 is None else p0)
        rest.append(rest[pr] @ a if pr >= 0 else a); pose.append(pose[pr] @ b if pr >= 0 else b)
    K = np.array([np.array(b @ a.inverted()) for a, b in zip(rest, pose)]); V = np.einsum('vkij,vk->vij', K[ji], jw); v = np.einsum('vij,vj->vi', V[:, :3, :3], P) + V[:, :3, 3]
    me = D.meshes.new('hero'); ix = dec(d['idx'], '<u2').reshape(-1, 3); me.from_pydata([(x, -z, y) for x, y, z in v], [], ix.tolist()); me.uv_layers.new().data.foreach_set('uv', uv[ix.ravel()].astype('f4').ravel())
    m = D.materials.new('hero'); m.use_nodes = True; n, l = m.node_tree.nodes, m.node_tree.links; t = n.new('ShaderNodeTexImage'); t.image = D.images.load(str(DATA / 'people/hero.webp')); l.new(t.outputs[0], n['Principled BSDF'].inputs['Base Color']); l.new(t.outputs[1], n['Principled BSDF'].inputs['Alpha']); n['Principled BSDF'].inputs['Roughness'].default_value = .7; me.materials.append(m)
    for f in me.polygons: f.use_smooth = True
    o = D.objects.new('hero', me); col.objects.link(o); o.location = (*LAY['hero']['at'], 0); o.rotation_euler = (0, 0, math.radians(LAY['hero']['yaw'])); return o


S.render.engine = 'CYCLES'; S.cycles.device = 'CPU'; S.cycles.samples = SPP; S.cycles.use_denoising = True; S.cycles.max_bounces = 6; S.cycles.sample_clamp_indirect = 4; S.cycles.caustics_reflective = False; S.cycles.caustics_refractive = False
S.render.threads_mode = 'FIXED'; S.render.threads = 4; cd = D.cameras.new('c'); co = D.objects.new('c', cd); col.objects.link(co); S.camera = co; S.render.image_settings.file_format = 'OPEN_EXR'; S.render.image_settings.color_depth = '16'
if MODE == 'view':
    car(); person(); k = LAY['cam'][CAM]; co.location = k['at']; co.rotation_euler = (Vector(k['to']) - co.location).to_track_quat('-Z', 'Y').to_euler(); cd.sensor_fit = 'VERTICAL'; cd.angle = math.radians(k['fov']); a = k['aspect']
    S.render.resolution_x = PX; S.render.resolution_y = round(PX / a); S.render.filepath = str(W / f'view_{CAM}.exr'); bpy.ops.render.render(write_still=True)
if MODE == 'env':  # из точки над машиной; самой машины и героя нет
    cd.type = 'PANO'; cd.panorama_type = 'EQUIRECTANGULAR'; co.location = LAY['probe']; co.rotation_euler = (math.radians(90), 0, 0); S.render.resolution_x = PX; S.render.resolution_y = PX // 2; S.render.filepath = str(W / 'env.exr'); bpy.ops.render.render(write_still=True)
if MODE in ('bake', 'glb'):
    for key in ('floor', 'panel', 'room'):
        o = objs[key]; bpy.context.view_layer.objects.active = o; [x.select_set(x is o) for x in D.objects]
        if key == 'room': bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT'); bpy.ops.uv.smart_project(angle_limit=1.1, island_margin=0.0015, area_weight=0, correct_aspect=False, scale_to_bounds=False); bpy.ops.object.mode_set(mode='OBJECT')
        else:
            u = o.data.uv_layers.new(name='UVMap'); ax = (0, 1) if key == 'floor' else (1, 2); v = np.array([o.data.vertices[lp.vertex_index].co[:] for lp in o.data.loops])[:, ax]; lo, hi = v.min(0), v.max(0); u.data.foreach_set('uv', ((v - lo) / (hi - lo)).astype('f4').ravel())
if MODE == 'bake':
    car(); person(); S.cycles.use_denoising = False; S.cycles.max_bounces = 4
    for key, size in (('floor', (PX, PX)), ('panel', (PX // 2, PX // 4)), ('room', (PX, PX))):
        if CAM != 'land' and key not in CAM.split(','): continue
        o = objs[key]; im = D.images.new('b_' + key, *size, float_buffer=True, alpha=False); im.colorspace_settings.name = 'Linear Rec.709'
        for m in o.data.materials: t = m.node_tree.nodes.new('ShaderNodeTexImage'); t.image = im; m.node_tree.nodes.active = t
        bpy.context.view_layer.objects.active = o; [x.select_set(x is o) for x in D.objects]
        bpy.ops.object.bake(type='COMBINED', pass_filter={'DIRECT', 'INDIRECT', 'DIFFUSE', 'EMIT'}, margin=6, use_clear=True)
        a = np.empty(size[0] * size[1] * 4, 'f4'); im.pixels.foreach_get(a); np.save(W / f'bake_{key}.npy', a.reshape(size[1], size[0], 4)[::-1, :, :3]); print('запечено', key, flush=True)
if MODE == 'glb':
    [x.select_set(x.name in ('floor', 'panel', 'room', 'lattice', 'led')) for x in D.objects]
    for k in ('floor', 'panel', 'room'): objs[k].data.materials.clear(); objs[k].data.materials.append(D.materials.new(k)); objs[k].data.polygons.foreach_set('material_index', [0] * len(objs[k].data.polygons))
    bpy.ops.export_scene.gltf(filepath=str(W / 'room_raw.glb'), export_format='GLB', use_selection=True, export_yup=True, export_animations=False, export_normals=True)
print('готово', MODE, flush=True)
