// Езда: связывает физику, столкновения, модель машины, камеру, приборы и звук с городом.
// Общее состояние st {x, z, y, yaw, v} остаётся прежним: им пользуются жизнь, такси, прохожие и поток.
import * as THREE from 'three';
import { CARS } from './specs.js';
import { createVehicle } from './vehicle.js';
import { createCollider } from './collide.js';
import { createCamera } from './camera.js';
import { createHud } from './hud.js';
import { loadKind } from '../cars.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), OF = { sedan: 'sedan', hatch: 'hatch', suv: 'suv' };
const PAINT = { hatch: '#e9ebec', suv: '#1f2a36', vaz2106: '#7a1f1c', vaz2107: '#e8e6df', w124: '#23272c', w210: '#b9bec2', w212: '#0f1113' };
const KEY = 'dd-car-1';

export function createDriving(g) { // g: st, car, models, keys, sound, toast, MOBILE, el, camera, groundAt, nearTiles, traffic, bounds, on…
  const { st, car, keys, sound, toast, MOBILE } = g, u = car.userData, last = { x: 0, z: 0, yaw: 0, v: 0, ok: false }, O = {}, eye = new THREE.Vector3(), q3 = new THREE.Quaternion();
  let pick = null, given = null, hitT = 0, clock = 0, sleep = 0, scrape = 0, kSteer = 0, kGas = 0, kBrake = 0, kClutch = 0, turnWas = 0, held = 0, wantD = 0, auto = false; try { pick = localStorage.getItem(KEY); } catch { /* хранилище закрыто */ }

  // мелкие неровности: волна асфальта, стыки и люки; на глаз не видны, но руль и подвеска их чувствуют
  const rough = (x, z, v) => { const a = Math.sin(x * 1.9 + z * 0.7) * Math.sin(z * 2.3 - x * 0.5) * 0.0035 + Math.sin(x * 0.61) * Math.sin(z * 0.53) * 0.006; let h = 0; const cx = Math.round(x / 23) * 23 + 3, cz = Math.round(z / 23) * 23 - 5; if (Math.abs(x - cx) < 0.36 && Math.abs(z - cz) < 0.36) h = -0.014; return (a + h) * Math.min(1, Math.abs(v) / 2); };
  const V = createVehicle({ ground: g.groundAt, rough, on: (e, t) => { if (e === 'msg') { if (g.active()) toast(t, true); } else if (g.active()) { sound.car?.(e); if (e === 'stall') wantD = 0; } } });

  // ---------- что вокруг ----------
  const postsOf = t => { if (t.posts) return t.posts; const m = new Map(), add = (x, z, r) => { const k = Math.floor(x / 16) + ',' + Math.floor(z / 16); (m.get(k) || m.set(k, []).get(k)).push([x, z, r]); };
    for (const [x, z] of t.lamps || []) add(x, z, 0.13); for (const L of t.lights) add(L.px, L.pz, 0.14); if (!t.trees) return m; for (const c of t.trees.chunks) for (const o of c) add(o.x, o.z, 0.16 * Math.max(0.7, o.k));
    for (const [x, z, rot] of t.stops) { const c = Math.cos(rot), s = Math.sin(rot); for (const l of [-1.7, 1.7]) add(x - 0.7 * c - l * s, z - 0.7 * s + l * c, 0.1); } return t.posts = m; };
  const out = [], posts = (x, z, r) => { out.length = 0; g.nearTiles(x, z, r, t => { const m = postsOf(t); for (let i = Math.floor((x - r) / 16); i <= Math.floor((x + r) / 16); i++) for (let j = Math.floor((z - r) / 16); j <= Math.floor((z + r) / 16); j++) { const l = m.get(i + ',' + j); if (l) out.push(...l); } }); return out; };
  const H = new Set(), houses = (x, z, r) => { H.clear(); g.nearTiles(x, z, r, t => { for (let i = Math.floor((x - r) / 40); i <= Math.floor((x + r) / 40); i++) for (let j = Math.floor((z - r) / 40); j <= Math.floor((z + r) / 40); j++) { const l = t.grid.get(i + ',' + j); if (l) for (const f of l) if (!(f.base > 2.6)) H.add(f); } }); return H; };
  const hits = [], blocked = (x, z, dx, dz, dist) => { hits.length = 0; for (const f of houses(x + dx * dist / 2, z + dz * dist / 2, dist / 2 + 1)) { const r = f.ring; let d = 1e9, n = 0; for (let i = 0, j = r.length - 1; i < r.length; j = i++) { const ex = r[i][0] - r[j][0], ez = r[i][1] - r[j][1], den = dx * ez - dz * ex; if (Math.abs(den) < 1e-9) continue; const ax = r[j][0] - x, az = r[j][1] - z, t = (ax * ez - az * ex) / den, s = (ax * dz - az * dx) / den; if (t > 0 && s >= 0 && s <= 1) { n++; if (t < d) d = t; } } if (d < dist && n % 2 === 0) hits.push({ d, top: f.top ?? 1e4 }); } return hits; };

  const railOut = [], railsOf = t => { if (t.rails) return t.rails; const m = t.rails = new Map(), on = (x, z, y, id) => (t.roadGrid.get(Math.floor(x / 16) + ',' + Math.floor(z / 16)) || []).some(s => { if (s[9] === id) return false; const dx = s[3] - s[0], dz = s[4] - s[1], k = clamp(((x - s[0]) * dx + (z - s[1]) * dz) / (dx * dx + dz * dz || 1), 0, 1); return Math.abs(s[2] + (s[5] - s[2]) * k - y) < 1.6 && Math.hypot(s[0] + dx * k - x, s[1] + dz * k - z) < s[6] + 0.6; });
    for (const w of t.ways) if (w.bridge && w.code <= 4 && w.w > 6) for (let i = 1; i < w.p.length; i++) { const [ax, az] = w.p[i - 1], [bx, bz] = w.p[i], l = Math.hypot(bx - ax, bz - az); if (l < 0.3) continue; const tx = (bx - ax) / l, tz = (bz - az) / l, y = (w.ys[i - 1] + w.ys[i]) / 2; for (const s of [1, -1]) { const ox = -tz * s * (w.w / 2), oz = tx * s * (w.w / 2), mx = (ax + bx) / 2 + ox, mz = (az + bz) / 2 + oz; if (on(mx, mz, y, w.id) || y - g.groundAt(mx + ox * 0.35, mz + oz * 0.35, y, 0.5) < 0.5) continue; const r = [ax + ox, az + oz, bx + ox, bz + oz, tz * s, -tx * s, l, w.ys[i - 1], w.ys[i]], k = Math.floor(mx / 16) + ',' + Math.floor(mz / 16); m.get(k)?.push(r) ?? m.set(k, [r]); } } return m; };
  const rails = (x, z) => { railOut.length = 0; g.nearTiles(x, z, 14, t => { const m = railsOf(t); if (m.size) for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) { const l = m.get((Math.floor(x / 16) + i) + ',' + (Math.floor(z / 16) + j)); if (l) railOut.push(...l); } }); return railOut; };
  const hitName = { house: 'дом', rail: 'ограждение моста', post: 'столб', car: 'машина' }, box = {};
  const col = createCollider({ V, houses, posts, rails, cars: () => g.traffic.cars, onHit: (what, h, x, z, nx, nz) => {
    if (h > 1.2) { const b = col.box, dx = x - b.x, dz = z - b.z, lx = dx * b.rx + dz * b.rz, lz = -(dx * b.fx + dz * b.fz); if (h > 2) u.dent(lx, 0.55, lz, nx * b.rx + nz * b.rz, -(nx * b.fx + nz * b.fz), h); cam.shake(h / 12); if (clock - hitT > 0.35) { sound.crash(h); hitT = clock; } }
    log.push([what, +h.toFixed(2)]); if (log.length > 30) log.shift(); if (what === 'car') { if (h > 2 && Math.abs(last.v) > 1.5) g.onCar(h); } else if (h > 3.2) g.onWall(h); else if (h > 0.4) scrape = 0.25; } }), log = [];

  const cam = createCamera({ camera: g.camera, V, el: g.el, active: g.active, blocked, ground: g.groundAt, box: col.box });
  // ---------- выбор машины ----------
  const spec = k => { const s = { ...CARS[k] }, i = u.cur.info; s.wb ??= [i.wheels[0][1], i.wheels[1][1]]; return s; };
  const auto2 = () => V.st.box === 'auto' || V.st.assist === 'full';
  function mode() { const a = hud.C.assist; V.st.assist = V.spec.box === 'auto' ? 'full' : a === 'car' ? 'none' : a; }
  let kind = 'sedan', loading = null;
  async function choose(k, given2) { // k — вид; given2 — своя машина с её цветом
    loading = k; try { await loadKind(g.models, k); } catch (e) { console.warn('машина', e); toast('Модель машины не загрузилась', true); return false; } if (loading !== k) return false; const on = V.st.on; kind = k;
    u.dress(given2 || (k === 'sedan' ? null : { kind: k, color: PAINT[k] })); V.setCar(k, spec(k)); mode(); V.st.sel = 'P'; V.st.gear = 0; V.st.on = on; if (st.ok) put(); hud.layout(); if (u.dented && g.condition() > 94) u.repair(); return true;
  }
  const own = c => { given = c; pick = null; try { localStorage.removeItem(KEY); } catch { /* закрыто */ } return choose(c?.kind || 'sedan', c); };
  function put(v = 0) { V.place(st.x, st.y, st.z, st.yaw, v); save(); u.pose(V, 0, { brake: false, turn: 0 }); sleep = 0; }
  function save() { V.origin(O); st.x = last.x = O.x; st.y = O.y; st.z = last.z = O.z; st.yaw = last.yaw = V.yaw; st.v = last.v = V.st.speed; last.ok = true; }
  function sync() { // кто-то переставил машину или изменил её скорость (подача машины, наезд, экзамен)
    if (Math.abs(st.x - last.x) > 0.01 || Math.abs(st.z - last.z) > 0.01 || Math.abs(Math.sin(st.yaw - last.yaw)) > 0.002 || !last.ok) { if (Math.abs(st.v) > 1) V.st.on = true; put(st.v); cam.snap(); }
    else if (Math.abs(st.v - last.v) > 1e-4) { const a = V.st.speed, b = st.v; { V.st.on = V.st.on || Math.abs(b) > 1; const R = V.R, d = b - a; V.v.x -= R[2] * d; V.v.y -= R[5] * d; V.v.z -= R[8] * d; for (const o of V.wheels) o.w = b / V.spec.r; V.st.speed = b; }
      if (Math.abs(st.v) > 1 && V.st.sel === 'P' && auto2()) V.select('D'); }
  }
  // ---------- кнопки ----------
  const say = t => toast(t);
  function act(what, arg) {
    if (what === 'out') g.out(); else if (what === 'horn') sound.horn(0); else if (what === 'light') g.light(); else if (what === 'key') V.ignition(); else if (what === 'view') near();
    else if (what === 'gear') { sound.start?.(); V.select(arg); } else if (what === 'config') { mode(); cam.s.back = hud.C.back; }
    else if (what === 'cars') return Object.entries(CARS).map(([k, c]) => [k, c.name, `${c.years ? c.years + ', ' : ''}${c.hp ? c.hp + ' л. с., ' : ''}${c.box === 'auto' ? 'автомат' : 'механика'}`, k === kind]);
    else if (what === 'car') { if (Math.abs(V.st.speed) > 0.6) return toast('Сначала остановитесь', true); pick = arg; try { localStorage.setItem(KEY, arg); } catch { /* закрыто */ } choose(arg, given && (given.kind || '') === arg ? given : null).then(ok => { if (!ok) return; V.ignition(true); say(CARS[arg].name + (V.spec.box === 'auto' ? ': автомат. Газ — и едем' : V.st.assist === 'none' ? ': сцепление, первая, плавно отпускайте' : ': механика')); cam.snap(); hud.settings(true); hud.settings(); }); }
  }
  const hud = createHud({ MOBILE, V: null ?? V, cam, act });
  function near() { const n = cam.s.view === 'cabin' ? 0.1 : 0.35; if (g.camera.near !== n) { g.camera.near = n; g.camera.updateProjectionMatrix(); } }
  addEventListener('keydown', e => { if (!g.active() || e.repeat || e.target.tagName === 'INPUT') return; const c = e.code, o = hud.out;
    if (c === 'KeyQ') V.shiftDown(); else if (c === 'KeyE') V.shiftUp(); else if (c === 'KeyZ') o.turn = o.turn < 0 ? 0 : -1; else if (c === 'KeyX') o.turn = o.turn > 0 ? 0 : 1; else if (c === 'KeyH') act('horn'); else if (c === 'KeyI') act('key'); else if (c === 'Space') { keys.hand = true; e.preventDefault(); } else if (/^Digit[0-6]$/.test(c) && V.st.box === 'manual' && V.st.assist !== 'full') V.select(c === 'Digit0' ? 'N' : c === 'Digit6' ? 'R' : c.slice(5));
    else if (c === 'KeyC') { const l = ['third', 'rear', 'side', 'top', 'cabin', 'free']; cam.set(l[(l.indexOf(cam.s.view) + 1) % l.length]); near(); hud.mark(); } });
  addEventListener('keyup', e => { if (e.code === 'Space') keys.hand = false; });

  // ---------- кадр ----------
  function eyes() { const c = u.cur.info.cab, e = c?.eye || [-0.37, u.cur.info.h - 0.3, 0.12]; car.updateMatrixWorld(); return eye.set(e[0], e[1], -e[2]).applyMatrix4(car.matrixWorld); }
  function update(dt) {
    clock += dt; sync(); const h = hud.input(dt), I = V.input, T = V.st, toward = (a, b, up, dn) => a + clamp(b - a, -dt * dn, dt * up), sp = Math.abs(T.speed);
    kSteer = toward(kSteer, (keys.right ? 1 : 0) - (keys.left ? 1 : 0), (keys.left || keys.right ? 2.4 : 4.5), (keys.left || keys.right ? 2.4 : 4.5)); kGas = toward(kGas, keys.up ? 1 : 0, 2.6, 6); kBrake = toward(kBrake, keys.down ? 1 : 0, 3.2, 8); kClutch = toward(kClutch, keys.run ? 1 : 0, 9, 1.35);
    I.gas = Math.max(kGas, h.gas); I.brake = Math.max(kBrake, h.brake); I.steer = clamp(kSteer + h.steer, -1, 1); I.clutch = Math.max(kClutch, h.clutch); I.hand = Math.max(keys.hand ? 1 : 0, h.hand); T.power = Math.min(1, g.power());
    if (I.gas > 0.05 && auto2() && T.on) { if (T.sel === 'P' || T.sel === 'N' && wantD) { V.select('D'); h.hand = 0; } } // газ в «P» — поехали: селектор сам встаёт в «D»
    if (T.on && !g.power()) V.ignition(false);
    if (!T.on && T.crank <= 0 && I.gas > 0.3 && !T.stalled && g.power() && (auto2() || T.gear === 0 || I.clutch > 0.6)) { V.ignition(true); wantD = 1; } else if (T.on && T.sel === 'D') wantD = 0;
    if (I.gas > 0.2 && I.hand > 0.5 && h.hand && sp < 1 && !keys.hand && auto2()) h.hand = 0;
    // поворотник сам гаснет, когда руль вернули
    if (h.turn) { if (T.steer * h.turn > 0.1) held = 1; else if (held && Math.abs(T.steer) < 0.03) { h.turn = 0; held = 0; } } else held = 0;
    V.update(dt, col.step); if (T.bumpHit > 1.6) sound.car?.('bump', T.bumpHit); T.bumpHit = 0;
    { const B = g.bounds; V.origin(O); if (O.x < B[0] + 20 || O.x > B[1] - 20 || O.z < B[2] + 20 || O.z > B[3] - 20) { V.scale(-0.3); V.p.x += clamp(O.x, B[0] + 21, B[1] - 21) - O.x; V.p.z += clamp(O.z, B[2] + 21, B[3] - 21) - O.z; } }
    save(); show(dt); near(); cam.update(dt, eyes()); hood();
  }
  const hood = () => { const c = cam.s.view === 'cabin'; if (u.cur.helm) u.cur.helm.visible = true; car.children[1].visible = !c; };
  function show(dt) { // свет, приборы, звук
    const T = V.st, I = V.input, S = V.spec, h = hud.out, braking = I.brake > 0.04 && T.on || I.brake > 0.04; u.pose(V, dt, { brake: braking, turn: h.turn });
    const blink = u.blinkOn, fuel = clamp(g.fuel() / 40, 0, 1), rpm = T.on || T.crank > 0 ? T.rpm : 0, stopped = Math.abs(T.speed) < 0.6, D = { kmh: Math.abs(T.speed) * 3.6, rpm, red: S.red, max: (S.tach || 7) * 1000, fuel, gear: V.label(), sel: auto2() ? T.sel : V.label(), limit: g.limit(), left: h.turn < 0 && blink, right: h.turn > 0 && blink, light: u.on, on: T.on, stopped, wheel: I.steer, gas: I.gas, brake: I.brake, clutch: T.box === 'manual' && T.assist === 'none' ? I.clutch : T.clutch,
      warn: !g.power() ? 'Кончился бензин' : T.stalled && !T.on ? 'Заглохла: сцепление и ключ' : T.crank > 0 ? 'Заводится…' : !T.on ? 'Мотор заглушен' : I.hand > 0.5 && Math.abs(T.speed) > 1 ? 'Ручник затянут' : '' };
    const job = u.taxi && document.body.classList.contains('work'); for (const t of u.cur.taxi) t.visible = job; // шашечки и фонарь — только на заказе
    hud.update(D); if (cam.s.view === 'cabin') u.gauges({ ...D, max: CARS[kind].hp > 180 ? 260 : CARS[kind].hp > 100 || !CARS[kind].hp ? 220 : 180, tach: S.tach || 7 });
    if (h.turn && blink !== turnWas) sound.car?.('tick', blink); turnWas = blink; scrape = Math.max(0, scrape - dt);
    sound.engine?.({ on: T.on, rpm: T.rpm, load: Math.max(I.gas * 0.9, T.load), cyl: /w210/.test(kind) ? 6 : 4, skid: T.slip, v: T.speed, inside: cam.s.view === 'cabin', scrape: scrape > 0 ? 1 : 0, low: S.mass / 1500 });
  }
  function idle(dt) { // без водителя: докатывается и засыпает
    if (!st.ok) return; if (!last.ok || Math.abs(st.x - last.x) > 0.01 || Math.abs(st.z - last.z) > 0.01) put(); if (sleep > 2) return; Object.assign(V.input, { gas: 0, brake: 0.6, steer: 0, clutch: 0, hand: 1 }); V.update(dt, col.step); save(); sleep = Math.abs(V.st.speed) < 0.05 ? sleep + dt : 0; u.pose(V, dt, { brake: false, turn: 0 });
  }
  return {
    V, cam, hud, col, u, hits: log, update, idle, choose, own, CARS, get kind() { return kind; }, spec, put, act, get picked() { return pick; },
    async init(c) { given = c; const k = pick && CARS[pick] ? pick : c ? null : 'w124'; await choose(k || c?.kind || 'sedan', k ? null : c); /* новичку — обычная машина, а не такси */ },
    enter() { hud.show(true); cam.s.back = hud.C.back; cam.snap(); cam.set(cam.s.view); near(); sleep = 0; if (st.ok) { if (!last.ok) put(); if (auto2()) { V.st.sel = V.st.speed > 1 ? 'D' : 'P'; if (V.st.sel === 'P') V.st.gear = 0; } if (g.power()) V.ignition(true); hud.out.hand = 0; } },
    leave() { hud.show(false); hud.out.turn = 0; V.ignition(false); if (auto2()) { V.st.sel = 'P'; V.st.gear = 0; } else V.st.gear = 1; sound.engine?.({ on: false }); sleep = 0; u.park(); g.camera.fov = 50; g.camera.updateProjectionMatrix(); car.children[1].visible = true; },
  };
}
