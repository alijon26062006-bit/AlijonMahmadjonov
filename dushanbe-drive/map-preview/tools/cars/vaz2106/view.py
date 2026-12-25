"""Снимок модели в Cycles: python view.py <куда.png> <камера: photo|front|rear|left|right|top|bottom|u,y,x→...> [ширина] < детали берутся из build.parts()"""
import sys
from kit import *
def scene(parts, hide=(), moves=None, paint='#ece6d3', env=1.0):
    bpy.ops.wm.read_factory_settings(use_empty=True); D = bpy.data; col = bpy.context.scene.collection; mats = {}
    def material(n):
        if n in mats: return mats[n]
        c, r, me, p, lamp, t = MAT[n]; m = D.materials.new(n); m.use_nodes = True; b = m.node_tree.nodes['Principled BSDF']; b.inputs['Base Color'].default_value = (*(lin(paint) if p else c), 1); b.inputs['Roughness'].default_value = max(r, .02); b.inputs['Metallic'].default_value = me
        if p: b.inputs['Coat Weight'].default_value = 1; b.inputs['Coat Roughness'].default_value = .03
        if n.startswith('glass'): b.inputs['Transmission Weight'].default_value = 1; b.inputs['IOR'].default_value = 1.05; b.inputs['Base Color'].default_value = (.72, .78, .76, 1)
        if t and ATLAS[0] is not None: tx = m.node_tree.nodes.new('ShaderNodeTexImage'); tx.image = ATLAS[0]; mul = m.node_tree.nodes.new('ShaderNodeMix'); mul.data_type = 'RGBA'; mul.blend_type = 'MULTIPLY'; mul.inputs['Factor'].default_value = 1; m.node_tree.links.new(tx.outputs[0], mul.inputs[6]); mul.inputs[7].default_value = (*c, 1); m.node_tree.links.new(mul.outputs[2], b.inputs['Base Color'])
        mats[n] = m; return m
    ATLAS = [None]
    import os
    f = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'atlas.png')
    if os.path.exists(f): ATLAS[0] = D.images.load(f)
    for p in parts:
        if any(p.name.startswith(h) for h in hide): continue
        V, N, U, F = p.arrays(); names = [m for m, _, _ in p.M]; uniq = list(dict.fromkeys(names)); mi = np.concatenate([np.full(k, uniq.index(m)) for m, _, k in p.M]); mv = (moves or {}).get(p.name)
        if mv is not None: R, t = mv; V = (V - p.pivot) @ R.T + p.pivot + t; N = N @ R.T
        me = D.meshes.new(p.name); W = V[:, [0, 2, 1]]; n = N[:, [0, 2, 1]]; me.from_pydata(W.tolist(), [], F[:, ::-1].tolist()); [me.materials.append(material(q)) for q in uniq]; me.polygons.foreach_set('material_index', mi.astype(np.int32)); me.polygons.foreach_set('use_smooth', np.ones(len(F), bool)); me.normals_split_custom_set_from_vertices(n.tolist()); uv = me.uv_layers.new(); uv.data.foreach_set('uv', (U * [1, -1] + [0, 1])[F[:, ::-1].ravel()].ravel()); o = D.objects.new(p.name, me); col.objects.link(o)
def shot(out, cam, w=870, h=580, spp=24, ground=None, floor='#6d6e6c'):
    S = bpy.context.scene; D = bpy.data; c = D.cameras.new('c'); o = D.objects.new('c', c); S.collection.objects.link(o); S.camera = o; c.sensor_width = 36; c.clip_start = .01
    if cam['k'] == 'photo':
        f, cx, cy, cz, yaw, pit, rol = cam['c']; a, b = math.cos(yaw), math.sin(yaw); r, fw, u = A(-a, 0, b), A(-b, 0, -a), A(0, 1, 0); cp, sp, cr, sr = math.cos(pit), math.sin(pit), math.cos(rol), math.sin(rol); u2 = u * cp + fw * sp; f2 = fw * cp - u * sp; R, U = r * cr - u2 * sr, r * sr + u2 * cr; pos = A(cx, cy, cz); c.lens = f / 1740 * 36; look = f2
    else:
        pos, tgt = A(*cam['pos']), A(*cam['at']); look = unit(tgt - pos); R = unit(np.cross(look, A(*cam.get('up', (0, 1, 0))))) * -1; R = -np.cross(A(*cam.get('up', (0, 1, 0))), look); R = unit(R) ; U = np.cross(R, look); U = U if U @ A(*cam.get('up', (0, 1, 0))) > 0 else -U; c.lens = cam.get('lens', 50)
        if cam.get('ortho'): c.type = 'ORTHO'; c.ortho_scale = cam['ortho']
    B = lambda v: Vector((v[0], v[2], v[1])); m = np.eye(4); from mathutils import Matrix
    X, Y, Z = B(R), B(U), -B(look)
    if X.cross(Y).dot(Z) < 0: X = -X
    o.matrix_world = Matrix([[X.x, Y.x, Z.x, pos[0]], [X.y, Y.y, Z.y, pos[2]], [X.z, Y.z, Z.z, pos[1]], [0, 0, 0, 1]])
    W = D.worlds.new('w'); S.world = W; W.use_nodes = True; nt = W.node_tree; bg = nt.nodes['Background']; sky = nt.nodes.new('ShaderNodeTexGradient'); mp = nt.nodes.new('ShaderNodeMapping'); tc = nt.nodes.new('ShaderNodeTexCoord'); mp.inputs['Rotation'].default_value = (0, -PI / 2, 0); ramp = nt.nodes.new('ShaderNodeValToRGB'); e = ramp.color_ramp.elements; e[0].position = .30; e[0].color = (.10, .11, .09, 1); e[1].position = .85; e[1].color = (.95, 1.0, 1.08, 1); k = e.new(.50); k.color = (.16, .20, .13, 1); k = e.new(.53); k.color = (.75, .80, .86, 1); sep = nt.nodes.new('ShaderNodeSeparateXYZ'); mr = nt.nodes.new('ShaderNodeMapRange'); mr.inputs[1].default_value = -1; mr.inputs[2].default_value = 1; nt.links.new(tc.outputs['Generated'], sep.inputs[0]); nt.links.new(sep.outputs[2], mr.inputs[0]); nt.links.new(mr.outputs[0], ramp.inputs[0]); nt.links.new(ramp.outputs[0], bg.inputs[0]); bg.inputs[1].default_value = cam.get('sky', 1.0)
    l = D.lights.new('s', 'SUN'); l.energy = cam.get('sun', 1.6); l.angle = .15; lo = D.objects.new('s', l); S.collection.objects.link(lo); lo.rotation_euler = cam.get('sunrot', (.6, .5, .4))
    if (cam['k'] == 'photo' or cam['pos'][1] > 0) if ground is None else ground: me = D.meshes.new('g'); me.from_pydata([(-20, -20, 0), (20, -20, 0), (20, 20, 0), (-20, 20, 0)], [], [(0, 1, 2, 3)]); g = D.objects.new('g', me); m = D.materials.new('g'); m.use_nodes = True; m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (*lin(floor), 1); m.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = .95; me.materials.append(m); S.collection.objects.link(g)
    S.render.engine = 'CYCLES'; S.cycles.samples = spp; S.cycles.use_denoising = True; S.cycles.max_bounces = 8; S.render.resolution_x, S.render.resolution_y = w, h; S.view_settings.view_transform = 'AgX'; S.view_settings.exposure = cam.get('exp', .35); S.render.filepath = out; S.render.image_settings.file_format = 'PNG'; bpy.ops.render.render(write_still=True)
VIEWS = dict(bay=dict(pos=(0, 1.95, .72), at=(0, .70, 1.50), lens=30, exp=.6), boot=dict(pos=(-.1, 1.65, -2.75), at=(0, .60, -1.5), lens=32, exp=.7), under=dict(pos=(-1.2, -1.7, 2.6), at=(0, .3, .2), lens=38, sun=0, sky=1.6, exp=1.0), salon=dict(pos=(0, 1.22, -.62), at=(0, .74, .62), lens=20, sky=1.6, exp=1.2), driver=dict(pos=(-.335, 1.17, -.10), at=(-.30, .90, .60), lens=22, sky=1.5, exp=1.0), dash=dict(pos=(-.36, 1.06, .0), at=(-.36, .87, .55), lens=32, sky=1.5, exp=1.0), seats=dict(pos=(.25, 1.25, .62), at=(-.05, .6, -.6), lens=20, sky=1.6, exp=1.2), left=dict(pos=(-9, .72, 0), at=(0, .72, 0), ortho=4.6), right=dict(pos=(9, .72, 0), at=(0, .72, 0), ortho=4.6), front=dict(pos=(0, .72, 9), at=(0, .72, 0), ortho=2.6), rear=dict(pos=(0, .72, -9), at=(0, .72, 0), ortho=2.6), top=dict(pos=(0, 9, 0), at=(0, 0, 0), ortho=4.6, up=(1, 0, 0)), bottom=dict(pos=(0, -9, 0), at=(0, 0, 0), ortho=4.6, up=(1, 0, 0)),
  rq=dict(pos=(-3.6, 1.7, -5.2), at=(0, .62, -.3), lens=58), fq=dict(pos=(-3.4, 1.5, 5.4), at=(0, .62, .2), lens=58), rq2=dict(pos=(3.6, 1.7, -5.2), at=(0, .62, -.3), lens=58), low=dict(pos=(-2.5, .25, 4.0), at=(0, .6, 1.2), lens=60))
