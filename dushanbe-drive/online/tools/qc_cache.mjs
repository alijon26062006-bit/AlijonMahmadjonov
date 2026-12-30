// Run with node tools/qc_cache.mjs. No network, account, browser or npm packages needed.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { setTimeout as delay } from 'node:timers/promises';

const root='https://mobile.test/game/', scope=new URL(root), tag='a1b2c3d4e5f6a7b8';
const url=path=>root+path+'?v='+tag;
const manifest={
  'src/game.js':[tag,9], 'map/city.bin':[tag,32], 'data/regions.json':[tag,5],
  'map_tj/atlas.bin':[tag,100], 'map_tj/h.bin':[tag,20], 'map_tj/v1-0.bin':[tag,45],
  'map_tj/v0-1.bin':[tag,22], 'map_tj/v2-2.bin':[tag,30], 'data/auto/test.glb':[tag,205],
  'net.json':[tag,4], 'shop/item.json':[tag,10], 'api/user.json':[tag,11]
};
const atlas='map_tj/atlas.bin', regions=url('data/regions.json');
const data=new Map(), BOX='dushanbe-files';
class Cache extends Map {
  async keys(){return [...super.keys()].map(url=>({url}));}
  async match(key,options){
    const url=key.url||key;
    if(options?.ignoreSearch)for(const [path,v] of this)if(path.split('?')[0]===url)return v;
    return this.get(url);
  }
  async delete(key){return super.delete(key.url||key);}
  async put(key,response){
    if(this.quota)throw new DOMException('Storage full','QuotaExceededError');
    this.set(key.url||key,response);
  }
}
globalThis.caches={
  async open(name){if(!data.has(name))data.set(name,new Cache());return data.get(name);},
  async delete(name){return data.delete(name);}
};
const files=await caches.open(BOX), unrelated=await caches.open('other-app');
const registration={scope:root,active:{scriptURL:root+'sw.js'},unregister:async()=>{registration.disabled=true;}};
const sw=new EventTarget();
const register=async path=>{
  assert.equal(path,root+'sw.js');
  setTimeout(()=>{sw.controller=registration.active;sw.dispatchEvent(new Event('controllerchange'));},5);
  return registration;
};
sw.register=register;
sw.getRegistration=async()=>registration;
const storage={estimate:async()=>({quota:1e6,usage:200})};
Object.defineProperty(globalThis,'navigator',{value:{serviceWorker:sw,storage,onLine:true},configurable:true});
globalThis.location=scope;
globalThis.document={getElementById:id=>id==='files'?{textContent:JSON.stringify(manifest)}:null,addEventListener(){}};
globalThis.addEventListener=()=>{};
const staticResponse=(etag=tag)=>new Response('asset',{headers:{'Cache-Control':'public, max-age=31536000, immutable',ETag:'"'+etag+'"'}});
const requests=[];
const assetResponse=key=>new Response(new Uint8Array(manifest[key.slice(root.length).split('?')[0]][1]),{headers:staticResponse().headers});
let concurrent=0,maxConcurrent=0,reply=assetResponse;
globalThis.fetch=async (key,{headers,signal})=>{
  assert.equal(sw.controller,registration.active); // No transfer before claim().
  assert.equal(headers['X-Dushanbe-Pack'],'1');
  requests.push(key);
  maxConcurrent=Math.max(maxConcurrent,++concurrent);
  try{
    await delay(5,null,{signal});
    return reply(key);
  }finally{concurrent--;}
};
const {box,ver}=await import('../web/src/cache.js');
assert.equal(ver('net-missing.json'),'net-missing.json');
assert.equal(ver(atlas),atlas+'?v='+tag);
assert.equal(box.paths.length,8);
assert.deepEqual(await box.size(),[0,463,0,8]);
const stale=url('src/game.js').replace(tag,'1111111111111111');
files.set(stale,staticResponse());
files.set(url(atlas),staticResponse());
files.set('https://mobile.test/another/map?v='+tag,staticResponse());
unrelated.set(root+'account','untouched');
assert.deepEqual(await box.size(),[100,463,1,8]);

// A blocked registration must not leave the startup screen hanging.
for(const blocked of [()=>undefined,()=>Promise.resolve(),()=>{throw Error('blocked');}]) {
  sw.register=blocked;
  assert.equal(await box.install(),false);
  assert.equal(box.reason,'unavailable');
  assert.equal(box.busy,false);
}
sw.register=register;
const ticks=[];
const run=box.install((...p)=>ticks.push([...p,box.busy]));
assert.equal(box.install(),run);
assert.equal(await run,true);
assert.equal(maxConcurrent,6);
assert.deepEqual(ticks[0],[100,463,1,8,true]);
assert.deepEqual(ticks.at(-1),[463,463,8,8,false]);
assert.deepEqual(requests.sort(),[...box.paths.filter(p=>p!==atlas).map(url),regions].sort());
assert(files.has(regions));
assert(!files.has(stale));
assert(files.has('https://mobile.test/another/map?v='+tag));
assert.deepEqual(await box.size(),[463,463,8,8]);

// A second launch requires zero asset downloads, including unvisited towns.
const {box:next}=await import('../web/src/cache.js?reload');
requests.length=0;
assert.equal(await next.install(),true);
assert.deepEqual(requests,[]);
assert.equal(next.bad,'');
assert.equal(next.reason,'');

// Node dynamically filters regions. Never store it under a static fingerprint.
await files.delete(regions);
for(const r of [new Response('[]',{headers:{'Cache-Control':'no-cache'}}),
    staticResponse('1111111111111111'),new Response('[]',{status:404})]) {
  reply=()=>r;
  assert.equal(await next.install(),true);
  assert.equal(files.has(regions),false);
}
reply=()=>staticResponse();
assert.equal(await next.install(),true);
assert(files.has(regions));
requests.length=0;

// One new fingerprint. Only the changed part should be fetched.
const previous=url('map_tj/v2-2.bin'), changed='0123456789abcdef';
manifest['map_tj/v2-2.bin']=[changed,30];
const {box:update}=await import('../web/src/cache.js?updated');
reply=()=>staticResponse(changed);
assert.equal(await update.install(),true);
assert.deepEqual(requests,[previous.replace(tag,changed)]);
assert(!files.has(previous));
assert.equal(await update.install(),true);
assert.equal(requests.length,1);

// An interruption must retain successful writes even on slow networks.
navigator.connection={saveData:true};
const lost=[atlas,'map_tj/h.bin','map_tj/v1-0.bin'];
for(const path of lost)await files.delete(url(path));
let count=0;
requests.length=0;
reply=()=>{if(++count===2)navigator.onLine=false;return staticResponse();};
assert.equal(await update.install(),false);
assert.equal(update.reason,'network');
assert.equal(update.busy,false);
assert.equal(concurrent,0);
assert.deepEqual(await update.size(),[418,463,7,8]);
const {box:resume}=await import('../web/src/cache.js?resume');
navigator.connection={};
navigator.onLine=true;
requests.length=0;
reply=()=>staticResponse();
assert.equal(await resume.install(),true);
assert.deepEqual(requests,[url(lost[2])]);

await files.delete(url(atlas));
storage.estimate=async()=>({quota:10,usage:9});
assert.equal(await resume.install(),false);
assert.equal(resume.reason,'space');
storage.estimate=async()=>{throw Error('Not supported');};
files.quota=true;
assert.equal(await resume.install(),false);
assert.match(resume.bad,/места/);
assert.equal(resume.reason,'space');
files.quota=false;
for(const bad of [new Response('stale'),staticResponse('0000000000000000'),
                 new Response('private',{headers:{'Cache-Control':'private, immutable'}})]){
  reply=()=>bad;
  assert.equal(await resume.install(),false);
  assert.equal(resume.reason,'version');
  assert.match(resume.bad,/обновилась/);
  assert.deepEqual(await resume.size(),[363,463,7,8]);
}
reply=()=>new Response(null,{status:404});
assert.equal(await resume.install(),false);
assert.equal(resume.reason,'http');
let failures=0;
reply=()=>failures++?staticResponse():new Response(null,{status:503});
assert.equal(await resume.install(),true);
assert.equal(failures,2);
assert.equal(resume.bad,'');
assert.equal(resume.reason,'');

// Regression: a permanently pending disk operation must not block startup.
// Shorten only the watchdog in this test, leaving transfer ordering intact.
const realTimeout=globalThis.setTimeout;
const realPut=files.put, realKeys=files.keys;
try {
  globalThis.setTimeout=(fn,ms,...args)=>realTimeout(fn,ms===8000||ms===18000?40:ms,...args);
  // A phone may need longer than the disk timeout to receive a complete GLB.
  // Make Cache.put consume the response just as an actual browser does.
  const model=url('data/auto/test.glb');
  await files.delete(model);
  requests.length=0;
  files.put=async function(key,r) {
    assert.equal((await r.clone().arrayBuffer()).byteLength,205);
    return realPut.call(this,key,r);
  };
  reply=()=>new Response(new ReadableStream({
    async pull(out) {
      await delay(25);
      out.enqueue(new Uint8Array(41));
      if(++this.n===5)out.close();
    },n:0
  }),{headers:staticResponse().headers});
  const slow=resume.install();
  await delay(70);
  assert.match(resume.status(),/test\.glb.*КБ/);
  assert.equal(await slow,true,'slow successful response must not time out during cache.put');
  assert.equal(resume.status(),'');
  assert.deepEqual(requests,[model]);
  // Reject a truncated model and fetch it afresh before committing its key.
  await files.delete(model);
  let sends=0;
  reply=key=>++sends===1?staticResponse():assetResponse(key);
  assert.equal(await resume.install(),true);
  assert.equal(sends,2);
  reply=()=>staticResponse();
  await files.delete(url(atlas));
  await files.delete(url('map/city.bin'));
  files.put=function(key,r){return key===url(atlas)?new Promise(()=>{}):realPut.call(this,key,r);};
  assert.equal(await resume.install(),false);
  assert.equal(resume.reason,'storage');
  assert(!resume.busy && files.has(url('map/city.bin')));
  files.put=realPut;
  requests.length=0;
  assert.equal(await resume.install(),true);
  assert.deepEqual(requests,[url(atlas)]);
  files.keys=()=>new Promise(()=>{});
  assert.equal(await resume.install(),false);
  assert.equal(resume.reason,'storage');
} finally {
  globalThis.setTimeout=realTimeout;
  files.put=realPut;
  files.keys=realKeys;
}
assert.equal(await resume.install(),true);

// Repair a single eviction during the last write, without redownloading the rest.
await files.delete(url(atlas));
requests.length=0;
reply=key=>{if(key===url(atlas))files.delete(url('map/city.bin'));return staticResponse();};
assert.equal(await resume.install(),true);
assert.deepEqual(requests,[url(atlas),url('map/city.bin')]);
assert.deepEqual(resume.progress,[463,463,8,8]);

// If each new write evicts another file, stop after one repair pass.
await files.delete(url(atlas));
requests.length=0;
reply=key=>{files.delete(key===url(atlas)?url('map/city.bin'):url(atlas));return staticResponse();};
assert.equal(await resume.install(),false);
assert.equal(resume.reason,'space');
assert.deepEqual(requests,[url(atlas),url('map/city.bin')]);
assert.deepEqual(resume.progress,[363,463,7,8]);
await resume.drop();
assert.equal(unrelated.get(root+'account'),'untouched');
assert.equal(files.size,1);
assert.equal(registration.disabled,true);
assert.deepEqual(await resume.size(),[0,463,0,8]);

// Exercise the actual service worker handlers in an isolated worker scope.
const handlers={};
let calls=0,workerReply=()=>staticResponse();
runInNewContext(readFileSync(new URL('../web/sw.js',import.meta.url),'utf8'),{
  self:{location:root+'sw.js',clients:{async claim(){}},addEventListener(name,cb){handlers[name]=cb;}},
  URL,caches,fetch:async()=>{calls++;return workerReply();},setTimeout,clearTimeout,AbortController
});
async function dispatch(path,init){
  let out;
  const waiting=[];
  handlers.fetch({request:new Request(new URL(path,root),init),respondWith(v){out=v;},waitUntil(v){waiting.push(v);}});
  const response=await out;
  await Promise.all(waiting);
  return response;
}
for(const path of ['net.json','api/player.json','shop/catalog.json','src/../api/user.json','../map/city.bin','https://other.test/map/x.bin'])
  assert.equal(await dispatch(path+'?v='+tag),undefined);
for(const init of [{method:'POST'},{headers:{Authorization:'token'}},{headers:{Range:'bytes=0-4'}},{headers:{'X-Dushanbe-Pack':'1'}}])
  assert.equal(await dispatch(url(atlas),init),undefined);
assert.equal(await dispatch(url(atlas)+'&id=1'),undefined);
assert.equal(calls,0);
assert.equal((await dispatch(url(atlas))).status,200);
assert.equal((await dispatch(url(atlas))).status,200);
assert.equal(calls,1);
assert(files.has(url(atlas)));
workerReply=()=>new Response('[]',{headers:{'Cache-Control':'no-cache'}});
await dispatch(regions);
assert(!files.has(regions));
workerReply=()=>staticResponse('1111111111111111');
await dispatch(regions);
assert(!files.has(regions));
workerReply=()=>staticResponse();
await dispatch(regions);
assert(files.has(regions));
await dispatch(regions);
assert.equal(calls,4);
files.set(url('img/start.webp'),staticResponse());
assert.equal((await dispatch('img/start.webp')).status,200);
assert.equal(calls,4);
workerReply=()=>new Response('shell',{headers:{'X-Dushanbe':'1'}});
let activation;
handlers.activate({waitUntil(task){activation=task;}});
await activation;
assert.equal(await (await (await caches.open('dushanbe-page')).match(root)).text(),'shell');
const shellCalls=calls;
for(const u of ['icon.svg','app.webmanifest'])assert.equal((await dispatch(u)).status,200);
assert.equal(calls,shellCalls);
// Start small assets alongside the maps on iPhone without opening more
// than three concurrent large transfers. Save-data mode stays serial.
for(const saveData of [false,true]) {
  navigator.userAgent='iPhone';
  navigator.connection={saveData};
  maxConcurrent=0;
  files.clear();
  requests.length=0;
  reply=key=>key.endsWith(changed)?staticResponse(changed):assetResponse(key);
  assert.equal(await resume.install(),true);
  assert.equal(maxConcurrent,saveData?1:5);
  assert.equal(requests.length,9);
  if(!saveData)assert.equal(requests.slice(0,5).filter(key=>key.includes('.bin?')).length,3);
}
navigator.connection={};

// A single missing map pack must not block a first installation. Keep the
// available group and request only the affected original. A broken catalog
// should also leave all of the original map URLs usable.
const cat='packs/catalog.json',partA='packs/a.bin',partB='packs/b.bin',other='map_tj/h.bin';
const layout=JSON.stringify({version:1,packs:[
  [partA,[[atlas,tag,0,100]]],[partB,[[other,tag,0,20]]]
]});
const packedFiles={[cat]:[tag,layout.length],[partA]:[tag,120],[partB]:[tag,40],
  [atlas]:manifest[atlas],[other]:manifest[other]};
globalThis.document.getElementById=()=>({textContent:JSON.stringify(packedFiles)});
// Each open returns a new wrapper around the same persistent contents.
const originalOpen=caches.open.bind(caches);
caches.open=async name=>{
  const db=await originalOpen(name);
  return Object.fromEntries(['match','keys','delete','put'].map(k=>[k,db[k].bind(db)]));
};
for(const missing of [partA,cat]) {
  files.clear();
  requests.length=0;
  reply=key=>{
    if(key===url(missing))return new Response(null,{status:404});
    if(key===url(cat))return new Response(layout,{headers:staticResponse().headers});
    if(key===url(partB))return new Response(new Uint8Array(20),{headers:staticResponse().headers});
    return assetResponse(key);
  };
  const {box:repair}=await import('../web/src/cache.js?missing='+missing);
  assert.equal(await repair.install(),true);
  assert.deepEqual(repair.progress,[120,120,2,2]);
  assert(files.has(url(atlas)));
  assert.equal(files.has(url(other)),missing===cat);
  assert.equal(files.has(url(partB)),missing!==cat);
  assert.equal(requests.filter(key=>key===url(missing)).length,1);
}
console.log('cache OK: slow network, truncated file, missing map pack or catalog, stalled writes and reads, automatic install, all towns, startup after reload, version, resume, quota, retry, eviction, scope, worker hits');
