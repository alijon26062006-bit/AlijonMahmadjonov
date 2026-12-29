"""Rebuild Dushanbe Drive's Tajik landmark meshes and their packed Blender scene.

blender -b --factory-startup -t 3 -P tools/taj-landmarks.py -- web/data/landmarks output
Add --render after the two folders for studio proofs.
Geographic sources, control points and approximation notes in taj-landmarks.md.
"""
from collections import defaultdict
from math import acos, cos, sin, pi, tau, tan, sqrt, radians, hypot
from pathlib import Path
import sys
import bpy
from mathutils import Vector
import numpy as np

args = sys.argv[sys.argv.index('--')+1:]
dest, work = [Path(x).resolve() for x in args[:2]]
for p in (dest, work):
    p.mkdir(exist_ok=True, parents=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 1
bpy.context.preferences.filepaths.save_version = 0
mats = {}
tex_m = {}
locations = {
    'hisor': ('Hisor · воротный комплекс', 55.3, 68.593764, 38.483598),
    'kokgumbaz': ('Истаравшан · Кок-Гумбаз', 91.5, 68.996217, 39.908410),
    'hamadoni': ('Куляб · мавзолей Хамадони', 118.5, 69.784976, 37.917896),
    'panjrud': ('Панджруд · мавзолей Рудаки', 155, 68.060545, 39.347039)
}


def linear(color):
    return [((i/255 + .055) / 1.055)**2.4 if i > 10 else i/3294.6 for i in color]


def surface(name, tint, tile=1., metallic=0., rough=.7, kind=None):
    # Generate a seamless swatch as part of each Blender material. No photos.
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mats[name] = mat
    tex_m[name] = tile
    node = mat.node_tree.nodes.get('Principled BSDF')
    node.inputs['Metallic'].default_value = metallic
    node.inputs['Roughness'].default_value = rough
    mat.diffuse_color = [*linear(tint), 1.]
    if not kind:
        node.inputs['Base Color'].default_value = mat.diffuse_color
        return
    size = 512 if kind in ('tile', 'ink') else 256
    y, x = np.mgrid[:size, :size].astype('f') / size
    if kind in ('brick', 'dome'):
        rows = 18 if kind == 'brick' else 10
        cols = 6 if kind == 'brick' else 8
        v = y*rows
        u = x*cols + .5*(np.floor(v) % 2)
        mix = np.random.default_rng(305).uniform(.865, 1.07, size=(rows, cols))
        s = mix[v.astype(int),u.astype(int) % cols]
        line = ((v % 1 < .072) | (u % 1 < .033))
        s = np.where(line, .65, s)
        s = np.where((v % 1 >= .072) & (v % 1 < .14), s*1.105, s)
        rgb = np.multiply(s[:,:,None], tint)
    else:
        # Interlocking eight-point girih stars. Distinct border and tympanum palettes.
        x = abs((x+.5) % 1-.5)
        y = abs((y+.5) % 1-.5)
        def star(x, y):
            return np.minimum(np.maximum(x, y), (x+y)*.70710678)
        a, b = star(x,y), star(.5-x,.5-y)
        d = np.minimum(a,b)
        rgb = np.full((size, size, 3), tint, dtype='f')
        rgb[d<.271] = [222,187,114]
        rgb[d<.257] = [22,60,94]
        rgb[d<.230] = [26,139,149] if kind=='tile' else [40,84,154]
        rgb[d<.165] = [234,205,138]
        rgb[d<.152] = tint
        rgb[d<.087] = [74,180,182]
        rgb[d<.039] = [248,231,195]
        rgb[(abs(x-y)<.012)&(d>.23)] = [224,217,182]
        rgb[abs(np.maximum(.5-x,y)-.104)<.015] = [229,186,122]
        rgb[abs(np.maximum(.5-y,x)-.104)<.015] = [229,186,122]
    pixels = np.ones((size,size,4),dtype='f')
    pixels[:,:,:3] = np.clip(rgb / 255, 0, 1)
    im = bpy.data.images.new(name, width=size, height=size, alpha=False)
    im.pixels.foreach_set(pixels.reshape(-1))
    im.pack()
    sampler = mat.node_tree.nodes.new('ShaderNodeTexImage')
    sampler.image = im
    sampler.location = (-360, 220)
    mat.node_tree.links.new(sampler.outputs['Color'], node.inputs['Base Color'])


surface('Brick', (189,111,67), 1.58, kind='brick')
surface('Adobe', (198,149,105), 1.7, kind='brick')
surface('Ochre', (210,170,118), 1.38, kind='brick')
surface('Fired clay', (140,70,41), 1.58, kind='brick')
surface('Turquoise', (37,142,152), 1.52, .06,.26,'dome')
surface('Girih', (16,73,96), .92,.08,.34,'tile')
surface('Lapis', (25,50,115), .69,.06,.38,'ink')
surface('Fret', (210,175,107), rough=.46)
surface('Gold leaf', (232,175,61), metallic=.63,rough=.32)
surface('Walnut', (105,59,35), rough=.5)
surface('Bronze', (149,94,53), metallic=.38,rough=.52)
surface('Shadow', (44,34,35))
surface('Glass', (42,68,74), metallic=.24,rough=.25)
surface('Granite',(112,99,90))
surface('Stone',(217,206,184))

# Build one editable mesh per finish, as few GPU submissions as possible.
faces = defaultdict(list)
rigs = []
origin = (0,0,0,False)


def set_frame(x=0, y=0, angle=0, taper=False):
    global origin
    origin = (x, y, angle, taper)


def position(p):
    x, y, h = p
    u, v, a, taper = origin
    if taper:
        y -= 2.39 - (h - 7.65)*.1246
    return (u + x*cos(a)-y*sin(a), v + x*sin(a)+y*cos(a), h)


def face(m, points, uv=None, smooth=False):
    if uv is None:
        n = (Vector(points[1]) - Vector(points[0])).cross(Vector(points[2]) - Vector(points[0]))
        a = max(range(3), key=lambda i: abs(n[i]))
        ix, iy = [(1,2),(0,2),(0,1)][a]
        uv = [(p[ix],p[iy]) for p in points]
    faces[m].append(([position(p) for p in points], uv, smooth))


def box(m, x, y, z, w, d, h):
    # Base height, centre in plan. All corners welded when packed.
    ring = [(x+i*w/2,y+j*d/2) for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]]
    prism(m,ring,z,h)


def prism(m, xy, z, h):
    for i, (x,y) in enumerate(xy):
        a,b = xy[(i+1)%len(xy)]
        face(m, [(x,y,z),(a,b,z),(a,b,z+h),(x,y,z+h)])
    face(m,[(x,y,z+h) for x,y in xy])
    face(m,[(x,y,z) for x,y in reversed(xy)])


def turn(m,x,y,levels,n=32,cap=True):
    pts = [[(x+r*cos(i*tau/n),y+r*sin(i*tau/n),z) for i in range(n)] for z,r in levels]
    repeat = max(1,round(tau * max(r for z,r in levels) / tex_m[m])) * tex_m[m]
    for j in range(len(levels)-1):
        for i in range(n):
            k=(i+1)%n
            u,v = repeat*i/n,repeat*(i+1)/n
            a,b = levels[j][0], levels[j+1][0]
            face(m,[pts[j][i],pts[j][k],pts[j+1][k],pts[j+1][i]],[(u,a),(v,a),(v,b),(u,b)],True)
    if cap:
        face(m,pts[-1])
        face(m,list(reversed(pts[0])))


def pipe(m,x,y,z,r,h,n=24):
    turn(m,x,y,[(z,r),(z+h,r)],n)


def dome(m,x,y,z,r,h,point=0,n=40):
    pts=[]
    for j in range(13):
        a=pi*.5*j/12
        pts.append((z+h*(sin(a)*(1-point)+point*j/12),max(.028,r*cos(a))))
    turn(m,x,y,pts,n)
    pipe('Bronze',x,y,z-.08,r*1.005,.1,n)


def arch(x, r, spring, rise, bottom=0, n=18):
    # Two intersecting circular arcs meet at a cusp.
    # The portal spans are wider than their rise. Compress the two circular
    # segments vertically to preserve the characteristic keystone angle.
    shift = r*.76
    rad = shift+r
    theta = acos(shift/rad)
    result=[(x-r,bottom)]
    left=[(x+shift-rad*cos(theta*j/n),spring+rise*sin(theta*j/n)/sin(theta)) for j in range(n+1)]
    return result+left+[(2*x-u,v) for u,v in left[-2::-1]]+[(x+r,bottom)]


def strip(m, inside, outside, y):
    for j, (a,b) in enumerate(zip(inside,inside[1:])):
        c,d = outside[j+1],outside[j]
        face(m,[(u,y,v) for u,v in (a,b,c,d)])


def lancet(x,y,base,r,spring,rise,frame,inner,th=.08,n=8):
    path=arch(x,r,spring,rise,base,n)
    face(inner,[(a,y,b) for a,b in reversed(path)])
    outer=arch(x,r+th,spring,rise+th,base,n)
    strip(frame,path,outer,y-.014)
    # The returns close the reveals at oblique viewing angles.
    for (a,b),(c,d) in zip(outer,outer[1:]):
        face(frame,[(a,y-.014,b),(c,y-.014,d),(c,y+.223,d),(a,y+.223,b)])


def portal(x, y, base, w, d, h, r, spring, rise, m):
    """Solid piers, projecting archivolts and a recessed soffit. No wall across the opening."""
    for sign in [-1,1]:
        box(m,x+sign*(w/2+r)/2,y+d/2,base,w/2-r,d,h)
    p=arch(x,r,spring,rise,base,18)[1:-1]
    top=base+h
    for (a,b),(c,e) in zip(p,p[1:]):
        face(m,[(a,y,b),(c,y,e),(c,y,top),(a,y,top)])
        face(m,[(a,y+d,top),(c,y+d,top),(c,y+d,e),(a,y+d,b)])
        face(m,[(a,y+d,b),(c,y+d,e),(c,y,e),(a,y,b)])
    face(m,[(x-r,y,top),(x+r,y,top),(x+r,y+d,top),(x-r,y+d,top)])


def fret(x,y,z,w,h,col='Fret',sz=.1):
    for i in [-1,1]:
        box(col,x+i*(w-sz)/2,y,z,sz,.075,h)
    box(col,x,y,z+h-sz,w-2*sz,.075,sz)
    box(col,x,y,z,w-2*sz,.075,sz)


def lattice(x,y,z,w,h,cols=7,rows=4):
    box('Glass',x,y,z,w,.08,h)
    for i in range(cols+1):
        box('Walnut',x+w*(i/cols-.5),y-.063,z,.045,.05,h)
    for i in range(rows+1):
        box('Walnut',x,y-.069,z+i/rows*h-.02,w,.06,.045)


def doors(x,y,z,w,h):
    box('Shadow',x,y+.05,z,w+.13,.17,h+.075)
    for s in [-1,1]:
        u=x+s*w/4
        box('Walnut',u,y-.05,z,w*.5-.025,.12,h)
        for dy,ratio in [(.055,.28),(.39,.54)]:
            fret(u,y-.119,z+h*dy,w*.4,h*ratio,'Bronze',.051)
        box('Bronze',x+s*.086,y-.149,z+.975,.037,.063,.22)


def rosette(x,y,z,r,m='Fret'):
    for j in range(16):
        a,b = j*pi/8,(j+1)*pi/8
        q,p = (r,.51*r) if j%2==0 else (.51*r,r)
        face(m,[(x,y,z),(x+q*cos(a),y,z+q*sin(a)),(x+p*cos(b),y,z+p*sin(b))])


def flush(key, x):
    title, deg, lon, lat = locations[key]
    coll = bpy.data.collections.new(key)
    scene.collection.children.link(coll)
    root = bpy.data.objects.new(key,None)
    coll.objects.link(root)
    root['site'] = title
    root['longitude'] = lon
    root['latitude'] = lat
    root['dimensions'] = 'Exterior reconstruction. Heights and detail estimated.'
    root.rotation_euler.z = radians(deg)
    for finish, polys in faces.items():
        coords, inds, faces_ix, uvs = [],{},[],[]
        for vs, uv, _ in polys:
            f=[]
            for p in vs:
                k = tuple(round(v,6) for v in p)
                if k not in inds:
                    inds[k]=len(coords)
                    coords.append(p)
                f.append(inds[k])
            assert len(set(f))==len(f), (key,finish,f,vs)
            faces_ix.append(f)
            uvs.extend([(a / tex_m[finish], b / tex_m[finish]) for a,b in uv])
        mesh=bpy.data.meshes.new(key+' · '+finish)
        mesh.from_pydata(coords,[],faces_ix)
        mesh.update()
        mesh.materials.append(mats[finish])
        layer=mesh.uv_layers.new()
        layer.data.foreach_set('uv',np.array(uvs,dtype='f').reshape(-1))
        for poly,record in zip(mesh.polygons,polys):
            poly.use_smooth=record[2]
        ob=bpy.data.objects.new(mesh.name,mesh)
        ob.parent=root
        coll.objects.link(ob)
    bpy.ops.object.select_all(action='DESELECT')
    for ob in coll.objects: ob.select_set(True)
    bpy.context.view_layer.update()
    bpy.ops.export_scene.gltf(filepath=str(dest/(key+'.glb')),export_format='GLB',use_selection=True,export_yup=True,export_cameras=False,export_lights=False,export_extras=True)
    root.location.x=x
    rigs.append(root)
    faces.clear()
    set_frame()

def hisor():
    # Gate axis follows the surveyed approach steps and footway. Model only
    # the central gateway and two short curtain-wall returns, not the whole hill.
    box('Granite',0,.2,-1.42,18,6.15,1.68)
    for i in range(5):
        box('Stone',0,-3.74+i*.33,-.48+i*.154,8.7,.34,.18)
    for sign in [-1,1]:
        x=sign*6.32
        box('Fired clay',x,-.2,-.79,6.1,5.9,1.43)
        turn('Adobe',x,0,[(.46,2.9),(4,2.7),(7.65,2.39),(10.94,1.98),(13.67,1.64)],40)
        for z,r,h in [(.52,2.95,.16),(7.54,2.5,.16),(10.87,2.08,.19),(13.58,1.72,.2)]:
            pipe('Ochre',x,0,z,r,h,40)
        dome('Adobe',x,0,13.77,1.68,1.02,.08)
        for j in range(12):
            a=tau*j/12
            set_frame(x,0,a)
            box('Shadow',0,-2.483,6.17,.115,.116,.51)
        for z in [8.58,11.42]:
            for j in range(5):
                a=tau*j/5
                set_frame(x,0,a,True)
                # Narrow arched lookouts, with a stone sill and dark reveals.
                lancet(0,-.005,z,.301,z+1.04,.35,'Fired clay','Shadow',.085,7)
                box('Ochre',0,-.038,z-.074,.83,.21,.103)
        set_frame()
        box('Adobe',sign*10.8,1.75,-1.29,5.1,1.5,7.73)
        box('Ochre',sign*10.8,1.75,6.41,5.18,1.61,.17)
        for j in range(6):
            u=sign*(8.63+j*.84)
            box('Adobe',u,1.75,6.58,.634,1.32,.61)
            roof=[(u-.315,6.58+.61),(u+.315,6.58+.61),(u,7.58)]
            face('Adobe',[(a,1.09,b) for a,b in roof])
            face('Adobe',[(a,2.41,b) for a,b in reversed(roof)])
            for d in [-1,1]:
                face('Adobe',[(a,y,b) for a,y,b in [(u+d*.315,1.09,7.19),(u+d*.315,2.41,7.19),(u,2.41,7.58),(u,1.09,7.58)]][::d])
    # Opening through the full thickness of the facade with a second nested arch.
    portal(0,-1.227,.21,9.4,3.74,8.1,2.68,3.83,2.31,'Adobe')
    portal(0,-1.623,.21,6.04,.395,8.98,2.68,3.83,2.31,'Adobe')
    strip('Ochre',arch(0,2.68,3.83,2.31,.22),arch(0,2.91,3.83,2.56,.22),-1.66)
    box('Ochre',0,-1.44,9.17,6.2,.65,.16)
    for i in range(7):
        box('Shadow',i*.81-2.43,-1.651,7.34,.108,.071,.425)
    box('Fired clay',0,-1.614,8.44,5.63,.101,.22)
    # Open leaves folded against the reveals, with iron battens.
    for s in (-1,1):
        box('Walnut',s*2.53,.35,.26,.172,2.46,3.52)
        for j in range(9):
            box('Bronze',s*2.436,-.78+j*.285,.3,.047,.025,3.44)
        for z in (.7,2.19,3.38):
            box('Shadow',s*2.396,.35,z,.066,2.43,.09)
    flush('hisor',-73)


def mosaic_portal(x,y,w,height,r,spring,rise,depth):
    # A decorated iwan with a deep, shaded arch. No photographic tile textures.
    portal(x,y,0,w,depth,height,r,spring,rise,'Girih')
    for sign in [-1,1]:
        a=x+sign*(w*.5-.12)
        box('Lapis',a,y-.075,.28,.195,.14,height-.31)
        box('Fret',a-sign*.139,y-.083,.28,.074,.13,height-.31)
        box('Fret',x+sign*(r+.32),y-.09,.1,.075,.139,height-.38)
        box('Granite',x+sign*(w/2+r)/2,y-.04,-.08,w/2-r,.24,1.01)
    box('Fret',x,y+depth/2,height-.05,w+.2,depth+.26,.132)
    box('Lapis',x,y+depth/2,height+.063,w+.28,depth+.32,.093)
    side=arch(x,r,spring,rise,.83)
    for m,size in [('Fret',.079),('Lapis',.21),('Fret',.295)]:
        outer=arch(x,r+size,spring,rise+size,.83)
        strip(m,side,outer,y-.028)
        side=outer
    peak=height-.33
    for p,q in zip(side[1:-1],side[2:-1]):
        face('Lapis',[(a,y-.032,b) for a,b in [p,q,(q[0],peak),(p[0],peak)]])
    for sign in [-1,1]:
        rosette(x+sign*(r*.79),y-.04,spring+rise*.891,r*.134)
    box('Fret',x,y-.04,peak,2*r+.65,.11,.072)


def kokgumbaz():
    # Length and width taken from the OSM block including the enclosed court.
    box('Granite',0,1,-1.09,34.4,39.09,1.14)
    box('Ochre',0,13.1,.04,33.9,10.7,9.1)
    box('Fret',0,13.1,9.1,34.2,10.91,.16)
    for s in [-1,1]:
        for j in range(3):
            x = (9.48 + j*2.873)*s
            lancet(x,7.72,.93,.909,5.556,1.42,'Adobe','Fired clay')
            lattice(x,7.647,1.036,1.79,4.49,4,8)
    box('Ochre',0,20.2,.04,7.8,4.26,8.9)
    pipe('Turquoise',0,11.48,8.99,5.47,2.37,40)
    for z in [9.1,9.68,10.29,11.25]:
        pipe('Fret',0,11.48,z,5.535,.094,40)
    dome('Turquoise',0,11.48,11.36,5.55,4.41)
    pipe('Bronze',0,11.48,15.7,.092,.684)
    for z,r in [(15.79,.22),(16.06,.13)]:
        pipe('Gold leaf',0,11.48,z,r,.137)
    mosaic_portal(0,4.7,15.75,13.23,4.63,6.93,3.72,3.12)
    for s in [-1,1]:
        x=s*6.26
        for j in range(3):
            zz=1.18+j*3.921
            fret(x,4.602,zz,2.005,3.61,'Fret',.091)
            lancet(x,4.55,zz+.19,.799,zz+2.56,.735,'Fret','Lapis',.061)
            for dz in (1.03,2.122):
                rosette(x,4.519,zz+dz,.487,'Turquoise')
    box('Ochre',0,4.638,11.756,9.23,.19,1.02)
    fret(0,4.49,11.72,9.284,1.11,'Lapis',.095)
    box('Girih',0,7.615,.02,9.51,.315,10.427)
    lancet(0,7.393,.132,2.812,4.795,2.239,'Lapis','Walnut',.18)
    lattice(0,7.198,.16,5.47,4.41,16,12)
    doors(0,6.967,.193,1.72,2.43)
    for j in range(3):
        box('Stone',0,6.2+j*.29,.048+j*.064,5.52,.31,.087)
    # Long classroom flanks around the courtyard.
    for s in [-1,1]:
        set_frame()
        box('Ochre',s*14,-5.435,0,6.09,26.371,5.686)
        box('Fret',s*14,-5.435,5.606,6.355,26.511,.178)
        for j in range(6):
            y=-16.37+j*4.35
            set_frame(s*10.95,y,-s*pi/2)
            lancet(0,-.038,.427,1.556,3.33,1.215,'Adobe','Fired clay',.132)
            lattice(0,-.095,.477,3.01,2.762,9,5)
            box('Ochre',1.973,-.053,0,.29,.26,5.548)
            if s<0:
                pipe('Walnut',1.953,-2.395,.055,.099,4.13,10)
                pipe('Bronze',1.953,-2.395,3.765,.19,.28,10)
                box('Walnut',0,-1.61,4.102,4.35,3.22,.125)
                box('Fret',0,-3.2,4.06,4.35,.075,.109)
    set_frame()
    for s in [-1,1]:
        box('Ochre',s*7.471,-16.305,.016,7,4.55,5.76)
        box('Fret',s*7.471,-16.305,5.7,7.177,4.61,.138)
        for j in range(3):
            lancet(s*(5.19+2.335*j),-18.603,.645,.79,3.431,1.126,'Adobe','Walnut',.081)
    portal(0,-19.811,0,8.095,5.985,7.287,2.29,3.371,2.025,'Ochre')
    strip('Lapis',arch(0,2.294,3.371,2.025,.082),arch(0,2.551,3.371,2.285,.082),-19.847)
    for s in [-1,1]:
        box('Girih',s*3.414,-19.84,.41,.77,.131,6.54)
    box('Turquoise',0,-16.814,7.26,8.333,6.096,.181)
    flush('kokgumbaz',0)


def hamadoni():
    # Three perpendicular wings of the mapped shrine and its four gilt domes.
    for x,y,w,d,h in [(-3.672,3.604,13.695,14.237,5.3),(.313,-8.174,8.568,9.77,7.08),(8.051,2.092,10.057,8.49,5.684)]:
        box('Granite',x,y,-1.174,w+.24,d+.19,1.7)
        box('Brick',x,y,.526,w,d,h-.526)
        box('Fired clay',x,y,h-.117,w+.17,d+.19,.18)
    for x,y,z,r,h in [(.211,-7.97,7.078,4.115,3.865),(-6.032,.937,5.271,4.17,3.44),(8.241,2.091,5.68,3.148,2.24),(-6.337,7.418,5.271,2.503,1.938)]:
        dome('Gold leaf',x,y,z,r,h,.205)
        pipe('Bronze',x,y,z+h-.039,.048,.267,12)
    mosaic_portal(.276,-14.598,8.362,9.585,2.127,4.89,2.051,1.675)
    box('Ochre',.276,-13.074,.536,4.168,.149,6.427)
    doors(.276,-13.213,.258,1.998,2.34)
    lattice(.276,-13.216,3.26,1.15,1.295,5,6)
    fret(.276,-13.295,3.02,1.645,1.755,'Lapis')
    rosette(.276,-13.323,5.441,.73,'Lapis')
    for s in [-1,1]:
        x=.276+s*1.559
        for j in range(6):
            rosette(x,-13.253,1.109+j*.721,.232,'Girih')
    for i in range(3):
        box('Granite',.276,-14.406+i*.37,.078*i,4.276,.399,.095)
    # The paired timber shelters and outward-sloping eaves flank the entrance.
    for s in (-1,1):
        x=.276+s*2.59
        for y in (-14.895,-16.477,-18.06):
            box('Bronze',x,y,.066,.112,.123,2.39)
            box('Walnut',x,y,0,.175,.189,.23)
            box('Walnut',x,y,2.19,.21,.2,.224)
            box('Bronze',x,y,2.35,1.163,.086,.104)
        box('Bronze',x,-16.472,.248,.054,3.229,.455)
        box('Walnut',x,-16.472,.713,.108,3.263,.073)
        box('Walnut',x+s*.182,-16.472,.413,.42,3.144,.077)
        box('Bronze',x,-16.472,2.378,.13,3.419,.153)
        for i in range(4):
            box('Stone',x+s*(i-1.5)*.334,-16.472,2.572-i*.041,.345,3.539,.086)
    lancet(8.785,-2.211,2.68,.599,3.57,.448,'Brick','Shadow')
    lattice(8.785,-2.331,2.725,1.179,.776,4,4)
    doors(8.785,-2.287,.047,1.35,2.229)
    for y in [-11.208,-7.753,-4.499]:
        for s in (-1,1):
            set_frame(.313+s*4.291,y,s*pi/2)
            lancet(0,-.033,1.351,.809,3.604,.911,'Ochre','Fired clay')
    set_frame()
    flush('hamadoni',76)


def panjrud():
    # Octagonal fired-brick drum, blind-arcade frieze and turquoise dome.
    a=7.751
    b=a*tan(pi/8)
    ring=lambda k:[(sin((j+.5)*pi/4)*k/cos(pi/8),-cos((j+.5)*pi/4)*k/cos(pi/8)) for j in range(8)]
    prism('Stone',ring(a+.448),-1.045,1.57)
    prism('Brick',ring(a),.522,7.211)
    for z,m,s,h in [(1,'Adobe',.124,.122),(5.731,'Fired clay',.212,.129),(5.863,'Adobe',.211,.074),(7.691,'Ochre',.198,.205),(7.885,'Granite',.229,.146)]:
        prism(m,ring(a+s),z,h)
    for j in range(8):
        set_frame(sin(j*pi/4)*a,-cos(j*pi/4)*a,j*pi/4)
        for s in [-1,1]:
            box('Adobe',s*(b-.179),-.077,.48,.291,.195,7.18)
            box('Fired clay',s*2.166,-.046,.525,.188,.153,5.131)
        fret(0,-.086,.552,4.107,4.884,'Fired clay',.214)
        lancet(0,-.169,.522,1.283,3.172,1.145,'Ochre','Fired clay',.147)
        if not j:
            lancet(0,-.196,.553,1.056,2.96,.941,'Adobe','Shadow',.071)
            lattice(0,-.239,2.702,1.927,.532,8,2)
            doors(0,-.249,.558,1.971,2.04)
            for i in range(4):
                box('Stone',0,-1.885+i*.37,.137*i,6.48,.39,.143)
        else:
            for i in range(3):
                for s in (-1,1):
                    rosette(.571*s,-.186,1+i*.811,.383,'Adobe')
            rosette(0,-.186,3.431,.401,'Adobe')
        for i in range(6):
            x=(i-2.5)*.938
            lancet(x,-.045,5.997,.265,6.961,.293,'Ochre','Fired clay',.087,5)
    set_frame()
    pipe('Brick',0,0,8.009,4.204,.351,40)
    dome('Turquoise',0,0,8.298,4.195,2.902)
    flush('panjrud',139)


hisor()
kokgumbaz()
hamadoni()
panjrud()
bpy.ops.wm.save_as_mainfile(filepath=str(work/'Taj-landmarks.blend'),compress=True)

if '--render' in args:
    # Studio proof lighting. The ground and cameras are not in the game exports.
    scene.render.engine='CYCLES'
    scene.cycles.samples=20
    scene.cycles.use_denoising=False
    scene.cycles.max_bounces=3
    scene.render.resolution_percentage=100
    scene.render.resolution_x=1024
    scene.render.resolution_y=640
    scene.world=bpy.data.worlds.new('Diffuse sky')
    scene.world.use_nodes=True
    scene.world.node_tree.nodes.get('Background').inputs[0].default_value=(.56,.718,.86,1)
    scene.world.node_tree.nodes.get('Background').inputs[1].default_value=.89
    bpy.ops.mesh.primitive_plane_add(size=1800, location=(0,0,.038))
    floor=bpy.context.object
    surface('Court',(198,186,163))
    floor.data.materials.append(mats['Court'])
    bpy.ops.object.light_add(type='SUN')
    sun=bpy.context.object
    sun.data.energy=3.83
    sun.data.angle=.045
    sun.data.color=(1,.87,.666)
    bpy.ops.object.camera_add()
    camera=bpy.context.object
    camera.data.lens=47
    scene.camera=camera
    for rig in rigs:
        if len(args)>3 and rig.name not in args[3:]:
            continue
        for other in rigs:
            for child in other.children: child.hide_render=other!=rig
        for key,x,y,z,d,t in {
          'hisor':[('hisor',14,-41,14,.2,5.981)],
          'kokgumbaz':[('kokgumbaz',-2.1,-12.86,3.51,7.43,7.83),('kokgumbaz-court',28,-73,39,0,3.4)],
          'hamadoni':[('hamadoni',8.215,-49.41,14.1,-5.91,4.044)],
          'panjrud':[('panjrud',4,-34,10,0,4.19)]}[rig.name]:
            camera.data.lens=28 if key=='kokgumbaz' else 47
            anchor=rig.matrix_world
            camera.location=anchor@Vector((x,y,z))
            camera.rotation_euler=(anchor@Vector((0,d,t))-camera.location).to_track_quat('-Z','Y').to_euler()
            sun.rotation_euler=(anchor.to_3x3()@Vector((-5,6,-8))).to_track_quat('-Z','Y').to_euler()
            scene.render.filepath=str(work/(key+'.png'))
            bpy.ops.render.render(write_still=True)
