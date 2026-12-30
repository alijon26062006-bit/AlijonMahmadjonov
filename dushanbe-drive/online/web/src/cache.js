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
const keys=async b=>new Set((await b.keys()).map(q=>q.url));
const count=(p,u)=>{p[0]+=files[u][1];p[2]++;};
function inventory(saved,p) {
  return paths.filter(u=>{
    if(!saved.has(urls.get(u)))return true;
    count(p,u);
    return false;
  });
}
class InstallError extends Error {
  constructor(reason,message) {super(message);this.reason=reason;}
}
const space=()=>new InstallError('space','Мало места на устройстве. Освободите память и повторите запуск.');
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

async function saveFile(cache,path,signal) {
  const url=urls.get(path);
  for(let attempt=0;;attempt++) {
    if(signal.aborted)return;
    if(navigator.onLine===false)throw new InstallError('network','Нет сети. Проверьте подключение к интернету.');
    const request=new AbortController(), cancel=()=>request.abort();
    const timer=setTimeout(cancel,45000);
    signal.addEventListener('abort',cancel,{once:true});
    try {
      // Заголовок отключает повторную запись того же потока через sw.js.
      const response=await fetch(url,{
        headers:{'X-Dushanbe-Pack':'1'},signal:request.signal,redirect:'error'
      });
      if(signal.aborted)return;
      if(response.status!==200) {
        const retry=response.status>=500 || [408,429].includes(response.status);
        if(!retry || attempt>=2)throw new InstallError('http','Сервер вернул HTTP '+response.status+'. Попробуйте снова.');
        throw new Error('HTTP '+response.status);
      }
      if(!current(response,path)) {
        throw new InstallError('version','Игра обновилась. Перезагрузите страницу.');
      }
      await cache.put(url,response);
      return;
    } catch(e) {
      if(signal.aborted || attempt>=2 || failure(e).reason!=='network')throw e;
    } finally {
      clearTimeout(timer);
      signal.removeEventListener('abort',cancel);
    }
    await new Promise(resolve=>setTimeout(resolve,450*2**attempt));
  }
}

// Одновременно передаём лишь несколько файлов. Байты засчитываются только
// после завершения cache.put(), поэтому прерванный файл загрузится сначала.
async function transfer(cache,pending,p,notify) {
  let estimate;
  try {estimate=await navigator.storage?.estimate?.();}catch {}
  if(estimate && estimate.quota-estimate.usage<p[1]-p[0])throw space();
  const slow=navigator.connection?.saveData || /2g/.test(navigator.connection?.effectiveType);
  const limit=slow?1:(navigator.deviceMemory||8)<=3?3:6;
  const controller=new AbortController(),signal=controller.signal;
  let cursor=0, fault;
  async function worker() {
    try {
      while(!signal.aborted && cursor<pending.length) {
        const u=pending[cursor++];
        await saveFile(cache,u,signal);
        if(!signal.aborted){count(p,u);notify(false);}
      }
    } catch(e) {
      if(!signal.aborted){fault=e;controller.abort();}
    }
  }
  await Promise.all(Array.from({length:Math.min(limit,pending.length)},worker));
  if(fault)throw fault;
}

async function download(p,notify) {
  await activate();
  let cache,saved;
  try {cache=await caches.open(BOX);saved=await keys(cache);}
  catch(e){throw e?.name==='QuotaExceededError'?space():unavailable();}
  const pending=inventory(saved,p);
  notify(true);
  const live=new Set(urls.values());
  if(regionURL)live.add(regionURL);
  for(const url of saved) {
    if(!url.startsWith(root.href) || live.has(url) || !/\?v=[\da-f]{16}$/.test(url))continue;
    await cache.delete(url,{ignoreVary:true});
  }
  if(pending.length)await transfer(cache,pending,p,notify);
  await cacheRegions(cache,saved);
  if(!pending.length)return;
  // При нехватке памяти браузер может вытеснить уже записанные файлы.
  const actual=empty();
  const missing=inventory(await keys(cache),actual);
  if(missing.length) {
    p.splice(0,4,...actual);
    throw space();
  }
  if(navigator.storage?.persist && !/Firefox/.test(navigator.userAgent)) {
    try {navigator.storage.persist().catch(()=>{});}catch {}
  }
}

let task,clearing;
export const box={
  paths,can,busy:false,bad:'',reason:'',progress:empty(),
  async size() {
    if(this.busy)return this.progress.slice();
    const p=empty();
    if(can()) {
      try {inventory(await keys(await caches.open(BOX)),p);}
      catch(e){this.bad=failure(e).message;}
    }
    return p;
  },
  install(tick) {
    if(task)return task;
    this.busy=true; this.bad=this.reason='';
    const p=this.progress=empty();
    let last=-Infinity;
    const notify=force=>{
      const now=performance.now();
      if(!force && now-last<120)return;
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
      this.progress=empty();this.bad=this.reason='';
    })().finally(()=>{clearing=null;});
    return clearing;
  }
};
