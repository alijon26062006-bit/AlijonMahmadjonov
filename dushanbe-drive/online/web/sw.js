// Храним только статические файлы игры с отпечатком версии.
// Счёт игрока, магазин, связь и остальные API всегда идут на сервер.
const BOX='dushanbe-files', PAGE='dushanbe-page', ROOT=new URL('./',self.location).href;
const any={ignoreVary:true};
// CacheStorage itself can stop responding on a suspended mobile tab.
// A cached read must never block a network response indefinitely.
async function bounded(task,ms=3000) {
  let timer;
  try {
    return await Promise.race([task,new Promise((_,reject)=>{
      timer=setTimeout(()=>reject(Error('cache timeout')),ms);
    })]);
  } finally {clearTimeout(timer);}
}
const asset=/^(?:(?:src|vendor|img|snd|data|map(?:_\w+)?)\/[\w./-]+\.(?:js|css|json|bin|webp|glb|mp3)|[\w.-]+\.css)$/;
self.addEventListener('install',e=>e.waitUntil(self.skipWaiting()));
const shell=['icon.svg','app.webmanifest'];
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim().then(()=>
  Promise.all(['',...shell].map(firstPage)))));
// Первое открытие произошло до установки sw.js. Сохраняем и этот вход
// в игру, даже если пользователь потеряет сеть до следующего открытия.
async function firstPage(path) {
  const request=new AbortController(),timer=setTimeout(()=>request.abort(),4000);
  try {
    const url=ROOT+path;
    const r=await fetch(url,{signal:request.signal,redirect:'error'});
    if(r.status===200 && (path || r.headers.get('X-Dushanbe')) &&
      !/\b(private|no-store)\b/i.test(r.headers.get('Cache-Control')||''))
      await bounded((await bounded(caches.open(PAGE))).put(url,r));
  } catch { /* При следующем открытии обновится через page(). */ }
  finally {clearTimeout(timer);}
}
self.addEventListener('fetch',e=>{
  const q=e.request;
  if(q.method!=='GET' || !q.url.startsWith(ROOT) || q.headers.has('Authorization') ||
     q.headers.has('Range') || q.headers.has('X-Dushanbe-Pack'))return;
  const u=new URL(q.url), path=(u.origin+u.pathname).slice(ROOT.length);
  if(asset.test(path) && /^\?v=[\da-f]{16}$/.test(u.search)) e.respondWith(file(e,q,path,u.search.slice(3)));
  else if(q.mode==='navigate' && (!path || path==='index.html')) e.respondWith(page(e,q));
  else if(path==='img/start.webp' && !u.search) e.respondWith(page(e,q,true));
  else if(shell.includes(path) && !u.search) e.respondWith(lookup(PAGE,q.url).then(([,hit])=>hit||fetch(q)));
});

async function lookup(name,url) {
  try {
    const cache=await bounded(caches.open(name));
    return [cache,await bounded(cache.match(url,any))];
  }catch{return [];}
}
async function file(e,q,path,version) {
  const [cache,hit]=await lookup(BOX,q.url);
  if(hit)return hit;
  const r=await fetch(q), policy=r.headers.get('Cache-Control')||'';
  // data/regions.json сервера Node не совпадает с файлом из манифеста.
  const verified=path!=='data/regions.json' || r.headers.get('ETag')?.replace(/^W\//,'').replace(/"/g,'')===version;
  if(cache && verified && r.status===200 && !r.redirected && /\bimmutable\b/i.test(policy) && !/\b(private|no-store)\b/i.test(policy))
    e.waitUntil(bounded(cache.put(q.url,r.clone()),12000).catch(()=>{}));
  return r;
}
// Заставку сразу берём с телефона. Для страницы ждём свежий список
// файлов с сервера до четырёх секунд и только потом берём сохранённую.
async function page(e,q,cover=false) {
  if(cover) {
    // В CSS у заставки нет ?v=. Сначала ищем уже установленную версию.
    try {
      const saved=await bounded((await bounded(caches.open(BOX))).match(q.url,{ignoreVary:true,ignoreSearch:true}));
      if(saved)return saved;
    }catch {}
  }
  const key=cover?q.url:ROOT, [cache,old]=await lookup(PAGE,key);
  const net=fetch(q).then(r=>{
    if(cache && r.status===200 && !r.redirected && (cover || r.headers.get('X-Dushanbe')))
      e.waitUntil(bounded(cache.put(key,r.clone()),8000).catch(()=>{}));
    return r;
  });
  if(!old)return net;
  e.waitUntil(net.catch(()=>{}));
  if(cover)return old;
  return Promise.race([net.then(r=>r.status>=500?old:r,()=>old),new Promise(ok=>setTimeout(ok,4000,old))]);
}
