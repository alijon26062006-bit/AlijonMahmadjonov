"""Набор деталей для знаменитых зданий (Blender как модуль Python: pip install bpy).

Оси модели: x — вдоль главного фасада, -y — к зрителю (главный вход), z — вверх, метры.
Каждая деталь кладётся в сетку своего материала; в конце всё здание — несколько сеток и один файл GLB.
"""
import math, bpy, bmesh
from mathutils import Matrix, Vector

PI = math.pi


def srgb(h):
    h = h.lstrip('#'); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1,)


class Build:
    def __init__(self, name):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.name, self.bm, self.mat, self.M = name, {}, {}, Matrix.Identity(4)

    def material(self, key, color, rough=0.8, metal=0.0, glow=None, power=1.0):
        m = bpy.data.materials.new(key); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']
        b.inputs['Base Color'].default_value = srgb(color); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
        if glow: b.inputs['Emission Color'].default_value = srgb(glow); b.inputs['Emission Strength'].default_value = power
        m.use_backface_culling = True; self.mat[key] = m; self.bm[key] = bmesh.new()

    def put(self, key, verts, faces, smooth=False):
        bm = self.bm[key]; vs = [bm.verts.new(self.M @ Vector(v)) for v in verts]
        for f in faces:
            try: bm.faces.new([vs[i] for i in f]).smooth = smooth
            except ValueError: pass

    # --- простые тела ---
    def box(self, key, x, y, z, w, d, h, rot=0, taper=1.0, bottom=False):
        """Центр основания (x, y, z), размеры по x, y, z; taper сужает верх."""
        c, s = math.cos(rot), math.sin(rot); v = []
        for zz, k in ((0, 1), (h, taper)):
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p, q = a * w / 2 * k, b * d / 2 * k; v.append((x + p * c - q * s, y + p * s + q * c, z + zz))
        f = [(4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        self.put(key, v, f + ([(3, 2, 1, 0)] if bottom else []))

    def prism(self, key, pts, z, h, top=True, bottom=False):
        """Стены по контуру pts (против часовой стрелки, если смотреть сверху) и крыша."""
        a = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1]))
        if a < 0: pts = pts[::-1]
        n = len(pts); v = [(x, y, z) for x, y in pts] + [(x, y, z + h) for x, y in pts]
        f = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        if top: f.append(tuple(range(n, 2 * n)))
        if bottom: f.append(tuple(range(n - 1, -1, -1)))
        self.put(key, v, f)

    def lathe(self, key, x, y, prof, seg=24, a0=0, a1=2 * PI, smooth=True, flute=0, sx=1, sy=1):
        """Тело вращения; prof — [(радиус, высота)] снизу вверх. flute — глубина каннелюр/рёбер."""
        full = abs(a1 - a0 - 2 * PI) < 1e-6; n = seg if full else seg + 1; v = []
        for r, z in prof:
            for i in range(n):
                a = a0 + (a1 - a0) * i / seg; k = 1 - (flute if i % 2 else 0); v.append((x + math.cos(a) * r * k * sx, y + math.sin(a) * r * k * sy, z))
        f = []
        for j in range(len(prof) - 1):
            for i in range(seg if not full else n):
                a, b = j * n + i, j * n + (i + 1) % n; c, d = b + n, a + n
                if prof[j][0] < 1e-6: f.append((a, c, d))
                elif prof[j + 1][0] < 1e-6: f.append((a, b, c))
                else: f.append((a, b, c, d))
        self.put(key, v, f, smooth)

    # --- архитектура ---
    def column(self, key, x, y, z, h, r, seg=14, cap=None, flute=0.06):
        cap = cap or key; b = r * 0.9
        self.box(cap, x, y, z, r * 2.8, r * 2.8, b * 0.5); self.lathe(cap, x, y, [(r * 1.32, z + b * 0.5), (r * 1.32, z + b * 0.9), (r * 1.02, z + b * 1.3)], seg)
        self.lathe(key, x, y, [(r, z + b * 1.3), (r * 0.98, z + h * 0.4), (r * 0.84, z + h - b * 1.7)], seg * 2 if flute else seg, flute=flute)
        self.lathe(cap, x, y, [(r * 0.86, z + h - b * 1.7), (r * 0.98, z + h - b * 1.4), (r * 1.3, z + h - b * 0.6)], seg); self.box(cap, x, y, z + h - b * 0.6, r * 2.9, r * 2.9, b * 0.6)

    def dome(self, key, x, y, z, r, h, seg=32, rings=9, rib=None, ribs=16, point=0.0, bulge=0.0):
        """Купол; point — заострение вершины, bulge — «луковица» у основания."""
        prof = []
        for i in range(rings + 1):
            t = i / rings; a = t * PI / 2; rr = math.cos(a) ** (1 - 0.25 * point) * (1 + bulge * math.sin(min(1, t * 2.2) * PI)); prof.append((r * rr if i < rings else 0, z + h * (math.sin(a) * (1 - point * 0.22) + point * 0.22 * t ** 3)))
        self.lathe(key, x, y, prof, seg)
        if rib:
            for k in range(ribs):
                a = 2 * PI * k / ribs; c, s = math.cos(a), math.sin(a); w = r * 0.022; v, f = [], []
                for (rr, zz) in prof[:-1]:
                    o = rr + r * 0.018
                    for q in (-w, w): v.append((x + c * o - s * q, y + s * o + c * q, zz))
                for j in range(len(prof) - 2): f.append((2 * j, 2 * j + 1, 2 * j + 3, 2 * j + 2))
                self.put(rib, v, f)

    def finial(self, key, x, y, z, h):
        r = h * 0.07; self.lathe(key, x, y, [(r * 1.6, z), (r * 0.5, z + h * 0.18), (r * 1.5, z + h * 0.32), (r * 0.4, z + h * 0.46), (r, z + h * 0.56), (r * 0.25, z + h * 0.66), (0, z + h)], 10)

    @staticmethod
    def arc(w, h, spring, kind='point', n=10):
        """Контур проёма: низ слева → верх → низ справа. kind: round, point (стрельчатая), flat."""
        a = w / 2
        if kind == 'flat': return [(-a, 0), (-a, h), (a, h), (a, 0)]
        L = []
        for i in range(n + 1):
            t = i / n
            if kind == 'round': p = (-a * math.cos(t * PI / 2), spring + (h - spring) * math.sin(t * PI / 2))
            else: p = (-a * (1 - t ** 1.7) if t < 1 else 0.0, spring + (h - spring) * (1 - (1 - t) ** 1.9) ** 0.9)
            L.append(p)
        return [(-a, 0)] + L + [(-x, z) for x, z in L[-2::-1]] + [(a, 0)]

    def opening(self, wall, inner, w, h, depth, spring=None, kind='point', W=None, H=None, frame=None, fw=0.25):
        """Прямоугольный кусок стены W×H в плоскости y=0 с проёмом и нишей глубиной depth; дно ниши — материал inner."""
        W, H = W or w * 1.3, H or h * 1.15; P = self.arc(w, h, h * 0.62 if spring is None else spring, kind); n = len(P); top = [i for i in range(1, n - 1)]
        v = [(x, 0, z) for x, z in P]; f = []
        o = [(-W / 2, 0, 0)] + [(max(-W / 2, min(W / 2, (P[i][0] / (w / 2)) * W / 2)), 0, H) if i not in (1, n - 2) else ((-W / 2 if i == 1 else W / 2), 0, H) for i in top] + [(W / 2, 0, 0)]
        for i in range(n - 1): f.append((i, n + i, n + i + 1, i + 1))
        self.put(wall, v + o, [q[::-1] for q in f])
        v = [(x, 0, z) for x, z in P] + [(x, depth, z) for x, z in P]; self.put(wall, v, [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)])
        self.put(inner, [(x, depth, z) for x, z in P], [tuple(range(n))[::-1]])
        if frame:
            k = [((x * (1 + 2 * fw / w)), z if i in (0, n - 1) else z + fw) for i, (x, z) in enumerate(P)]
            v = [(x, -0.12, z) for x, z in P] + [(x, -0.12, z) for x, z in k] + [(x, 0, z) for x, z in k] + [(x, 0.05, z) for x, z in P]
            self.put(frame, v, [(i, i + 1, n + i + 1, n + i)[::-1] if False else (n + i, i, i + 1, n + i + 1)[::-1] for i in range(n - 1)] + [(2 * n + i, n + i, n + i + 1, 2 * n + i + 1)[::-1] for i in range(n - 1)] + [(3 * n + i, 3 * n + i + 1, i + 1, i) for i in range(n - 1)])

    def window(self, glass, frame, x, y, z, w, h, rot=0, bars=(1, 1), kind='flat', sill=True, t=0.14):
        """Окно, наложенное на стену: стекло и выступающая рама."""
        with self.at(x, y, z, rot):
            P = self.arc(w, h, h * 0.7, kind, 6); self.put(glass, [(a, -0.04, b) for a, b in P], [tuple(range(len(P)))[::-1]])
            n = len(P); k = [(a * (1 + 2 * t / w), b + (0 if i in (0, n - 1) else t)) for i, (a, b) in enumerate(P)]
            v = [(a, -0.16, b) for a, b in P] + [(a, -0.16, b) for a, b in k] + [(a, 0, b) for a, b in k]
            self.put(frame, v, [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)] + [(n + i, n + i + 1, 2 * n + i + 1, 2 * n + i) for i in range(n - 1)])
            for i in range(1, bars[0] + 1): self.box(frame, -w / 2 + w * i / (bars[0] + 1), -0.08, 0, t * 0.6, 0.08, h * (0.98 if kind == 'flat' else 0.9))
            for i in range(1, bars[1] + 1): self.box(frame, 0, -0.08, h * i / (bars[1] + 1), w, 0.08, t * 0.6, bottom=True)
            if sill: self.box(frame, 0, -0.12, -t, w + 4 * t, 0.36, t, bottom=True)

    def cornice(self, key, pts, z, steps):
        """Карниз по контуру: steps — [(вынос, высота)]."""
        for out, h in steps: self.prism(key, offset(pts, out), z, h, bottom=True); z += h
        return z

    def text(self, key, s, x, y, z, size, depth=0.25, width=None):
        """Объёмная надпись в плоскости фасада, по центру x."""
        cu = bpy.data.curves.new('t', 'FONT'); cu.body = s; cu.size = size; cu.extrude = depth / 2; cu.align_x = 'CENTER'; cu.resolution_u = 2; o = bpy.data.objects.new('t', cu); bpy.context.scene.collection.objects.link(o)
        dg = bpy.context.evaluated_depsgraph_get(); me = bpy.data.meshes.new_from_object(o.evaluated_get(dg)); k = 1.0
        if width: xs = [v.co.x for v in me.vertices]; k = width / (max(xs) - min(xs))
        self.put(key, [(x + v.co.x * k, y - v.co.z, z + v.co.y * (k if width else 1)) for v in me.vertices], [tuple(p.vertices) for p in me.polygons]); bpy.data.objects.remove(o)

    def lattice(self, key, x, y, z, w, h, cell, bar=0.16, depth=0.12):
        """Резная решётка (панджара): восьмиконечные звёзды в квадратах."""
        nx, nz = max(1, round(w / cell)), max(1, round(h / cell)); cx, cz = w / nx, h / nz; v, f = [], []
        def seg(a, b):
            dx, dz = b[0] - a[0], b[1] - a[1]; l = math.hypot(dx, dz) or 1; px, pz = -dz / l * bar / 2, dx / l * bar / 2; i = len(v)
            for q in (a, b):
                v.extend([(x + q[0] + px, y - depth, z + q[1] + pz), (x + q[0] - px, y - depth, z + q[1] - pz)])
            f.append((i, i + 1, i + 3, i + 2))
        for i in range(nx):
            for j in range(nz):
                ox, oz = -w / 2 + (i + 0.5) * cx, (j + 0.5) * cz; r = min(cx, cz) * 0.5
                P = [(ox + math.cos(k * PI / 4 + PI / 8) * r * 0.72, oz + math.sin(k * PI / 4 + PI / 8) * r * 0.72) for k in range(8)]
                for k in range(8): seg(P[k], P[(k + 1) % 8])
                for a, b in (((ox - cx / 2, oz), (ox - r * 0.66, oz)), ((ox + r * 0.66, oz), (ox + cx / 2, oz)), ((ox, oz - cz / 2), (ox, oz - r * 0.66)), ((ox, oz + r * 0.66), (ox, oz + cz / 2))): seg(a, b)
        self.put(key, v, f)

    def statue(self, key, path, x, y, z, h, rot=0):
        """Готовая фигура (GLB с текстурой): высота h, лицом к -y; узор текстуры переносится в яркость вершин."""
        old = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=path); new = [o for o in bpy.data.objects if o not in old]; bm = self.bm[key]; lum = bm.verts.layers.float.get('lum') or bm.verts.layers.float.new('lum'); P = []
        for o in new:
            if o.type != 'MESH': continue
            me = o.data; im = next(n.image for n in me.materials[0].node_tree.nodes if n.type == 'TEX_IMAGE' and n.image and n.image.colorspace_settings.name == 'sRGB'); W, H = im.size; px = list(im.pixels) if W <= 512 else None
            if px is None: im.scale(512, 512); W = H = 512; px = list(im.pixels)
            uv = me.uv_layers.active.data; L = [0.0] * len(me.vertices)
            for lp in me.loops: u, v = uv[lp.index].uv; i = (min(H - 1, int(v % 1 * H)) * W + min(W - 1, int(u % 1 * W))) * 4; L[lp.vertex_index] = 0.3 * px[i] + 0.59 * px[i + 1] + 0.11 * px[i + 2]
            P.append(([o.matrix_world @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons], L))
        A = [v for q in P for v in q[0]]; lo = [min(v[i] for v in A) for i in range(3)]; hi = [max(v[i] for v in A) for i in range(3)]; s = h / (hi[2] - lo[2]); cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2; M = sum(sum(q[2]) for q in P) / len(A)
        with self.at(x, y, z, rot):
            for V, F, L in P:
                vs = [];
                for v, l in zip(V, L): w = bm.verts.new(self.M @ Vector(((v.x - cx) * s, (v.y - cy) * s, (v.z - lo[2]) * s))); w[lum] = max(0.45, min(1.35, 1 + (l / M - 1) * 0.9)); vs.append(w)
                for f in F:
                    try: bm.faces.new([vs[i] for i in f]).smooth = True
                    except ValueError: pass
        for o in new: bpy.data.objects.remove(o)

    def stairs(self, key, x, y, z, w, n, step=0.35, rise=0.16):
        for i in range(n): self.box(key, x, y - step * (n - i) / 2, z + rise * i, w + (n - i) * step * 0.6, step * (n - i), rise)

    def at(self, x, y, z=0, rot=0, scale=1):
        b = self
        class Ctx:
            def __enter__(s): s.o = b.M; b.M = b.M @ Matrix.Translation((x, y, z)) @ Matrix.Rotation(rot, 4, 'Z') @ Matrix.Scale(scale, 4)
            def __exit__(s, *a): b.M = s.o
        return Ctx()

    def wall_rows(self, pts, fn, skip=()):
        """Обходит стены контура: fn(длина) вызывается в осях стены (x вдоль, -y наружу)."""
        a = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1]))
        if a < 0: pts = pts[::-1]
        for i, (p, q) in enumerate(zip(pts, pts[1:] + pts[:1])):
            if i in skip: continue
            L = math.dist(p, q)
            with self.at((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, 0, math.atan2(q[1] - p[1], q[0] - p[0])): fn(L, i)

    # --- сборка ---
    def finish(self, out, ao=True):
        obs = []
        for k, bm in self.bm.items():
            if not bm.verts: continue
            me = bpy.data.meshes.new(k); bm.normal_update(); bm.to_mesh(me); bm.free(); me.materials.append(self.mat[k]); o = bpy.data.objects.new(k, me); bpy.context.scene.collection.objects.link(o); obs.append(o)
        self.obs = obs
        if ao: self.shade(obs)
        for o in obs:
            if 'lum' in o.data.attributes: o.data.attributes.remove(o.data.attributes['lum'])
        n = sum(len(p.vertices) - 2 for o in obs for p in o.data.polygons)
        bpy.ops.export_scene.gltf(filepath=out, export_format='GLB', export_yup=True, export_apply=True, export_attributes=False, export_vertex_color='ACTIVE', export_texcoords=False, export_animations=False, export_draco_mesh_compression_enable=False)
        return n

    def shade(self, obs):
        """Мягкие тени в углах (ambient occlusion), запечённые в цвет вершин лучами по полусфере."""
        from mathutils.bvhtree import BVHTree
        V, F = [], []
        for o in obs:
            b = len(V); V += [v.co.copy() for v in o.data.vertices]; F += [[b + i for i in p.vertices] for p in o.data.polygons]
        T = BVHTree.FromPolygons(V, F); rays = []
        for i in range(20):
            z = math.sqrt((i + 0.5) / 20); r = math.sqrt(1 - z * z); a = i * 2.39996; rays.append(Vector((r * math.cos(a), r * math.sin(a), z)))
        for o in obs:
            me = o.data; lum = me.attributes.get('lum'); ca = me.color_attributes.new('Col', 'BYTE_COLOR', 'CORNER'); cache = {}
            for p in me.polygons:
                n = p.normal; q = n.to_track_quat('Z', 'Y').to_matrix(); c = p.center
                for li in p.loop_indices:
                    vi = me.loops[li].vertex_index; key = (vi, round(n.x, 1), round(n.y, 1), round(n.z, 1)); co = me.vertices[vi].co; dist = (c - co).length; s = cache.get(key) if dist < 4 else None  # у большой плоскости тень берётся в глубине, а не в самом углу
                    if s is None:
                        base = co.lerp(c, 0.06 if dist < 4 else min(0.6, 3.5 / dist)) + n * 0.05; hit = 0
                        for r in rays:
                            d = q @ r; h = T.ray_cast(base, d, 9.0)
                            if h[0] is not None: hit += 1 - (h[3] / 9.0) * 0.7
                            elif d.z < 0 and co.z < 4: hit += 0.35
                        s = max(0.42, 1 - 0.72 * hit / len(rays)); s = cache[key] = min(1.0, s * (lum.data[vi].value * 0.8 if lum else 1))
                    ca.data[li].color = (s, s, s, 1)


def offset(pts, d):
    """Сдвиг контура наружу на d."""
    a = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(pts, pts[1:] + pts[:1]))
    if a < 0: pts = pts[::-1]
    out, n = [], len(pts)
    for i in range(n):
        p, c, q = pts[i - 1], pts[i], pts[(i + 1) % n]; l1 = math.dist(p, c) or 1; l2 = math.dist(c, q) or 1
        n1 = ((c[1] - p[1]) / l1, -(c[0] - p[0]) / l1); n2 = ((q[1] - c[1]) / l2, -(q[0] - c[0]) / l2); m = max(0.35, 1 + n1[0] * n2[0] + n1[1] * n2[1])
        out.append((c[0] + (n1[0] + n2[0]) / m * d, c[1] + (n1[1] + n2[1]) / m * d))
    return out


def rect(x, y, w, d): return [(x - w / 2, y - d / 2), (x + w / 2, y - d / 2), (x + w / 2, y + d / 2), (x - w / 2, y + d / 2)]
def ring(x, y, r, n, a0=0, sx=1, sy=1): return [(x + math.cos(a0 + 2 * PI * i / n) * r * sx, y + math.sin(a0 + 2 * PI * i / n) * r * sy) for i in range(n)]
