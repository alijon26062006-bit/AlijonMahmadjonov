"""Веточки с листьями для деревьев: форма листа рисуется по контуру, веточка собирается и снимается в Blender.

Клетки атласа 2 × 2: чинара (Platanus orientalis), пирамидальный тополь (Populus nigra), ясень (Fraxinus), роза.
Выход: leaves.webp (цвет + прозрачность) и leaves_n.webp (нормали). Сосна берётся из ez-tree (MIT).
Запуск: python leaves.py <куда> <pine_color.png из ez-tree>
"""
import math, os, random, sys, tempfile
import bpy, numpy as np
from mathutils import Matrix, Vector
from PIL import Image, ImageDraw, ImageFilter

OUT, PINE = sys.argv[1:3]; tmp = tempfile.mkdtemp(); rnd = random.Random(4); N = 768

# половина контура листа: x — вбок, y — вдоль главной жилки
SHAPE = {
    'chinar': [(0, 0), (.08, -.05), (.2, -.03), (.3, -.1), (.44, -.12), (.4, .02), (.46, .09), (.3, .17), (.42, .21), (.5, .19), (.57, .28), (.78, .36), (.66, .43), (.65, .53), (.5, .5), (.42, .57), (.235, .47), (.27, .6), (.36, .64), (.29, .74), (.3, .84), (.16, .9), (0, 1.14)],
    'poplar': [(0, 0), (.12, .0), (.3, .06), (.44, .17), (.47, .28), (.4, .42), (.28, .58), (.16, .76), (.06, .95), (0, 1.08)],
    'ash': [(0, 0), (.05, .06), (.13, .2), (.18, .38), (.175, .55), (.12, .75), (.05, .93), (0, 1.02)],
    'rose': [(0, 0), (.1, .03), (.24, .16), (.31, .36), (.29, .56), (.2, .78), (.08, .95), (0, 1.03)],
}
VEIN = {'chinar': [((0, 0), (.72, .36)), ((0, 0), (.4, -.1))], 'poplar': [], 'ash': [], 'rose': []}
TONE = {'chinar': ((66, 98, 30), (120, 148, 74)), 'poplar': ((62, 104, 34), (132, 160, 84)), 'ash': ((52, 88, 30), (112, 142, 74)), 'rose': ((38, 74, 30), (98, 128, 66))}


def leaf_image(kind):
    half = SHAPE[kind]; k = N / 1.9; P = lambda x, y: (N / 2 + x * k, N - 60 - (y + .14) * k * 1.18)
    pts = [P(x, y) for x, y in half] + [P(-x, y) for x, y in half[::-1]]
    a = Image.new('L', (N, N), 0); ImageDraw.Draw(a).polygon(pts, fill=255)
    a = a.filter(ImageFilter.GaussianBlur(7 if kind == 'chinar' else 4)).point(lambda v: 255 if v > 127 else 0)
    if kind in ('rose', 'poplar'):  # мелкие зубчики по краю
        e = np.array(a) > 0; yy, xx = np.mgrid[:N, :N]; g = np.array(a.filter(ImageFilter.GaussianBlur(9)), float) / 255
        saw = ((yy * .055 + np.abs(xx - N / 2) * .02) % 1); a = Image.fromarray(((g > .5 - .16 * (saw - .5)) * 255).astype('u1'))
    lo, hi = (np.array(c, float) for c in TONE[kind]); r = np.random.default_rng(len(kind))
    nz = sum(np.array(Image.fromarray(r.random((s, s)).astype('f4')).resize((N, N), Image.BICUBIC)) / (i + 1) for i, s in enumerate((6, 18, 60, 200))) / 2.08
    v = Image.new('L', (N, N), 0); d = ImageDraw.Draw(v); ang = 48 if kind != 'poplar' else 58
    def side(p0, p1, n, ln):  # боковые жилки от главной
        (x0, y0), (x1, y1) = p0, p1; b = math.atan2(y1 - y0, x1 - x0)
        for i in range(1, n):
            t = i / n; x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t; l = ln * math.sin(math.pi * min(1, t * 1.02 + .08)) ** .6 * (1.1 - t * .5)
            for s in (1, -1):
                q = b + s * math.radians(ang); d.line([P(x, y), P(x + math.cos(q) * l * .6, y + math.sin(q) * l * .6), P(x + math.cos(q - s * .15) * l, y + math.sin(q - s * .15) * l)], fill=110, width=2)
    main = [((0, 0), (0, half[-1][1]))] + VEIN[kind] + [((0, 0), (-x, y)) for (_, (x, y)) in VEIN[kind]]
    for p0, p1 in main: side(p0, p1, 9 if kind != 'chinar' else 8, .42 if kind != 'ash' else .2); d.line([P(*p0), P(*p1)], fill=230, width=6)
    v = np.array(v.filter(ImageFilter.GaussianBlur(1.3)), float)[..., None] / 255
    c = lo + (hi - lo) * (.12 + nz[..., None] * .34) + (hi - lo) * v * .75
    f = os.path.join(tmp, kind + '.png'); Image.fromarray(np.dstack([np.clip(c, 0, 255), np.array(a)]).astype('u1')).save(f); return f


bpy.ops.wm.read_factory_settings(use_empty=True); S = bpy.context.scene
def material(kind):
    m = bpy.data.materials.new(kind); m.use_nodes = True; n, l = m.node_tree.nodes, m.node_tree.links; b = n['Principled BSDF']
    t = n.new('ShaderNodeTexImage'); t.image = bpy.data.images.load(leaf_image(kind)); at = n.new('ShaderNodeAttribute'); at.attribute_name = 'tone'; at.attribute_type = 'OBJECT'
    h = n.new('ShaderNodeHueSaturation'); l.new(t.outputs[0], h.inputs['Color']); l.new(at.outputs['Fac'], h.inputs['Value']); l.new(h.outputs[0], b.inputs['Base Color']); l.new(t.outputs[1], b.inputs['Alpha']); b.inputs['Roughness'].default_value = .55; b.inputs['Specular IOR Level'].default_value = .25
    return m
def flat(name, col):
    m = bpy.data.materials.new(name); m.use_nodes = True; m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (*col, 1); m.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = .8; return m

def leaf(mat, at, yaw, size, tilt, roll, curl=.22):
    n = 8; v, f, uv = [], [], []
    for j in range(n + 1):
        for i in range(n + 1):
            x, y = (i / n - .5) * 1.9, j / n * 1.9 / 1.18; bend = -curl * (y - .3) ** 2 * .9 + abs(x) * curl * .5
            v.append((x, y - .14 + -.09, bend)); uv.append((i / n, j / n))
    f = [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i) for j in range(n) for i in range(n)]
    me = bpy.data.meshes.new('l'); me.from_pydata(v, [], f); u = me.uv_layers.new()
    for lp in me.loops: u.data[lp.index].uv = uv[lp.vertex_index]
    me.materials.append(mat); [setattr(p, 'use_smooth', True) for p in me.polygons]
    o = bpy.data.objects.new('l', me); S.collection.objects.link(o); o['tone'] = rnd.uniform(.72, 1.22)
    o.matrix_world = Matrix.Translation(at) @ Matrix.Rotation(yaw, 4, 'Z') @ Matrix.Rotation(tilt, 4, 'X') @ Matrix.Rotation(roll, 4, 'Y') @ Matrix.Scale(size, 4)
def stem(pts, r, mat):
    c = bpy.data.curves.new('s', 'CURVE'); c.dimensions = '3D'; c.bevel_depth = r; s = c.splines.new('POLY'); s.points.add(len(pts) - 1)
    for p, q in zip(s.points, pts): p.co = (*q, 1)
    c.materials.append(mat); o = bpy.data.objects.new('s', c); S.collection.objects.link(o)

wood, green = flat('wood', (.12, .085, .05)), flat('green', (.17, .24, .07))
def twig(kind, cx):  # всё в квадрате 2 × 2 вокруг (cx, 0), основание снизу
    m = material(kind); at = lambda t, wob: Vector((cx + math.sin(t * 2.6 + wob) * .07, -.98 + t * 1.38, t * .1))
    if kind in ('chinar', 'poplar'):
        big = kind == 'chinar'; stem([at(i / 12, 0) for i in range(13)], .013, wood); n = 15 if big else 26
        for i in range(n):
            t = .1 + .9 * i / (n - 1); s = 1 if i % 2 else -1; b = at(t, 0); q = s * (rnd.uniform(.7, 1.35) * (1 - t * .55)); L = (.26 if big else .2) * rnd.uniform(.7, 1.2)
            e = b + Vector((-math.sin(q) * L, math.cos(q) * L, rnd.uniform(-.05, .16))); stem([b, (b + e) / 2 + Vector((0, 0, .03)), e], .0055, green)
            leaf(m, e, q + rnd.uniform(-.35, .35), (.46 if big else .27) * rnd.uniform(.75, 1.12), rnd.uniform(-.5, .3), rnd.uniform(-.45, .45))
    else:
        stem([at(i / 12, 0) for i in range(13)], .012, wood); n = 9 if kind == 'ash' else 8
        for i in range(n):  # перистый лист: пары листочков и один на конце
            t = .06 + .94 * i / (n - 1); s = 1 if i % 2 else -1; b = at(t, 0); q = s * rnd.uniform(.75, 1.2) * (1 - t * .75); L = (.78 if kind == 'ash' else .5) * rnd.uniform(.85, 1.1); z = rnd.uniform(0, .2); D = Vector((-math.sin(q), math.cos(q), 0)); W = Vector((math.cos(q), math.sin(q), 0))
            pt = lambda u: b + D * L * u + Vector((0, 0, z * u - .06 * u * u)); stem([pt(u / 5) for u in range(6)], .006, green); pairs = 4 if kind == 'ash' else 2
            for k in range(pairs):
                u = .3 + .62 * k / pairs
                for w in (1, -1): leaf(m, pt(u) + W * .01 * w, q - w * rnd.uniform(.85, 1.1), (.33 if kind == 'ash' else .27) * rnd.uniform(.85, 1.1), rnd.uniform(-.35, .2), rnd.uniform(-.4, .4), .3)
            leaf(m, pt(1), q, (.36 if kind == 'ash' else .32), rnd.uniform(-.3, .2), rnd.uniform(-.3, .3), .3)

kinds = ['chinar', 'poplar', 'ash', 'rose']
for i, k in enumerate(kinds): twig(k, i * 2.4)
w = bpy.data.worlds.new('w'); S.world = w; w.use_nodes = True; w.node_tree.nodes['Background'].inputs[0].default_value = (1, 1, 1, 1); w.node_tree.nodes['Background'].inputs[1].default_value = .85
sun = bpy.data.lights.new('s', 'SUN'); sun.energy = 1.1; sun.angle = .5; so = bpy.data.objects.new('s', sun); S.collection.objects.link(so); so.rotation_euler = (.35, -.25, 0)
cam = bpy.data.cameras.new('c'); cam.type = 'ORTHO'; cam.ortho_scale = 2.06; co = bpy.data.objects.new('c', cam); S.collection.objects.link(co); S.camera = co
S.render.engine = 'CYCLES'; S.cycles.samples = 24; S.cycles.use_denoising = True; S.render.film_transparent = True; S.render.resolution_x = S.render.resolution_y = 1024; S.view_settings.view_transform = 'Standard'; S.cycles.transparent_max_bounces = 24
S.render.image_settings.file_format = 'OPEN_EXR'
import OpenEXR
def shot(name):
    S.render.filepath = f'{tmp}/{name}.exr'; bpy.ops.render.render(write_still=True); return next(iter(OpenEXR.File(S.render.filepath).channels().values())).pixels.astype('f4')
col, nrm = Image.new('RGBA', (2048, 2048)), Image.new('RGB', (2048, 2048), (128, 128, 255))
srgb = lambda x: np.where(x < .0031308, x * 12.92, 1.055 * np.clip(x, 0, None) ** (1 / 2.4) - .055)
shots = []
for i, k in enumerate(kinds): co.location = (i * 2.4, 0, 6); shots.append(shot(k))
for m in bpy.data.materials:  # второй проход: вместо цвета — нормаль
    n, l = m.node_tree.nodes, m.node_tree.links; o = next(x for x in n if x.type == 'OUTPUT_MATERIAL'); b = n['Principled BSDF']; g = n.new('ShaderNodeNewGeometry'); e = n.new('ShaderNodeEmission'); v = n.new('ShaderNodeVectorMath'); v.operation = 'MULTIPLY_ADD'; v.inputs[1].default_value = v.inputs[2].default_value = (.5, .5, .5)
    l.new(g.outputs['Normal'], v.inputs[0]); l.new(v.outputs[0], e.inputs[0]); t = n.new('ShaderNodeBsdfTransparent'); mx = n.new('ShaderNodeMixShader'); l.new(t.outputs[0], mx.inputs[1]); l.new(e.outputs[0], mx.inputs[2]); mx.inputs[0].default_value = 1
    if b.inputs['Alpha'].links: l.new(b.inputs['Alpha'].links[0].from_socket, mx.inputs[0])
    l.new(mx.outputs[0], o.inputs[0])
S.cycles.samples = 8; S.cycles.use_denoising = False
for i, k in enumerate(kinds):
    co.location = (i * 2.4, 0, 6); q = shot(k + '_n'); rgb, a = shots[i][..., :3], shots[i][..., 3]; no = q[..., :3] / np.maximum(q[..., 3:], 1e-3) * 2 - 1
    c = srgb(rgb / np.maximum(a, 1e-3)[..., None]).clip(0, 1); no = np.where((no[..., 2:] < 0), -no, no); l = np.linalg.norm(no, axis=2, keepdims=True); no = np.where(l > .1, no / np.maximum(l, 1e-6), (0, 0, 1))
    A = Image.fromarray((a.clip(0, 1) * 255).astype('u1')); C = Image.fromarray((c * 255).astype('u1'))
    acc = C.convert('RGBA'); acc.putalpha(A.point(lambda v: 255 if v > 200 else 0))  # цвет растекается за край листа, чтобы не было тёмной каймы
    base = Image.new('RGBA', C.size, tuple(int(v) for v in np.array(C)[a > .9].mean(0)) + (255,))
    for r in (24, 12, 6, 3, 1): base.alpha_composite(acc.filter(ImageFilter.GaussianBlur(r)))
    base.alpha_composite(acc); out = base.convert('RGB').convert('RGBA'); out.putalpha(A); x, y = (i % 2) * 1024, (i // 2) * 1024
    col.paste(out, (x, y)); nrm.paste(Image.fromarray(((no * .5 + .5) * 255).astype('u1')), (x, y)); print(k, 'заполнено', round(float((a > .5).mean()), 2), flush=True)
col.save(OUT + '/leaves.png'); col.save(OUT + '/leaves.webp', quality=86, method=6, exact=True); nrm.save(OUT + '/leaves_n.webp', quality=80, method=6)
p = Image.open(PINE).convert('RGBA'); print('сосна', p.size); p.save(OUT + '/pine.webp', quality=86, method=6)
bg = Image.new('RGBA', col.size, (150, 170, 200, 255)); bg.alpha_composite(col); bg.resize((1024, 1024)).convert('RGB').save(OUT + '/leaves_prev.png')
