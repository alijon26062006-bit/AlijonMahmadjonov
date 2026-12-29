"""Build the continuous Tajikistan map.

python tools/taj_map.py tj.pbf elev web/map_tj
Dependencies: osmium, shapely, numpy, Pillow, scipy. See TAJIKISTAN.md.
Raster input: Copernicus GLO-90 tiles named LAT-LON.tif (SW corner).
"""
import argparse
import collections
import gzip
import json
import math
import re
import struct
from pathlib import Path

import numpy as np
import osmium as osm
import shapely as geo
from scipy.ndimage import map_coordinates
from scipy.spatial import cKDTree
from PIL import Image

R = 6371008.8
RAD = math.pi / 180
TILE = 20000
CELL = 500
N = TILE // CELL
KINDS = [
    'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified',
    'residential', 'living_street', 'service', 'track', 'road', 'pedestrian',
    'cycleway', 'footway', 'path', 'steps', 'bridleway',
]
HIGHWAY = {kind: i+1 for i,kind in enumerate(KINDS)}
W = [0, 14, 11, 10, 8, 7, 6, 6, 5, 4, 3.6, 5, 4, 2.5, 2.1, 1.3, 1.9, 1.6]
SITES = {'attraction','museum','viewpoint','artwork','gallery','theme_park','zoo'}
HISTORIC = {'fort','castle','monument','archaeological_site','memorial','ruins'}
PLACES = ['city','town','village','hamlet','isolated_dwelling']
def project(lon,lat):
    # Spherical transverse Mercator, central meridian 71 E. +z south.
    l = (lon-71)*RAD
    b = lat*RAD
    return (400000 + R*math.atanh(math.cos(b)*math.sin(l)),
            270000 + R*(39*RAD-math.atan2(math.tan(b),math.cos(l))))

def reverse(x,z):
    a,b = (x-400000)/R, 39*RAD+(270000-z)/R
    return 71+np.arctan2(np.sinh(a),np.cos(b))/RAD,np.arcsin(np.sin(b)/np.cosh(a))/RAD

def border(file):
    for rel in osm.FileProcessor(file,osm.osm.RELATION).with_filter(osm.filter.IdFilter([214626])):
        ids = [m.ref for m in rel.members if m.type=='w']
    edges=[]
    for way in osm.FileProcessor(file,osm.osm.NODE|osm.osm.WAY).with_locations().with_filter(
            osm.filter.EntityFilter(osm.osm.WAY)).with_filter(osm.filter.IdFilter(ids)):
        edges.append(geo.LineString([project(n.lon,n.lat) for n in way.nodes]))
    assert len(ids)==len(edges)
    rings=geo.get_parts(geo.line_merge(geo.MultiLineString(edges)))
    assert all(r.is_closed for r in rings)
    region = geo.build_area(geo.MultiLineString(edges))
    assert region.is_valid and 135000 < region.area/1e6 < 149000, region.area
    geo.prepare(region)
    return region

def write(out,name,raw):
    with (out/name).open('wb') as f:
        with gzip.GzipFile(filename='',fileobj=f,mode='wb',mtime=0,compresslevel=6) as z:
            z.write(raw)
def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()

def dem(directory):
    mosaic=np.zeros((7200,10800),np.float32)
    for y in range(36,42):
        for x in range(67,76):
            file = directory / f'{y}-{x}.tif'
            if y==41 and x>70: continue
            with Image.open(file) as im:
                assert im.size==(1200,1200) and im.mode=='F'
                mosaic[(41-y)*1200:(42-y)*1200,(x-67)*1200:(x-66)*1200]=np.asarray(im)
    def sample(x,z):
        lon,lat = reverse(x,z)
        return np.rint(map_coordinates(mosaic, [(42-lat)*1200,(lon-67)*1200],order=1,mode='nearest')).astype('<i2')
    return sample

def num(s):
    if s is None: return 0
    m = re.match(r'^(\d+(?:[.,]\d+)?)\s*(?:m|м)?$',s.strip())
    return float(m[1].replace(',','.')) if m else 0

def pack(data,kind,meta,pts,stats):
    # The coordinates are absolute quarter-metres at the anchor. Deltas are
    # signed 16-bit, with a reserved escape for long edges of lakes.
    x,z=pts[len(pts)//2]
    i,j = int(x//TILE),int(z//TILE)
    slot=int(z//CELL)%N*N+int(x//CELL)%N
    out=data[i,j][slot]
    a,b=pts[0]
    out.extend(struct.pack('<BHHii',kind,meta,len(pts),round(a*4),round(b*4)))
    a,b=round(a*4),round(b*4)
    for p,q in pts[1:]:
        c,d=round(p*4),round(q*4)
        if abs(c-a)>32767 or abs(d-b)>32767: out.extend(struct.pack('<hii',-32768,c,d))
        else: out.extend(struct.pack('<hh',c-a,d-b))
        a,b=c,d
    stats['features']+=1

def build(file,heights,out):
    out.mkdir(exist_ok=True,parents=True)
    reader= osm.io.Reader(str(file))
    stamp=reader.header().get('osmosis_replication_timestamp')
    reader.close()
    area=border(file)
    stats=collections.Counter()
    print('National boundary',area.area/1e6,'km²',stamp,flush=True)
    rings=[[round(k) for p in ring.coords for k in p] for poly in geo.get_parts(area)
           for ring in [poly.exterior,*poly.interiors]]
    tiles=collections.defaultdict(lambda: collections.defaultdict(bytearray))
    airports=[]; places=[]; overview=[]; rivers=[]; anchors=[]
    kinds=collections.Counter()
    lakes=[]
    def named(t,p):
        name=t.get('name:ru') or t.get('name') or t.get('name:tg')
        if not name or len(name)>95: return
        kind=t.get('place','')
        code=PLACES.index(kind) if kind in PLACES else 5 if t.get('tourism') in SITES or t.get('historic') in HISTORIC else 6 if t.get('natural') in ('peak','waterfall','lake') else 7 if t.get('leisure')=='park' else None
        if code is None or not geo.contains_xy(area,*p):return
        alias=' '.join(dict.fromkeys(t.get(n) for n in ('name:tg','name','name:en') if t.get(n) and t.get(n)!=name))
        places.append([name,round(p[0]),round(p[1]),code,alias])
    # Boundaries are checked once per feature here and on every user move in game.
    processor=osm.FileProcessor(file,osm.osm.NODE|osm.osm.WAY).with_locations().with_filter(
        osm.filter.KeyFilter('place','tourism','historic','natural','highway','building','building:part','waterway','aeroway','leisure','landuse'))
    for item in processor:
        t=item.tags
        if item.is_node():
            named(t,project(item.location.lon,item.location.lat))
            continue
        if len(item.nodes)<2:continue
        high=t.get('highway','').removesuffix('_link')
        road=HIGHWAY.get(high)
        building=t.get('building') or t.get('building:part')
        river=t.get('waterway')
        natural=t.get('natural')
        runway=t.get('aeroway')=='runway'
        park=t.get('leisure') in ('garden','park') or t.get('landuse') in ('forest','orchard','grass','village_green') or natural=='wood'
        water=natural=='water' or river=='riverbank'
        stream=river in ('stream','river','canal')
        if not (road or runway or building or park or water or stream or 'tourism' in t or 'historic' in t):continue
        if not item.nodes[0].location.valid():continue
        pts=[project(n.lon,n.lat) for n in item.nodes if n.location.valid()]
        if len(pts)<2: continue
        x,z=pts[len(pts)//2]
        if not geo.contains_xy(area,x,z) and not (stream or road or water):continue
        if 'leisure' in t or 'tourism' in t or 'historic' in t or 'place' in t:
            named(t,(sum(a for a,b in pts)/len(pts),sum(b for a,b in pts)/len(pts)))
        if runway:
            a,b=pts[0],pts[-1]
            length=math.dist(a,b)
            if length<700 or not geo.contains_xy(area,*a) or not geo.contains_xy(area,*b):continue
            airports.append([item.id,*map(round,a+b),t.get('ref','')])
            continue
        if building and building!='no' and len(pts)>=4 and pts[0]==pts[-1]:
            h=num(t.get('height'))
            if h:stats['height']+=1
            elif (levels:=num(t.get('building:levels'))):
                h=levels*3.1+.9
                stats['levels']+=1
            else:
                h={'apartments':15,'residential':7,'hotel':13,'school':10,'commercial':8,'industrial':7,
                   'office':12,'church':14,'mosque':13,'garage':2.9,'garages':3,'shed':2.8,'house':4.2}.get(building,3.8+item.id%6*.36)
            flag=1 if building in ('industrial','commercial','warehouse','school','retail') else 2 if h>8 else 0
            pack(tiles,32+flag,max(15,min(3000,round(h*10))),pts[:-1],stats)
            stats['buildings']+=1
        elif road or stream:
            code=road or (24 if river=='river' else 25)
            width=num(t.get('width'))
            if not width:
                width= W[road] if road else 24 if river=='river' else 3 if river=='canal' else 1.8
                if road and road<=9:
                    lanes=num(t.get('lanes'))
                    if lanes:width=max(3.2,min(24,lanes*3.35+.65))
            flags=(t.get('oneway') in ('yes','1','true','-1') or t.get('junction')=='roundabout')
            if t.get('oneway')=='-1':pts.reverse()
            flags= int(flags) | (2 if t.get('bridge') not in (None,'no') else 0) | (4 if 'tunnel' in t else 0)
            if t.get('access') in ('private','no') or t.get('motor_vehicle')=='no':flags|=8
            if t.get('surface') in ('gravel','ground','unpaved','dirt','sand','fine_gravel','compacted') or code==10:flags|=16
            meta=flags*1024+min(1023,max(6,round(width*10)))
            if road:
                stats['highways']+=1;kinds[high]+=1
            if code<=5 or code==24:
                line=geo.LineString(pts).simplify(65 if road else 110)
                flat=[round(c/10) for p in line.coords for c in p]
                if code==24:rivers.append(flat)
                elif not flags&8:overview.append([code,*flat])
            # Short runs allow nearby loading without chopping the roads at tile seams.
            part=[pts[0]];run=0
            for a,b in zip(pts,pts[1:]):
                d=math.dist(a,b)
                if d<.12:continue
                steps=math.ceil(d/230)
                for k in range(1,steps+1):
                    q=b if k==steps else (a[0]+(b[0]-a[0])*k/steps,a[1]+(b[1]-a[1])*k/steps)
                    part.append(q);run+=d/steps
                    if run>=205:
                        pack(tiles,code,meta,part,stats)
                        part=[q];run=0
                if road:
                    stats['drive_m' if road<=11 else 'walk_m']+=round(d)
                    if code<=8 and not flags&12 and (d>25 or not len(anchors)%5):
                        anchors.append((a[0],a[1],math.atan2(b[0]-a[0],a[1]-b[1]),code))
            if len(part)>1:pack(tiles,code,meta,part,stats)
        elif (water or park) and len(pts)>=4 and pts[0]==pts[-1]:
            geom=geo.Polygon(pts)
            if geom.area<80: continue
            if geom.area>100000 and water:
                lakes.append([round(k/10) for p in geom.simplify(35).exterior.coords for k in p])
            if geom.length>1000:
                geom=geo.make_valid(geom)
                # Clip large vegetation/water polygons to avoid invisible lakes at their shores.
                l,t0,r,b=geom.bounds
                if geom.area>500000000:continue
                for i in range(math.floor(l/700),math.ceil(r/700)):
                    for j in range(math.floor(t0/700),math.ceil(b/700)):
                        piece=geo.clip_by_rect(geom,700*i,700*j,700*(i+1),700*(j+1))
                        for f in geo.get_parts(piece):
                            if f.geom_type=='Polygon' and f.area>90:
                                pack(tiles,26 if water else 27,0,list(f.simplify(1.5).exterior.coords)[:-1],stats)
            else:pack(tiles,26 if water else 27,0,pts[:-1],stats)
    print('Features',stats,'Airports',airports,flush=True)
    A=np.asarray(anchors)
    tree=cKDTree(A[:,:2])
    for p in places:
        _,ids=tree.query(p[1:3],k=12)
        for k in sorted(ids,key=lambda k: math.hypot(A[k][0]-p[1],A[k][1]-p[2])+A[k][3]*22):
            x,z,h,_=A[k]
            if geo.contains_xy(area,x,z):
                p.extend([round(x),round(z),round(h,4)])
                break
    places.sort(key=lambda v:(v[3],v[0]))
    print('Places',len(places),flush=True)
    for (i,j),cells in tiles.items():
        header=bytearray(b'TJC1')
        header.extend(struct.pack('<H',len(cells)))
        content=bytearray()
        for n,cell in sorted(cells.items()):
            header.extend(struct.pack('<HI',n,len(cell)))
            content.extend(cell)
        write(out,f'v{i}-{j}.bin.gz',header+content)
    elevation=dem(heights)
    terrain=[]
    for i in range(40):
        for j in range(27):
            x,z=i*TILE,j*TILE
            if not geo.intersects(area,geo.box(x-3200,z-3200,x+TILE+3200,z+TILE+3200)):continue
            terrain.append([i,j])
            a,b=np.meshgrid(x+np.arange(201)*100,z+np.arange(201)*100)
            d=elevation(a,b)
            d[:,1:]=np.diff(d,axis=1)
            write(out,f'h{i}-{j}.bin.gz',d.tobytes())
    a,b=np.meshgrid(np.arange(801)*1000,np.arange(541)*1000)
    write(out,'h.bin.gz',elevation(a,b).tobytes())
    print('Tiles',len(terrain),len(tiles),flush=True)
    manifest=dict(version=1,stamp=stamp,rings=rings,places=places,airports=airports,overview=overview,
                  rivers=rivers,lakes=lakes,terrain=terrain,tiles=list(tiles),stats=stats,roads=kinds)
    write(out,'atlas.bin.gz',encode(manifest))
    (out/'stats.json').write_bytes(encode(dict(stamp=stamp,counts=stats,roads=kinds,places=collections.Counter(p[3] for p in places))))
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ['file','heights','out']:parser.add_argument(arg,type=Path)
    args=parser.parse_args()
    build(str(args.file),args.heights,args.out)
