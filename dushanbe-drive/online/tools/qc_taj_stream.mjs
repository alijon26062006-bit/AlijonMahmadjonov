// node tools/qc_taj_stream.mjs (Node 22.15+). CPU-side geometry, no GPU or network.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {crc32,gunzipSync} from 'node:zlib';
import {Atlas,CELL} from '../web/src/taj-data.js';

const web=new URL('../web/',import.meta.url);
registerHooks({
  resolve(id,context,next) {
    if(id==='three' || id.startsWith('three/addons/')) {
      const file=id==='three'?'three.module.min.js':id.slice(6);
      return {url:new URL('vendor/'+file,web).href,format:'module',shortCircuit:true};
    }
    return next(id,context);
  }
});
globalThis.location={href:'https://test.local/'};
const T=await import('three');
const {Landscape,landmarks}=await import('../web/src/taj-scene.js');
landmarks.length=0; // Standalone GLB downloads are checked separately.
const read=async key=>Uint8Array.from(gunzipSync(readFileSync(new URL('map_tj/'+key+'.bin.gz',web)))).buffer;
const atlas=new Atlas(JSON.parse(new TextDecoder().decode(await read('atlas'))),await read('h'),read);
const kit={trees:Array.from({length:6},()=>[]),far:new T.MeshBasicMaterial(),
  facade:new T.MeshStandardMaterial(),ground:new T.MeshStandardMaterial(),
  signs:new T.MeshBasicMaterial(),neon:new T.MeshBasicMaterial()};
const landscape=()=>new Landscape(atlas,new T.Group(),kit,true);
const place=atlas.places.find(q=>q.name==='Худжанд');
await atlas.around(place.x,place.z);
const p=atlas.nearest(place.x,place.z,900);
assert(p);

function signature(w) {
  assert(w.ready(p.x,p.z));
  assert(w.slot(p.x,p.z));
  return Array.from(w.cells,([key,c])=>{
    assert.equal(c.base.parent,w.root);
    assert(!c.pending && !c.bs && !c.bp && !c.bm && !c.rows);
    let hash=0;
    const check=a=>{hash=crc32(new Uint8Array(a.buffer,a.byteOffset,a.byteLength),hash)};
    c.base.traverse(o=>{
      if(!o.isMesh)return;
      for(const attr of Object.values(o.geometry.attributes))check(attr.array);
      if(o.geometry.index)check(o.geometry.index.array);
      if(o.instanceMatrix)check(o.instanceMatrix.array);
    });
    for(const id of c.slots)assert(w.slots.get(id).has(c));
    return [key,c.paths.length,c.slots.size,hash];
  });
}
function close(w) {
  w.dispose();
  assert(!w.job && !w.gridJob && !w.hills.length && !w.slots.size && !w.cells.size && !w.root.children.length);
}
const sync=landscape();
sync.update(p,0,true);
const expected=signature(sync);
for(const cell of sync.cells.values())for(const o of cell.base.children) {
  if(!o.isMesh)continue;
  const original=o.geometry,reference=original.clone();
  reference.computeVertexNormals();
  reference.computeBoundingSphere();
  assert.deepEqual(original.attributes.normal.array,reference.attributes.normal.array);
  assert.deepEqual(original.boundingSphere,reference.boundingSphere);
  reference.dispose();
}
assert(expected.length>=4);
close(sync);

const warm=landscape();
const elapsed=[];
const update=warm.update.bind(warm);
warm.update=(...args)=>{
  const t=performance.now(), result=update(...args);
  elapsed.push(performance.now()-t);
  return result;
};
assert(await warm.warmup(p));
assert.equal(warm.hills.filter(Boolean).length,4);
assert.deepEqual(signature(warm),expected);
const from=new Set(warm.cells.values());
const destination={x:p.x+2300,z:p.z};
await atlas.around(destination.x,destination.z);
warm.update(destination,0);
for(const c of from)assert(!c.base.parent);
for(const bucket of warm.slots.values())for(const c of bucket.keys())assert(!from.has(c));
close(warm);
console.log('OK warmup',place.name,{cells:expected.length,slices:elapsed.length,
  peakMs:+Math.max(...elapsed).toFixed(2),totalMs:+elapsed.reduce((a,b)=>a+b,0).toFixed(2)});

// Force a frame break at each checkpoint, independent of machine speed.
const world=landscape(), now=performance.now;
let t=0;
try {
  performance.now=()=>t+=10;
  for(let n=0;n<1500 && !world.job?.cell.pending.size;n++)world.update(p,0);
  const partial=world.job?.cell;
  assert(partial?.pending.size,'Expected staged collisions');
  assert.equal(world.job.key,Math.floor(p.x/CELL)*2000+Math.floor(p.z/CELL));
  assert(!world.slots.size && !world.cells.size && !world.ready(p.x,p.z));
  assert(!partial.base.parent);
  world.update(destination,0);
  assert.notEqual(world.job?.cell,partial);
  assert(!partial.base.parent && !world.slots.size);
  const controller=new AbortController();
  const loading=world.warmup(p,controller.signal);
  controller.abort();
  assert.equal(await loading,false);
  assert(!world.job);
} finally {
  performance.now=now;
  close(world);
}
console.log('OK nearest cell first, atomic colliders, jump, abort and disposal');
