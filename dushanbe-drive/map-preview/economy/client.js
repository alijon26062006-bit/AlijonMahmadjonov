// Связь игры с экономикой. Если страницу отдал наш сервер — все команды идут к нему, и решает он.
// Если сервера нет (обычная страница) — то же ядро работает прямо здесь: одиночная игра, запись хранится в браузере.
import { act, fresh, view } from './core.js';
import { xpFor } from './config.js';
const KEY = 'dd-eco-1', TOKEN = 'dd-token-1';
const get = k => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } }, put = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* хранилище закрыто */ } };

export function createEconomy({ pois, old, name = 'Житель', changed = () => {} }) {
  const online = !!document.querySelector('meta[name=dd-server]'), world = { pois: pois.map(p => ({ n: p.n, c: p.c, x: p.rx ?? p.x, z: p.rz ?? p.z })), stops: [] };
  let raw = null, S = null, led = [], chain = Promise.resolve(), me = null, late = 0; const E = { online, get S() { return S; }, get ledger() { return online ? me?.ledger || [] : led; }, get me() { return me; }, late: ms => { late += ms; } }; // late — только для проверок
  const now = () => Date.now() + late;
  const ready = fetch('data/stops.json').then(r => r.json()).then(l => { world.stops = l; }).catch(e => console.warn('остановки', e));

  if (!online) {
    const have = get(KEY); if (have?.S?.v === 1) { raw = have.S; led = have.led || []; }
    else { // первый запуск: переносим то, что человек уже заработал в прежней версии игры
      raw = fresh(now()); led = [{ amount: raw.money, kind: 'start', at: now(), balance_after: raw.money }];
      if (old) { const n = (old.jobs?.taxi || 0) + (old.jobs?.courier || 0) + (old.jobs?.shifts || 0); raw.money = Math.max(raw.money, Math.round(old.money || 0)); raw.rep = old.rep ?? 50; raw.lic = !!(old.lic?.ok && !old.lic.stop); raw.home = old.place || 0; raw.xp = Math.min(xpFor(8), n * 60 + (raw.lic ? 300 : 0)); const k = { varzob: 'hatch', pamir: 'suv' }[old.own]; if (k) { raw.cars[k] = { parts: { engine: 90, brakes: 90, susp: 90, tyres: 90, body: Math.round(old.car ?? 90) }, km: 0 }; raw.use = k; } }
    }
    S = view(raw);
  } else S = view(fresh(now()));
  const save = () => put(KEY, { S: raw, led });

  // --- сервер ---
  let token = get(TOKEN); const newKey = () => (crypto.randomUUID?.() || Date.now().toString(36) + Math.random().toString(36).slice(2)), wait = ms => new Promise(r => setTimeout(r, ms));
  async function send(path, body, again = 0) { // при обрыве повторяем с тем же ключом: сервер не проведёт операцию дважды
    try {
      const r = await fetch('/api/' + path, { method: 'POST', headers: { 'content-type': 'application/json', ...(token ? { authorization: 'Bearer ' + token } : {}) }, body: JSON.stringify(body) });
      if (r.status === 401 && path !== 'login' && !again) { await login(); return send(path, body, 1); } if ((r.status === 429 || r.status >= 502) && again < 4) { await wait(400 * (again + 1)); return send(path, body, again + 1); }
      return await r.json();
    } catch { if (again < 4) { await wait(700 * (again + 1)); return send(path, body, again + 1); } return { ok: false, err: 'Нет связи с сервером. Попробуйте ещё раз' }; }
  }
  async function login() { token = null; const r = await send('login', { initData: window.Telegram?.WebApp?.initData || '', name }); if (r.token) { token = r.token; put(TOKEN, token); } else throw new Error(r.err || 'вход не удался'); }
  E.refresh = async () => { if (!online) return; const r = await send('me', {}); if (r.S) { S = r.S; me = r; changed(); } return r; };

  E.run = (cmd, args = {}) => {
    if (online) return chain = chain.then(async () => { const r = await send('act', { key: newKey(), cmd, args }); if (r.S) S = r.S; changed(r); return r; });
    const o = act(raw, cmd, args, { now: now(), r: Math.random, world }); raw = o.S; let b = raw.money - o.log.reduce((s, l) => s + l.n, 0); for (const l of o.log) { b += l.n; led.unshift({ amount: l.n, kind: l.kind, note: l.note, at: now(), balance_after: b }); } led.length = Math.min(led.length, 60);
    S = view(raw); save(); const r = { ok: !o.err, err: o.err || null, out: o.out, S }; changed(r); return Promise.resolve(r);
  };
  E.social = (what, args = {}) => online ? (chain = chain.then(async () => { const r = await send('social', { key: newKey(), do: what, ...args }); if (r.S) S = r.S; await E.refresh(); return r; })) : Promise.resolve({ ok: false, err: 'Другие игроки появятся, когда игра будет работать через сервер' });
  E.start = async pos => { await ready; if (online) { try { if (!token) await login(); } catch (e) { console.warn('вход', e); return { ok: false, err: 'Сервер не пустил в игру: ' + e.message }; } await E.refresh(); } return E.run('hello', pos); };
  if (!online) save();
  return E;
}
