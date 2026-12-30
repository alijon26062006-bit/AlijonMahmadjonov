// CPU test of the progressive terrain builder using real Tajikistan elevation tiles.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {gunzipSync} from 'node:zlib';
import {Atlas,project} from '../web/src/taj-data.js';

const web=new URL('../web/',import.meta.url);
registerHooks({resolve(id,ctx,next) {
  if(id==='three')return {url:new URL('vendor/three.module.min.js',web).href,format:'module',shortCircuit:true};
  return next(id,ctx);
}});
const T=await import('three');
const {updateTerrain,disposeTerrain}=await import('../web/src/taj-terrain.js');
const read=async key=>Uint8Array.from(gunzipSync(readFileSync(new URL('map_tj/'+key+'.bin.gz',web)))).buffer;
const atlas=new Atlas(JSON.parse(new TextDecoder().decode(await read('atlas'))),await read('h'),read);
const p=project(68.793,38.568);
await atlas.around(p.x,p.z);
const w={atlas,root:new T.Group(),hills:[],mat:{road:{userData:{paving:true}},hill:{userData:{}}}};
const extent=[[10,60,0],[50,78,9],[250,79,11],[1000,48,15]];
const sky=[[100,42,0],[500,60,6],[1000,64,27]];
function check(specs) {
  assert.equal(w.root.children.length,specs.length);
  for(const [j,[step,r,hole]] of specs.entries()) {
    const {group}=w.hills[j], g=group.geometry, n=r*2+1;
    assert.equal(group.parent,w.root);
    assert.equal(g.attributes.position.count,n*n);
    assert.equal(g.index.count,6*((n-1)**2-4*hole*hole));
    const v=new T.Vector3();
    for(let k=0;k<n*n;k++) {
      v.fromBufferAttribute(g.attributes.position,k);
      assert(g.boundingSphere.containsPoint(v) || g.boundingSphere.distanceToPoint(v)<1e-6);
      const skirt=Math.max(Math.abs(v.x),Math.abs(v.z))===step*r?step*1.6:0;
      assert.equal(v.y,Math.fround(atlas.ground(group.position.x+v.x,group.position.z+v.z)-skirt));
    }
    const ref=g.clone();
    ref.computeVertexNormals();
    assert.deepEqual(g.attributes.normal.array,ref.attributes.normal.array);
    ref.dispose();
  }
}
const times=[];
while(w.hills.length<4 && times.length<500) {
  const start=performance.now();
  updateTerrain(w,p,false);
  times.push(performance.now()-start);
}
check(extent);
const before=w.hills.map(q=>q.group);
atlas.revision++; // A vector-only load must not cause a terrain rebuild.
updateTerrain(w,p,false,true);
assert(w.hills.every((q,i)=>q.group===before[i]));
const now=performance.now;
let t=0;
try {
  performance.now=()=>t+=3;
  updateTerrain(w,p,true);
  assert(w.staged && w.gridJob);
  assert(w.hills.every((q,i)=>q.group===before[i]));
  for(let i=0;i<210;i++)updateTerrain(w,p,true);
  assert(w.staged.length && w.root.children.length===4);
  updateTerrain(w,p,false);
  assert(!w.staged && !w.gridJob);
} finally {performance.now=now;}
updateTerrain(w,p,true,true);
check(sky);
updateTerrain(w,p,false,true);
atlas.heightRevision++;
const old=w.hills.map(q=>q.group);
updateTerrain(w,p,false,true);
assert(w.hills.every((q,i)=>i===3?q.group===old[i]:q.group!==old[i]));
const next={...p,x:p.x+101};
updateTerrain(w,next,false,true);
assert.equal(w.hills[0].x,next.x);
assert.equal(w.hills[1].x,p.x);
check(extent);
disposeTerrain(w);
assert(!w.hills.length && !w.gridJob && !w.root.children.length);
console.log('OK height samples, normals, bounds, load, flight, cancellation, release', {
  slices:times.length, peakMs:+Math.max(...times).toFixed(2), totalMs:+times.reduce((a,b)=>a+b,0).toFixed(2)
});
