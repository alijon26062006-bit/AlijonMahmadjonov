"""Моторный отсек для спорткара: блок, крышки, впуск, радиатор, шкивы, шланги, бачок, аккумулятор. Координаты Blender исходной модели (перёд — в −y)."""
import bpy, math
from mathutils import Vector


def add(col):
    made = []
    def mat(n, c, r, m=0): k = bpy.data.materials.new('Eng ' + n); k.use_nodes = True; b = k.node_tree.nodes['Principled BSDF']; b.inputs['Base Color'].default_value = (*c, 1); b.inputs['Roughness'].default_value = r; b.inputs['Metallic'].default_value = m; return k
    alu, dark, red, rub, gold = mat('alu', (.5, .5, .5), .42, .9), mat('dark', (.03, .03, .032), .6), mat('red', (.42, .02, .015), .38), mat('rubber', (.018, .018, .018), .8), mat('brass', (.6, .42, .12), .35, .9)
    def keep(o, m, bev=0):
        o.name = 'Engine_' + str(len(made)); o.data.materials.clear(); o.data.materials.append(m)
        if bev: b = o.modifiers.new('b', 'BEVEL'); b.width = bev; b.segments = 2; b.limit_method = 'ANGLE'
        for p in o.data.polygons: p.use_smooth = True
        if not bev: o.modifiers.new('e', 'EDGE_SPLIT').split_angle = .6
        made.append(o); return o
    def box(x, y, z, sx, sy, sz, m, rot=(0, 0, 0), bev=.012): bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z), rotation=rot); o = bpy.context.object; o.scale = (sx, sy, sz); bpy.ops.object.transform_apply(location=False, rotation=False, scale=True); return keep(o, m, bev)
    def cyl(x, y, z, r, d, m, rot=(0, 0, 0), n=20): bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=d, vertices=n, location=(x, y, z), rotation=rot); return keep(bpy.context.object, m)
    def hose(pts, r, m):
        c = bpy.data.curves.new('h', 'CURVE'); c.dimensions = '3D'; c.bevel_depth = r; c.bevel_resolution = 2; c.resolution_u = 6; s = c.splines.new('BEZIER'); s.bezier_points.add(len(pts) - 1)
        for p, q in zip(s.bezier_points, pts): p.co = q; p.handle_left_type = p.handle_right_type = 'AUTO'
        o = bpy.data.objects.new('h', c); col.objects.link(o); bpy.context.view_layer.update(); me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get())); bpy.data.objects.remove(o); k = bpy.data.objects.new('h', me); col.objects.link(k); return keep(k, m)
    H = math.pi / 2
    box(0, -1.83, .33, .40, .50, .26, alu); box(0, -1.83, .19, .32, .44, .08, dark)  # блок и поддон
    for s in (1, -1):  # две головки под углом, рёбра, катушки
        box(s * .17, -1.83, .505, .17, .50, .10, red, (0, s * .55, 0), .02); box(s * .135, -1.83, .455, .17, .52, .07, alu, (0, s * .55, 0))
        for i in range(4): y = -2.02 + i * .127; cyl(s * .175, y, .575, .022, .05, dark, (0, s * .55, 0), 12); hose([(s * .18, y, .59), (s * .11, y, .635), (s * .06, y, .60)], .006, rub); cyl(s * .29, y, .40, .026, .16, alu, (0, s * 1.15, 0), 12)
        for i in range(5): box(s * .172, -2.03 + i * .1, .562, .12, .012, .014, red, (0, s * .55, 0), .003)
        hose([(s * .33, -2.02, .36), (s * .36, -1.8, .32), (s * .34, -1.55, .24), (s * .28, -1.42, .20)], .034, alu)
        cyl(s * .74, -1.52, .66, .055, .10, alu); [cyl(s * .74, -1.52, .725, .008, .02, dark, n=8) for _ in (0,)]
    cyl(0, -1.83, .61, .062, .46, alu, (H, 0, 0)); cyl(0, -2.09, .61, .05, .08, dark, (H, 0, 0)); hose([(0, -2.13, .61), (.12, -2.2, .62), (.34, -2.16, .60), (.46, -1.98, .56)], .042, rub); box(.50, -1.84, .53, .19, .28, .14, dark, bev=.02)  # впуск и фильтр
    for x, z, r in ((0, .30, .085), (.15, .40, .05), (-.14, .42, .045), (-.17, .27, .055)): cyl(x, -2.10, z, r, .03, dark, (H, 0, 0), 24); cyl(x, -2.118, z, r * .45, .02, alu, (H, 0, 0), 16)
    hose([(-.045, -2.10, .22), (-.225, -2.10, .25), (-.19, -2.10, .44), (0, -2.10, .465), (.19, -2.10, .435), (.13, -2.10, .31), (.05, -2.10, .22)], .009, rub)
    box(0, -2.19, .36, .90, .045, .30, dark); [box(0, -2.216, .225 + i * .019, .86, .006, .006, alu, bev=0) for i in range(15)]; box(0, -2.19, .52, .92, .06, .035, alu); cyl(-.36, -2.19, .55, .026, .03, gold)  # радиатор
    hose([(-.40, -2.2, .56), (-.36, -2.08, .60), (-.20, -2.06, .52)], .024, rub); hose([(.40, -2.2, .28), (.32, -2.08, .26), (.18, -2.02, .32)], .024, rub)
    box(-.53, -1.86, .50, .19, .27, .19, dark, bev=.01); cyl(-.48, -1.95, .605, .012, .03, gold, n=10); cyl(-.48, -1.77, .605, .012, .03, alu, n=10); hose([(-.48, -1.95, .62), (-.40, -1.9, .64), (-.30, -1.85, .54)], .009, red)  # аккумулятор
    white = mat('tank', (.75, .76, .72), .35); box(.50, -1.55, .56, .15, .17, .16, white, bev=.025); cyl(.50, -1.55, .655, .03, .03, dark); box(-.52, -1.55, .56, .13, .14, .13, white, bev=.02); cyl(-.52, -1.55, .64, .025, .025, dark)
    hose([(-.74, -1.52, .70), (0, -1.50, .69), (.74, -1.52, .70)], .018, alu); box(0, -1.83, .13, 1.30, .85, .02, dark)
    for o in made: o.location.y += .15  # ближе к салону: спереди нужно место под нос капота
    return made
