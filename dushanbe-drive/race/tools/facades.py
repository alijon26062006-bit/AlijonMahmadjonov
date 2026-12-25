"""Свои фасады: рельефная стена 12,8 x 12,8 м (4 окна x 4 этажа) строится в Blender, снимается прямо спереди.
Цвет, нормали и маска стекла -> слои текстуры. Рисунок типовой, не снимок настоящего дома.
    python facades.py <папка с текстурами godot/game/tex> <куда> [номера...]"""
import math, random, sys
from pathlib import Path
import bpy, numpy as np
from PIL import Image
TEX, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(); W = 12.8; N = 1024; F = 3.2; DATA = False

class Scene:
    def __init__(s):
        bpy.ops.wm.read_factory_settings(use_empty=True); s.m = {}; s.box = {}; s.r = random.Random(3); s.holes = []
    def mat(s, name, col, tex=None, size=3.2, rough=.8, glass=False, brick=None, bump=.4):
        m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; b = nt.nodes["Principled BSDF"]; b.inputs["Roughness"].default_value = rough; b.inputs["Specular IOR Level"].default_value = 0; b.inputs["Base Color"].default_value = (*col, 1); m.pass_index = 1 if glass else 0
        geo = nt.nodes.new("ShaderNodeNewGeometry"); sep = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(geo.outputs["Position"], sep.inputs[0]); comb = nt.nodes.new("ShaderNodeCombineXYZ"); nt.links.new(sep.outputs["X"], comb.inputs["X"]); nt.links.new(sep.outputs["Z"], comb.inputs["Y"])
        if tex:
            sc = nt.nodes.new("ShaderNodeVectorMath"); sc.operation = "SCALE"; sc.inputs["Scale"].default_value = 1 / size; nt.links.new(comb.outputs[0], sc.inputs[0]); im = nt.nodes.new("ShaderNodeTexImage"); im.image = bpy.data.images.load(str(TEX / (tex + ".webp"))); nt.links.new(sc.outputs[0], im.inputs[0])
            mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1; mx.inputs[6].default_value = (*col, 1); nt.links.new(im.outputs[0], mx.inputs[7]); nt.links.new(mx.outputs[2], b.inputs["Base Color"])
            bp = nt.nodes.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = bump; bp.inputs["Distance"].default_value = .02; nt.links.new(im.outputs[0], bp.inputs["Height"]); nt.links.new(bp.outputs[0], b.inputs["Normal"])
        if brick:
            t = nt.nodes.new("ShaderNodeTexBrick"); t.inputs["Scale"].default_value = 1; t.inputs["Brick Width"].default_value = .256; t.inputs["Row Height"].default_value = .08; t.inputs["Mortar Size"].default_value = .008; t.inputs["Color1"].default_value = (*col, 1); t.inputs["Color2"].default_value = (*brick, 1); t.inputs["Mortar"].default_value = (.55, .52, .48, 1); nt.links.new(comb.outputs[0], t.inputs[0]); nt.links.new(t.outputs[0], b.inputs["Base Color"])
            bp = nt.nodes.new("ShaderNodeBump"); bp.invert = True; bp.inputs["Strength"].default_value = .6; bp.inputs["Distance"].default_value = .01; nt.links.new(t.outputs[1], bp.inputs["Height"]); nt.links.new(bp.outputs[0], b.inputs["Normal"])
        s.m[name] = m; s.box[name] = []
    def b(s, m, u0, v0, u1, v1, y0, y1): s.box[m].append((u0, v0, u1, v1, y0, y1))  # y: наружу, стена = 0
    def wall(s, m, holes, d=.35, v0=0, v1=W, u0=0, u1=W):
        us = sorted({u0, u1, *[h[i] for h in holes for i in (0, 2) if u0 < h[i] < u1]}); vs = sorted({v0, v1, *[h[i] for h in holes for i in (1, 3) if v0 < h[i] < v1]})
        for a, b in zip(us, us[1:]):
            run = None
            for c, e in zip(vs, vs[1:]):
                q = ((a + b) / 2, (c + e) / 2); inside = any(h[0] < q[0] < h[2] and h[1] < q[1] < h[3] for h in holes)
                if not inside: run = [c, e] if run is None else [run[0], e]
                if inside and run: s.b(m, a, run[0], b, run[1], -d, 0); run = None
            if run: s.b(m, a, run[0], b, run[1], -d, 0)
    def window(s, u0, v0, u1, v1, d=.2, fr="frame", nx=1, top=.3, t=.06, gl="glass"):
        s.b(gl, u0, v0, u1, v1, -d - .06, -d); g = lambda *a: s.b(fr, *a, -d, -d + .06)
        g(u0 + t, v0, u1 - t, v0 + t); g(u0 + t, v1 - t, u1 - t, v1); g(u0, v0, u0 + t, v1); g(u1 - t, v0, u1, v1)
        for i in range(1, nx + 1): u = u0 + (u1 - u0) * i / (nx + 1); g(u - t / 2, v0 + t, u + t / 2, v1 - t)
        if top: v = v1 - (v1 - v0) * top; s.b(fr, u0 + t, v - t / 2, u1 - t, v + t / 2, -d, -d + .07)
    def arch(s, m, u0, u1, v0, v1, y0, y1, k=10):  # заполнение углов над стрельчатой аркой
        c, w = (u0 + u1) / 2, (u1 - u0) / 2
        for i in range(k):
            a, b = i / k, (i + 1) / k; top = lambda x: v0 + (v1 - v0) * math.sqrt(max(0, 1 - ((x + .0) ** 2))) * (.86 + .14 * (1 - x))
            for sg in (-1, 1): x0, x1 = sorted((c + sg * w * a, c + sg * w * b)); s.b(m, x0, top((a + b) / 2), x1, v1 + .001, y0, y1)
    def ac(s, u, v): s.b("metal", u, v, u + .8, v + .55, 0, .28); s.b("dark", u + .08, v + .07, u + .5, v + .48, .28, .285)
    def render(s, path):
        for name, bs in s.box.items():
            if not bs: continue
            vs, fs, seen = [], [], set()
            for du in (-W, 0, W):
                for dv in (-W, 0, W):
                    for u0, v0, u1, v1, y0, y1 in bs:
                        if u1 + du < -2 or u0 + du > W + 2 or v1 + dv < -2 or v0 + dv > W + 2: continue
                        key = tuple(round(x, 2) for x in (u0 + du, v0 + dv, u1 + du, v1 + dv, y0, y1))
                        if key in seen: continue
                        seen.add(key); n = len(vs); vs += [(x + du, -y, z + dv) for x in (u0, u1) for y in (y0, y1) for z in (v0, v1)]; fs += [[n + i for i in f] for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))]
            me = bpy.data.meshes.new(name); me.from_pydata(vs, [], fs); me.validate(); o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o); me.materials.append(s.m[name]); o.pass_index = s.m[name].pass_index
            import bmesh; bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me)
        sc = bpy.context.scene; w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1); w.node_tree.nodes["Background"].inputs[1].default_value = 1.05
        cam = bpy.data.cameras.new("c"); cam.type = "ORTHO"; cam.ortho_scale = W; co = bpy.data.objects.new("c", cam); bpy.context.collection.objects.link(co); co.location = (W / 2, -20, W / 2); co.rotation_euler = (math.pi / 2, 0, 0); sc.camera = co
        sc.render.engine = "CYCLES"; sc.cycles.samples = 40; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 3; sc.render.resolution_x = sc.render.resolution_y = N; sc.view_settings.view_transform = "Standard"; sc.render.threads_mode = "FIXED"; sc.render.threads = 2
        
        if DATA:
            for m in s.m.values():  # второй снимок: вместо цвета — наклон поверхности и маска стекла
                nt = m.node_tree; b = nt.nodes["Principled BSDF"]; bm_ = next((n for n in nt.nodes if n.type == "BUMP"), None); g = nt.nodes.new("ShaderNodeNewGeometry"); sp = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(bm_.outputs[0] if bm_ else g.outputs["Normal"], sp.inputs[0]); cc = nt.nodes.new("ShaderNodeCombineColor"); em = nt.nodes.new("ShaderNodeEmission")
                for a, o in (("X", "Red"), ("Z", "Green")): q = nt.nodes.new("ShaderNodeMapRange"); q.inputs[1].default_value = -1; nt.links.new(sp.outputs[a], q.inputs[0]); nt.links.new(q.outputs[0], cc.inputs[o])
                cc.inputs["Blue"].default_value = m.pass_index; nt.links.new(cc.outputs[0], em.inputs[0]); nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
            sc.cycles.samples = 12; sc.cycles.use_denoising = False; sc.cycles.max_bounces = 0
        sc.render.image_settings.media_type = "MULTI_LAYER_IMAGE"; sc.render.image_settings.file_format = "OPEN_EXR_MULTILAYER"; sc.render.filepath = str(path) + ".exr"; bpy.ops.render.render(write_still=True)

def base(s, wall=(.86, .84, .8), tex="plaster"):
    s.mat("wall", wall, tex); s.mat("trim", (.93, .92, .89), "plaster", bump=.15); s.mat("frame", (.86, .86, .85)); s.mat("glass", (.03, .035, .04), glass=True); s.mat("metal", (.72, .73, .73)); s.mat("dark", (.05, .05, .055)); s.mat("conc", (.8, .79, .76), "concrete")
r = random.Random(11)
def f0(s):  # сталинка: высокие окна в наличниках, пояс, балконы
    base(s); H = []
    for i in range(4):
        for k in range(4):
            u, v = i * F + F / 2, k * F; q = (u - .62, v + .75, u + .62, v + 2.75) if not (i == 1 and k % 2) else (u - .62, v + .12, u + .62, v + 2.75); H.append(q); s.window(*q, d=.24)
            s.b("trim", q[0] - .2, q[1], q[0], q[3], 0, .06); s.b("trim", q[2], q[1], q[2] + .2, q[3], 0, .06); s.b("trim", q[0] - .24, q[3], q[2] + .24, q[3] + .2, 0, .09)
            if k % 2 == 0: s.b("trim", q[0] - .3, q[3] + .2, q[2] + .3, q[3] + .29, 0, .2)
            if q[1] - v > .5: s.b("trim", q[0] - .24, q[1] - .1, q[2] + .24, q[1], 0, .16)
            if i == 1 and k % 2:
                s.b("trim", u - 1.25, v - .02, u + 1.25, v + .12, 0, .95); s.b("trim", u - 1.25, v + .95, u + 1.25, v + 1.06, .8, .95)
                for j in range(13): s.b("trim", u - 1.2 + j * .195, v + .12, u - 1.11 + j * .195, v + .95, .84, .92)
            elif r.random() < .3: s.ac(u + .85, v + .3)
    s.wall("wall", H)
    for k in range(4): s.b("trim", 0, k * F - .1, W, k * F + .08, 0, .1)
    for u in (0, W / 2, W): s.b("trim", u - .22, 0, u + .22, W, 0, .07)
def f1(s):  # кирпичная пятиэтажка
    base(s); s.mat("wall", (.52, .33, .22), brick=(.62, .43, .3)); H = []
    for i in range(4):
        for k in range(4):
            u, v = i * F + F / 2, k * F; bal = i in (0, 3); q = (u - .95, v + .1, u + .85, v + 2.45) if bal else (u - .72, v + .85, u + .72, v + 2.35); H.append(q); s.window(*q, d=.16, nx=2 if bal else 1, top=0); s.b("conc", q[0] - .1, q[3], q[2] + .1, q[3] + .22, -.1, .015)
            if bal:
                s.b("conc", u - 1.4, v - .08, u + 1.4, v + .08, 0, .95); c = r.choice(["metal", "conc", "trim"]); s.b(c, u - 1.4, v + .14, u + 1.4, v + 1.05, .9, .95); s.b("metal", u - 1.42, v + 1.05, u + 1.42, v + 1.1, .88, .98)
                if r.random() < .45: s.window(u - 1.4, v + 1.1, u + 1.4, v + 2.7, d=-.95, nx=3, top=0); s.b("metal", u - 1.45, v + 2.7, u + 1.45, v + 2.78, 0, 1.0)
            else:
                s.b("trim", q[0] - .06, q[1] - .07, q[2] + .06, q[1], 0, .1)
                if r.random() < .45: s.ac(u + r.choice([-1.6, .8]), v + .4)
    s.wall("wall", H)
def f2(s):  # панельная с лоджиями и солнцезащитной решёткой «панджара»
    base(s, (.84, .82, .77), "concrete"); H = []
    for i in range(4):
        for k in range(4):
            u, v = i * F, k * F
            if i in (1, 2):
                H.append((u + .12, v + .12, u + F - .12, v + F - .12)); s.b("conc", u + .12, v + .12, u + F - .12, v + F - .12, -1.3, -1.2); s.window(u + .5, v + .3, u + 2.7, v + 2.5, d=1.12, nx=2, top=0)
                if (i + k) % 2:
                    for a in range(9):
                        for b in range(3): x, y = u + .16 + a * .325, v + .14 + b * .34; s.b("trim", x, y, x + .06, y + .34, -.12, -.02); s.b("trim", x, y, x + .325, y + .055, -.12, -.02); s.b("trim", x + .1, y + .12, x + .24, y + .24, -.11, -.04)
                    s.b("trim", u + .12, v + 1.15, u + F - .12, v + 1.23, -.14, .0)
                else: s.b(r.choice(["conc", "wall"]), u + .12, v + .12, u + F - .12, v + 1.1, -.14, -.04); s.b("trim", u + .12, v + 1.1, u + F - .12, v + 1.18, -.18, 0)
                if r.random() < .4: s.window(u + .12, v + 1.2, u + F - .12, v + F - .12, d=.1, nx=3, top=0)
            else:
                q = (u + .85, v + .85, u + 2.35, v + 2.4); H.append(q); s.window(*q, d=.18, nx=1, top=0); s.b("trim", q[0] - .05, q[1] - .06, q[2] + .05, q[1], 0, .09)
                if r.random() < .4: s.ac(u + 2.4, v + .5) if i == 0 else s.ac(u + .02, v + .5)
    s.wall("wall", H, d=1.3)
    for i in range(5): s.b("dark", i * F - .012, 0, i * F + .012, W, 0, .002)
    for k in range(4): s.b("dark", 0, k * F - .012, W, k * F + .012, 0, .002)
def f3(s):  # новостройка: светлый камень, тёмные вставки, французские окна
    base(s, (.88, .85, .79), "stone"); s.mat("frame", (.16, .15, .15)); s.mat("wood", (.36, .27, .2), "plaster"); s.mat("rail", (.10, .13, .14), glass=True); H = []
    for i in range(4):
        for k in range(4):
            u, v = i * F, k * F; q = (u + .35, v + .1, u + F - .35, v + 2.7) if i in (0, 3) else (u + .6, v + .55, u + F - .6, v + 2.7); H.append(q); s.window(*q, d=.28, nx=2 if i in (0, 3) else 1, top=0, t=.07)
            if i in (0, 3): s.b("trim", u + .1, v - .1, u + F - .1, v + .08, 0, 1.25); s.b("rail", u + .1, v + .1, u + F - .1, v + 1.05, 1.17, 1.2); s.b("frame", u + .1, v + 1.05, u + F - .1, v + 1.1, 1.15, 1.23)
            else: s.b("wood", u + .6, v + 2.7, u + F - .6, v + F + .55, -.02, .03)
    s.wall("wall", H)
    for u in (0, 2 * F, W): s.b("wood", u - .16, 0, u + .16, W, 0, .12)
def f4(s):  # стеклянный навесной фасад
    base(s); s.mat("mul", (.35, .38, .4)); s.mat("span", (.10, .16, .2), glass=False)
    for k in range(4):
        v = k * F; s.b("glass", 0, v + .75, W, v + F, -.1, 0); s.b("span", 0, v, W, v + .75, -.1, .0); s.b("mul", 0, v + .72, W, v + .78, 0, .07); s.b("mul", 0, v - .03, W, v + .03, 0, .07)
    for i in range(9): s.b("mul", i * 1.6 - .035, 0, i * 1.6 + .035, W, 0, .13)
def f5(s):  # учреждение: камень, пилястры, стрельчатые арки в два этажа
    base(s, (.92, .89, .82), "stone"); s.mat("frame", (.3, .24, .16)); H = []
    for i in range(4):
        u = i * F
        for k in (0, 2):
            v = k * F; q = (u + .7, v + .5, u + F - .7, v + 5.2); H.append(q); s.window(*q, d=.45, nx=1, top=0); s.arch("wall", q[0], q[2], v + 3.9, v + 5.2, -.4, 0)
            for z in (v + 2.0, v + 3.5): s.b("frame", q[0], z, q[2], z + .08, -.45, -.37)
            s.b("trim", q[0], v + 2.55, q[2], v + 3.2, -.44, -.36); s.arch("trim", q[0] - .16, q[2] + .16, v + 3.85, v + 5.45, 0, .06); s.b("trim", q[0] - .12, v + .38, q[2] + .12, v + .5, -.1, .18)
        s.b("trim", u - .3, 0, u + .3, W, 0, .2); s.b("wall", u - .18, 0, u + .18, W, .2, .26)
    for v in (0, 2 * F, W): s.b("trim", 0, v - .28, W, v + .16, 0, .32); s.b("trim", 0, v + .16, W, v + .26, 0, .42)
    s.wall("wall", H, d=.5)
def f6(s):  # частный дом: штукатурка, небольшие окна
    base(s, (.9, .87, .8)); s.mat("frame", (.36, .24, .15)); H = []
    for k in range(4):
        for i in (0, 2):
            u, v = i * F + F, k * F; q = (u - .7, v + .9, u + .7, v + 2.3); H.append(q); s.window(*q, d=.16, nx=1, top=0); s.b("trim", q[0] - .12, q[1] - .1, q[2] + .12, q[1], 0, .12)
            for a, b, c, e in ((q[0] - .12, q[1], q[0], q[3] + .12), (q[2], q[1], q[2] + .12, q[3] + .12), (q[0], q[3], q[2], q[3] + .12)): s.b("trim", a, b, c, e, 0, .04)
    s.wall("wall", H); s.b("conc", 0, 0, W, .4, 0, .05); s.b("conc", 0, 2 * F, W, 2 * F + .05, 0, .01)
def f7(s):  # глухая: панели и верхние окна
    base(s, (.78, .78, .77)); s.mat("wall", (.74, .75, .75), "concrete"); H = []
    for k in (0, 2):
        for i in range(4): q = (i * F + .3, k * F + 4.6, i * F + F - .3, k * F + 5.8); H.append(q); s.window(*q, d=.14, nx=3, top=.5, t=.05)
    s.wall("wall", H)
    for i in range(16): s.b("metal", i * .8 + .05, .3, i * .8 + .4, 4.3, 0, .05); s.b("metal", i * .8 + .05, 2 * F + .3, i * .8 + .4, 2 * F + 4.3, 0, .05)
def shop(s, v, kind):  # витрина: полоса 12,8 x 4,26 м
    H = W / 3; q = lambda *a, **k: s.window(a[0], v + a[1], a[2], v + a[3], **k)
    if kind == 0: s.wall("stone", [(.3, v + .5, 4.2, v + 3.1), (4.7, v + .05, 6.4, v + 3.1), (6.9, v + .5, 12.5, v + 3.1)], v0=v, v1=v + H); q(.3, .5, 4.2, 3.1, nx=2, top=0, d=.15); q(4.7, .05, 6.4, 3.1, nx=1, top=.22, d=.3); q(6.9, .5, 12.5, 3.1, nx=3, top=0, d=.15)
    if kind == 1:
        s.b("glass", 0, v + .15, W, v + 3.15, -.1, 0); s.b("dark", 0, v, W, v + .15, -.1, .03)
        for i in range(7): s.b("frame", i * W / 6 - .05, v, i * W / 6 + .05, v + 3.2, 0, .1)
        s.b("frame", 0, v + 2.45, W, v + 2.53, 0, .08); s.b("wood", 0, v + 3.15, W, v + H, -.1, .06)
    if kind == 2:
        h = [(a, v + (.05 if k % 2 else .8), a + 1.7, v + 3.0) for k, a in enumerate((.6, 2.9, 5.55, 8.2, 10.5))]; s.wall("brick", h, v0=v, v1=v + H)
        for k, a in enumerate(h): s.window(*a, nx=1, top=.25, d=.22); s.arch("brick", a[0], a[2], v + 2.55, v + 3.0, -.2, 0)
        for i in range(26): s.b("red" if i % 2 else "trim", i * W / 26, v + 3.05, (i + 1) * W / 26, v + 3.12, 0, .9); s.b("red" if i % 2 else "trim", i * W / 26, v + 2.8, (i + 1) * W / 26, v + 3.06, .86, .9)
    if kind == 3:
        s.wall("stone", [(i * F + .25, v + .1, i * F + F - .25, v + 3.2) for i in range(4)], v0=v, v1=v + H)
        for i in range(4): q(i * F + .25, .1, i * F + F - .25, 3.2, nx=1 + i % 2, top=.2, d=.35)
        for i in range(5): s.b("trim", i * F - .2, v, i * F + .2, v + 3.4, 0, .16)
    if kind == 4:  # гаражные ворота и дверь
        s.wall("wall", [(7.6, v + .05, 9.0, v + 2.5), (9.6, v + .9, 12.0, v + 2.5)], v0=v, v1=v + H); q(9.6, .9, 12.0, 2.5, nx=2, top=0); s.b("wood", 7.6, v + .05, 9.0, v + 2.5, -.2, -.1); s.b("metal", .5, v, 6.9, v + 3, 0, .06)
        for i in range(12): s.b("dark", .5, v + .24 * i + .1, 6.9, v + .24 * i + .115, .06, .064)
    if kind == 5:  # подъезд жилого дома
        s.wall("wall", [(1, v + .9, 2.6, v + 2.6), (5.4, v + .05, 7.4, v + 2.6), (10.2, v + .9, 11.8, v + 2.6)], v0=v, v1=v + H); q(1, .9, 2.6, 2.6, top=0); q(10.2, .9, 11.8, 2.6, top=0); s.b("wood", 5.4, v + .05, 6.4, v + 2.3, -.2, -.12); s.b("metal", 6.42, v + .05, 7.4, v + 2.3, -.2, -.12); s.b("conc", 4.9, v + 2.75, 7.9, v + 2.95, 0, 1.5); s.b("conc", 0, v, W, v + .45, 0, .06)
    s.b("trim", 0, v + H - .16, W, v + H + .02, 0, .22)
def shops(a):
    def f(s):
        base(s, (.86, .83, .77)); s.mat("stone", (.85, .83, .79), "granite"); s.mat("wood", (.2, .15, .12), "plaster"); s.mat("brick", (.42, .22, .16), brick=(.5, .29, .2)); s.mat("red", (.5, .07, .06)); s.mat("frame", (.13, .13, .135))
        for i, k in enumerate(a): shop(s, i * W / 3, k)
    return f
ALL = [f0, f1, f2, f3, f4, f5, f6, f7, shops((0, 1, 2)), shops((3, 5, 4))]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); DATA = 'data' in sys.argv; ids = [int(a) for a in sys.argv[3:] if a != 'data'] or range(len(ALL))
    for i in ids: s = Scene(); ALL[i](s); s.render(OUT / f"{chr(110) if DATA else chr(102)}{i}"); print("готов", i, flush=True)
