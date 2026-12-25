// Другие игроки: связь с сервером, люди и машины вокруг, пассажиры, время города, чат и звонки. Что можно, решает сервер (server/world.js).
import * as THREE from 'three';
import { server } from './server.js';
import { createPerson, turn } from '../people.js';
import { carBatch, eachWheel, loadKind, underShadow, headBeam } from '../cars.js';
import { buildHero } from '../hero.js';

const LAG = 130, clamp = (v, a, b) => Math.max(a, Math.min(b, v)), r2 = v => Math.round(v * 100) / 100, r3 = v => Math.round(v * 1000) / 1000, wrap = a => Math.atan2(Math.sin(a), Math.cos(a));

export function createNet(g) { // g: scene, camera, models, plate, plateMat, walker, st, car, mode, toast, on(событие, данные)
  let ws = null, dead = false, tries = 0, offset = server.skew, sentAt = 0, last = '', still = 0, ping = 0, timer = 0, ride = null, rowCar = '', hornAt = 0; const all = new Map(), tags = document.createElement('div'); tags.id = 'ntags'; document.body.append(tags);
  const N = { state: 'off', id: 0, max: 0, online: 0, others: all, group: [], radio: null, call: null, voice: { on: false, why: '' }, anim: 0, windows: false, get ride() { return ride; }, get ping() { return ping; }, now: () => Date.now() + offset, tx: o => { if (ws?.readyState === 1) { ws.send(JSON.stringify(o)); return true; } return false; }, room: '', chat: [] };
  const say = (t, bad) => g.toast(t, bad), emit = (k, v) => g.on(k, v);

  // ---------- связь ----------
  function open() {
    if (dead || ws) return; N.state = tries ? 'again' : 'opening'; emit('state', N.state); const w = ws = new WebSocket(server.ws()); let fine = false; const slow = setTimeout(() => w.close(), 9000);
    w.onopen = () => w.send(JSON.stringify({ t: 'hi', token: server.token, v: 1 }));
    w.onmessage = e => { let m; try { m = JSON.parse(e.data); } catch { return; } if (m.t === 'hi') { fine = true; clearTimeout(slow); tries = 0; } if (m.t === 'full') { say(`На сервере нет мест: играют ${m.max} человек. Пробую ещё раз`, true); } const f = IN[m.t]; if (f) f(m); emit(m.t, m); };
    w.onclose = e => { clearTimeout(slow); if (ws !== w) return; ws = null; N.id && emit('lost'); for (const o of [...all.values()]) gone(o.id); if (e.code === 4002) { dead = true; N.state = 'kicked'; return emit('state', 'kicked'); } if (e.code === 4001 && !fine) { dead = true; N.state = 'login'; return emit('state', 'login'); } if (e.code === 4004) { dead = true; N.state = 'banned'; return emit('state', 'banned'); }
      if (dead) return; N.state = 'again'; emit('state', 'again'); timer = setTimeout(open, Math.min(15000, 700 * 1.8 ** Math.min(tries++, 7)) * (0.8 + Math.random() * 0.4)); };
    w.onerror = () => {};
  }
  const wake = () => { if (!ws && !dead) { clearTimeout(timer); open(); } }; addEventListener('online', wake); document.addEventListener('visibilitychange', () => { if (!document.hidden) wake(); });
  const clock = setInterval(() => N.tx({ t: 'p', c: performance.now() }), 5000); let best = 1e9;

  const IN = {
    hi(m) { N.id = m.id; N.max = m.max; N.online = m.online; offset = m.now - Date.now(); best = 1e9; N.voice = m.voice; N.radio = m.radio; N.group = m.group?.list || []; N.state = 'on'; last = rowCar = ''; if (m.seat) IN.seat({ car: m.seat.car, n: m.seat.n }); else if (ride) { ride = null; g.land(g.walker); } emit('state', 'on'); N.tx({ t: 'p', c: performance.now() }); },
    q(m) { const rtt = performance.now() - m.c; ping = Math.round(ping ? ping * 0.7 + rtt * 0.3 : rtt); if (rtt < best * 1.3) { best = Math.min(best, rtt); const o = m.now + rtt / 2 - Date.now(); offset = Math.abs(o - offset) > 2000 ? o : offset + (o - offset) * 0.5; } }, // время города берём с самых быстрых ответов
    in(m) { const o = all.get(m.id) || make(m.id); Object.assign(o, { name: m.name, adult: m.adult }); if (o.look !== m.look) { o.look = m.look; body(o); } o.tag.firstChild.textContent = m.name; },
    bye(m) { gone(m.id); },
    s(m) { for (const r of m.l) { const o = all.get(r[0]) || make(r[0]); o.m = r[1]; o.a = r[7]; o.seat = r[8]; push(o.b, m.now, r[2], r[3], r[4], r[5], r[6]); if (r.length > 9) { const c = r[9]; if (!c) dropCar(o); else { o.info = { s: c[8], l: c[9], w: c[10], o: c[11] }; if (o.kind !== c[0] || o.paint !== c[1]) { o.kind = c[0]; o.paint = c[1]; o.no = c[2]; dress(o); } push(o.cb, m.now, c[3], c[4], c[5], c[6], c[7]); } } } },
    fix(m) { if (ride) return; const d = Math.hypot(m.x - g.walker.x, m.z - g.walker.z); if (g.mode() === 'drive') { Object.assign(g.st, { x: m.x, z: m.z, v: 0 }); } else Object.assign(g.walker, { x: m.x, z: m.z, v: 0 }); last = ''; if (d > 30) say('Сервер вернул вас на место: слишком быстрое перемещение', true); },
    seat(m) { if (m.car) { ride = { car: m.car, n: m.n }; say('Вы в машине. Кнопка «Выйти» работает, когда машина стоит'); emit('ride', true); } else { ride = null; if (m.x !== undefined) g.land(m); emit('ride', false); } },
    'say!': m => say(m.text, m.bad), group(m) { N.group = m.list; }, radio(m) { N.radio = m.radio; }, voice(m) { N.voice = m; }, horn(m) { const o = all.get(m.id); if (o) g.horn(Math.hypot(o.x - g.camera.position.x, o.z - g.camera.position.z)); },
    call(m) { N.call = m.s === 'end' ? null : m; }, chat(m) { N.chat.push(m); if (N.chat.length > 60) N.chat.shift(); if (m.ch === 'near' && all.has(m.id)) { const o = all.get(m.id); o.tag.lastChild.textContent = m.text; o.said = performance.now() + 5000; } },
  };
  const push = (b, t, x, y, z, yaw, v) => { const l = b.at(-1); if (l && t <= l.t) return; if (l && Math.hypot(x - l.x, z - l.z) > 25 + Math.abs(v) * 0.6) b.length = 0; b.push({ t, x, y, z, yaw, v }); if (b.length > 24) b.shift(); };

  // ---------- люди и машины ----------
  function make(id) { const o = { id, name: '', look: '', b: [], cb: [], m: 'w', a: 0, x: 0, y: 0, z: 0, yaw: 0, v: 0, seat: 0, info: null, kind: '', person: null, car: null, tag: document.createElement('div'), said: 0, roll: 0 }; o.tag.className = 'ntag'; o.tag.append(document.createElement('b'), document.createElement('span')); o.tag.style.display = 'none'; tags.append(o.tag); all.set(id, o); return o; }
  function gone(id) { const o = all.get(id); if (!o) return; o.dead = true; o.person?.dispose(); dropCar(o); o.tag.remove(); all.delete(id); emit('gone', id); }
  function body(o) { const want = o.look; createPerson(want).catch(() => createPerson('hero')).then(p => { if (o.dead || o.look !== want) return p.dispose(); o.person?.dispose(); o.person = p; p.mesh.visible = false; g.scene.add(p.mesh); p.play('idle'); }).catch(e => console.warn('игрок', e)); }
  function dropCar(o) { if (o.car) { o.car.g.removeFromParent(); o.car.free?.(); } o.car = null; o.kind = ''; o.cb.length = 0; o.solid = null; }
  async function dress(o) {
    const k = o.kind; let m; try { m = await loadKind(g.models, k); } catch (e) { return console.warn('машина игрока', e); } if (o.dead || o.kind !== k) return; if (o.car) { o.car.g.removeFromParent(); o.car.free?.(); }
    const G = new THREE.Group(), i = m.info, under = underShadow(1); under.setMatrixAt(0, new THREE.Matrix4().makeScale(i.w, 1, i.L * 2)); G.add(under);
    if (m.hero) { const h = buildHero(m, { plate: g.plate, plateMat: g.plateMat, plateNo: o.no }); h.color(o.paint || '#ece6d3'); G.add(h.g); o.car = { g: G, hero: h, info: i }; }
    else { const b = carBatch(m.body, g.models.mat, 1), W = carBatch(g.models.wheels[i.wheel] || m[i.wheel], g.models.mat, i.wheels.length * 2); b.setMatrixAt(0, new THREE.Matrix4()); b.setColorAt(0, new THREE.Color(o.paint || '#f4b90d')); for (let j = 0; j < W.count; j++) W.setColorAt(j, new THREE.Color('#fff')); G.add(b, W); if (!o.paint && m.taxi) { const t = carBatch(m.taxi, g.models.mat, 1); t.setMatrixAt(0, new THREE.Matrix4()); G.add(t); }
      if (g.plate) { const pl = new THREE.InstancedMesh(g.plate, g.plateMat, 2); pl.setMatrixAt(0, new THREE.Matrix4().makeRotationY(Math.PI).setPosition(0, i.pf[0], -i.pf[1])); pl.setMatrixAt(1, new THREE.Matrix4().setPosition(0, i.pr[0], -i.pr[1])); for (const j of [0, 1]) pl.setColorAt(j, new THREE.Color().setRGB(((o.no || 0) % 32 + 0.5) / 32, 0, 0)); G.add(pl); } o.car = { g: G, body: b, W, info: i, free() { b.geometry.dispose(); W.geometry.dispose(); } }; }
    const beam = headBeam(1); beam.setMatrixAt(0, new THREE.Matrix4()); beam.visible = false; G.add(beam); o.car.beam = beam; o.solid = { kind: k, x: 0, y: 0, z: 0, yaw: 0, v: 0, hl: i.L, hw: i.w / 2, mass: 1300 }; g.scene.add(G);
  }
  // где объект был 130 мс назад: между двумя точками — плавно, дальше последней — недолго по скорости
  function at(b, t, o) {
    if (!b.length) return null; let i = b.length - 1; while (i > 0 && b[i - 1].t > t) i--; const q = b[i], p = b[i - 1]; if (p && t < q.t) { const k = clamp((t - p.t) / (q.t - p.t || 1), 0, 1); return Object.assign(o, { x: p.x + (q.x - p.x) * k, y: p.y + (q.y - p.y) * k, z: p.z + (q.z - p.z) * k, yaw: p.yaw + wrap(q.yaw - p.yaw) * k, v: p.v + (q.v - p.v) * k }); }
    const l = b.at(-1), dt = clamp((t - l.t) / 1000, 0, 0.3); return Object.assign(o, { x: l.x - Math.sin(l.yaw) * l.v * dt, y: l.y, z: l.z - Math.cos(l.yaw) * l.v * dt, yaw: l.yaw, v: l.v });
  }
  const tmp = {}, ct = {}, lampK = o => o.info?.l || 0, M = new THREE.Matrix4(), P3 = new THREE.Vector3(), up = new THREE.Vector3(), q1 = new THREE.Quaternion(), wheels = [0, 0, 0, 0].map(() => ({ a: 0, up: 0 })), REST = { gas: 0, brake: 0, clutch: 0, hand: 0, gear: 1, rpm: 900, on: true, key: true, fuel: 0.5 };
  const ease = (o, s, k) => { o.x += (s.x - o.x) * k; o.y += (s.y - o.y) * k; o.z += (s.z - o.z) * k; o.yaw += wrap(s.yaw - o.yaw) * k; o.v = s.v; };
  function draw(dt) { // каждый кадр
    const t = N.now() - LAG, cam = g.camera.position, k = 1 - Math.exp(-dt * 18), blink = performance.now() % 690 < 380, W = innerWidth, Hh = innerHeight; let shown = 0;
    for (const o of all.values()) {
      const s = at(o.b, t, tmp); if (s) { if (Math.hypot(s.x - o.x, s.z - o.z) > 12) Object.assign(o, { x: s.x, y: s.y, z: s.z, yaw: s.yaw, v: s.v }); else ease(o, s, k); }
      const d = Math.hypot(o.x - cam.x, o.z - cam.z), foot = o.m === 'w', p = o.person; if (p) { p.mesh.visible = foot && d < 220 && !!s; if (p.mesh.visible) { const gy = g.ground(o.x, o.z, o.y), up = o.y - gy; p.mesh.position.set(o.x, (up > 0.1 && up < 1 || Math.abs(up) > 1 ? o.y : gy) + 0.02, o.z); p.mesh.rotation.y = o.yaw; p.play(o.a === 3 && o.v < 0.3 ? 'talk' : o.a === 4 && o.v < 0.3 ? 'phone' : o.v < 0.25 ? 'idle' : o.v > 2.6 ? 'run' : 'walk', o.v); p.update(dt); } }
      const c = o.car; if (c) { const s2 = at(o.cb, t, ct), a = c.at ??= { x: s2?.x, y: s2?.y, z: s2?.z, yaw: s2?.yaw, v: 0 }; if (s2) { if (Math.hypot(s2.x - a.x, s2.z - a.z) > 14) Object.assign(a, s2); else ease(a, s2, k); } const cd = Math.hypot(a.x - cam.x, a.z - cam.z); c.d = cd; c.g.visible = !!s2 && cd < 330; Object.assign(o.solid, { x: a.x, y: a.y, z: a.z, yaw: a.yaw, v: a.v });
        if (c.g.visible) { // наклон — по дороге под колёсами
          const fx = -Math.sin(a.yaw), fz = -Math.cos(a.yaw), wb = 1.25, y1 = g.ground(a.x + fx * wb, a.z + fz * wb, a.y), y2 = g.ground(a.x - fx * wb, a.z - fz * wb, a.y), y3 = g.ground(a.x - fz * 0.7, a.z + fx * 0.7, a.y), y4 = g.ground(a.x + fz * 0.7, a.z - fx * 0.7, a.y); c.g.position.set(a.x, cd < 90 ? (y1 + y2) / 2 : a.y, a.z); c.g.rotation.set(clamp(Math.atan2(y1 - y2, wb * 2), -0.4, 0.4), a.yaw, clamp(Math.atan2(y4 - y3, 1.4), -0.3, 0.3), 'YXZ');
          o.roll += a.v * dt; const L = lampK(o), st = o.info?.s || 0, left = blink && L & 40, right = blink && L & 48; c.beam.visible = !!(L & 1) && g.dark() > 0.25;
          if (c.hero) { const h = c.hero; for (const w of wheels) w.a = o.roll / 0.29; h.range(cd, ride?.car === o.id, false); for (const [i, n] of ['winFL', 'winFR', 'winRL', 'winRR'].entries()) h.set(n, o.info?.w >> i & 1); for (const [i, n] of ['doorFL', 'doorFR', 'doorRL', 'doorRR'].entries()) h.set(n, o.info?.o >> i & 1); h.tick(dt); h.wheels(wheels, st); h.drive({ ...REST, steer: st, kmh: Math.abs(a.v) * 3.6, rpm: 900 + Math.abs(a.v) * 130 % 3000, light: L & 1, high: L & 2, stop: L & 4, left, right, rear: L & 64, hour: g.hour() }, dt); }
          else { const lamp = c.body.lamp; lamp.setXYZW(0, L & 1 ? 1 : 0, L & 4 ? 1 : 0, left ? 1 : 0, right ? 1 : 0); lamp.needsUpdate = true; let j = 0; eachWheel(c.info, -st, o.roll, m => c.W.setMatrixAt(j++, m)); c.W.instanceMatrix.needsUpdate = true; } } }
      // имя над головой
      const said = o.said > performance.now(), show = foot && d < 28 && !g.hidden() || o.m === 'd' && o.car?.d < 40 && ride?.car !== o.id; let ok = false; if (show && shown < 12) { const top = foot ? P3.set(o.x, o.y + 2.02, o.z) : P3.set(o.solid.x, (o.car.g.position.y || 0) + 1.85, o.solid.z); top.project(g.camera); if (top.z < 1 && Math.abs(top.x) < 1 && Math.abs(top.y) < 1) { ok = true; shown++; o.tag.style.transform = `translate(${(top.x + 1) / 2 * W}px,${(1 - top.y) / 2 * Hh}px) translate(-50%,-100%)`; o.tag.classList.toggle('talk', !!o.loud); o.tag.lastChild.hidden = !said; } } o.tag.style.display = ok ? '' : 'none';
    }
  }

  // ---------- своё положение ----------
  function mine(dt) { // до 20 раз в секунду, на месте — раз в две
    if (N.state !== 'on' || !g.ready() || g.mode() === 'orbit') return; const now = performance.now(), m = g.mode() === 'drive' ? 'd' : g.mode() === 'room' ? 'i' : 'w', w = m === 'd' ? g.st : g.walker; if (now - sentAt < 50) return; if (ride) { if (now - sentAt > 900) { sentAt = now; N.tx({ t: 'm', m: 'r', x: 0, y: 0, z: 0, yaw: 0, v: 0 }); } return; } if (!w.x && !w.z) return;
    const row = { t: 'm', m, x: r2(w.x), y: r2(m === 'd' ? w.y : w.y + (w.jy || 0)), z: r2(w.z), yaw: r3(wrap(w.yaw)), v: r2(w.v), a: N.anim }; if (m === 'i') row.room = N.room; const c = g.carRow(); if (c) { const key = JSON.stringify(c); if (key !== rowCar || m === 'd') { row.car = c; } }
    const key = JSON.stringify(row); if (key === last && now - still < 2000) return; if (key !== last) still = now; if (N.tx(row)) { last = key; sentAt = now; still = now; if (c) rowCar = JSON.stringify(c); }
  }
  // ---------- поездка пассажиром ----------
  function carOf(id) { const o = all.get(id); return o?.car?.at ? { ...o.car.at, y: o.car.g.position.y, name: o.name, info: o.info } : null; }
  function nearCar(x, z, r = 5) { let b = r, hit = null; for (const o of all.values()) if (o.solid && o.car?.at) { const fx = -Math.sin(o.solid.yaw), fz = -Math.cos(o.solid.yaw), dx = x - o.solid.x, dz = z - o.solid.z, a = Math.max(0, Math.abs(dx * fx + dz * fz) - o.solid.hl), s = Math.max(0, Math.abs(-dx * fz + dz * fx) - o.solid.hw), d = Math.hypot(a, s); if (d < b && o.m === 'd') { b = d; hit = o; } } return hit; }
  const near = (x, z, r = 6) => { let b = r, hit = null; for (const o of all.values()) if (o.m === 'w') { const d = Math.hypot(o.x - x, o.z - z); if (d < b) { b = d; hit = o; } } return hit; };
  return Object.assign(N, { open, draw, mine, near, nearCar, carOf, solids: () => { const l = []; for (const o of all.values()) if (o.solid && o.car?.g.visible && o.car.d < 60) l.push(o.solid); return l; }, horn() { const t = performance.now(); if (t - hornAt > 500) { hornAt = t; N.tx({ t: 'horn' }); } }, leaveSeat: () => N.tx({ t: 'out' }), retry() { dead = false; tries = 0; wake(); }, stop() { dead = true; clearInterval(clock); clearTimeout(timer); ws?.close(); ws = null; for (const id of [...all.keys()]) gone(id); } });
}
