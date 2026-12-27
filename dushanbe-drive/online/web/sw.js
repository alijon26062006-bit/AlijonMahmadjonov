// Хранитель файлов игры: файл с отпечатком (?v=) отдаёт с телефона, страницу берёт с сервера, а если его нет или он молчит 4 секунды — сохранённую.
// Счёт, деньги, магазин и связь с другими игроками сюда не попадают: они всегда идут на сервер.
const BOX = 'dushanbe-files', PAGE = 'dushanbe-page', ROOT = new URL('./', self.location).href, any = { ignoreVary: true };
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => { const q = e.request, u = new URL(q.url); if (q.method !== 'GET' || !u.href.startsWith(ROOT)) return; const p = u.origin + u.pathname;
  if (u.searchParams.has('v')) e.respondWith(file(e, q)); else if (q.mode === 'navigate' && (p === ROOT || p === ROOT + 'index.html')) e.respondWith(page(e, q)); else if (p === ROOT + 'img/start.webp') e.respondWith(cover(e, q)); });
// фон загрузки: сразу с телефона, свежий берётся к следующему разу
async function cover(e, q) { let b, h; try { b = await caches.open(PAGE); h = await b.match(q.url, any); } catch { b = null; } const net = fetch(q).then(async r => { if (b && r.status === 200) await b.put(q.url, r.clone()).catch(() => {}); return r; }); if (!h) return net; e.waitUntil(net.catch(() => {})); return h; }
async function file(e, q) { let b; try { b = await caches.open(BOX); const h = await b.match(q.url, any); if (h) return h; } catch { b = null; }
  const r = await fetch(q); if (b && r.status === 200 && /immutable/.test(r.headers.get('Cache-Control'))) { const c = r.clone(); e.waitUntil(b.put(q.url, c).catch(() => {})); } return r; }
async function page(e, q) { let b, old; try { b = await caches.open(PAGE); old = await b.match(ROOT, any); } catch { b = null; }
  const net = fetch(q).then(async r => { if (b && r.status === 200 && r.headers.get('X-Dushanbe')) await b.put(ROOT, r.clone()).catch(() => {}); return r; }); if (!old) return net; e.waitUntil(net.catch(() => {}));
  return Promise.race([net.then(r => r.status >= 500 ? old : r, () => old), new Promise(ok => setTimeout(ok, 4000, old))]); }
