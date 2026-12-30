// Run with node tools/qc_taj_radar.mjs. Record canvas commands without a browser.
import assert from 'node:assert/strict';
import { Radar } from '../web/src/taj-radar.js';

let dx,dz,sx,sz,ox,oz,repaints=0;
const roads=[];
const layer={
  clearRect() { roads.length=0;repaints++; },
  save() { dx=dz=0;sx=sz=1; }, restore() {},
  translate(x,z) { dx+=sx*x;dz+=sz*z; }, scale(x,z) { sx*=x;sz*=z; },
  beginPath() { this.points=[]; },
  moveTo(x,z) { this.points.push([dx+sx*x,dz+sz*z]); },lineTo(x,z) { this.moveTo(x,z); },
  stroke() { roads.push({points:this.points,color:this.strokeStyle,width:this.lineWidth*sx}); }
};
globalThis.document={createElement:()=>({getContext:()=>layer})};
const radar=new Radar({width:344,height:180});
const hud={drawImage(image,x,z) { ox=x;oz=z; }};
const world={cells:new Map()};
const x=395140.5,z=198089.75;
const road={kind:2,width:10.9,p:[x-500,z,x,z,x+500,z]};
const side={kind:12,width:.5,p:[x,z-200,x,z+200]};
const outside={kind:5,width:7,p:[x,z-400,x,z-320]};
const move=(east=0,south=0)=>radar.roads(hud,world,{x:x+east,z:z+south});
function check(east,south) {
  const [a,b]=roads[0].points[1];
  assert.ok(Math.abs(a+ox+.66*east)<1e-8 && Math.abs(b+oz+.66*south)<1e-8);
  assert.equal(roads[0].color,'#f4d397');
  assert.equal(roads[0].width,10*.66);
}
world.cells.set(1,{x,z,paths:[road,outside]});
for (let i=0;i<100;i++) { move(i*.85,-i*.45);check(i*.85,-i*.45); }
assert.equal(roads.length,1);
assert.equal(repaints,1);
move(110);check(110,0);assert.equal(repaints,2);
// Loading, replacement under the same key, unloading and crossing the 780 m radius.
world.cells.set(2,{x:x+880,z,paths:[side]});
move(110);assert.equal(roads.length,2);assert.equal(roads[1].width,2.6*.66);
move(90);assert.equal(roads.length,1);
move(110);assert.equal(roads.length,2);
world.cells.set(2,{x,z,paths:[{...side,kind:8}]});
move(110);assert.equal(roads[1].color,'#abbfbd');
world.cells.clear();move(110);assert.equal(roads.length,0);

// Exact nearest name, including the point where both towns are equidistant.
const places=[{name:'A',x,z,kind:1},{name:'B',x:x+200,z,kind:3},{name:'C',x:x+90,z,kind:8}];
assert.equal(radar.nearest(places,{x,z}),'A');
const first=radar.label;
assert.equal(radar.nearest(places,{x:x+99,z}),'A');
assert.equal(radar.label,first);
assert.equal(radar.nearest(places,{x:x+100,z}),'A');
assert.equal(radar.nearest(places,{x:x+101,z}),'B');
assert.equal(radar.nearest([],{x,z},'Site'),'Site');
console.log('Radar checks passed. One road redraw in 100 updates over 95 m.');
