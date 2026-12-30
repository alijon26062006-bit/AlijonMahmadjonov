// node tools/qc_render_buffers.mjs (Node 22.15+), uses the game's Three.js.
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
const web = new URL('../web/',import.meta.url);
registerHooks({resolve(id,ctx,next) {
  if (id === 'three' || id.startsWith('three/addons/')) {
    const file = id === 'three' ? 'three.module.min.js' : id.slice(6);
    return {url:new URL('vendor/'+file,web).href,format:'module',shortCircuit:true};
  }
  return next(id,ctx);
}});
globalThis.location = {href:'https://game.invalid/'};
const T = await import('three');
const {Post} = await import('../web/src/post.js');
const {Mirror} = await import('../web/src/light.js');

const renderer = {extensions:{has:name=>name==='EXT_color_buffer_float'}};
const post = new Post(renderer,3), mirror = new Mirror(renderer,3);
const w=844*3,h=390*3;
post.rich(true);
function size(x=w,y=h) {
  post.size(x,y);
  mirror.size(x,y);
}
size();
const targets = () => [post.rt,post.ray,...post.mp,...(post.at||[]),mirror.rt];
const initial = targets(),disposed = new Set();
for (const t of initial)t.addEventListener('dispose',()=>disposed.add(t));
assert.equal(post.rt.width,w);
assert.equal(post.rt.height,h);
assert.equal(post.rt.samples,4);
assert.equal(post.rt.resolveDepthBuffer,true);
assert.equal(post.at[0].texture.format,T.RGFormat);
assert.equal(post.at[1].texture.format,T.RedFormat);
assert(post.at.every(t=>t.width===w/2 && t.height===h/2 && t.texture.type===T.HalfFloatType));
for (let i=0;i<100;i++)size();
assert.equal(disposed.size,0);
assert(initial.every((t,i)=>targets()[i]===t));
post.rich(false);size();
assert.equal(post.at,null);
assert.equal(post.rt.resolveDepthBuffer,false);
assert.equal(disposed.size,3);
assert(post.mp.every(t=>initial.includes(t)));
assert(initial.includes(mirror.rt));
post.rich(true);size();
assert.equal(post.rt.depthTexture.type,T.UnsignedIntType);
size(2400,1100);
assert.equal(disposed.size,initial.length);
assert.equal(post.rt.width,2400);
assert.equal(post.at[0].width,1200);
assert.equal(mirror.rt.width,1680);
for (const q of [0,1,2,3]) {
  const oldGPU = new Post({extensions:{has:()=>false}},q);
  oldGPU.rich(true);oldGPU.size(965,529);
  if (!q) { assert(!oldGPU.rt);continue; }
  assert(oldGPU.at.every(t=>t.texture.format===T.RGBAFormat));
  assert.equal(oldGPU.rt.samples,q===1?2:4);
  assert.equal(oldGPU.mp.length,q>1?6:5);
}
console.log('OK cached render targets:',initial.length,'AO bytes saved at 844x390 DPR 3:',(w/2)*(h/2)*(8-3)*2);
