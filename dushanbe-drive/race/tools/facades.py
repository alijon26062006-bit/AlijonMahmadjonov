"""Свои фасады: рельефная стена 12,8 x 12,8 м (4 окна x 4 этажа) строится в Blender, снимается прямо спереди.
Цвет, нормали и маска стекла -> слои текстуры. Рисунок типовой, не снимок настоящего дома.
    python facades.py <папка с текстурами godot/game/tex> <куда> [номера...]"""
import math, os, random, sys
from pathlib import Path
import bpy, numpy as np
from PIL import Image
TEX, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(); W = 12.8; N = int(os.environ.get('SIZE', 1024)); F = 3.2; DATA = False

class Scene:
    def __init__(s):
        bpy.ops.wm.read_factory_settings(use_empty=True); s.m = {}; s.box = {}; s.k = {}; s.r = random.Random(3); s.holes = []; s.pol = {}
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
    def b(s, m, u0, v0, u1, v1, y0, y1): s.c = (getattr(s, 'c', 0) + 7) % 23; s.box[m].append((u0, v0, u1, v1, y0, y1 + s.c * 2e-4))  # y: наружу, стена = 0
    def p(s, m, pts, y0, y1): s.c = (getattr(s, 'c', 0) + 7) % 23; s.pol.setdefault(m, []).append((pts, y0, y1 + s.c * 2e-4))  # выпуклая фигура (u, v) толщиной y0..y1: скосы и дуги без ступенек
    def star(s, m, u, v, R, y0, y1, k=.62):  # восьмиконечная звезда: два квадрата
        for a in (0, math.pi / 4): s.p(m, [(u + math.cos(a + i * math.pi / 2) * R, v + math.sin(a + i * math.pi / 2) * R) for i in range(4)], y0, y1)
    def romb(s, m, u, v, w, h, y0, y1): s.p(m, [(u - w, v), (u, v - h), (u + w, v), (u, v + h)], y0, y1)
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
    def arch(s, m, u0, u1, v0, v1, y0, y1, k=20):  # заполнение углов над стрельчатой аркой: гладкая дуга, k кусков на половину
        c, w = (u0 + u1) / 2, (u1 - u0) / 2; top = lambda x: v0 + (v1 - v0) * math.sqrt(max(0, 1 - x * x)) * (.86 + .14 * (1 - x))
        for i in range(k):
            a, b = [math.sin(q / k * math.pi / 2) for q in (i, i + 1)]
            for sg in (-1, 1): s.p(m, [(c + sg * w * a, top(a)), (c + sg * w * b, top(b)), (c + sg * w * b, v1 + .001), (c + sg * w * a, v1 + .001)], y0, y1)
    def ac(s, u, v): s.b("metal", u, v, u + .8, v + .55, 0, .28); s.b("dark", u + .08, v + .07, u + .5, v + .48, .28, .285)
    def render(s, path):
        for name, bs in s.box.items():
            if not bs and not s.pol.get(name): continue
            vs, fs, seen = [], [], set()
            for du in (-W, 0, W):
                for dv in (-W, 0, W):
                    for u0, v0, u1, v1, y0, y1 in bs:
                        if u1 + du < -2 or u0 + du > W + 2 or v1 + dv < -2 or v0 + dv > W + 2: continue
                        key = tuple(round(x, 3) for x in (u0 + du, v0 + dv, u1 + du, v1 + dv, y0, y1))
                        if key in seen: continue
                        seen.add(key); n = len(vs); vs += [(x + du, -y, z + dv) for x in (u0, u1) for y in (y0, y1) for z in (v0, v1)]; fs += [[n + i for i in f] for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))]
            for pts, y0, y1 in s.pol.get(name, []):
                k = len(pts); us, zs = [q[0] for q in pts], [q[1] for q in pts]
                if len({(round(q[0], 4), round(q[1], 4)) for q in pts}) < 3: continue
                for du in (-W, 0, W):
                    for dv in (-W, 0, W):
                        if max(us) + du < -2 or min(us) + du > W + 2 or max(zs) + dv < -2 or min(zs) + dv > W + 2: continue
                        n = len(vs); vs += [(x + du, -y, z + dv) for y in (y0, y1) for x, z in pts]; fs += [[n + i for i in range(k)], [n + k + i for i in range(k)]] + [[n + i, n + (i + 1) % k, n + k + (i + 1) % k, n + k + i] for i in range(k)]
            me = bpy.data.meshes.new(name); me.from_pydata(vs, [], fs); me.validate(); o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o); me.materials.append(s.m[name]); o.pass_index = s.m[name].pass_index
            import bmesh; bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me)
        sc = bpy.context.scene; w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1); w.node_tree.nodes["Background"].inputs[1].default_value = 1.05
        cam = bpy.data.cameras.new("c"); cam.type = "ORTHO"; cam.ortho_scale = W; co = bpy.data.objects.new("c", cam); bpy.context.collection.objects.link(co); co.location = (W / 2, -20, W / 2); co.rotation_euler = (math.pi / 2, 0, 0); sc.camera = co
        sc.render.engine = "CYCLES"; sc.cycles.samples = int(os.environ.get('SAMPLES', 40)); sc.cycles.use_denoising = True; sc.cycles.max_bounces = 3; sc.render.resolution_x = sc.render.resolution_y = N; sc.view_settings.view_transform = "Standard"; sc.render.threads_mode = "FIXED"; sc.render.threads = 2
        
        if DATA:
            for m in s.m.values():  # второй снимок: вместо цвета — наклон поверхности и маска стекла
                nt = m.node_tree; b = nt.nodes["Principled BSDF"]; bm_ = next((n for n in nt.nodes if n.type == "BUMP"), None); g = nt.nodes.new("ShaderNodeNewGeometry"); sp = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(bm_.outputs[0] if bm_ else g.outputs["Normal"], sp.inputs[0]); cc = nt.nodes.new("ShaderNodeCombineColor"); em = nt.nodes.new("ShaderNodeEmission")
                for a, o in (("X", "Red"), ("Z", "Green")): q = nt.nodes.new("ShaderNodeMapRange"); q.inputs[1].default_value = -1; nt.links.new(sp.outputs[a], q.inputs[0]); nt.links.new(q.outputs[0], cc.inputs[o])
                cc.inputs["Blue"].default_value = s.k.get(m.name, m.pass_index); nt.links.new(cc.outputs[0], em.inputs[0]); nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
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
    base(s, (1.3, 1.26, 1.17), "concrete"); H = []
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
def f7(s):  # глухая: панели и верхние окна
    base(s, (.78, .78, .77)); s.mat("wall", (.74, .75, .75), "concrete"); H = []
    for k in (0, 2):
        for i in range(4): q = (i * F + .3, k * F + 4.6, i * F + F - .3, k * F + 5.8); H.append(q); s.window(*q, d=.14, nx=3, top=.5, t=.05)
    s.wall("wall", H)
    for i in range(16): s.b("metal", i * .8 + .05, .3, i * .8 + .4, 4.3, 0, .05); s.b("metal", i * .8 + .05, 2 * F + .3, i * .8 + .4, 2 * F + 4.3, 0, .05)
def keep(s, *names):  # отделка, которую цвет дома не перекрашивает (0,3 в маске)
    for n in names: s.k[n] = .3
def glazed(s, u0, v0, u1, v1, d, nx=3, fr="frame"): s.window(u0, v0, u1, v1, d=d, fr=fr, nx=nx, top=0, t=.05)
def pandjara(s, u0, v0, u1, v1, y=-.1, m="trim", n=4):  # решётка-панджара: ромбы и крестовины из бетона
    st = (u1 - u0) / n; k = max(1, round((v1 - v0) / st)); h = (v1 - v0) / k
    for a in range(n):
        for b in range(k):
            x, z = u0 + a * st, v0 + b * h; t = st * .13
            s.b(m, x, z, x + t, z + h, y - .1, y); s.b(m, x + t, z, x + st, z + t, y - .1, y)
            s.romb(m, x + st * .565, z + h * .565, st * .4, h * .4, y - .1, y - .02); s.romb("dark", x + st * .565, z + h * .565, st * .23, h * .23, y - .1, y - .015)
def girih(s, u0, v0, u1, v1, m, y0, y1, st=.8):  # пояс орнамента: восьмиконечные звёзды и ромбы между ними
    n = max(1, round((u1 - u0) / st)); w = (u1 - u0) / n; h = v1 - v0; z = (v0 + v1) / 2; R = min(w, h) * .43
    for i in range(n):
        c = u0 + (i + .5) * w; s.star(m, c, z, R, y0, y1)
        if i: s.romb(m, u0 + i * w, z, w * .1, h * .36, y0, y1)
    s.b(m, u0, v0, u1, v0 + h * .05, y0, y1); s.b(m, u0, v1 - h * .05, u1, v1, y0, y1)
def f12(s):  # панельная девятиэтажка: лоджии вразнобой, лестница за решёткой-панджарой
    base(s, (1.5, 1.46, 1.36), "concrete"); keep(s, "trim", "frame", "metal", "pvc", "blue", "wood"); s.mat("pvc", (.93, .94, .95)); s.mat("blue", (.42, .56, .62)); s.mat("wood", (.42, .3, .2)); H = []; R = random.Random(5)
    for k in range(4):
        v = k * F
        for i in (0, 2):  # лоджии во всю ширину плиты
            u = i * F; H.append((u + .1, v + .14, u + F - .1, v + F - .08)); s.b("conc", u + .1, v + .14, u + F - .1, v + F - .08, -1.3, -1.22); c = R.choice(["wall", "wall", "blue", "pvc", "wood"]); s.b(c, u + .1, v + .14, u + F - .1, v + 1.12, -.1, -.02)
            for j in range(9): s.b("dark", u + .3 + j * .32, v + .2, u + .315 + j * .32, v + 1.08, -.03, -.015)
            s.b("trim", u + .1, v + 1.1, u + F - .1, v + 1.18, -.14, .02); g = R.random()
            if g < .62: glazed(s, u + .1, v + 1.18, u + F - .1, v + F - .08, .06, 3 if g < .4 else 5, "pvc" if g < .45 else "wood")
            else: s.window(u + .45, v + .3, u + 1.5, v + 2.5, d=1.14, nx=0, top=0); s.window(u + 1.7, v + 1.0, u + 2.8, v + 2.5, d=1.14, nx=1, top=0)
        q = (F + .75, v + .85, F + 2.45, v + 2.4); H.append(q); s.window(*q, d=.16, nx=2, top=0); s.b("trim", q[0] - .06, q[1] - .07, q[2] + .06, q[1], 0, .1)
        if R.random() < .5: s.ac(F + 2.42, v + .28)
        u = 3 * F; H.append((u + .7, v + .1, u + F - .7, v + F - .1)); s.b("dark", u + .7, v + .1, u + F - .7, v + F - .1, -.5, -.42); pandjara(s, u + .7, v + .1, u + F - .7, v + F - .1, -.02, "trim", 4)
    s.wall("wall", H, d=1.3)
    for i in range(5): s.b("dark", i * F - .014, 0, i * F + .014, W, 0, .002)
    for k in range(4): s.b("dark", 0, k * F - .014, W, k * F + .014, 0, .002)
def f13(s):  # жёлто-белая сталинка: пилястры, русты, наличники с сандриками, пояс
    base(s); keep(s, "trim", "frame", "metal"); H = []
    for i in range(4):
        u = i * F
        for k in range(4):
            v = k * F; c = u + F / 2; q = (c - .66, v + .7, c + .66, v + 2.65); H.append(q); s.window(*q, d=.26, nx=1, top=.28); s.b("trim", q[0] - .2, q[1], q[0], q[3] + .16, 0, .07); s.b("trim", q[2], q[1], q[2] + .2, q[3] + .16, 0, .07); s.b("trim", q[0], q[3], q[2], q[3] + .16, 0, .07); s.b("trim", q[0] - .26, q[1] - .13, q[2] + .26, q[1], 0, .18)
            if k % 2 == 0:
                s.p("trim", [(c - 1.05, q[3] + .16), (c + 1.05, q[3] + .16), (c + 1.05, q[3] + .22), (c, q[3] + .5), (c - 1.05, q[3] + .22)], 0, .2)
            else: s.b("trim", q[0] - .3, q[3] + .16, q[2] + .3, q[3] + .27, 0, .2); s.b("trim", c - .5, v + .1, c + .5, v + .42, 0, .03)
        s.b("trim", u - .3, 0, u + .3, W, 0, .16); s.b("trim", u - .2, 0, u + .2, W, .16, .2)
        for v in (2 * F, W): s.b("trim", u - .42, v - .62, u + .42, v - .2, 0, .24); s.b("trim", u - .36, v - .74, u + .36, v - .62, 0, .2)
    s.wall("wall", H)
    for v in (0, 2 * F, W): s.b("trim", 0, v - .2, W, v + .1, 0, .3); s.b("trim", 0, v + .1, W, v + .2, 0, .4)
def f14(s):  # новостройка: белый и графит, панорамные лоджии, корзины для кондиционеров
    base(s, (.9, .9, .89)); s.mat("graph", (.16, .17, .185)); s.mat("frame", (.12, .125, .13)); s.mat("wood", (.5, .33, .2), "plaster"); keep(s, "graph", "frame", "wood", "metal"); H = []
    for i in range(4):
        for k in range(4):
            u, v = i * F, k * F
            if i in (1, 2): q = (u + (.35 if i == 1 else .05), v + .12, u + F - (.05 if i == 1 else .35), v + F - .25); H.append(q); s.window(*q, d=.12, nx=2, top=.0, t=.06); s.b("frame", q[0], v + 1.05, q[2], v + 1.12, -.12, -.03)
            else: q = (u + .8, v + .45, u + 2.4, v + 2.75); H.append(q); s.window(*q, d=.25, nx=1, top=0); e = q[2] if i == 0 else q[0] - .62; s.b("graph", e, v + .45, e + .62, v + 2.75, 0, .03)
            if i == 3:
                for j in range(6): s.b("graph", u + 2.45, v + .5 + j * .11, u + 3.1, v + .555 + j * .11, .02, .3)
                s.b("dark", u + 2.47, v + .5, u + 3.08, v + 1.12, 0, .1)
    s.wall("wall", H)
    for k in range(4): s.b("graph", F + .1, k * F - .25, 3 * F - .1, k * F + .12, -.1, .1)
    for u in (F + .1, 3 * F - .1): s.b("graph", u - .14, 0, u + .14, W, 0, .16)
    s.b("wood", 0, 0, .22, W, 0, .06); s.b("wood", W - .22, 0, W, W, 0, .06)
def f15(s):  # новостройка «восточная»: травертин, стрельчатые проёмы, пояса орнамента
    base(s, (.88, .8, .66), "stone"); s.mat("cream", (.93, .9, .83), "plaster", bump=.1); s.mat("turq", (.1, .42, .45)); s.mat("frame", (.32, .2, .12)); s.mat("rail", (.24, .16, .1)); keep(s, "cream", "turq", "frame", "metal", "rail"); H = []
    for i in range(4):
        for k in range(4):
            u, v = i * F, k * F; q = (u + .62, v + .15, u + F - .62, v + 2.75) if i % 2 == 0 else (u + .8, v + .6, u + F - .8, v + 2.7); H.append(q); s.window(*q, d=.3, nx=1, top=.36, t=.07); s.arch("cream", q[0], q[2], q[3] - .8, q[3], -.22, .03); s.b("cream", q[0] - .16, q[1], q[0], q[3] + .16, 0, .07); s.b("cream", q[2], q[1], q[2] + .16, q[3] + .16, 0, .07); s.b("cream", q[0], q[3], q[2], q[3] + .16, 0, .07)
            if i % 2 == 0:
                s.b("cream", u + .35, v - .02, u + F - .35, v + .13, 0, .7)
                for j in range(14): x = u + .42 + j * .178; s.b("rail", x, v + .13, x + .04, v + 1.05, .62, .66)
                s.b("rail", u + .38, v + 1.05, u + F - .38, v + 1.11, .58, .7)
            else: s.b("cream", q[0] - .22, q[1] - .12, q[2] + .22, q[1], 0, .16)
        s.b("cream", u - .2, 0, u + .2, W, 0, .1)
    for k in (0, 2): v = k * F; s.b("turq", 0, v - .27, W, v - .0, 0, .05); girih(s, 0, v - .27, W, v, "cream", .05, .07, .4)
    s.wall("wall", H, d=.4)
def f16(s):  # офис: зеркальное стекло со светлыми поясами и рёбрами
    base(s, (.8, .82, .84)); s.mat("fin", (.78, .8, .82)); s.mat("span", (.17, .26, .33)); keep(s, "fin", "metal")
    for k in range(4):
        v = k * F; s.b("glass", 0, v + .5, W, v + F - .35, -.12, 0); s.b("span", 0, v + 1.0, W, v + 1.04, 0, .03); s.b("wall", 0, v - .35, W, v + .5, -.1, .14)
    for i in range(12): u = i * W / 12; s.b("fin" if i % 3 == 0 else "span", u - (.09 if i % 3 == 0 else .025), 0, u + (.09 if i % 3 == 0 else .025), W, 0, .34 if i % 3 == 0 else .05)
def f17(s):  # школа, больница, контора: широкие окна лентой, цветные простенки
    base(s, (.88, .86, .8)); s.mat("ins", (.93, .92, .88), "plaster", bump=.1); keep(s, "trim", "frame", "metal"); H = []
    for i in range(4):
        for k in range(4):
            u, v = i * F, k * F; q = (u + .42, v + .85, u + F - .42, v + 2.75); H.append(q); s.window(*q, d=.18, nx=2, top=.3); s.b("trim", q[0] - .08, q[1] - .1, q[2] + .08, q[1], 0, .14); s.b("ins", u + .42, v + .1, u + F - .42, v + .7, 0, .04)
            if (i * 3 + k * 5) % 11 == 0: s.ac(u + 1.2, v + .1)
        s.b("trim", u - .17, 0, u + .17, W, 0, .22)
    s.wall("wall", H)
    for k in range(4): s.b("trim", 0, k * F - .12, W, k * F + .05, 0, .06)
def f18(s):  # торец панельного дома: швы, заделка, утеплённые квартиры, редкие окна
    base(s, (1.45, 1.41, 1.32), "concrete"); s.mat("ins", (.95, .94, .9), "plaster", bump=.1); s.mat("seam", (.34, .33, .31)); s.mat("patch", (.72, .71, .68), "plaster"); keep(s, "frame", "metal"); H = []; R = random.Random(8)
    for k in range(4):
        q = (2 * F + 1.05, k * F + 1.0, 2 * F + 2.15, k * F + 2.4); H.append(q); s.window(*q, d=.16, nx=1, top=0); s.b("trim", q[0] - .06, q[1] - .07, q[2] + .06, q[1], 0, .09)
    s.wall("wall", H)
    for a, k, n in ((0, 1, 2), (3, 2, 1)): s.b("ins", a * F + .03, k * F + .03, (a + n) * F - .03, (k + 1) * F - .03, 0, .06)
    for i in range(5): s.b("seam", i * F - .035, 0, i * F + .035, W, 0, .008)
    for k in range(5): s.b("seam", 0, k * F - .035, W, k * F + .035, 0, .008)
    for _ in range(9): i, k = R.randrange(4), R.randrange(4); z = k * F + R.random() * 2; s.b("patch", i * F - .11, z, i * F + .11, z + .8, 0, .012)
def f6(s):  # частный дом: четыре вида окон, по этажу на вид
    base(s, (.9, .88, .82)); s.mat("pvc", (.95, .95, .95)); s.mat("wood", (.36, .22, .13)); s.mat("stone", (.8, .72, .6), "stone"); keep(s, "pvc", "wood", "stone", "metal", "frame"); H = []
    for i in range(4):
        u = i * F + F / 2
        q = (u - .75, .9, u + .75, 2.35); H.append(q); s.window(*q, d=.18, fr="pvc", nx=1, top=0); s.b("trim", q[0] - .1, q[1] - .08, q[2] + .1, q[1], 0, .12)
        v = F; q = (u - .7, v + .85, u + .7, v + 2.3); H.append(q); s.window(*q, d=.18, fr="wood", nx=1, top=.3)
        for a, b, c, e in ((q[0] - .14, q[1] - .1, q[0], q[3] + .14), (q[2], q[1] - .1, q[2] + .14, q[3] + .14), (q[0] - .2, q[3], q[2] + .2, q[3] + .16), (q[0] - .2, q[1] - .1, q[2] + .2, q[1])): s.b("wood", a, b, c, e, 0, .07)
        for j in range(5): x = q[0] + .14 + j * .28; s.b("metal", x, q[1], x + .025, q[3], -.04, -.01)
        v = 2 * F; q = (u - 1.15, v + .6, u + 1.15, v + 2.5); H.append(q); s.window(*q, d=.2, fr="wood" if i % 2 else "pvc", nx=2, top=0)
        for a, b, c, e in ((q[0] - .2, q[1], q[0], q[3] + .2), (q[2], q[1], q[2] + .2, q[3] + .2), (q[0], q[3], q[2], q[3] + .2), (q[0] - .25, q[1] - .14, q[2] + .25, q[1])): s.b("stone", a, b, c, e, 0, .08)
        v = 3 * F; q = (u - .55, v + .95, u + .55, v + 2.2); H.append(q); s.window(*q, d=.16, fr="wood", nx=1, top=0); s.b("trim", q[0] - .14, q[3], q[2] + .14, q[3] + .12, 0, .05); s.b("trim", q[0] - .14, q[1] - .1, q[2] + .14, q[1], 0, .1)
    s.wall("wall", H)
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
    if kind == 6:  # аптека, банк, магазин в новом доме: стекло от пола и светлый короб вывески
        s.b("glass", .3, v + .12, W - .3, v + 2.95, -.2, -.1); s.b("stone", 0, v, .3, v + H, -.2, .05); s.b("stone", W - .3, v, W, v + H, -.2, .05); s.b("stone", 0, v, W, v + .12, -.2, .05); s.b("pvc", 0, v + 2.95, W, v + 3.95, -.2, .22); s.b("frame", 0, v + 2.9, W, v + 2.97, 0, .24)
        for i in range(9): u = .3 + i * (W - .6) / 8; s.b("frame", u - .03, v + .12, u + .03, v + 2.95, -.1, -.02)
        s.b("frame", 5.0, v + .12, 5.09, v + 2.5, -.1, .03); s.b("frame", 7.7, v + .12, 7.79, v + 2.5, -.1, .03); s.b("frame", 5.0, v + 2.42, 7.79, v + 2.5, -.1, .03); s.b("metal", 6.3, v + .9, 6.34, v + 1.7, 0, .06); s.b("metal", 6.46, v + .9, 6.5, v + 1.7, 0, .06)
    if kind == 7:  # чайхана: резные колонны, стрельчатые проёмы, орнамент
        h = [(i * F + .32, v + .1, i * F + F - .32, v + 3.05) for i in range(4)]; s.wall("cream", h, v0=v, v1=v + H)
        for i, a in enumerate(h): s.window(*a, nx=2, top=.3, d=.4, fr="wood"); s.arch("wood", a[0], a[2], v + 2.2, v + 3.05, -.3, -.02); s.b("turq", a[0], v + .1, a[2], v + .75, -.36, -.2); girih(s, a[0], v + .16, a[2], v + .7, "cream", -.2, -.17, .55)
        for i in range(5): u = i * F; s.b("wood", u - .1, v + .3, u + .1, v + 3.0, 0, .22); s.b("wood", u - .17, v, u + .17, v + .32, 0, .3); s.p("wood", [(u - .1, v + 2.7), (u + .1, v + 2.7), (u + .34, v + 3.18), (u - .34, v + 3.18)], 0, .28)
        s.b("turq", 0, v + 3.2, W, v + 4.0, 0, .08); girih(s, 0, v + 3.22, W, v + 3.98, "cream", .08, .11, .8)
    if kind in (10, 11):  # первый этаж жилого дома: 10 с подъездом, 11 только окна в решётках
        d = [(5.35, v + .3, 7.45, v + 3.0)] if kind == 10 else []; w = [(a, v + 1.5, a + 1.5, v + 3.0) for a in ((.85, 3.0, 8.3, 10.45) if kind == 10 else (.85, 4.05, 7.25, 10.45))]; s.wall("wall", d + w, v0=v, v1=v + H); s.b("conc", 0, v, W if kind == 11 else 5.35, v + .75, 0, .07)
        if kind == 10: s.b("conc", 7.45, v, W, v + .75, 0, .07)
        for a in w:
            s.window(*a, d=.17, nx=1, top=0, fr="pvc"); s.b("trim", a[0] - .06, a[1] - .07, a[2] + .06, a[1], 0, .1)
            for j in range(8): x = a[0] + .06 + j * .195; s.b("dark", x, a[1] - .02, x + .02, a[3] + .02, .02, .05)
            for z in (0, .5, 1.0): s.b("dark", a[0], a[1] + z, a[2], a[1] + z + .025, .02, .05); s.b("dark", a[0], a[3] - .03, a[2], a[3], .02, .05)
        for x in (1.4, 3.6, 8.9, 11.0): s.b("dark", x, v + .3, x + .5, v + .55, .05, .072)
        if kind == 10:
            s.b("wood", 5.35, v + .3, 7.45, v + 3.0, -.3, -.24); s.b("steel", 5.75, v + .3, 7.05, v + 2.5, -.24, -.18); s.b("dark", 6.38, v + .3, 6.41, v + 2.5, -.19, -.175); s.b("metal", 6.46, v + 1.3, 6.52, v + 1.6, -.18, -.12); s.b("glass", 5.5, v + 2.58, 7.3, v + 2.92, -.25, -.2); s.b("metal", 7.5, v + 1.55, 7.75, v + 1.95, 0, .04); s.b("conc", 5.35, v, 7.45, v + .3, -.3, .3); s.b("blue", 4.55, v + 2.0, 5.1, v + 2.35, 0, .02)
            for j in range(3): s.b("steel", 5.85, v + .5 + j * .66, 6.3, v + 1.0 + j * .66, -.18, -.165); s.b("steel", 6.5, v + .5 + j * .66, 6.95, v + 1.0 + j * .66, -.18, -.165)
    if kind == 12:  # вестибюль новостройки: камень, стеклянная дверь, узкие окна
        h = [(5.0, v + .1, 7.8, v + 3.1), (1.0, v + .9, 1.9, v + 3.2), (2.7, v + .9, 3.6, v + 3.2), (9.2, v + .9, 10.1, v + 3.2), (10.9, v + .9, 11.8, v + 3.2)]; s.wall("stone", h, v0=v, v1=v + H); s.window(*h[0], d=.3, nx=3, top=.25, fr="steel")
        for a in h[1:]: s.window(*a, d=.2, nx=0, top=0, fr="steel")
        s.b("woodp", 4.0, v, 5.0, v + 3.9, 0, .1); s.b("woodp", 7.8, v, 8.8, v + 3.9, 0, .1); s.b("woodp", 5.0, v + 3.1, 7.8, v + 3.9, -.1, .1)
    if kind == 13:  # вход школы, больницы, учреждения: двери в три створки между окнами
        h = [(4.3, v + .2, 8.5, v + 3.3), (.45, v + 1.05, 3.6, v + 3.1), (9.2, v + 1.05, 12.35, v + 3.1)]; s.wall("wall", h, v0=v, v1=v + H); s.window(*h[0], d=.35, nx=5, top=.24, fr="pvc")
        for a in h[1:]: s.window(*a, d=.18, nx=3, top=.3, fr="pvc")
        for u in (4.0, 8.5): s.b("trim", u, v, u + .3, v + 3.6, 0, .25)
        s.b("trim", 3.8, v + 3.3, 9.0, v + 3.7, 0, .3); s.b("conc", 0, v, W, v + .55, 0, .06); s.b("conc", 4.0, v, 8.8, v + .2, 0, .3)
    if kind == 14:  # гаражи: четыре ворот
        for i in range(4):
            u = i * F; m = ("gr", "steel", "blue", "gr")[i]; s.b(m, u + .3, v + .05, u + F - .3, v + 2.65, -.1, -.04); s.b("dark", u + F / 2 - .012, v + .05, u + F / 2 + .012, v + 2.65, -.04, -.03)
            for z in (.7, 1.4, 2.1): s.b(m, u + .34, v + z, u + F - .34, v + z + .06, -.04, -.01)
            s.b("metal", u + F / 2 + .1, v + 1.2, u + F / 2 + .2, v + 1.4, -.04, .0)
        s.wall("brick", [(i * F + .3, v + .05, i * F + F - .3, v + 2.65) for i in range(4)], v0=v, v1=v + H)
    if kind == 15:  # торговый ряд: лавки, половина под роллетами, товар на прилавке
        cs = ("red", "gold", "gr", "turq", "blue", "pvc")
        for i in range(6):
            a, b = i * W / 6 + .08, (i + 1) * W / 6 - .08; s.b("trim", i * W / 6 - .08, v, i * W / 6 + .08, v + 3.2, -.2, .06)
            if i in (1, 4):
                for j in range(24): s.b("metal", a, v + .05 + j * .11, b, v + .145 + j * .11, -.1, -.04)
                s.b("metal", a, v + .0, b, v + 2.75, -.14, -.09)
            else:
                s.b("dark", a, v, b, v + 2.75, -1.6, -1.5); s.b("wood", a, v, b, v + .8, -.3, -.06)
                for j in range(5): u = a + .06 + j * (b - a - .1) / 5; s.b(cs[(i + j) % 6], u, v + .8, u + (b - a - .1) / 5 - .05, v + 1.02 + (j * 7 % 3) * .05, -.5, -.1); s.b(cs[(i * 2 + j) % 6], u, v + 1.6, u + (b - a - .1) / 5 - .08, v + 2.1 + (j * 5 % 3) * .1, -1.3, -1.1)
            s.b(cs[i], a - .06, v + 2.75, b + .06, v + 3.05, -.1, .5)
        s.b("pvc", 0, v + 3.1, W, v + H, -.2, .1)
    if kind == 16:  # глухая стена двора с воротами-дарвоза: три пары ворот
        g = [(k * W / 3 + .55, v, k * W / 3 + W / 3 - .55, v + 2.95) for k in range(3)]; s.wall("wall", g, v0=v, v1=v + H)
        for k, a in enumerate(g):
            m, o = (("gr", "gold"), ("wood", "gold"), ("steel", "metal"))[k]; c = (a[0] + a[2]) / 2; s.b(m, a[0], a[1], a[2], a[3], -.12, -.05); s.b("dark", c - .015, a[1], c + .015, a[3], -.05, -.04)
            for sd in (-1, 1):
                x0, x1 = sorted((c + sd * .08, c + sd * (a[2] - c - .08))); xm = (x0 + x1) / 2
                for z0, z1 in ((.12, .95), (1.1, 2.2), (2.32, 2.85)):
                    for p in ((x0, z0, x1, z0 + .05), (x0, z1 - .05, x1, z1), (x0, z0, x0 + .05, z1), (x1 - .05, z0, x1, z1)): s.b(o, p[0], v + p[1], p[2], v + p[3], -.05, -.02)
                for z, q in ((.53, .3), (1.65, .42), (2.58, .2)):
                    s.romb(o, xm, v + z, q * 1.15, q, -.05, -.028); s.romb(m, xm, v + z, q * .92, q * .8, -.05, -.018); s.star(o, xm, v + z, q * .5, -.05, -.01); s.star(m, xm, v + z, q * .24, -.05, -.003)
            s.b("trim", a[0] - .3, v, a[0], v + 3.15, 0, .16); s.b("trim", a[2], v, a[2] + .3, v + 3.15, 0, .16); s.b("trim", a[0] - .38, v + 3.15, a[2] + .38, v + 3.4, -.1, .22)
    if kind == 17:  # глухая стена двора: цоколь под камень, филёнки, верх плиткой
        s.wall("wall", [], v0=v, v1=v + H); s.b("stone", 0, v, W, v + .7, 0, .07); s.b("trim", 0, v + .7, W, v + .76, 0, .1)
        for i in range(5): s.b("trim", i * F - .2, v, i * F + .2, v + H, 0, .1)
        for i in range(4): s.b("cream", i * F + .5, v + 1.15, i * F + F - .5, v + 3.4, 0, .025); girih(s, i * F + .6, v + 3.0, i * F + F - .6, v + 3.36, "wall", .02, .04, .5)
    if kind == 18:  # айван: навес на резных столбах, за ним окна и дверь
        s.b("cream", 0, v, W, v + H, -1.7, -1.6); s.b("wall", 0, v, W, v + .35, -1.7, 0); s.b("wall", 0, v + 3.0, W, v + H, -1.7, 0)
        for i in range(4):
            u = i * F; s.window(u + .7, v + .45 if i == 1 else v + 1.0, u + 2.5, v + 2.6, d=1.54, fr="wood", nx=1, top=.25)
            if i == 1: s.b("wood", u + .95, v + .4, u + 2.2, v + 2.6, -1.58, -1.46)
        for i in range(5): u = i * F; s.b("wood", u - .09, v + .35, u + .09, v + 3.0, -.24, -.06); s.b("wood", u - .16, v + .35, u + .16, v + .7, -.3, -.0); s.p("wood", [(u - .1, v + 2.45), (u + .1, v + 2.45), (u + .5, v + 2.92), (u - .5, v + 2.92)], -.24, -.06)
        s.b("wood", 0, v + 2.92, W, v + 3.1, -.3, .02)
        for i in range(4):
            u = i * F
            if i == 1: continue
            s.b("wood", u + .1, v + 1.0, u + F - .1, v + 1.07, -.18, -.1)
            for j in range(13): x = u + .2 + j * .232; s.b("wood", x, v + .35, x + .05, v + 1.0, -.17, -.12)
    s.b("trim", 0, v + H - .16, W, v + H + .02, 0, .22)
def shops(a, dye=False):  # dye — цвет дома красит стену, но не двери и рамы
    def f(s):
        base(s, (.86, .83, .77)); s.mat("stone", (.85, .83, .79), "granite"); s.mat("wood", (.2, .15, .12) if not dye else (.34, .2, .12), "plaster"); s.mat("brick", (.42, .22, .16), brick=(.5, .29, .2)); s.mat("red", (.5, .07, .06)); s.mat("frame", (.13, .13, .135))
        s.mat("pvc", (.92, .93, .94)); s.mat("cream", (.92, .88, .79), "plaster", bump=.1); s.mat("turq", (.07, .36, .4)); s.mat("steel", (.27, .3, .33)); s.mat("blue", (.1, .2, .42)); s.mat("gr", (.06, .24, .14)); s.mat("gold", (.62, .45, .14)); s.mat("woodp", (.45, .29, .17), "plaster")
        if dye: keep(s, *[m for m in s.m if m not in ("wall", "conc", "glass")])
        for i, k in enumerate(a): shop(s, i * W / 3, k)
    return f
ALL = [f0, f1, f2, f3, f4, f5, f6, f7, shops((0, 1, 2)), shops((3, 6, 7)), None, None, f12, f13, f14, f15, f16, f17, f18, shops((10, 11, 12), True), shops((13, 14, 15), True), shops((16, 17, 18), True)]
NEW = [6, 9, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); DATA = 'data' in sys.argv; ids = [int(a) for a in sys.argv[3:] if a != 'data'] or [i for i, f in enumerate(ALL) if f]
    for i in ids: s = Scene(); ALL[i](s); s.render(OUT / f"{chr(110) if DATA else chr(102)}{i}"); print("готов", i, flush=True)
