"""Спорткар главного экрана: Khronos «Car Concept» (CC BY 4.0, Eric Chadwick / DGG; исходник — CC0, Unity Fan).

Что меняем: убираем логотипы Khronos и 3D Commerce, ставим игровой номер, упрощаем скрытые мелочи,
сливаем детали по материалам: кузов отдельно от четырёх колёс, чтобы работала подвеска.
Запуск: python car.py <CarConcept.glb> <куда.glb> [parts]
parts — раздельные двери, капот, задняя крышка, стёкла, зеркала и руль на своих осях: для машины, которая ездит и бьётся.
"""
import io, math, os, sys, tempfile
import bpy, numpy as np
from mathutils import Matrix, Vector
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SRC, OUT = sys.argv[1:3]; PARTS = 'parts' in sys.argv[3:]
bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=SRC)
D = bpy.data; tmp = tempfile.mkdtemp()
for im in D.images:  # одноцветные картинки WebP не принимает
    q = Image.open(io.BytesIO(im.packed_file.data)); f = os.path.join(tmp, im.name + '.png'); space = im.colorspace_settings.name
    if q.size[0] > 1024: q = q.convert('L').resize((1024, 1024), Image.LANCZOS)
    q.convert('RGB').save(f); im.unpack(method='REMOVE'); im.filepath = f; im.reload(); im.colorspace_settings.name = space
col = bpy.context.scene.collection
objs = [o for o in D.objects if o.type == 'MESH']; name = lambda o: o.name.split('.')[0]
for o in list(objs):  # знак на руле — чужой логотип; дворники прорежены: их 24 тысячи треугольников
    if 'Emblem' in o.name: D.objects.remove(o); objs.remove(o)
if PARTS:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'poly')); import engine
    for o in list(objs):
        if name(o) == 'Engine': D.objects.remove(o); objs.remove(o)
    objs += engine.add(col)
EASY = {'BodyWindshieldWipers': 0.10, 'InteriorSeatsFrame1': 0.35, 'InteriorSeatsFrame2': 0.4, 'BodyHoodInterior01': 0.3, 'InteriorCage': 0.6, 'InteriorRearPanels': 0.4,
        'BodyHood': 0.62, 'BodyRearPanelsColor1': 0.62, 'BodyPanelsColor2': 0.6, 'BodyPillars': 0.6, 'BodyWindshield': 0.5, 'BodyRearwindow': 0.5}
dg = bpy.context.evaluated_depsgraph_get()
for o in objs:
    n = name(o); k = EASY.get(n) or (0.42 if n.endswith('Rim') else 0.3 if n.endswith('BrakePad') else None)
    if k: m = o.modifiers.new('d', 'DECIMATE'); m.ratio = k; m.use_collapse_triangulate = True
bpy.context.view_layer.update(); dg.update()
wheel_of = lambda o: next((p.name for p in chain(o) if p.name.startswith('Wheel') and p.name[5:].rstrip('LR') in ('Front', 'Rear')), None)


def chain(o):
    while o: yield o; o = o.parent


HINGE = {'DoorL': (1.02, -.93, .5), 'DoorR': (-1.02, -.93, .5), 'Hood': (0, -2.3, .22), 'Hatch': (0, .44, 1.12)}  # оси дверей, капота и задней крышки
for s_ in 'LR': HINGE['GlassDoor' + s_] = HINGE['Mirror' + s_] = HINGE['Door' + s_]
HINGE['GlassHatch'] = HINGE['Hatch']


def piece(n):
    for s in 'LR':
        if n == f'BodyDoor{s}Window': return 'GlassDoor' + s
        if n.startswith(f'BodyDoor{s}Mirror'): return 'Mirror' + s
        if n.startswith((f'BodyDoor{s}', f'InteriorDoor{s}')): return 'Door' + s
    if n == 'BodyRearwindow': return 'GlassHatch'
    if n == 'InteriorRearHatch': return 'Hatch'
    if n in ('BodyWindshield', 'BodyWindowsRearSides'): return 'Glass' + n[4:]
    if n.startswith('BodyHood') or n == 'BodyHeadlights': return 'Hood'
    if n.startswith(('InteriorSteeringWheel', 'InteriorSteeringCylinder', 'InteriorSteeringEmblem', 'InteriorSteeringHandle')): return 'Steer'
    if n.startswith('Engine_'): return 'Engine'
    return 'Body'


groups, done = {}, []
for o in objs:
    me = D.meshes.new_from_object(o.evaluated_get(dg), depsgraph=dg); me.transform(o.matrix_world)
    if o.matrix_world.determinant() < 0: me.flip_normals()
    w = wheel_of(o); part = w or (piece(name(o)) if PARTS else 'Body')
    if w and ('BrakePad' in o.name): part = w.replace('Wheel', 'Brake')  # суппорт не крутится
    k = D.objects.new('p', me); col.objects.link(k); groups.setdefault(part, []).append(k)
axis = D.objects['InteriorSteeringCylinder'].matrix_world.copy(); print('руль', axis.translation[:], axis.to_euler()[:])
centers = {n: D.objects[n].matrix_world.translation.copy() for n in list(groups) if n.startswith('Wheel')}
for o in list(D.objects):
    if o.name != 'p' and not o.name.startswith('p.'): D.objects.remove(o)
low = min((o.matrix_world @ v.co).z for n in groups if n.startswith('Wheel') for o in groups[n] for v in o.data.vertices)
lo, hi = [f(centers[n].y for n in centers) for f in (min, max)]; mid = (lo + hi) / 2  # начало координат — между осями, на земле
YAW = {}
for part, os_ in sorted(groups.items(), key=lambda k: not k[0].startswith('Wheel')):
    c = centers.get(part.replace('Brake', 'Wheel')) or (Vector(HINGE[part]) if part in HINGE else axis.translation if part == 'Steer' else Vector((0, mid, low)))
    with bpy.context.temp_override(active_object=os_[0], selected_editable_objects=os_, selected_objects=os_): bpy.ops.object.join()
    j = os_[0]; j.name = part; j.data.transform(Matrix.Translation(-c)); j.location = c - Vector((0, mid, low))
    if PARTS and 'Front' in part:  # в исходной модели передние колёса повёрнуты: ставим прямо
        if part.startswith('Wheel'): v = np.array([x.co[:] for x in j.data.vertices]); ax = np.linalg.eigh(np.cov(v.T))[1][:, 0]; ax *= np.sign(ax[0]); YAW[part[5:]] = math.atan2(ax[1], ax[0])
        j.data.transform(Matrix.Rotation(-YAW[part[5:]], 4, 'Z')); print('поворот', part, round(math.degrees(YAW[part[5:]]), 1))
    print(part, len(j.data.loop_triangles) or sum(len(p.vertices) - 2 for p in j.data.polygons), [round(x, 3) for x in j.location], len(j.data.materials))

# --- картинки без чужих знаков ---
plate = Image.new('RGB', (512, 128), '#f4f4f1'); g = ImageDraw.Draw(plate); g.rounded_rectangle((3, 3, 508, 124), 12, outline='#111', width=5)
F = lambda s: ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', s); g.text((216, 66), '0001 DD', font=F(82), fill='#111', anchor='mm'); g.line((424, 6, 424, 122), fill='#111', width=4)
g.text((466, 46), '01', font=F(46), fill='#111', anchor='mm'); [g.rectangle((444, 84 + i * 8, 488, 92 + i * 8), fill=c) for i, c in enumerate(('#c8102e', '#ffffff', '#0a7a32'))]
tire = Image.new('RGB', (512, 512), (128, 128, 255)); a = np.zeros((512, 512)); yy, xx = np.mgrid[0:512, 0:512]; r = np.hypot(xx - 255.5, yy - 255.5) / 256
for q in (0.80, 0.86, 0.93, 0.975): a += np.exp(-((r - q) / 0.006) ** 2)
a += (np.abs(((np.arctan2(yy - 255.5, xx - 255.5) * 90 / math.pi) % 1) - .5) < .22) * np.exp(-((r - 0.955) / 0.012) ** 2) * .7
dy, dx = np.gradient(a); nn = np.dstack([-dx * 3, dy * 3, np.ones_like(a)]); nn /= np.linalg.norm(nn, axis=2)[..., None]; tire = Image.fromarray(((nn * .5 + .5) * 255).astype('u1'))


def swap(mat, socket, im, fn):
    p = os.path.join(tmp, fn); im.save(p); b = D.materials[mat].node_tree.nodes['Principled BSDF']; l = b.inputs[socket].links[0].from_node
    while l.type != 'TEX_IMAGE': l = next(i.links[0].from_node for i in l.inputs if i.links and i.name in ('Color', 'A', 'B', 'Image') or i.links and i.type == 'RGBA')
    was = l.image; l.image = D.images.load(p); l.image.colorspace_settings.name = was.colorspace_settings.name


swap('License', 'Base Color', plate, 'plate.png'); swap('Tireside', 'Normal', tire, 'tire_n.png')
b = D.materials['Tireside'].node_tree.nodes['Principled BSDF']
for l in list(b.inputs['Base Color'].links): D.materials['Tireside'].node_tree.links.remove(l)
b.inputs['Base Color'].default_value = (0.010, 0.010, 0.010, 1); b.inputs['Roughness'].default_value = 0.62
D.materials['Tiretread'].node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 0.8
bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', export_apply=False, export_materials='EXPORT', export_image_format='WEBP', export_image_quality=88, export_yup=True, export_extras=False, export_animations=False, export_tangents=False)
print('готово', os.path.getsize(OUT) // 1024, 'КБ')
