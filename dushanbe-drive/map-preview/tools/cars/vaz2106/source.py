"""Исходники для Blender и Unreal: python source.py <папка>. Нужен готовый parts_hi.pkl (build.py export hi).
Каждая деталь — отдельный объект со своей осью; двери держат стёкла и ручки. Единицы — метры, вверх Z, нос смотрит в +Y Blender."""
import os, sys, pickle
from build import *
import bpy, view
from mathutils import Vector, Matrix
out = os.path.abspath(sys.argv[1]); os.makedirs(out, exist_ok=True); L, _ = pickle.load(open(os.path.join(RAW, 'parts_hi.pkl'), 'rb')); view.scene(L); D = bpy.data; B = lambda v: Vector((v[0], v[2], v[1])); P = {p.name: p for p in L}
for o in list(D.objects):
    p = P.get(o.name)
    if not p: continue
    c = B(p.pivot); o.data.transform(Matrix.Translation(-c)); o.location = c; [o.__setitem__(k, v if isinstance(v, (int, float, str)) else [float(x) for x in v]) for k, v in p.extra.items()]
    if p.name in OPEN: R = OPEN[p.name][:, [0, 2, 1]][[0, 2, 1]]; q = Matrix(R.tolist()).to_quaternion(); o['open_deg'] = round(math.degrees(q.angle), 1); o['open_axis'] = [round(x, 4) for x in q.axis]
    if p.name in SLIDE: o['slide'] = list(B(SLIDE[p.name]))
for n, p in P.items():
    par = p.extra.get('parent') or ('door' + n[-2:] if n.startswith(('win', 'quart')) else None)
    if par in P and n in D.objects: o = D.objects[n]; o.parent = D.objects[par]; o.location = B(p.pivot) - B(P[par].pivot)
nrm = D.images.load(os.path.join(HERE, 'atlas_n.png')); nrm.colorspace_settings.name = 'Non-Color'
for m in D.materials:
    if any(n.type == 'TEX_IMAGE' for n in m.node_tree.nodes): t = m.node_tree; i = t.nodes.new('ShaderNodeTexImage'); i.image = nrm; k = t.nodes.new('ShaderNodeNormalMap'); k.inputs['Strength'].default_value = .7; t.links.new(i.outputs[0], k.inputs['Color']); t.links.new(k.outputs[0], t.nodes['Principled BSDF'].inputs['Normal'])
bpy.ops.file.pack_all(); bpy.context.view_layer.update()
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, 'vaz2106.blend'), compress=True)
bpy.ops.export_scene.gltf(filepath=os.path.join(out, 'vaz2106_source.glb'), export_format='GLB', export_extras=True, export_image_format='AUTO')
for m in D.materials:  # FBX понимает только картинку прямо в цвете: белые с картинкой соединяем напрямую, цветные стёкла фонарей оставляем цветом
    t = m.node_tree; b = t.nodes['Principled BSDF']; mix = next((n for n in t.nodes if n.type == 'MIX'), None)
    if not mix: continue
    im = next(n for n in t.nodes if n.type == 'TEX_IMAGE' and n.image.name.startswith('atlas.')); c = list(mix.inputs[7].default_value); [t.links.remove(l) for l in list(b.inputs['Base Color'].links)]
    if min(c[:3]) > .5: t.links.new(im.outputs[0], b.inputs['Base Color'])
    else: b.inputs['Base Color'].default_value = c
bpy.ops.export_scene.fbx(filepath=os.path.join(out, 'vaz2106_unreal.fbx'), object_types={'MESH', 'EMPTY'}, axis_forward='-Z', axis_up='Y', use_custom_props=True, mesh_smooth_type='FACE', path_mode='COPY', embed_textures=True)
print({f: os.path.getsize(os.path.join(out, f)) // 1024 for f in os.listdir(out)}, 'объектов', len(D.objects), 'треугольников', sum(len(o.data.polygons) for o in D.objects if o.type == 'MESH'))
