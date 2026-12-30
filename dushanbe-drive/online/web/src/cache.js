import { MapPacks } from './map-packs.js';
// #files задаёт [версия, размер файла на сервере]. Для карт .bin указан
// размер .bin.gz, при записи в Cache Storage браузер может распаковать данные.
const BOX='dushanbe-files', PAGE='dushanbe-page', root=new URL('./',location.href);
const files=(()=>{
  try {return JSON.parse(document.getElementById('files').textContent)||{};}
  catch {return {};}
})();
const valid=u=>/^(?:(?:src|vendor|img|snd|data|map(?:_\w+)?)\/[\w./-]+\.(?:js|css|json|bin|webp|glb|mp3)|[\w.-]+\.css)$/.test(u)
  && !u.includes('..') && /^[\da-f]{16}$/.test(files[u]?.[0]) && Number.isSafeInteger(files[u][1]) && files[u][1]>=0;
// Запасной сервер Node сам формирует список городов независимо от #files.
const regions='data/regions.json';
const paths=Object.freeze(Object.keys(files).filter(u=>u!==regions && valid(u)));
export const ver=u=>Object.prototype.hasOwnProperty.call(files,u)?u+'?v='+files[u][0]:u;
const urls=new Map(paths.map(u=>[u,new URL(ver(u),root).href]));
const regionURL=valid(regions)?new URL(ver(regions),root).href:null;
const total=paths.reduce((n,u)=>n+files[u][1],0);
const can=()=>urls.size>0 && 'caches' in globalThis && 'serviceWorker' in navigator && globalThis.isSecureContext!==false;
const empty=()=>[0,total,0,paths.length];
const catalog='packs/catalog.json';
const absolute=u=>new URL(ver(u),root).href;
const packed=!!files[catalog] && typeof DecompressionStream==='function';
let layout=null, store=null;
const active=new Set();
const filename=path=>path.split('/').pop();
const readError=()=>new InstallError('storage','Хранилище не отвечает. Повторяю запись.');
const netError=()=>new InstallError('network','Сеть не отвечает. Возобновляю загрузку.');
// AbortController alone cannot stop a stalled Cache.put / keys / match.
// Bound the promise itself. A late write is harmless: keys are versioned.
async function within(task,ms=8000,error=readError) {
  let timer;
  try {
    return await Promise.race([task,new Promise((_,reject)=>{
      timer=setTimeout(()=>reject(error()),ms);
    })]);
  } finally {clearTimeout(timer);}
}
const keys=async b=>new Set((await within(b.keys())).map(q=>q.url));
function inventory(saved,p) {
  const tasks=new Map();
  layout?.ready.clear();
  for(const path of paths) {
    const url=urls.get(path),bytes=files[path][1];
    if(saved.has(url)){p[0]+=bytes;p[2]++;continue;}
    if(layout?.plan(path,saved,p,tasks))continue;
    tasks.set(path,{path,url,bytes});
  }
  return [...tasks.values()];
}
async function readPart(cache,pack) {
  const result=await within(cache.match(pack.url,{ignoreVary:true}),3500);
  if(!result)throw Error('missing map segment');
  const bytes=await within(result.arrayBuffer(),3500);
  if(bytes.byteLength!==pack.size) {
    within(cache.delete(pack.url,{ignoreVary:true})).catch(()=>{});
    throw Error('invalid cached segment');
  }
  return bytes;
}
export function mapResponse(path,options) {
  if(store && layout?.ready.has(path)) {
    try {return layout.open(path,store,options?.signal,readPart);}
    catch {layout.ready.delete(path);}
  }
  return fetch(ver(path),options);
}
class InstallError extends Error {
  constructor(reason,message) {super(message);this.reason=reason;}
}
const space=()=>new InstallError('space','Мало места для кэша. Освободите память на устройстве.');
const unavailable=()=>new InstallError('unavailable','Браузер не разрешил сохранить игру. Откройте её по HTTPS в Chrome или Safari.');
function failure(e) {
  if(e instanceof InstallError)return e;
  if(e?.name==='QuotaExceededError')return space();
  if(['SecurityError','NotAllowedError','InvalidStateError','NotSupportedError'].includes(e?.name))return unavailable();
  return new InstallError('network','Загрузка прервалась. Проверьте подключение к интернету.');
}

// При первой установке register() завершается ещё до активации sw.js.
// Ждём clients.claim(), чтобы первая сцена уже читала карты с устройства.
async function activate() {
  if(!can())throw unavailable();
  const sw=navigator.serviceWorker, script=new URL('sw.js',root).href;
  if(sw?.controller?.scriptURL===script)return;
  if(!sw?.register || !sw.addEventListener)throw unavailable();
  await new Promise((resolve,reject)=>{
    const done=e=>{
      clearTimeout(timer);
      sw.removeEventListener('controllerchange',check);
      if(e)reject(e);else resolve();
    };
    const check=()=>{if(sw.controller?.scriptURL===script)done();};
    const timer=setTimeout(()=>done(unavailable()),15000);
    sw.addEventListener('controllerchange',check);
    Promise.resolve().then(()=>sw.register(script)).then(reg=>{
      if(!reg || reg.scope!==root.href)done(unavailable());
      else check();
    },()=>done(unavailable()));
  });
}

function current(response,path) {
  const tag=response.headers.get('ETag')?.replace(/^W\//,'').replace(/"/g,'');
  const policy=response.headers.get('Cache-Control')||'';
  if(!/\bimmutable\b/i.test(policy) || /\b(private|no-store)\b/i.test(policy))return false;
  return path===regions?tag===files[path][0]:!tag || !/^[\da-f]{16}$/.test(tag) || tag===files[path][0];
}
// В Rust список регионов статический. Node отвечает без immutable и
// формирует другой список. Его нельзя сохранять под отпечатком из #files.
async function cacheRegions(cache,saved) {
  if(!regionURL || saved.has(regionURL) || navigator.onLine===false)return;
  const request=new AbortController(),timer=setTimeout(()=>request.abort(),4000);
  try {
    const r=await fetch(regionURL,{headers:{'X-Dushanbe-Pack':'1'},signal:request.signal,redirect:'error'});
    if(r.status===200 && current(r,regions))await cache.put(regionURL,r);
  } catch { /* Получить список повторно можно при выборе города. */ }
  finally {clearTimeout(timer);}
}

// Streaming watchdog measures *inactivity*, not the duration of a healthy
// transfer. A slow 5G connection may legitimately take longer than 45s.
async function buffered(response,job) {
  const headers=new Headers(response.headers);
  for(const h of ['Content-Encoding','Content-Length','Transfer-Encoding','Vary'])headers.delete(h);
  const pieces=[];
  let length=0;
  if(response.body?.getReader) {
    const rd=response.body.getReader();
    for(;;) {
      const {done,value}=await within(rd.read(),15000,netError);
      if(done)break;
      pieces.push(value);
      length+=value.byteLength;
      job.loaded=length;
    }
  } else {
    const bytes=await within(response.arrayBuffer(),15000,netError);
    pieces.push(bytes);
    length=bytes.byteLength;
  }
  // A .bin file without a pack has an encoded size in the manifest.
  const expected=job.size || (!job.path.endsWith('.bin') && files[job.path][1]);
  if(expected && length!==expected)throw netError();
  const bytes=new Uint8Array(length);
  let offset=0;
  for(const part of pieces){bytes.set(part,offset);offset+=part.byteLength;}
  return new Response(bytes,{headers});
}

// On older devices a single city can decode to 47 MB. Stream it to disk
// with backpressure and reset the deadline as each chunk arrives.
async function streamCity(cache,job,response) {
  if(!response.body?.getReader)return within(cache.put(job.url,response),45000);
  const reader=response.body.getReader(),headers=new Headers(response.headers);
  for(const h of ['Content-Encoding','Content-Length','Transfer-Encoding','Vary'])headers.delete(h);
  let timer,fail,stopped=false;
  const timeout=new Promise((_,reject)=>{fail=reject;});
  const arm=()=>{
    clearTimeout(timer);
    if(!stopped)timer=setTimeout(()=>fail(job.writing?readError():netError()),job.writing?18000:15000);
  };
  const stream=new ReadableStream({
    async pull(out) {
      const {done,value}=await reader.read();
      if(done){job.writing=true;out.close();}
      else {job.loaded+=value.byteLength;out.enqueue(value);}
      arm();
    },
    cancel:reason=>reader.cancel(reason)
  });
  arm();
  try {await Promise.race([cache.put(job.url,new Response(stream,{headers})),timeout]);}
  finally {stopped=true;clearTimeout(timer);}
}

async function saveFile(cache,job,signal) {
  active.add(job);
  try {await receive(cache,job,signal);}
  catch(e) {
    const cause=failure(e);
    cause.message=filename(job.path)+' · '+cause.message;
    throw cause;
  } finally {active.delete(job);}
}

async function receive(cache,job,signal) {
  const {path,url}=job;
  for(let attempt=0;;attempt++) {
    if(signal.aborted)return;
    job.loaded=0;job.writing=false;job.attempt=attempt;
    if(navigator.onLine===false)throw netError();
    const request=new AbortController(), cancel=()=>request.abort();
    signal.addEventListener('abort',cancel,{once:true});
    try {
      const response=await within(fetch(url,{
        headers:{'X-Dushanbe-Pack':'1'},signal:request.signal,redirect:'error',
        cache:job.size?'no-store':attempt?'reload':'default'
      }),15000,netError);
      if(signal.aborted)return;
      if(response.status!==200) {
        const retry=response.status>=500 || [408,429].includes(response.status);
        if(!retry || attempt>=2) {
          const error=new InstallError('http','Сервер вернул HTTP '+response.status+'.');
          error.missing=response.status===404 || response.status===410;
          throw error;
        }
        throw netError();
      }
      if(!current(response,path))throw new InstallError('version','Игра обновилась. Перезагрузите страницу.');
      if(!job.size && path.endsWith('/city.bin')) {
        await streamCity(cache,job,response);
        return;
      }
      // Cache.put also waits for the body. Start its disk timer only once
      // a bounded file has arrived, even over a very slow connection.
      const output=await buffered(response,job);
      if(signal.aborted)return;
      job.writing=true;
      await within(cache.put(url,output),job.size?8000:18000);
      return;
    } catch(e) {
      cancel();
      const cause=failure(e);
      if(signal.aborted || navigator.onLine===false || attempt>=2 || !['storage','network'].includes(cause.reason))throw cause;
      if(cause.reason==='storage')throw cause;
    } finally {signal.removeEventListener('abort',cancel);}
    await new Promise(resolve=>setTimeout(resolve,450*2**attempt));
  }
}

async function prepare(cache,saved) {
  if(!packed)return;
  const url=absolute(catalog);
  // CacheStorage.open can yield a different JS wrapper on every call.
  // The versioned catalog identifies the layout across repair passes.
  if(layout && saved.has(url)) {store=cache;return;}
  if(!saved.has(url))await saveFile(cache,{path:catalog,url},new AbortController().signal);
  const r=await within(cache.match(url,{ignoreVary:true}));
  if(!r)throw readError();
  try {
    layout=new MapPacks(await within(r.json()),files,absolute);
    store=cache;
  } catch(e) {
    await within(cache.delete(url,{ignoreVary:true}));
    if(e instanceof InstallError)throw e;
    throw new InstallError('version','Список карт изменился. Проверяю версию.');
  }
}

async function transfer(cache,pending,p,notify) {
  let estimate;
  try {estimate=await within(navigator.storage?.estimate?.(),2000);}catch {}
  if(estimate && estimate.quota-estimate.usage<p[1]-p[0])throw space();
  const slow=navigator.connection?.saveData || /2g/.test(navigator.connection?.effectiveType);
  const mobile=/iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.maxTouchPoints>1 && /Macintosh/.test(navigator.userAgent));
  const limit=slow?1:mobile || (navigator.deviceMemory||8)<=4?3:6;
  const controller=new AbortController(),signal=controller.signal;
  // Let small requests complete alongside large maps. The two extra phone
  // slots can never start a city, a pack or a file above 96 KiB.
  const small=[], normal=[];
  for(const job of pending) {
    const light=limit===3 && job.bytes<=96*1024 && !job.path.endsWith('.bin');
    (light?small:normal).push(job);
  }
  let cursor=0, tiny=0, fault, deferred;
  async function worker(smallOnly) {
    while(!signal.aborted) {
      const job=!smallOnly && cursor<normal.length ? normal[cursor++] : small[tiny++];
      if(!job)return;
      try {
        await saveFile(cache,job,signal);
        if(signal.aborted)return;
        p[0]+=job.bytes;
        if(job.items) {
          for(const file of job.items)if(--file.n===0)p[2]++;
        } else p[2]++;
        notify(false);
      } catch(e) {
        if(signal.aborted)return;
        // A missing pack does not mean the original map is missing. The
        // verification pass will schedule its original file(s) instead.
        if(job.size && e.missing) {
          layout.parts.get(job.path).missing=true;
          continue;
        }
        // An isolated failure must not prevent other files from being saved.
        if(!deferred && ['http','storage','network'].includes(e.reason) && navigator.onLine!==false){
          deferred=e;continue;
        }
        fault=e;controller.abort();
      }
    }
  }
  const workers=Array.from({length:Math.min(limit,pending.length)},()=>worker(false));
  for(let i=0;i<Math.min(2,small.length);i++)workers.push(worker(true));
  await Promise.all(workers);
  if(fault || deferred)throw fault || deferred;
}

async function download(p,notify,repair=true) {
  await activate();
  let cache;
  try {cache=await within(caches.open(BOX));}
  catch(e){if(e instanceof InstallError)throw e;throw e?.name==='QuotaExceededError'?space():unavailable();}
  const saved=await keys(cache);
  try {await prepare(cache,saved);}
  catch(e) {
    if(!e.missing)throw e;
    // The original map URLs work independently of the optional catalog.
    layout=store=null;
  }
  const pending=inventory(saved,p);
  notify(true);
  const live=new Set(urls.values());
  if(regionURL)live.add(regionURL);
  // Keep previously saved pieces even if this browser cannot read the catalog.
  for(const path of Object.keys(files))if(path.startsWith('packs/'))live.add(absolute(path));
  for(const url of saved) {
    if(!url.startsWith(root.href) || live.has(url) || !/\?v=[\da-f]{16}$/.test(url))continue;
    await within(cache.delete(url,{ignoreVary:true}));
  }
  if(pending.length) {
    // Limit peak memory even on an older server without generated packs.
    const large=pending.filter(t=>!t.size && t.path.endsWith('/city.bin') && t.bytes>2e6);
    if(large.length) {
      await transfer(cache,pending.filter(t=>!large.includes(t)),p,notify);
      for(const item of large)await transfer(cache,[item],p,notify);
    } else await transfer(cache,pending,p,notify);
  }
  await within(cacheRegions(cache,saved)).catch(()=>{});
  if(!pending.length)return;
  const actual=empty(), committed=await keys(cache);
  if(inventory(committed,actual).length || (layout && !committed.has(absolute(catalog)))) {
    // A browser may evict an older file while accepting new writes. Reopen
    // storage once and resume only the missing pieces. Never loop on quota.
    if(repair && actual[0]>0) {
      p.splice(0,4,...empty());
      return download(p,notify,false);
    }
    p.splice(0,4,...actual);
    throw space();
  }
  if(navigator.storage?.persist && !/Firefox/.test(navigator.userAgent)) {
    try {navigator.storage.persist().catch(()=>{});}catch {}
  }
}

let task,clearing;
export const box={
  status() {
    const job=active.values().next().value;
    if(!job)return '';
    const name=filename(job.path);
    if(job.writing)return 'Сохраняю '+name;
    const size=job.loaded?' · '+Math.ceil(job.loaded/1024)+' КБ':'';
    return (job.attempt?'Повторяю загрузку ':'Получаю ')+name+size;
  },
  paths,can,busy:false,bad:'',reason:'',progress:empty(),
  async size() {
    if(this.busy)return this.progress.slice();
    const p=empty();
    if(can()) {
      try {inventory(await keys(await within(caches.open(BOX))),p);}
      catch(e){this.bad=failure(e).message;}
    }
    return p;
  },
  install(tick) {
    if(task)return task;
    this.busy=true; this.bad=this.reason='';
    const p=this.progress=empty();
    let last=-Infinity,flush;
    const notify=force=>{
      const now=performance.now();
      if(!force && now-last<120) {
        flush??=setTimeout(()=>notify(true),120-(now-last));
        return;
      }
      clearTimeout(flush);flush=null;
      last=now;
      if(tick) {
        try {Promise.resolve(tick(...p)).catch(()=>{});}catch {}
      }
    };
    task=Promise.resolve(clearing).then(()=>download(p,notify)).then(()=>true,e=>{
      const error=failure(e);
      this.bad=error.message;this.reason=error.reason;
      return false;
    }).finally(()=>{this.busy=false;task=null;notify(true);});
    return task;
  },
  drop() {
    if(clearing)return clearing;
    clearing=(async()=>{
      await task;
      const reg=await navigator.serviceWorker.getRegistration(root.href);
      if(reg?.scope===root.href && [reg.active,reg.waiting,reg.installing].some(w=>w?.scriptURL===root.href+'sw.js'))
        await reg.unregister();
      for(const name of [BOX,PAGE]) {
        const cache=await caches.open(name), entries=await cache.keys();
        if(entries.every(q=>q.url.startsWith(root.href)))await caches.delete(name);
        else for(const q of entries)if(q.url.startsWith(root.href))await cache.delete(q,{ignoreVary:true});
      }
      layout=store=null;
      this.progress=empty();this.bad=this.reason='';
    })().finally(()=>{clearing=null;});
    return clearing;
  }
};
