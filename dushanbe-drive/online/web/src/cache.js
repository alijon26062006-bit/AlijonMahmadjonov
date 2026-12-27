// Хранение файлов игры в браузере. Сервер вписывает в страницу список файлов с отпечатками, у каждого файла свой адрес ?v=отпечаток:
// пока файл не изменился, он берётся с телефона, после обновления игры заново скачиваются только изменённые.
const BOX = 'dushanbe-files', PAGE = 'dushanbe-page';
const F = (() => { try { return JSON.parse(document.getElementById('files').textContent); } catch { return {}; } })(), root = new URL('./', location.href), used = new Set(), wait = ms => new Promise(q => setTimeout(q, ms));
export const ver = u => { const f = F[u]; if (!f) return u; used.add(u); return u + '?v=' + f[0]; };
const far = u => /^(map_|data\/places_)/.test(u) && !used.has(u); // карты других городов скачиваются, только когда туда едут
const full = u => new URL(u + '?v=' + F[u][0], root).href, mine = Object.keys(F), can = () => mine.length > 0 && 'caches' in window && 'serviceWorker' in navigator;
export const box = {
  can, busy: false, all: false, bad: '',
  // что уже лежит в телефоне: [есть, всего] в байтах
  async size() { const b = await caches.open(BOX), h = new Set((await b.keys()).map(q => q.url)); let a = 0, n = 0; for (const u of mine) { const y = h.has(full(u)); if (!y && far(u)) continue; n += F[u][1]; if (y) a += F[u][1]; } return [a, n]; },
  async save(list, pause, tick) { const b = await caches.open(BOX), h = new Set((await b.keys()).map(q => q.url)); for (const u of list) { const k = full(u); if (h.has(k)) continue; const r = await fetch(k); if (!r.ok) throw new Error(u + ' ' + r.status); if (/immutable/.test(r.headers.get('Cache-Control'))) await b.put(k, r); else throw new Error('игра обновилась, перезагрузите страницу'); tick && await tick(); if (pause) await wait(pause); } },
  // после загрузки: включить хранителя, убрать старые версии, досохранить то, чем игра уже воспользовалась
  async start() { if (!can()) return; try { await navigator.serviceWorker.register('sw.js'); const b = await caches.open(BOX), ok = new Set(mine.map(full)); for (const q of await b.keys()) if (!ok.has(q.url)) await b.delete(q); const p = await caches.open(PAGE); if (!await p.match(root.href)) { const r = await fetch(root.href); if (r.ok && r.headers.get('X-Dushanbe')) await p.put(root.href, r); }
      await this.save(mine.filter(u => /^(src|vendor)\/|\.css$/.test(u) || used.has(u)), 60); if (navigator.storage && navigator.storage.persist && !/Firefox/.test(navigator.userAgent)) await navigator.storage.persist();
      const c = navigator.connection; if (c && /wifi|ethernet/.test(c.type) && !c.saveData && await this.room()) { await wait(2e4); if (!this.busy) await this.save(mine.filter(u => !far(u)), 400); } } catch (e) { console.info('хранение файлов:', e.message); } },
  async room() { try { const [a, n] = await this.size(), e = await navigator.storage.estimate(); return e.quota - e.usage > (n - a) * 2 + 5e7; } catch { return true; } },
  // кнопка в настройках: вся игра сразу
  async get(tick) { if (this.busy) return; this.busy = true; this.bad = ''; try { if (!await this.room()) throw new Error('на телефоне мало места'); await this.save(mine.filter(u => !far(u)), 0, tick); if (navigator.storage && navigator.storage.persist) await navigator.storage.persist(); } catch (e) { this.bad = e.message; } this.busy = false; },
  async drop() { for (const k of [BOX, PAGE]) await caches.delete(k); const r = await navigator.serviceWorker.getRegistration(root.href); if (r) await r.unregister(); }
};
