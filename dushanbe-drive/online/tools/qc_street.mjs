// node tools/qc_street.mjs (Node 22.15+). Дороги, трафик и фонари
// поездки по стране. Для самих пикселей освещения нужен WebGL.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { registerHooks } from 'node:module';
import { gunzipSync } from 'node:zlib';
import { Atlas, project, CELL } from '../web/src/taj-data.js';
import { lanes, connect, locate, safeSpeed } from '../web/src/taj-lanes.js';

// Дорожная сеть страны хранит направление в порядке точек OSM.
const way = (p,flags=0,kind=3,width=8)=>({kind,width,flags,p});
const road = way([0,200,0,0]);
const roadLanes = lanes(road), forward = roadLanes[0];
assert.equal(roadLanes.length,4);
assert.equal(locate(forward,50,{}).x,2);
assert.equal(locate(roadLanes[1],50,{}).x,-2);
assert.equal(locate(roadLanes[2],50,{}).x,4.84);
const oneWay = lanes(way([0,0,0,-100],1));
assert.equal(oneWay.filter(a=>!a.walk).length,1);
connect([...roadLanes,...oneWay]);
assert.equal(forward.next,oneWay[0]);
assert.equal(locate(forward,200,{}).x,locate(oneWay[0],0,{}).x);
assert.equal(lanes(way([0,0,40,0],8)).length,0);
assert.equal(lanes(way([0,0,40,0],4)).length,0);
assert.ok(lanes(way([0,0,40,0],0,14)).every(a=>a.walk));
const driver = {x:2,z:15,dx:0,dz:-1,v:10};
assert.equal(safeSpeed(driver,{x:2,z:9,v:0},10),0);
assert.equal(safeSpeed(driver,{x:-2,z:9,v:10},10),10);
assert.ok(safeSpeed(driver,{x:4,z:0,v:1.4,dx:-1,dz:0,walk:true},10)<10);
console.log('OK national lanes, links, access, priority');

// Те же сборки Three.js, что загружает браузер. Не нужен npm install.
const web=new URL('../web/',import.meta.url);
registerHooks({
  resolve(id,context,next) {
    if (id==='three' || id.startsWith('three/addons/')) {
      const file=id==='three' ? 'three.module.min.js' : id.slice(6);
      return {url:new URL('vendor/'+file,web).href,format:'module',shortCircuit:true};
    }
    return next(id,context);
  },
});
globalThis.location={href:'https://test.local/'};
const T=await import('three');
const { U }=await import('../web/src/world.js');
const { Landscape }=await import('../web/src/taj-scene.js');
const { StreetLights }=await import('../web/src/taj-lights.js');
const { LocalTraffic }=await import('../web/src/taj-traffic.js');

const read=async key=>new Uint8Array(gunzipSync(fs.readFileSync(new URL('map_tj/'+key+'.bin.gz',web)))).buffer;
const atlas=new Atlas(JSON.parse(new TextDecoder().decode(await read('atlas'))),await read('h'),read);
const p={...project(68.794,38.5687),yaw:0,speed:0};
await atlas.around(p.x,p.z);

// Девять соседних ячеек Душанбе, включая контуры зданий и полосы.
const world=Object.assign(Object.create(Landscape.prototype),{
  atlas,cells:new Map(),slots:new Map(),version:1,low:false,kit:{lamp:new T.MeshBasicMaterial()}
});
const a=Math.floor(p.x/CELL),b=Math.floor(p.z/CELL);
for (let i=a-1;i<=a+1;i++) for (let j=b-1;j<=b+1;j++) {
  const cell={paths:[],slots:new Set(),x:(i+.5)*CELL,z:(j+.5)*CELL};
  atlas.cell(i,j,(kind,meta,points)=>{
    const wall=kind>=32,width=(meta&1023)*.1,flags=meta>>10;
    if (kind>17 && !wall) return;
    if (!wall) cell.paths.push({kind,flags,width,p:points});
    for (let k=2;k<points.length;k+=2)
      world.line(cell,[...points.slice(k-2,k+2),width/2,kind,flags],wall);
    if (wall) world.line(cell,[...points.slice(-2),points[0],points[1],meta*.1],true);
  });
  world.cells.set(i*2000+j,cell);
}
const scene=new T.Scene(),root=new T.Group(),cam=new T.PerspectiveCamera();
scene.add(root);
root.position.set(-p.x,-world.ground(p.x,p.z),-p.z);

// Проверяем регистрацию всех мазков карты света в буфере. Сам GPU
// не участвует, границы камеры и положение проекции проверяем численно.
let target=null,calls=0;
const r={
  getRenderTarget:()=>target, getClearColor:c=>c, getClearAlpha:()=>1,
  setRenderTarget:t=>target=t, setClearColor(){}, clear(){},
  render(s,c){
    assert.ok(target && s.isScene && c.isCamera);
    assert.equal(s.children[0].geometry.attributes.position.count,lights.posts.count);
    calls++;
  }
};
const app={q:2,r,world:{env:{vis:3000},lc:new T.OrthographicCamera(-320,320,320,-320,0,10),glowMat:new T.PointsMaterial()}};
const saved=U.uLamp.value=new T.Texture(), rect=U.uLampR.value.set(355,166,640,0).clone();
const lights=new StreetLights({app,p,scene,cam,root,world,atlas});
lights.update(.016);
assert(lights.posts.count>30);
assert(!lights.halos.visible && !lights.beams.o.visible && !calls);
U.uNight.value=.9; U.uWet.value=.5; lights.update(.016);
assert(lights.halos.visible && lights.beams.o.count>0);
assert.equal(target,null);
assert.equal(U.uLamp.value,lights.map.lrt.texture);
assert.equal(U.uLampR.value.x,-320);
const origin=p.x;
for (let i=1;i<=54;i++) {
  p.x=origin+i; root.position.x=-p.x;
  lights.update(.016);
  assert.equal(U.uLampR.value.x,-320-i);
}
assert.equal(calls,1);
p.x+=10; root.position.x=-p.x; lights.update(.016);
assert.equal(calls,2);
assert.equal(U.uLampR.value.x,-320);
const pos=new T.Vector3(),matrix=new T.Matrix4();
for (let i=0;i<lights.posts.count;i++) {
  lights.posts.getMatrixAt(i,matrix);
  pos.setFromMatrixPosition(matrix).add(lights.group.position);
  assert.notEqual(world.surf(pos.x,pos.z),0,'столб на проезжей части');
  pos.set(2.1,8.15,0).applyMatrix4(matrix);
  assert(Math.abs(pos.x-lights.patch.lights[i*6])<.001);
  assert(Math.abs(pos.z-lights.patch.lights[i*6+1])<.001);
}
console.log('OK Dushanbe lighting', {posts:lights.posts.count,beams:lights.beams.o.count,calls});

const person=new T.InstancedMesh(new T.BufferGeometry(),new T.MeshBasicMaterial(),16);
person.geometry.setAttribute('ph',new T.InstancedBufferAttribute(new Float32Array(16),1));
const group=new T.Group();
scene.add(group,person);
const crowd={g:group,k:{nexia:{}},begin(){this.cars=0},end(){},blink(){},
  put(id,m) {assert.equal(id,'nexia'); assert(m.elements.every(Number.isFinite)); this.cars++}
};
const random=Math.random;
let seed=414;
Math.random=()=>((seed=seed*16807%2147483647)/2147483647);
const life=new LocalTraffic({crowd,people:{k:[person]},save:{set:{cars:1,people:1}}},root,world);
for (let i=0;i<500;i++) {
  life.update(.025,p,'car');
  for (const actor of life.actors) {
    assert(Number.isFinite(actor.x+actor.z+actor.yaw+actor.v));
    assert(!(actor.r.path.flags&12));
    if (!actor.walk) assert(actor.r.kind<=7);
  }
}
assert(person.count>0 && crowd.cars>0);
console.log('OK traffic', {cars:crowd.cars,people:person.count});
life.update(.025,p,'plane');
assert(!person.visible && !group.visible);
life.update(.025,p,'foot');
assert(person.visible && group.visible);
life.dispose();
Math.random=random;
assert.equal(group.parent,scene);
assert.equal(person.parent,scene);
world.cells.clear(); world.version++; lights.update(.3);
assert(!lights.group.visible && !lights.beams.o.visible);
lights.dispose();
assert.equal(U.uLamp.value,saved);
assert(U.uLampR.value.equals(rect));
assert.equal(root.children.length,0);
console.log('OK city assets restored');

// Проверка геометрии кварталов в точках старта. Без GPU, без скачивания GLB.
// Изолируем только файлы памятников, их проверяет qc_landmarks.js.
if (process.argv.includes('--towns')) {
  const {landmarks}=await import('../web/src/taj-scene.js');
  const savedSites=landmarks.splice(0);
  const kit={trees:Array.from({length:6},()=>[]),far:new T.MeshBasicMaterial(),
    facade:new T.MeshStandardMaterial(),ground:new T.MeshStandardMaterial(),
    signs:new T.MeshBasicMaterial(),neon:new T.MeshBasicMaterial()};
  let total=0, towns=0, peak=0;
  for(const place of atlas.places.filter(p=>p.kind<2)) {
    await atlas.around(place.x,place.z,3400);
    const start=atlas.nearest(place.x,place.z,1550);
    assert(start,place.name);
    const root=new T.Group(), town=new Landscape(atlas,root,kit,true);
    town.update(start,0,true);
    assert(town.cells.size>0 && town.slot(start.x,start.z),place.name);
    let triangles=0;
    root.traverse(o=>{
      if(!o.isMesh)return;
      const g=o.geometry, n=g.attributes.position.count;
      for(const attr of Object.values(g.attributes)){
        assert(attr && (attr.isInstancedBufferAttribute || attr.count===n),place.name);
        if(!attr.isInstancedBufferAttribute && attr.array instanceof Float32Array)
          assert(attr.array.every(Number.isFinite),place.name);
      }
      if(g.index)assert(g.index.array.every(i=>i<n),place.name);
      triangles+=(g.index?.count??n)/3;
    });
    total+=town.cells.size;peak=Math.max(peak,triangles);towns++;
    town.dispose();
    assert.equal(root.children.length,0);
  }
  landmarks.push(...savedSites);
  assert.equal(towns,80);
  console.log('OK generated Three.js geometry', {towns, cells:total, peak});
}
