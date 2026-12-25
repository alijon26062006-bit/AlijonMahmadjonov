// Общий мир: кто где стоит и едет, кто кого видит и слышит. Телефон присылает своё положение, сервер проверяет скорость и раздаёт остальным.
// Звук через сервер не идёт: телефоны соединяются напрямую или через TURN, но только с теми, кого разрешил сервер.
import crypto from 'node:crypto'; import { WebSocketServer } from 'ws';

const TICK = 50, NEAR = 60, MID = 150, FAR = 300, WALK = 7, DRIVE = 85, SEE = 330; // метры и метры в секунду
export const HEAR = [3, 15, 30]; // шёпот, речь, крик — на сколько метров слышно
const MAX_NEAR = 8, MAX_PEERS = 12, GROUP = 8, KINDS = /^(sedan|hatch|suv|classic|vaz2106|vaz2107|w124|w210|w212|van|truck|bus)$/;
export const CH = { near: 1, car: 2, call: 4, group: 8, radio: 16 };
const dist = (a, b) => Math.hypot(a.x - b.x, a.z - b.z), fin = Number.isFinite, r2 = v => Math.round(v * 100) / 100, clamp = (v, a, b) => Math.max(a, Math.min(b, v));

export function createWorld({ pool, one, log, byToken, radioOf, extra, str, alarm, max = 50, stay = 30000, voice = {}, wait = 30000 }) {
  const P = new Map(), groups = new Map(), wss = new WebSocketServer({ noServer: true, maxPayload: 16384, perMessageDeflate: false }), S = { msgs: 0, sent: 0, fixed: 0, kicked: 0, pairs: 0 };
  let timers = [], groupNo = 1, opts = {};
  const live = p => p.ws?.readyState === 1, send = (p, o) => { if (!live(p)) return; const s = JSON.stringify(o); S.sent += s.length; p.ws.send(s); }, say = (p, text, bad) => send(p, { t: 'say!', text, bad: !!bad });
  const blocked = (a, b) => a.blocks.has(b.id) || b.blocks.has(a.id), card = p => ({ id: p.id, name: p.name, look: p.look, adult: p.adult });

  // ---------- вход ----------
  function attach(server, o = {}) {
    opts = o; server.on('upgrade', (req, sock, head) => {
      sock.on('error', () => {}); const host = (() => { try { return new URL(req.headers.origin).host; } catch { return ''; } })();
      if (!/^\/ws(\?|$)/.test(req.url) || req.headers.origin && host !== req.headers.host && !o.ALLOW?.has(req.headers.origin)) return sock.end('HTTP/1.1 403 Forbidden\r\n\r\n');
      wss.handleUpgrade(req, sock, head, ws => { ws.ip = o.proxy?.(req); ws.alive = true; ws.on('pong', () => { ws.alive = true; }); const t = setTimeout(() => ws.close(4001, 'вход'), 8000); ws.on('error', () => {}); ws.once('message', async d => { clearTimeout(t); try { await hello(ws, JSON.parse(d)); } catch (e) { log.error('вход в мир', e.message); ws.close(4001, 'вход'); } }); });
    });
    timers = [setInterval(tick, TICK), setInterval(() => { try { voiceTick(); } catch (e) { log.error('голос', e); } }, 400), setInterval(beat, 15000), setInterval(() => { for (const p of P.values()) if (p.dirty) store(p); }, 30000)];
  }
  async function hello(ws, m) {
    const id = m?.t === 'hi' && await byToken(m.token); if (!id) return ws.close(4001, 'Войдите в игру'); let p = P.get(id);
    if (!p && P.size >= max) { ws.send(JSON.stringify({ t: 'full', max })); return ws.close(4003, 'Сервер полон'); }
    const row = await one(pool, 'select name,frozen from players where id=$1', [id]); if (!row || row.frozen) return ws.close(4004, 'Вход закрыт'); const more = await extra(id), radio = await radioOf(id); p = P.get(id); // пока ждали базу, мог прийти другой вход
    if (ws.readyState !== 1) return; if (p?.ws && p.ws !== ws) { p.ws.dead = true; p.ws.close(4002, 'Вход с другого устройства'); }
    if (!p) { const s = more.save || {}; p = { id, x: s.x ?? 0, y: 0, z: s.z ?? 0, yaw: s.yaw || 0, v: 0, a: 0, m: 'w', placed: s.x != null, car: s.car ? { ...s.car, v: 0, s: 0, l: 0, w: 0, o: 0 } : null, seat: null, budget: 6, t: Date.now(), free: 0, bad: 0, seen: new Map(), pairs: new Map(), voice: { on: false, loud: 1, talk: 0, mute: false }, call: null, group: null, dirty: false, rate: {} }; P.set(id, p); }
    Object.assign(p, { ws, name: row.name, look: more.profile?.look?.m || 'hero', adult: !!more.profile?.adult, blocks: new Set(more.blocks.map(b => +b.id)), radio, gone: 0 }); p.seen.clear(); for (const q of p.pairs.keys()) unpair(p, P.get(q)); p.free = Date.now() + 20000; // первые секунды можно встать на своё место
    ws.p = p; ws.on('message', d => { if (ws.dead) return; S.msgs++; let m2; try { m2 = JSON.parse(d); } catch { return; } if (!limit(p, 'all', 90, 1)) return; try { const f = ON[m2?.t]; if (Object.hasOwn(ON, m2?.t)) f(p, m2); } catch (e) { log.error('сообщение', m2?.t, e); } });
    ws.on('close', () => { if (p.ws === ws) { p.ws = null; p.gone = Date.now(); p.v = 0; p.voice.on = false; p.voice.talk = 0; if (p.car) p.car.v = 0; if (p.call) hang(p); store(p); } });
    send(p, { t: 'hi', id, now: Date.now(), you: { x: r2(p.x), z: r2(p.z), yaw: p.yaw, placed: p.placed, car: p.car && { x: p.car.x, z: p.car.z, yaw: p.car.yaw } }, max, online: count(), voice: voiceInfo(p), radio: p.radio, group: p.group && groupView(p.group), seat: p.seat });
  }
  function voiceInfo(p) { // пропуск к TURN живёт 12 часов и выдаётся каждому свой: общий пароль в игру не попадает
    if (voice.on === false) return { on: false, why: 'Голос на этом сервере выключен' }; const ice = [...(voice.ice || [])]; if (voice.turn?.length && voice.secret) { const user = `${Math.floor(Date.now() / 1000) + 43200}:${p.id}`; ice.push({ urls: voice.turn, username: user, credential: crypto.createHmac('sha1', voice.secret).update(user).digest('base64') }); }
    return { on: p.adult, why: p.adult ? '' : 'Голос доступен с 18 лет', ice, relay: !!voice.relay && !!voice.turn?.length, hear: HEAR };
  }
  const limit = (p, k, n, sec) => { const t = Date.now(), b = p.rate[k] ??= { n, t }; b.n = Math.min(n, b.n + (t - b.t) / 1000 * n / sec); b.t = t; if (b.n < 1) return false; b.n--; return true; };
  const count = () => { let n = 0; for (const p of P.values()) if (live(p)) n++; return n; };

  // ---------- движение ----------
  function fix(p, why) { S.fixed++; p.bad++; send(p, { t: 'fix', x: r2(p.x), y: r2(p.y), z: r2(p.z), why }); if (p.bad === 6) alarm(p.id, 'move', { why, x: Math.round(p.x), z: Math.round(p.z) }).catch(e => log.error('тревога', e.message)); }
  function moveCar(p, c) { // [вид, цвет, номер, x, y, z, yaw, v, руль, огни, стёкла, двери]
    if (!Array.isArray(c) || !KINDS.test(c[0]) || ![3, 4, 5, 6, 7, 8].every(i => fin(c[i]))) return null; return { k: c[0], c: /^#[0-9a-f]{6}$/i.test(c[1]) ? c[1] : '', p: clamp(c[2] | 0, 0, 9999), x: clamp(c[3], -12000, 13000), y: clamp(c[4], -50, 4000), z: clamp(c[5], -13000, 14000), yaw: c[6], v: clamp(c[7], -30, 90), s: clamp(c[8], -1, 1), l: c[9] & 255, w: c[10] & 15, o: c[11] & 15 };
  }
  const ON = {
    m(p, m) { // {m: 'w'|'d'|'r'|'i', x, y, z, yaw, v, a, car, room}
      const now = Date.now(), dt = Math.min(5, (now - p.t) / 1000); p.t = now; if (![m.x, m.y, m.z, m.yaw, m.v].every(fin) || !/^[wdri]$/.test(m.m)) return; const kind = m.m === 'd' ? DRIVE : WALK; p.budget = Math.min(kind * 1.5 + 8, p.budget + dt * kind);
      if (p.seat) { const c = P.get(p.seat.car)?.car; if (c) Object.assign(p, { x: c.x, y: c.y, z: c.z, yaw: c.yaw, v: c.v, m: 'r', a: 0 }); return; } if (m.m === 'r') return;
      const d = Math.hypot(m.x - p.x, m.z - p.z), free = now < p.free || !p.placed; if (d > p.budget && !free) return fix(p, 'скорость'); if (d > p.budget + 30) { p.free = Math.min(p.free, now + 3000); p.budget = 6; } else p.budget = Math.max(0, p.budget - d); // одно перемещение по билету
      const car = m.car === null ? null : m.car ? moveCar(p, m.car) : undefined; if (m.m === 'd' && !(car || p.car)) return;
      // пешком машину можно подать рядом, но не часто
      if (car) { const far = p.car && Math.hypot(car.x - p.car.x, car.z - p.car.z), mine = m.m === 'd' ? Math.hypot(car.x - m.x, car.z - m.z) < 6 : far < 3 || free || !p.car || Math.hypot(car.x - m.x, car.z - m.z) < 200 && limit(p, 'carput', 3, 30); if (!mine) return fix(p, 'машина'); if (m.m !== 'd') car.v = 0; p.car = car; p.carN = (p.carN || 0) + 1; } else if (car === null && m.m !== 'd') { p.car = null; empty(p); }
      Object.assign(p, { x: m.x, y: clamp(m.y, -50, 4000), z: m.z, yaw: m.yaw, v: clamp(m.v, -90, 90), a: m.a & 7, m: m.m, room: m.m === 'i' ? str(m.room, 40) : '', placed: true, dirty: true, n: (p.n || 0) + 1 });
    },
    p(p, m) { send(p, { t: 'q', c: m.c, now: Date.now() }); },
    horn(p) { if (p.m === 'd' && limit(p, 'horn', 4, 3)) around(p, 120, q => send(q, { t: 'horn', id: p.id })); },
    // пассажир: просит, водитель пускает
    ask(p, m) { const q = P.get(+m.id); if (!q?.car || !live(q) || p.seat || p.m !== 'w' || blocked(p, q)) return say(p, 'Сесть сюда нельзя', true); if (Math.hypot(q.car.x - p.x, q.car.z - p.z) > 7) return say(p, 'Подойдите ближе к машине', true); if (q.m !== 'd') return say(p, 'В машине нет водителя', true); if (Math.abs(q.car.v) > 1.5) return say(p, 'Машина ещё едет', true); if (!freeSeat(q)) return say(p, 'Свободных мест нет', true); if (!limit(p, 'ask', 3, 20)) return say(p, 'Подождите немного', true); q.asks ??= new Map(); q.asks.set(p.id, Date.now()); send(q, { t: 'ask', id: p.id, name: p.name }); say(p, 'Вы попросили подвезти. Ждите ответа водителя'); },
    let(p, m) { const q = P.get(+m.id), t = p.asks?.get(+m.id); p.asks?.delete(+m.id); if (!q || !t || Date.now() - t > 30000 || !live(q)) return; if (!m.ok) return say(q, `${p.name} не берёт пассажиров`, true); const n = freeSeat(p); if (!n || q.seat || q.m !== 'w' || p.m !== 'd' || Math.abs(p.car.v) > 1.5 || Math.hypot(p.car.x - q.x, p.car.z - q.z) > 9) return say(q, 'Сесть не получилось: подойдите к стоящей машине', true); q.seat = { car: p.id, n }; q.m = 'r'; q.n = (q.n || 0) + 1; send(q, { t: 'seat', car: p.id, n, name: p.name }); say(p, `${q.name} сел к вам`); },
    out(p) { if (!p.seat) return; const c = P.get(p.seat.car); if (c?.car && Math.abs(c.car.v) > 2) return say(p, 'Дождитесь остановки', true); leaveSeat(p); },
    drop(p, m) { const q = P.get(+m.id); if (q?.seat?.car === p.id) { if (p.car && Math.abs(p.car.v) > 2) return say(p, 'Сначала остановитесь', true); leaveSeat(q); say(q, 'Водитель попросил вас выйти', true); } },
    // чат рядом, в группе и по рации
    chat(p, m) {
      const text = str(m.text, 160).replace(/\s+/g, ' '), ch = ['near', 'group', 'radio'].includes(m.ch) ? m.ch : 'near'; if (!text) return; if (!limit(p, 'chat', 5, 12)) return say(p, 'Слишком часто. Подождите немного', true);
      const to = ch === 'near' ? [...P.values()].filter(q => dist(p, q) < 30 && (p.m === 'i') === (q.m === 'i') && p.room === q.room) : ch === 'group' ? p.group?.list : p.radio && [...P.values()].filter(q => q.radio?.key === p.radio.key); if (!to) return say(p, ch === 'group' ? 'Вы не в группе' : 'Рация есть только на работе', true);
      for (const q of to) if (!blocked(p, q)) send(q, { t: 'chat', id: p.id, name: p.name, ch, text }); pool.query('insert into chat_log(player_id,channel,text) values($1,$2,$3)', [p.id, ch, text]).catch(e => log.error('чат', e.message));
    },
    who(p) { send(p, { t: 'who', online: count(), max, list: [...P.values()].filter(q => q !== p && live(q) && !blocked(p, q)).map(q => ({ id: q.id, name: q.name, d: Math.round(dist(p, q)), call: !!q.call })).sort((a, b) => a.d - b.d).slice(0, 60) }); },
    // ---------- голос ----------
    voice(p, m) { if ('on' in m) { if (m.on && (!p.adult || voice.on === false)) return send(p, { t: 'voice', ...voiceInfo(p) }); p.voice.on = !!m.on; if (!m.on) p.voice.talk = 0; } if ('loud' in m) p.voice.loud = clamp(m.loud | 0, 0, 2); if ('mute' in m) p.voice.mute = !!m.mute; if (m.on) send(p, { t: 'voice', ...voiceInfo(p) }); told(p); },
    talk(p, m) { if (!p.voice.on || p.voice.mute) m.ch = 0; const ch = [0, 1, 8, 16].includes(m.ch) ? m.ch : 0; if (p.voice.talk === ch) return; p.voice.talk = ch; p.talkAt = Date.now(); told(p); },
    sig(p, m) { const q = P.get(+m.to); if (!q || !p.pairs.has(q.id) || !limit(p, 'sig', 150, 10)) return; const d = m.d; if (!d || JSON.stringify(d).length > 12000) return; send(q, { t: 'sig', from: p.id, d }); },
    call(p, m) { const q = P.get(+m.to); if (p.call) return; if (!q || !live(q) || q === p || blocked(p, q)) return say(p, 'Игрок сейчас не в сети', true); if (q.call) return say(p, 'Занято', true); if (!limit(p, 'call', 4, 30)) return say(p, 'Подождите немного', true); const c = { a: p, b: q, on: false, t: Date.now() }; p.call = q.call = c; send(p, { t: 'call', s: 'out', id: q.id, name: q.name }); send(q, { t: 'call', s: 'in', id: p.id, name: p.name }); },
    pick(p) { const c = p.call; if (!c || c.b !== p || c.on) return; c.on = true; c.t = Date.now(); send(c.a, { t: 'call', s: 'on', id: c.b.id, name: c.b.name }); send(c.b, { t: 'call', s: 'on', id: c.a.id, name: c.a.name }); voiceTick(); },
    hang(p) { hang(p); },
    ginvite(p, m) { const q = P.get(+m.id); if (!q || !live(q) || q === p || blocked(p, q)) return say(p, 'Игрок сейчас не в сети', true); if (q.group) return say(p, `${q.name} уже в группе`, true); if (p.group?.list.length >= GROUP) return say(p, `В группе не больше ${GROUP} человек`, true); if (!limit(p, 'inv', 6, 30)) return; (q.invites ??= new Map()).set(p.id, Date.now()); send(q, { t: 'ginvite', id: p.id, name: p.name }); say(p, `Приглашение отправлено: ${q.name}`); },
    gjoin(p, m) { const q = P.get(+m.id), t = p.invites?.get(+m.id); p.invites?.delete(+m.id); if (!q || !t || Date.now() - t > 60000 || p.group) return say(p, 'Приглашение устарело', true); if (!q.group) { q.group = { id: groupNo++, list: [q] }; groups.set(q.group.id, q.group); } if (q.group.list.length >= GROUP) return say(p, 'В группе нет места', true); q.group.list.push(p); p.group = q.group; for (const g of p.group.list) send(g, { t: 'group', ...groupView(p.group) }); },
    gleave(p) { quitGroup(p); },
  };
  const around = (p, r, fn) => { for (const q of P.values()) if (q !== p && live(q) && dist(p, q) < r && !blocked(p, q)) fn(q); };
  const seats = c => c.k === 'classic' ? 3 : 4, freeSeat = d => { const used = new Set([...P.values()].filter(q => q.seat?.car === d.id).map(q => q.seat.n)); for (let n = 1; n < seats(d.car); n++) if (!used.has(n)) return n; return 0; };
  function leaveSeat(p) { const c = P.get(p.seat.car)?.car; p.seat = null; p.m = 'w'; p.free = Date.now() + 2500; p.n = (p.n || 0) + 1; if (c) { const s = Math.cos(c.yaw), k = -Math.sin(c.yaw); p.x = c.x + s * 1.9; p.z = c.z + k * 1.9; p.y = c.y; } p.v = 0; p.dirty = true; send(p, { t: 'seat', car: 0, x: r2(p.x), y: r2(p.y), z: r2(p.z) }); }
  function empty(p) { for (const q of P.values()) if (q.seat?.car === p.id) leaveSeat(q); }
  function hang(p, why = '') { const c = p.call; if (!c) return; for (const q of [c.a, c.b]) { q.call = null; send(q, { t: 'call', s: 'end', why: why || (q === p ? '' : c.on ? 'Разговор окончен' : 'Звонок отменён') }); } }
  const groupView = g => ({ id: g.id, list: g.list.map(card) });
  function quitGroup(p) { const g = p.group; if (!g) return; g.list = g.list.filter(q => q !== p); p.group = null; send(p, { t: 'group', id: 0, list: [] }); if (g.list.length < 2) { for (const q of g.list) { q.group = null; send(q, { t: 'group', id: 0, list: [] }); } groups.delete(g.id); } else for (const q of g.list) send(q, { t: 'group', ...groupView(g) }); }

  // ---------- кто кого слышит: решает сервер ----------
  const inside = p => p.m === 'd' ? p.id : p.seat ? p.seat.car : 0;
  function channels(a, b) {
    if (blocked(a, b)) return 0; let c = 0; const cab = inside(a), room = (a.m === 'i') === (b.m === 'i') && a.room === b.room, d = dist(a, b), was = a.pairs.get(b.id)?.ch & CH.near; if (cab && cab === inside(b)) c |= CH.car | CH.near; else if (room && d < HEAR[2] * (was ? 1.25 : 1.1)) c |= CH.near;
    if (a.call?.on && a.call === b.call) c |= CH.call; if (a.group && a.group === b.group) c |= CH.group; if (a.radio && a.radio.key === b.radio?.key) c |= CH.radio; return c;
  }
  function unpair(a, b) { if (!b) return; a.pairs.delete(b.id); b.pairs.delete(a.id); send(a, { t: 'peer', id: b.id, ch: 0 }); send(b, { t: 'peer', id: a.id, ch: 0 }); }
  function voiceTick() {
    const now = Date.now(); for (const p of P.values()) { if (p.call && !p.call.on && now - p.call.t > wait) hang(p, 'Не ответили'); if (p.voice.talk && now - p.talkAt > 60000) { p.voice.talk = 0; told(p); send(p, { t: 'talkoff' }); } } // залипшая кнопка: минута — предел
    const L = [...P.values()].filter(p => live(p) && p.voice.on), want = [], room = new Map(L.map(p => [p.id, { near: 0, all: 0 }]));
    for (let i = 0; i < L.length; i++) for (let j = i + 1; j < L.length; j++) { const ch = channels(L[i], L[j]); if (ch) want.push([L[i], L[j], ch, (ch & 4 ? 0 : ch & 2 ? 1 : ch & 8 ? 2 : ch & 1 ? 10 + dist(L[i], L[j]) : 100) - (L[i].pairs.has(L[j].id) ? 3 : 0)]); } // звонок важнее машины, машина — группы, группа — соседей, рация — последняя
    want.sort((a, b) => a[3] - b[3]); const keep = new Set(); S.pairs = 0;
    for (const [a, b, ch] of want) { const A = room.get(a.id), B = room.get(b.id), only = ch === CH.near; if (A.all >= MAX_PEERS || B.all >= MAX_PEERS || only && (A.near >= MAX_NEAR || B.near >= MAX_NEAR)) continue; A.all++; B.all++; if (only) { A.near++; B.near++; } S.pairs++; keep.add(a.id + ':' + b.id); const old = a.pairs.get(b.id); if (old?.ch === ch) continue; const fresh = !old; a.pairs.set(b.id, { ch }); b.pairs.set(a.id, { ch }); send(a, { t: 'peer', id: b.id, name: b.name, ch, start: fresh, talk: b.voice.talk, loud: b.voice.loud }); send(b, { t: 'peer', id: a.id, name: a.name, ch, start: false, talk: a.voice.talk, loud: a.voice.loud }); }
    for (const p of P.values()) for (const id of [...p.pairs.keys()]) { const q = P.get(id); if (!q) { p.pairs.delete(id); send(p, { t: 'peer', id, ch: 0 }); } else if (!keep.has(p.id + ':' + id) && !keep.has(id + ':' + p.id)) unpair(p, q); }
  }
  function told(p) { for (const id of p.pairs.keys()) { const q = P.get(id); if (q) send(q, { t: 'talk', id: p.id, ch: p.voice.on && !p.voice.mute ? p.voice.talk : 0, loud: p.voice.loud }); } }

  // ---------- рассылка ----------
  let turn = 0;
  function tick() {
    turn++; const now = Date.now(), L = [...P.values()]; for (const p of L) if (!p.ws && p.gone && now - p.gone > stay) remove(p);
    for (const v of L) {
      if (!live(v) || v.ws.bufferedAmount > 262144) continue; const out = [];
      for (const o of L) {
        if (o === v || !P.has(o.id)) continue; const d = Math.min(dist(v, o), o.car ? Math.hypot(v.x - o.car.x, v.z - o.car.z) : 1e9), s = v.seen.get(o.id); if (d > (s ? SEE : FAR) || blocked(v, o)) { if (s) { v.seen.delete(o.id); send(v, { t: 'bye', id: o.id }); } continue; }
        if (!s) send(v, { t: 'in', ...card(o) }); const every = d < NEAR ? 1 : d < MID ? 2 : 7; if (s && (s.n === o.n || (turn + o.id) % every)) continue; const c = o.car, row = [o.id, o.m, r2(o.x), r2(o.y), r2(o.z), r2(o.yaw), r2(o.v), o.a, o.seat?.car || 0]; if (!s || s.c !== o.carN || !c !== !s.had) row.push(c ? [c.k, c.c, c.p, r2(c.x), r2(c.y), r2(c.z), Math.round(c.yaw * 1000) / 1000, r2(c.v), r2(c.s), c.l, c.w, c.o] : null); out.push(row); v.seen.set(o.id, { n: o.n, c: o.carN, had: !!c });
      }
      if (out.length) send(v, { t: 's', now, l: out });
    }
  }
  function remove(p) { store(p); empty(p); quitGroup(p); if (p.call) hang(p, 'Собеседник вышел'); P.delete(p.id); for (const q of P.values()) { if (q.seen.delete(p.id)) send(q, { t: 'bye', id: p.id }); if (q.pairs.delete(p.id)) send(q, { t: 'peer', id: p.id, ch: 0 }); } }
  function beat() { for (const p of P.values()) if (p.ws) { if (!p.ws.alive) { p.ws.terminate(); continue; } p.ws.alive = false; p.ws.ping(); } }
  const store = p => { if (!p.placed) return Promise.resolve(); p.dirty = false; return pool.query('insert into saves(player_id,x,z,yaw,car) values($1,$2,$3,$4,$5) on conflict (player_id) do update set x=$2,z=$3,yaw=$4,car=$5,at=now()', [p.id, p.x, p.z, p.yaw, p.car && { k: p.car.k, c: p.car.c, p: p.car.p, x: r2(p.car.x), y: r2(p.car.y), z: r2(p.car.z), yaw: r2(p.car.yaw) }]).catch(e => log.error('место игрока', e.message)); };

  // что случилось в экономике или анкете и важно для мира
  const TICKET = new Set(['ward', 'bizcar', 'usecar', 'buycar', 'sellcar', 'home']);
  function event(id, what, args, res) {
    const p = P.get(id); if (what === 'social.accept' || what === 'social.offer' || what === 'social.transfer' || what === 'social.order') for (const q of P.values()) if (q !== p && (what !== 'social.transfer' || q.id === +args.to)) { if (what === 'social.offer' ? q.id === +args.to : true) send(q, { t: 'news' }); }
    if (!p) return; if (TICKET.has(what) || what === 'buy' && (args.what === 'bus' || args.what === 'callcar')) p.free = Date.now() + 20000;
    if (what === 'acc.block') { const o = +args.id; if (args.on === false) p.blocks.delete(o); else { p.blocks.add(o); const q = P.get(o); if (q) { unpair(p, q); if (p.call && p.call === q.call) hang(p); if (q.seat?.car === p.id) leaveSeat(q); if (p.seat?.car === q.id) leaveSeat(p); if (p.group && p.group === q.group) quitGroup(p); } } }
    if (what === 'acc.profile') { p.name = res.name; p.look = res.look.m; p.adult = res.adult; if (!p.adult) p.voice.on = false; for (const q of P.values()) if (q.seen.has(id)) send(q, { t: 'in', ...card(p) }); send(p, { t: 'voice', ...voiceInfo(p) }); }
    if (what === 'acc.logout' || what === 'acc.erase') { p.ws?.close(4001, 'Вы вышли'); if (what === 'acc.erase') { p.placed = false; remove(p); } }
    if (['answer', 'quit', 'interview', 'social.join', 'social.leave', 'step', 'cancel'].includes(what)) radioOf(id).then(r => { if (r?.key !== p.radio?.key) { p.radio = r; send(p, { t: 'radio', radio: r }); } }).catch(e => log.error('рация', e.message));
  }
  async function stop() { for (const t of timers) clearInterval(t); await Promise.all([...P.values()].map(store)); for (const p of P.values()) p.ws?.close(1012, 'Сервер перезапускается'); const L = [...wss.clients]; P.clear(); wss.close(); setTimeout(() => { for (const w of L) w.terminate(); }, 400); }
  return { attach, event, stop, count, max, players: P, metrics: () => ({ dd_ws_messages_total: S.msgs, dd_ws_sent_bytes_total: S.sent, dd_moves_rejected_total: S.fixed, dd_voice_pairs: S.pairs, dd_players_kept: P.size }) };
}
