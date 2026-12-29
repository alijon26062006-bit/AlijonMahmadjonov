"""Blender pass for the original Dushanbe Drive online meshes. Run via finish.mjs."""
import json
import sys
from pathlib import Path

import bpy
import numpy as np

work, scene_path = sys.argv[sys.argv.index('--') + 1:]
root = Path(work)
web = Path(__file__).resolve().parent.parent / 'web'
fleet = json.loads((web / 'src/fleet.js').read_text().split(' = ', 1)[1].strip().rstrip(';'))
bpy.ops.wm.read_factory_settings(use_empty=True)
# Radius of rim, front lip offset, outer shoulder and inner wall (metres).
wheels = {'w124': (.226, .096, .108, -.148), 'w212': (.256, .112, .127, -.171),
          'w222': (.252, .138, .142, -.140), 'g463': (.296, .131, .139, -.137)}
keys = ['POSITION', 'NORMAL', 'COLOR_0', 'TEXCOORD_0', 'TEXCOORD_2', 'TEXCOORD_3']
dtypes = {5121: 'u1', 5122: '<i2', 5123: '<u2', 5126: '<f4'}


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)


def lathe(profile, rgb, rough, metal, steps=64, lamp=0, centre=None):
    """Spin a bevelled cross-section about the hub axis. One row per profile point."""
    a = np.arange(steps) * (np.pi * 2 / steps)
    y, z = np.cos(a), np.sin(a)
    rows = []
    for (x, r), (dx, dr) in zip(profile, np.gradient(profile, axis=0)):
        p = np.column_stack((np.full(steps, x), r*y, r*z))
        n = unit(np.column_stack((np.full(steps, dr), -dx*y, -dx*z)))
        if centre is not None:
            p = p[:, [1, 2, 0]] * [1, -1, -1] + centre
            n = n[:, [1, 2, 0]] * [1, -1, -1]
        rows.append(np.column_stack((p, n, np.tile([*rgb, 1, .985, .985, rough, metal, 0, lamp], (steps, 1)))))
    i = np.arange(steps * (len(rows)-1))
    j = i + 1 - (i % steps == steps-1) * steps
    return np.vstack(rows), np.vstack((np.stack((i, i+steps, j), 1), np.stack((j, i+steps, j+steps), 1)))


def merge(parts):
    verts, faces, offset = [], [], 0
    for v, f in parts:
        verts.append(v)
        faces.append(f + offset)
        offset += len(v)
    return np.vstack(verts), np.vstack(faces)


def wheel(model, v, f):
    rim, lip, outside, inside = wheels[model]
    radius = fleet[model]['r']
    # Keep the original spokes, hub, calipers and bolts. Remove the tyre shell,
    # including disconnected patches left by the original mesh simplifier.
    rad = np.linalg.norm(v[:, 1:3], axis=1)
    tire = rad[f].max(1) > radius * .93
    while True:
        more = np.isin(f, np.unique(f[tire])).any(1)
        if np.array_equal(more, tire):
            break
        tire = more
    keep = ~tire & (rad[f].mean(1) < rim+.011)
    used, indices = np.unique(f[keep], return_inverse=True)
    parts = [(v[used], indices.reshape(-1, 3))]
    width = outside-inside
    # Rounded shoulders, three recessed water channels, rolled bead and turned rim.
    profile = [(lip-.009, rim-.008), (lip-.002, rim+.004), (outside, rim+.023),
               (outside, radius-.035), (outside-.006, radius-.016), (outside-.016, radius-.004),
               (outside-.031, radius)]
    for t in (.29, .50, .71):
        x = outside-t*width
        profile.extend([(x+.006, radius), (x+.003, radius-.006),
                        (x-.003, radius-.006), (x-.006, radius)])
    profile.extend([(inside+.032, radius), (inside+.015, radius-.004),
                    (inside, radius-.03), (inside+.005, rim-.005)])
    parts.append(lathe(profile, [.014,.015,.017], .69, 0))
    parts.append(lathe([(lip-.012,rim-.006), (lip+.001,rim-.005), (lip+.003,rim),
                        (lip+.001,rim+.004), (lip-.006,rim+.005)], [.63,.66,.69], .17, .94))
    if model == 'g463':
        # Brake disc and backing barrel behind the open five-spoke wheel.
        parts.append(lathe([(.065,.034),(.064,.176),(.062,.18),(.048,.18)], [.21,.22,.23], .36, .8, 48))
        parts.append(lathe([(inside,.272),(.074,.272),(.078,rim)], [.047,.05,.052], .39, .74, 48))
    return merge(parts)


def projectors():
    for side in (-1, 1):
        c = (side*.632, .883, -2.186)
        yield lathe([(.012,.064),(.014,.076),(.009,.087),(-.012,.093)], [.44,.48,.52], .16, .93, 48, centre=c)
        yield lathe([(.011,.057),(.015,.061),(.014,.066)], [.59,.70,.82], .16, .1, 48, 1, c)
        yield lathe([(.008,.001),(.006,.024),(-.002,.036),(.007,.056),(.012,.058)],
                    [.029,.046,.075], .10, .4, 48, centre=c)
        yield lathe([(.01,.001),(.009,.021),(.004,.027)], [.22,.29,.39], .09, .46, 32, 1, c)


def polish(mesh, v, mask):
    # Average across coincident UV seams only when normals agree. Tangent creases
    # and panel gaps are intentional; do not weld doors, glass or lamp boundaries.
    n = v[:, 3:6]
    groups = {}
    for index in np.flatnonzero(mask):
        key = tuple(round(x, 4) for x in mesh.vertices[int(index)].co)
        groups.setdefault(key, []).append(index)
    for group in groups.values():
        if len(group) > 1:
            a = n[group]
            n[group] = unit((a @ a.T > .965) @ a)
    edges = np.empty(len(mesh.edges)*2, np.int32)
    mesh.edges.foreach_get('vertices', edges)
    i, j = edges.reshape(-1, 2).T
    valid = mask[i] & mask[j] & ((n[i]*n[j]).sum(1) > .978)
    i, j = i[valid], j[valid]
    adj = np.zeros_like(n)
    np.add.at(adj, i, n[j])
    np.add.at(adj, j, n[i])
    n[mask] = unit(n[mask] + .27 * unit(adj[mask]))
    # Keep the baked contact shadow but suppress isolated dark flecks on paint.
    v[mask, 9] = .22 + .78 * v[mask, 9]


def read(doc, model, index):
    a = doc['accessors'][index]
    view = doc['bufferViews'][a['bufferView']]
    raw = (root / (model+str(a['bufferView'])+'.bin')).read_bytes()
    dtype = np.dtype(dtypes[a['componentType']])
    stride = view['extensions']['EXT_meshopt_compression']['byteStride']
    size = 1 if a['type'] == 'SCALAR' else int(a['type'][-1])
    x = np.ndarray((a['count'],size), dtype, raw, a.get('byteOffset',0), (stride,dtype.itemsize))
    return x / np.iinfo(dtype).max if a.get('normalized') else x


def write(doc, model, index, x):
    a = doc['accessors'][index]
    dtype = np.dtype(dtypes[a['componentType']])
    if a.get('normalized'):
        x = np.rint(np.clip(x,-1,1)*np.iinfo(dtype).max)
    assert np.isfinite(x).all() and len(x) < 65536
    a['count'] = len(x)
    if 'min' in a:
        a['min'], a['max'] = x.min(0).astype(int).tolist(), x.max(0).astype(int).tolist()
    if x.shape[1] == 3:
        x = np.pad(x, ((0,0),(0,1)))
    x.astype(dtype).tofile(root / (model+str(a['bufferView'])+'.bin'))


def build(model, position):
    path = root / (model+'.json')
    doc = json.loads(path.read_text())
    col = bpy.data.collections.new(model.upper())
    bpy.context.scene.collection.children.link(col)
    indices = bytearray()
    for node in doc['nodes']:
        name = node['name']
        prim = doc['meshes'][node['mesh']]['primitives'][0]
        attrs = prim['attributes']
        points = np.column_stack([read(doc, model, attrs[k]) for k in keys])
        faces = read(doc, model, prim['indices']).reshape(-1,3).astype(np.int32)
        offset = np.array(node.get('translation',[0,0,0]))
        scale = node['scale'][0]
        points[:,:3] = points[:,:3]*scale + offset
        if name == 'wheel':
            points, faces = wheel(model, points, faces)
            offset = np.zeros(3)
            scale = float(np.abs(points[:, :3]).max())
            node.update(translation=offset.tolist(), scale=[scale]*3)
        if model == 'g463' and name == 'body':
            points, faces = merge([(points, faces), *projectors()])
        if model == 'w212' and name == 'glass':
            # Glass in front of the projectors must transmit more than tinted windows.
            points[points[:,2] < -1.65, 14] = 1
        if model == 'w124' and name in ('body','mid','low'):
            main = (points[:,15] == 1) & (points[:,2] < 0)
            indicator = main & (np.abs(points[:,0]) > .681)
            points[main,6:9] = [.39,.37,.33]
            points[main,15] = 1.2  # fluted lens, same rounded lamp ID
            points[indicator,6:9] = [.69,.19,.015]
            points[indicator,15] = 0
        mesh = bpy.data.meshes.new(model+'_'+name)
        mesh.from_pydata(points[:,:3].tolist(), [], faces.tolist())
        mesh.update()
        mask = points[:,14] > .5
        if model == 'w222':
            uv = np.clip(points[:,10:12],0,1)
            mask = orm[((1-uv[:,1])*(orm.shape[0]-1)).astype(int),
                       (uv[:,0]*(orm.shape[1]-1)).astype(int),0] > .6
        if name in ('body','dl','dr','trunk','hood','mid','low','glass','dlg','drg'):
            glass = name in ('glass','dlg','drg')
            polish(mesh, points, np.ones(len(points),bool) if glass else mask)
        mesh.polygons.foreach_set('use_smooth',np.ones(len(faces),bool))
        mesh.normals_split_custom_set_from_vertices(points[:,3:6].tolist())
        if scene_path:
            preview(col, model, name, mesh, points, mask, position)
        points[:,:3] = (points[:,:3]-offset)/scale
        assert np.abs(points[:,:3]).max() < 1.00001
        for key, x in zip(keys, np.split(points,[3,6,10,12,14],axis=1)):
            write(doc, model, attrs[key], x)
        acc = doc['accessors'][prim['indices']]
        assert acc['bufferView']==0 and acc['componentType']==5123
        acc.update(byteOffset=len(indices),count=faces.size)
        indices.extend(faces.astype('<u2').tobytes())
    (root / (model+'0.bin')).write_bytes(indices)
    path.write_text(json.dumps(doc))


def image_data(suffix, linear):
    tex = bpy.data.images.load(str(web/'img/cars'/('w222'+suffix+'.webp')))
    if linear:
        tex.colorspace_settings.name = 'Non-Color'
    return np.asarray(tex.pixels[:]).reshape(tex.size[1], tex.size[0], 4)


def preview(col, model, name, mesh, v, mask, position):
    if name in ('low','mid','wl'):
        return
    glass = name in ('glass','dlg','drg')
    color = v[:,6:10].copy()
    mat_data = v[:,12:14].copy()
    if model == 'w222':
        uv = np.clip(v[:,10:12],0,1)
        def sample(texture):
            return texture[((1-uv[:,1])*(texture.shape[0]-1)).astype(int),
                           (uv[:,0]*(texture.shape[1]-1)).astype(int)]
        color[:,:3] *= sample(albedo)[:,:3]
        mat_data *= sample(orm)[:,1:3]
    color[mask,:3] = [.045,.09,.16]
    mat_data[mask] = [.18,.38]
    if glass:
        color[:,:3] = [.035,.063,.087]
        mat_data[:] = [.065,.14]
    mesh.materials.append(window if glass else finish)
    for key, values in [('Color',color),('Surface',np.column_stack((mat_data,mask,np.ones(len(mask)))))]:
        attr = mesh.color_attributes.new(name=key,type='FLOAT_COLOR',domain='POINT')
        attr.data.foreach_set('color', values.astype(np.float32).ravel())
    ob = bpy.data.objects.new(mesh.name, mesh)
    col.objects.link(ob)
    ob.rotation_euler.x = np.pi/2
    ob.location.x = position
    if name == 'wheel':
        spec = fleet[model]
        for sign in (-1,1):
            for x,y in ((spec['wx'],spec['wf']),(spec['wr'],-spec['wb'])):
                w = ob.copy()
                col.objects.link(w)
                w.location = (position+sign*x,y,spec['r'])
                w.rotation_euler.z = np.pi if sign < 0 else 0
        bpy.data.objects.remove(ob, do_unlink=True)


def material(name, glass=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    shader = nt.nodes['Principled BSDF']
    if glass:
        shader.inputs['Transmission Weight'].default_value = .55
    for i, key in enumerate(['Color','Surface']):
        node = nt.nodes.new('ShaderNodeVertexColor')
        node.layer_name = key
        node.location = (-660, 240-i*230)
        if i == 0:
            nt.links.new(node.outputs[0],shader.inputs[0])
        else:
            split = nt.nodes.new('ShaderNodeSeparateColor')
            split.location = (-390,0)
            nt.links.new(node.outputs[0],split.inputs[0])
            for channel, socket in enumerate(('Roughness','Metallic','Coat Weight')):
                nt.links.new(split.outputs[channel],shader.inputs[socket])
    return m


orm = image_data('_r', True)
if scene_path:
    albedo = image_data('', False)
    finish, window = material('Automotive finish'), material('Smoked glass', True)
for index, model in enumerate(wheels):
    build(model,(index-1.5)*3.4)
if scene_path:
    bpy.context.scene.world = bpy.data.worlds.new('Studio')
    bpy.context.scene.world.color = (.6,.65,.72)
    # Store useful lighting and a full lineup camera with the editable models.
    from mathutils import Vector
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 32
    scene.cycles.use_denoising = False
    scene.render.resolution_x, scene.render.resolution_y = 1800, 820
    bpy.ops.object.camera_add(location=(6,20,6.3))
    camera = scene.camera = bpy.context.object
    camera.rotation_euler = (Vector((0,0,.85))-camera.location).to_track_quat('-Z','Y').to_euler()
    camera.data.lens = 49
    bpy.ops.mesh.primitive_plane_add(size=140, location=(0,0,-.002))
    floor = bpy.data.materials.new('Slate')
    floor.diffuse_color = (.083,.102,.14,1)
    bpy.context.object.data.materials.append(floor)
    for x,y,z,w,h,energy in [(0,1,6,15,1.6,1100),(-6,5,3,6,2,520),(6,-4,4,9,2,950)]:
        bpy.ops.object.light_add(type='AREA', location=(x,y,z))
        light = bpy.context.object
        light.rotation_euler = (Vector((0,0,.7))-light.location).to_track_quat('-Z','Y').to_euler()
        light.data.shape = 'RECTANGLE'
        light.data.size,light.data.size_y,light.data.energy = w,h,energy
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces.active.region_3d.view_perspective = 'CAMERA'
            area.spaces.active.overlay.show_overlays = False
            area.spaces.active.shading.color_type = 'VERTEX'
    credits = bpy.data.texts.new('Credits.txt')
    credits.write('Dushanbe Drive Online | Mercedes-Benz | CC BY 4.0\n')
    credits.write('Panel normals, tyres, wheel rims, brakes, lights and paint modified in Blender.\n')
    credits.write('https://creativecommons.org/licenses/by/4.0/\n')
    credits.write((web / 'src/credits.js').read_text())
    credits.write('\nSketchfab: https://sketchfab.com/3d-models/ + model ID.\n')
    bpy.ops.wm.save_as_mainfile(filepath=scene_path, compress=True)
