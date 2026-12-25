// Где сервер и вошёл ли игрок. Адрес берём у приложения Android, из страницы сервера или из ?server= на своём компьютере. Нет адреса — одиночная игра.
const app = window.DDApp || null, TOKEN = 'dd-token-1', mem = {};
const get = k => { try { const v = localStorage.getItem(k); return v === null ? mem[k] ?? null : v; } catch { return mem[k] ?? null; } }, put = (k, v) => { mem[k] = v; try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* хранилище закрыто */ } };
const meta = document.querySelector('meta[name=dd-server]'), clean = u => String(u || '').trim().replace(/\/+$/, '');
const own = app?.canSetServer?.() ? get('dd-server-url') : null; // свой адрес можно вписать только в проверочной сборке
let url = meta ? '' : clean(own ?? app?.server?.() ?? ''), known = !!meta || !!url;

export const server = {
  app, get known() { return known; }, get url() { return url; }, solo: !known, // solo — играть одному, без сервера
  get on() { return known && !server.solo; }, info: null, me: null, skew: 0, // skew — насколько часы сервера впереди наших
  get token() { try { return JSON.parse(get(TOKEN)); } catch { return null; } }, set token(v) { put(TOKEN, v === null ? null : JSON.stringify(v)); },
  get canSet() { return !!app?.canSetServer?.(); }, setUrl(u) { put('dd-server-url', clean(u)); url = clean(u); known = !!url; server.solo = !known; server.info = null; },
  ws() { const u = new URL('ws', url ? url + '/' : location.href); u.protocol = u.protocol === 'https:' ? 'wss:' : 'ws:'; return u.href; },
  // один запрос; ошибку сети отличаем от отказа сервера
  async call(path, body = {}, { timeout = 12000, keep = false } = {}) {
    const stop = new AbortController(), t = setTimeout(() => stop.abort(), timeout);
    try { const r = await fetch(`${url}/api/${path}`, { method: 'POST', signal: stop.signal, keepalive: keep, headers: { 'content-type': 'application/json', ...(server.token ? { authorization: 'Bearer ' + server.token } : {}) }, body: JSON.stringify(body) }), v = await r.json(); if (v.now) server.skew = v.now - Date.now(); return { code: r.status, ...v }; } catch { return { code: 0, ok: false, err: 'Нет связи с сервером. Проверьте интернет' }; } finally { clearTimeout(t); }
  },
  async ping() { const r = await server.call('ping', {}, { timeout: 6000 }); server.info = r.game === 'dushanbe-drive' ? r : null; return server.info; },
  // уже входили раньше — проверяем, что пропуск ещё действует. true — вошли, false — нужен вход, null — нет связи
  async resume() {
    if (!server.token && window.Telegram?.WebApp?.initData) { const r = await server.call('login', { initData: window.Telegram.WebApp.initData }); if (r.token) server.token = r.token; }
    if (!server.token) return false; const r = await server.call('me'); if (r.code === 200) { server.me = r; return true; } if (r.code === 401) { server.token = null; server.me = null; return false; } return null;
  },
  async enter(kind, b) { const r = await server.call(kind, b, { timeout: 30000 }); if (!r.token) return r; server.token = r.token; const m = await server.call('me', {}, { timeout: 30000 }); if (m.code !== 200) return { ok: false, err: m.err }; server.me = m; return { ok: true }; }, // вход важнее скорости: на слабой сети ждём дольше
  async logout() { await server.call('logout'); server.token = null; server.me = null; },
};
