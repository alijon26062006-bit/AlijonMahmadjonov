// node tools/qc_taj.mjs — independent offline check of the shipped atlas and flight physics.
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { Atlas, Border, TILE, CELL, vectorTile, degrees, project, airports, parked, onStrip, fly, dist }
  from '../web/src/taj-data.js';

// Control points in the 2026-12-28 Geofabrik extract, read independently with pyosmium.
// © OpenStreetMap contributors, ODbL 1.0 — https://www.openstreetmap.org/copyright
// Update these fixtures when refreshing the source data or changing the order of c0…c79.
// Node ID, name, longitude, latitude. Repeated names are different locations.
const cities = [
  [1813877089, 'Бохтар', 68.7820957, 37.8357217],
  [366229444, 'Бустан', 69.6988599, 40.2355209],
  [287905725, 'Вахдат', 69.0172675, 38.5614133],
  [10671831815, 'Гиссар', 68.5579161, 38.5297202],
  [2381990033, 'Гулистан', 69.7980606, 40.2670118],
  [27547977, 'Душанбе', 68.785433, 38.5767045],
  [249278903, 'Истаравшан', 68.9956351, 39.9080152],
  [972207771, 'Истиклол', 69.6415178, 40.5662018],
  [271645383, 'Исфара', 70.6132286, 40.1235245],
  [271643214, 'Канибадам', 70.4254538, 40.2908394],
  [11342465163, 'Куляб', 69.7739482, 37.9081024],
  [271666345, 'Левакант', 68.9255931, 37.8718162],
  [288384192, 'Нурек', 69.3081146, 38.3896911],
  [271664614, 'Пенджикент', 67.6141456, 39.4961693],
  [1830741873, 'Рогун', 69.7572332, 38.695202],
  [364463217, 'Турсунзаде', 68.2317099, 38.5138769],
  [271687522, 'Хорог', 71.548922, 37.4909171],
  [246078046, 'Худжанд', 69.6191174, 40.2842191],
  [2503241202, 'Абдурахмана Джами', 68.8029959, 37.9491273],
  [5930070304, 'Адрасман', 69.9867142, 40.6480761],
  [2503630306, 'Балх', 68.6617267, 37.5868045],
  [6900413159, 'Бохтариён', 68.7304228, 37.8813746],
  [13819464280, 'Боғистон', 68.4340842, 38.5308443],
  [2426684592, 'Бустан', 69.3342323, 40.5253991],
  [6860053589, 'Бустонкала', 68.8304568, 37.8461278],
  [13622219529, 'Вамар', 71.5802819, 37.941689],
  [5334113002, 'Вахдат', 71.2001393, 39.219213],
  [2503241199, 'Вахш', 68.8372632, 37.7162784],
  [2496787219, 'Ганчи', 69.1345113, 39.9602062],
  [450766812, 'Гарм', 70.3738916, 39.0274695],
  [2501980963, 'Гафуров', 69.7295878, 40.221587],
  [271642244, 'Дангара', 69.3321224, 38.0954432],
  [11065084307, 'Дарбанд', 70.1164332, 38.8938646],
  [271756383, 'Дусти', 68.6788357, 37.350605],
  [6900341726, 'Зарнисор', 68.856677, 37.8175807],
  [2497934311, 'Зафарабад', 68.8521506, 40.1763985],
  [367924218, 'Зеравшан', 68.5352514, 39.1842309],
  [2503241201, 'Исмоили Сомони', 68.8005061, 37.7660825],
  [3957846966, 'Ишкашим', 71.6142247, 36.726816],
  [5641652796, 'Кансай', 69.7016591, 40.492348],
  [2518625092, 'Мехнатабад', 68.95565, 40.1968771],
  [2496981337, 'Мехрабад (Пролетарск)', 69.5006461, 40.1674291],
  [7431371545, 'Мирзо Турсунзода', 68.800807, 38.504822],
  [10671784910, 'Мирзо Турсунзода', 68.3313212, 38.529509],
  [366860645, 'Московский', 69.6254029, 37.6652522],
  [1799686827, 'Муминабад', 70.0272544, 38.1090077],
  [249151574, 'Мургаб', 73.9668836, 38.1709568],
  [6932918689, 'Навабад', 70.1521191, 39.0095603],
  [4887205915, 'Навгарзан', 70.4317076, 40.9966081],
  [2496981336, 'Навкат', 69.3726841, 40.1506469],
  [13521445545, 'Навобод', 68.67476, 38.5290161],
  [2377765337, 'Нафтабад', 70.5700515, 40.2180345],
  [2500455743, 'Нурафшан', 70.4700205, 40.2078922],
  [13521445546, 'Нуъмон Розиқ', 69.0156055, 38.5742593],
  [2032607766, 'Обигарм', 69.7134525, 38.7182807],
  [2503057092, 'Обикиик', 68.6741077, 38.1642006],
  [2511410567, 'Обшорон', 69.380177, 40.5761804],
  [6856876009, 'Орзу', 68.8174839, 37.5588118],
  [5971254469, 'Палас', 69.7446154, 40.3120489],
  [2503630312, 'Пархар', 69.4003889, 37.4932136],
  [271755152, 'Пяндж', 69.0947128, 37.2422965],
  [1577904854, 'Сомониён', 68.7738867, 38.4419092],
  [3270212291, 'Сугдиян', 69.4307708, 40.4879029],
  [2518625094, 'Суғдиён', 68.7456258, 40.1589185],
  [7487380601, 'Сырдарья', 69.7242325, 40.2522354],
  [1295847953, 'Тавилдара', 70.4841338, 38.6976345],
  [2504011115, 'Таджикабад', 70.8479332, 39.1148012],
  [7306625801, 'Такоб', 68.8978386, 38.8381115],
  [3223122336, 'Темурмалик', 69.5890981, 38.0494688],
  [7028188672, 'Хаётинав', 68.8907422, 38.1357417],
  [1799673975, 'Ховалинг', 69.9728374, 38.3455653],
  [6888584194, 'Хуррамдиёр', 68.4470961, 37.5669005],
  [367851604, 'Чарух-Дайран', 69.6672424, 40.3951739],
  [7029456739, 'Шайдон', 70.3597068, 40.6601966],
  [7351090003, 'Шарора', 68.6569734, 38.4960422],
  [1573694697, 'Шахритус', 68.1438187, 37.2665198],
  [271645808, 'Шураб', 70.5411511, 40.0462667],
  [379294951, 'Яван', 69.046985, 38.3177385],
  [2503517017, 'Қубодиён', 68.1837869, 37.4059808],
  [366857557, 'Ҳулбук', 69.6427389, 37.8053722]
];

// OSM way ID, longitude/latitude of the first and last runway nodes.
const runways = [
  [23343879, 68.6577114, 38.5107141, 68.6883158, 38.5137257],
  [24988179, 68.8619918, 37.8778688, 68.8666875, 37.8568327],
  [26979424, 70.5003019, 40.3423906, 70.5266814, 40.3455388],
  [30922719, 74.0117296, 38.1865126, 74.037984, 38.1944084],
  [32605322, 71.570228, 37.9426289, 71.58075, 37.9394638],
  [32620178, 69.810241, 38.0011719, 69.8006762, 37.9747051],
  [32621947, 69.653212, 37.6356231, 69.6375908, 37.6459538],
  [32622970, 71.5173854, 37.4957244, 71.5095761, 37.5109133],
  [35354666, 70.6502298, 40.1191978, 70.6834148, 40.123774],
  [80007635, 70.2817209, 39.0038881, 70.2988732, 39.0041291],
  [181728354, 68.8065722, 38.5437357, 68.8376427, 38.5436701],
  [188676353, 69.9908313, 38.3693518, 69.9831252, 38.360448],
  [194584181, 67.6116958, 39.475542, 67.5993158, 39.4890689],
  [221855560, 68.5200233, 39.4090496, 68.5258123, 39.4015086],
  [229290075, 69.676878, 40.2134585, 69.710433, 40.2169588],
  [377332157, 69.0868456, 37.2634058, 69.0976121, 37.2503836],
  [495600290, 68.6789012, 37.377865, 68.6868373, 37.3666593],
  [542930585, 70.193879, 37.7564938, 70.1981167, 37.7633084],
  [894696968, 69.3778145, 37.467467, 69.3839943, 37.4728146],
  [962378057, 71.5935833, 36.7349544, 71.6002044, 36.72888],
  [1018614974, 71.2062168, 39.217636, 71.2095736, 39.2252615],
  [1164689129, 68.1039312, 37.2793089, 68.1080574, 37.2922035]
];

const map = new URL('../web/map_tj/', import.meta.url);
const opened = new Set();
function read(key) {
  const file = key + '.bin.gz';
  const raw = gunzipSync(readFileSync(new URL(file, map)));
  opened.add(file);
  // Pass an exact view of the inflated bytes, as fetch(...).arrayBuffer() does.
  return raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength);
}
const stats = JSON.parse(readFileSync(new URL('stats.json', map), 'utf8'));
const info = JSON.parse(new TextDecoder().decode(read('atlas')));
const atlas = new Atlas(info, read('h'), async key => read(key));
assert.equal(stats.stamp,info.stamp);
assert.deepEqual(stats.counts,info.stats);
assert.deepEqual(stats.roads,info.roads);
assert.equal(atlas.sources.size,info.tiles.length+info.terrain.length);
assert.equal(TILE/CELL,40);
const listed = readdirSync(map).sort();
assert.deepEqual(listed, ['atlas.bin.gz','h.bin.gz','stats.json', ...Array.from(atlas.sources,key=>key+'.bin.gz')].sort());

function inCountry(x,z,which) {
  assert(x>=0 && x<=800000 && z>=0 && z<=540000 && atlas.border.inside(x,z),which+' outside Tajikistan');
  const [lon,lat] = degrees({x,z});
  assert(lon>67 && lon<76 && lat>36 && lat<42,which+' longitude/latitude');
  assert(dist({x,z},project(lon,lat))<1e-5,which+' inverse projection');
}
function checkControl(x,z,lon,lat,which) {
  inCountry(x,z,which);
  // The builder stores coordinates rounded to whole metres.
  assert(dist({x,z},project(lon,lat))<=Math.SQRT1_2+1e-6,which+' OSM mismatch');
}

function vectors() {
  let records=0, buildings=0, driving=0, walking=0, corners=0, zero=0, margin=0, beyond=0;
  let probe;
  const kinds = new Set();
  for (const [i,j] of info.tiles) {
    const key='v'+i+'-'+j, raw=read(key), view=new DataView(raw);
    const decode=vectorTile(raw);
    const cells=view.getUint16(4,true);
    assert(cells>0 && cells<=1600,key);
    let prev=-1;
    for (let n=0;n<cells;n++) {
      const slot=view.getUint16(6+n*6,true);
      assert(slot>prev && slot<1600 && view.getUint32(8+n*6,true)>=17,key+' cell directory');
      prev=slot;
      const left=i*TILE+slot%40*CELL, top=j*TILE+Math.floor(slot/40)*CELL;
      const before=records;
      decode(slot,(kind,meta,p)=>{
        records++;
        kinds.add(kind);
        const mid=Math.floor(p.length/4)*2, x=p[mid], z=p[mid+1];
        // Anchor rounded to 0.25 m can move up to 0.125 m across a cell edge.
        assert(x>=left-.125 && x<=left+CELL+.125 && z>=top-.125 && z<=top+CELL+.125,key+' cell anchor');
        assert(p.length%2===0 && p.length>=(kind<=25?4:6),key+' geometry');
        const outside=!atlas.border.inside(x,z);
        if (outside) margin++;
        if (x<0 || z<0 || x>800000 || z>540000) {
          assert(outside,key+' playable vector outside map grid');
          beyond++;
        }
        corners+=p.length/2;
        if (kind>=32) {
          buildings++;
          assert(meta>=15 && meta<=3000,key+' height');
        } else if (kind>25) assert.equal(meta,0,key+' surface');
        else {
          assert((meta&1023)>=6 && (meta>>10)<=31,key+' width/flags');
          for (let k=2;k<p.length;k+=2) {
            const len=Math.hypot(p[k]-p[k-2],p[k+1]-p[k-1]);
            if (!len) zero++;
            assert(len<231,key+' segment');
            if (kind<=11) driving+=len;
            else if (kind<=17) walking+=len;
          }
        }
      });
      assert(records>before,key+' empty directory entry');
    }
    probe ||= raw;
  }
  for (const kind of kinds) assert((kind>=1 && kind<=17) || [24,25,26,27,32,33,34].includes(kind),'feature kind '+kind);
  assert.equal(records,stats.counts.features);
  assert.equal(buildings,stats.counts.buildings);
  // The builder rounds each source segment length to 1 m before accumulating.
  assert(Math.abs(driving/stats.counts.drive_m-1)<.002,'driving distance');
  assert(Math.abs(walking/stats.counts.walk_m-1)<.002,'walking distance');
  assert.throws(()=>vectorTile(probe.slice(0,-1)));
  const bad=probe.slice(0); new DataView(bad).setUint32(0,0);
  assert.throws(()=>vectorTile(bad));
  console.log('Vector files',info.tiles.length,{records,buildings,corners,drivingKm:Math.round(driving/1000),walkingKm:Math.round(walking/1000)});
  console.log('Boundary buffer and quarter-metre quantization',{outsideAnchors:margin,outsideRaster:beyond,zeroLengthSegments:zero});
}

async function terrain() {
  const edges=new Map();
  let lo=Infinity, hi=-Infinity, seams=0;
  for (const [i,j] of info.terrain) {
    const id='h'+i+'-'+j;
    await Promise.all([atlas.load(id),atlas.load(id)]);
    const grid=atlas.tiles.get(id);
    assert(grid instanceof Int16Array && grid.length===201*201,id);
    for (let k=0;k<grid.length;k++) {
      if (grid[k]<lo) lo=grid[k];
      if (grid[k]>hi) hi=grid[k];
    }
    for (let x=0;x<=200;x+=10) for (let z=0;z<=200;z+=10)
      assert.equal(grid[x+z*201],atlas.raster[i*20+x/10+(j*20+z/10)*801],id+' disagrees with overview');
    const mid=grid[100*201+100];
    assert.equal(atlas.height((i+.5)*TILE,(j+.5)*TILE),mid,id);
    for (const [side,offset,step] of [
      ['x'+i+'-'+j,0,201],['x'+(i+1)+'-'+j,200,201],
      ['z'+i+'-'+j,0,1],['z'+i+'-'+(j+1),200*201,1]]) {
      const edge=Int16Array.from({length:201},(_,k)=>grid[offset+k*step]);
      if (edges.has(side)) {
        assert.deepEqual(edge,edges.get(side),id+' seam '+side);
        edges.delete(side);
        seams++;
      } else edges.set(side,edge);
    }
    assert(atlas.tiles.size<=28,'tile cache limit');
  }
  assert.equal(atlas.revision,info.terrain.length,'duplicate reads');
  assert(!atlas.loading.size);
  assert(lo>=0 && lo<400 && hi>7000 && hi<8000,'terrain range');
  console.log('Height files',info.terrain.length,{seams,minimum:lo,maximum:hi});
}

async function places() {
  const counts={};
  let noAnchor=0;
  for (const p of atlas.places) {
    counts[p.kind]=(counts[p.kind]||0)+1;
    assert(p.name && p.name.length<=190 && typeof p.alias==='string');
    inCountry(p.x,p.z,p.name);
    if (p.a===undefined) noAnchor++;
    else {
      inCountry(p.a,p.b,p.name+' fallback');
      assert(Math.abs(p.yaw)<=Math.PI+.0001);
    }
  }
  assert.deepEqual(counts,stats.places);
  const urban=atlas.places.filter(p=>p.kind<2);
  assert.equal(urban.length,cities.length);
  let maxStart=0;
  for (const [index,[id,name,lon,lat]] of cities.entries()) {
    const p=urban[index];
    assert.equal(p.name,name,'c'+index+' OSM node '+id);
    checkControl(p.x,p.z,lon,lat,name+' '+id);
    await atlas.around(p.x,p.z,3400);
    assert(atlas.ready(p.x,p.z) && atlas.height(p.x,p.z)>0,name+' map loading');
    const road=atlas.nearest(p.x,p.z,1550);
    assert(road && road.kind<=11 && Number.isFinite(road.yaw),name+' no road');
    inCountry(road.x,road.z,name+' road spawn');
    assert(atlas.ready(road.x,road.z),name+' spawn not loaded');
    maxStart=Math.max(maxStart,dist(p,road));
  }
  console.log('Locations',atlas.places.length,{cities:counts[0],towns:counts[1],maxUrbanRoadMetres:Math.ceil(maxStart),noFallbackAnchor:noAnchor});
}

const keys={gas:0,brake:0,left:0,right:0,up:0,down:0};

async function flights() {
  assert.equal(info.airports.length,runways.length);
  for (const [id,lon,lat,lon2,lat2] of runways) {
    const row=info.airports.find(a=>a[0]===id);
    assert(row,'missing runway '+id);
    const [,x,z,a,b]=row;
    checkControl(x,z,lon,lat,'runway '+id);
    checkControl(a,b,lon2,lat2,'runway '+id);
    assert(atlas.border.allows(x,z,a,b) && Math.hypot(x-a,z-b)>699,'runway path '+id);
  }
  const fields=atlas.fields=airports(atlas);
  assert.equal(fields.length,8);
  assert.equal(new Set(fields.map(f=>f.city)).size,8);
  assert.equal(fields[0].city,'Душанбе');
  for (const r of fields) {
    const nearby=atlas.places.some(p=>p.kind<2 && p.name===r.city && dist(p,r)<15000);
    assert(nearby,r.name+' city');
    await atlas.around(r.x,r.z,3400);
    r.h=atlas.height(r.x+r.dx*r.length/2,r.z+r.dz*r.length/2);
    assert(r.h>0 && Number.isFinite(r.h),r.name+' altitude');
    const p=parked(r), notices=[];
    const note=msg=>notices.push(msg);
    assert(onStrip(r,p.x,p.z) && !p.air && p.speed===0,r.name+' parking');
    assert(!onStrip(r,p.x+24*r.dz,p.z-24*r.dx),r.name+' runway width');
    for (let u=0;u<=r.length;u+=100)
      assert.equal(atlas.ground(r.x+u*r.dx,r.z+u*r.dz),r.h,r.name+' uneven runway');
    const accel={...keys,gas:1,up:1};
    for (let i=0;i<150;i++) {
      assert(fly(p,accel,.05,atlas,note),r.name+' takeoff blocked');
      assert(atlas.border.inside(p.x,p.z) && onStrip(r,p.x,p.z),r.name+' runway alignment');
    }
    const climb=p.y-r.h;
    assert(p.air && p.speed>40 && climb>30 && !notices.length,r.name+' failure to climb');
    // A separate shallow, low-speed final approach must put the plane back on its wheels.
    const q={...parked(r),air:true,speed:42,throttle:.32,pitch:-.09,y:r.h+1.15};
    for (let i=0;i<30 && q.air;i++) assert(fly(q,keys,.05,atlas,note));
    assert(!q.air && q.y===r.h+.18 && onStrip(r,q.x,q.z) && notices.length===1,r.name+' landing');
    console.log('Flight',r.city,'length',Math.round(r.length),'m, climb',Math.round(climb),'m, landing OK');
  }
  console.log('Runways',info.airports.length,'in atlas,',fields.length,'playable');
}

function borders() {
  for (const [lon,lat] of [[69.24,41.3],[66.96,39.65],[71.97,40.53],[70.58,37.12]]) {
    const p=project(lon,lat);
    assert(!atlas.border.inside(p.x,p.z),'outside reference '+lon+' '+lat);
  }
  // Try to fly across one actual edge of every polygon, including the exclaves.
  for (const ring of info.rings) {
    assert.deepEqual(ring.slice(0,2),ring.slice(-2),'unclosed ring');
    let tested=false;
    for (let i=2;i<ring.length && !tested;i+=2) {
      const x=ring[i-2], z=ring[i-1], dx=ring[i]-x, dz=ring[i+1]-z;
      const len=Math.hypot(dx,dz);
      if (len<25) continue;
      const point=d=>({x:x+dx/2+dz*d/len,z:z+dz/2-dx*d/len});
      const sign=atlas.border.inside(point(2).x,point(2).z)?1:-1;
      const a=point(2*sign), b=point(-3*sign);
      if (!atlas.border.inside(a.x,a.z) || atlas.border.inside(b.x,b.z)) continue;
      assert(!atlas.border.allows(a.x,a.z,b.x,b.z));
      const yaw=Math.atan2(b.x-a.x,a.z-b.z), notices=[];
      const p={...a,yaw,air:true,speed:100,throttle:.8,pitch:0,bank:0,spin:0,y:8400};
      assert.equal(fly(p,keys,.05,atlas,msg=>notices.push(msg)),false,'border overflight');
      assert.equal(p.x,a.x);
      assert.equal(p.z,a.z);
      assert(Math.abs(p.yaw-yaw-Math.PI)<1e-9 && notices.length===1,'missed automatic turn');
      tested=true;
    }
    assert(tested,'no usable border edge');
  }
  // Exiting and re-entering the same territory in one step must also be blocked.
  const border=new Border([[0,0,4000,0,4000,4000,0,4000,0,0],
    [1600,1000,2400,1000,2400,3000,1600,3000,1600,1000]]);
  assert(border.inside(1500,2000) && border.inside(2500,2000) && !border.inside(2000,2000));
  assert(!border.allows(1500,2000,2500,2000));
  assert(!border.allows(2000,400,2000,3600));
  assert(border.allows(500,400,500,3600));
  console.log('Border turns',info.rings.length,'real polygons, inside-to-inside crossings rejected');
}

vectors();
await terrain();
assert.equal(opened.size+1,listed.length,'unread files');
console.log('Checked files',listed.length,'including',opened.size,'gzip streams and stats.json');
await places();
await flights();
borders();
console.log('Atlas checks passed',info.stamp);
