// Машины города: едут по настоящим дорогам в своей полосе, стоят на красный, пропускают пешеходов и игрока.
import * as THREE from 'three';
import { turn } from './people.js';
import { carBatch, eachWheel, signText, underShadow, headBeam } from './cars.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const LANES = { 1: [1.75], 2: [1.75, 5.25], 3: [1.75, 5.25, 8.75], 4: [0], 5: [-1.75, 1.75], 6: [-3.5, 0, 3.5] }; // вправо от оси
const COLORS = ['#f2f3f3', '#f2f3f3', '#e4e6e8', '#c3c7ca', '#b5babd', '#8d9296', '#3a3d41', '#1d1f22', '#7a1f22', '#28466e', '#c9b896'];

const PI = Math.PI;

// Номера: случайные, в таджикском формате «четыре цифры, две буквы, код региона» (01 — Душанбе). Это игровые номера, не настоящие.
function plateAtlas(n = 32) {
  const c = document.createElement('canvas'); c.width = 1024; c.height = 512; const g = c.getContext('2d'), AB = 'ABCDEHKMOPTX', RG = ['01', '01', '01', '01', '01', '01', '02', '03', '04', '07'];
  for (let i = 0; i < n; i++) {
    const x = (i % 4) * 256, y = Math.floor(i / 4) * 64, d = () => (Math.random() * 10) | 0, l = () => AB[(Math.random() * AB.length) | 0];
    g.fillStyle = '#16181a'; g.beginPath(); g.roundRect(x + 2, y + 4, 252, 56, 7); g.fill(); g.fillStyle = '#f6f6f2'; g.beginPath(); g.roundRect(x + 5, y + 7, 246, 50, 5); g.fill();
    g.fillStyle = '#16181a'; g.fillRect(x + 190, y + 7, 3, 50); g.textBaseline = 'middle'; g.textAlign = 'center';
    g.font = '700 40px "Arial Narrow", Arial, sans-serif'; g.fillText(`${d()}${d()}${d()}${d()}`, x + 62, y + 34, 104); g.fillText(l() + l(), x + 152, y + 34, 62);
    g.font = '700 25px Arial, sans-serif'; g.fillText(RG[(Math.random() * RG.length) | 0], x + 221, y + 24);
    g.fillStyle = '#c8102e'; g.fillRect(x + 199, y + 40, 20, 4); g.fillStyle = '#fff'; g.fillRect(x + 199, y + 44, 20, 5); g.fillStyle = '#0b7a3b'; g.fillRect(x + 199, y + 49, 20, 4); g.strokeStyle = '#888'; g.lineWidth = 0.6; g.strokeRect(x + 199, y + 40, 20, 13);
    g.fillStyle = '#16181a'; g.font = '700 13px Arial, sans-serif'; g.fillText('TJ', x + 234, y + 47);
  }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
export function plateMaterial(n = 32) { // картинка номера выбирается красным каналом цвета экземпляра
  const mat = new THREE.MeshStandardMaterial({ map: plateAtlas(n), roughness: 0.5, metalness: 0.1 });
  mat.onBeforeCompile = sh => { sh.vertexShader = sh.vertexShader.replace('#include <color_vertex>', `#include <color_vertex>
    float plateNo = floor(vColor.r * ${n}.0 + 0.01); vMapUv = (vMapUv + vec2(mod(plateNo, 4.0), 7.0 - floor(plateNo / 4.0))) / vec2(4.0, 8.0); vColor = vec3(1.0);`); };
  return mat;
}
export const PLATE = new THREE.PlaneGeometry(0.52, 0.13);

export function createTraffic({ scene, models, nearTiles, signal, crowd, max, radius, limitAt, horn, parking, others = () => [] }) {
  // машины собирательные, без марок: новый седан, седан девяностых, хэтчбек, внедорожник, маршрутка, грузовичок, автобус
  const KINDS = ['sedan', 'classic', 'hatch', 'suv', 'van', 'truck', 'bus'], share = [0.3, 0.46, 0.64, 0.8, 0.9, 0.95, 1], some = { bus: 0.2, truck: 0.2, van: 0.3, classic: 0.4 };
  const M = {}, add = o => { o.count = 0; scene.add(o); return o; };
  for (const k of KINDS) {
    const { body, info } = models.kinds[k], n0 = Math.max(3, Math.ceil(max * (some[k] || 0.6))), still = k === 'bus' || k === 'truck' ? 0 : parking?.max || 0, n = n0 + Math.ceil(still * (k === 'van' ? 0.35 : 0.6));
    M[k] = { ...info, info, n, n0, mesh: add(carBatch(body, models.mat, n)), pf: new THREE.Matrix4().makeRotationY(PI).setPosition(0, info.pf[0], -info.pf[1]), pr: new THREE.Matrix4().setPosition(0, info.pr[0], -info.pr[1]) };
  }
  const P = parking?.max || 0, W = {}; for (const k of ['alloy', 'steel']) { W[k] = add(carBatch(models.wheels[k], models.mat, (k === 'alloy' ? max * 4 : Math.ceil(max * 0.7 + 4) * 6) + P * 4)); W[k].castShadow = false; for (let i = 0; i < W[k].instanceMatrix.count; i++) W[k].setColorAt(i, new THREE.Color('#fff')); }
  const signs = add(carBatch(models.kinds.sedan.taxi, models.mat, M.sedan.n)); signs.castShadow = false;
  const signTex = (() => { const c = document.createElement('canvas'); c.width = 256; c.height = 59; const g = c.getContext('2d'); g.fillStyle = '#15171a'; g.font = '700 52px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('ТАКСИ', 128, 33); const x = new THREE.CanvasTexture(c); x.colorSpace = THREE.SRGBColorSpace; return x; })();
  const words = add(new THREE.InstancedMesh(...signText(signTex), M.sedan.n)); words.frustumCulled = false;
  const under = add(underShadow(max + 4 + P)), beams = add(headBeam(max + 4, 0.22)), stretch = new THREE.Matrix4();
  const plates = new THREE.InstancedMesh(PLATE, plateMaterial(), (max + P) * 2 + 8); plates.frustumCulled = false; plates.count = 0; plates.setColorAt(0, new THREE.Color('#000')); scene.add(plates);
  const cars = [], m2 = new THREE.Matrix4(), mtx = new THREE.Matrix4(), quat = new THREE.Quaternion(), eul = new THREE.Euler(0, 0, 0, 'YXZ'), one = new THREE.Vector3(1, 1, 1), pos = new THREE.Vector3(), v3 = new THREE.Vector3(), col = new THREE.Color();

  const measure = w => { if (!w.s) { w.s = [0]; for (let i = 1; i < w.p.length; i++) w.s.push(w.s[i - 1] + Math.hypot(w.p[i][0] - w.p[i - 1][0], w.p[i][1] - w.p[i - 1][1])); w.L = w.s[w.s.length - 1]; } return w; };
  function at(w, s) { // точка, направление и высота на дороге
    let i = 1; while (i < w.s.length - 1 && w.s[i] < s) i++;
    const a = w.p[i - 1], b = w.p[i], l = w.s[i] - w.s[i - 1] || 1, k = clamp((s - w.s[i - 1]) / l, 0, 1);
    return { x: a[0] + (b[0] - a[0]) * k, z: a[1] + (b[1] - a[1]) * k, y: w.ys[i - 1] + (w.ys[i] - w.ys[i - 1]) * k, tx: (b[0] - a[0]) / l, tz: (b[1] - a[1]) / l, sl: (w.ys[i] - w.ys[i - 1]) / l };
  }
  const slot = (w, lane) => { const l = LANES[w.mt]; return l ? l[Math.min(lane, l.length - 1)] : null; };
  function lateral(c) { // отступ вправо по ходу; на перекрёстке остаётся прежним
    const o = slot(c.way, c.lane); if (o !== null) return c.way.one ? o : o;
    return c.way.one ? 0 : clamp(c.off ?? 1.6, 1.3, Math.max(1.3, c.way.w / 2 - 1.1));
  }
  function next(c, q, hx, hz) { // куда ехать дальше: дороги, которые касаются конца этой
    const list = []; let total = 0;
    nearTiles(q.x, q.z, 6, t => { for (const w of t.ways) {
      if (w === c.way || w.code > 4) continue;
      const b = w.box; if (q.x < b[0] - 2 || q.x > b[1] + 2 || q.z < b[2] - 2 || q.z > b[3] + 2) continue;
      let best = 1.6, s0 = 0, y = 0; measure(w);
      for (let i = 1; i < w.p.length; i++) { const [ax, az] = w.p[i - 1], dx = w.p[i][0] - ax, dz = w.p[i][1] - az, l2 = dx * dx + dz * dz || 1, k = clamp(((q.x - ax) * dx + (q.z - az) * dz) / l2, 0, 1), d = Math.hypot(ax + dx * k - q.x, az + dz * k - q.z); if (d < best) { best = d; s0 = w.s[i - 1] + (w.s[i] - w.s[i - 1]) * k; y = w.ys[i - 1]; } }
      if (best >= 1.6 || Math.abs(y - q.y) > 2.5) continue;
      for (const dir of w.one ? [1] : [1, -1]) {
        if ((dir > 0 ? w.L - s0 : s0) < 1) continue;
        const p = at(w, clamp(s0 + dir, 0, w.L)), dot = (p.tx * hx + p.tz * hz) * dir; if (dot < -0.35) continue;
        const k = (0.12 + Math.max(0, dot + 0.1)) * (w.code <= 3 ? 1 : 0.1); total += k; list.push([k, w, dir, s0]);
      }
    } });
    let r = Math.random() * total; for (const o of list) if ((r -= o[0]) <= 0) return o;
    return list[0];
  }

  function spawn(me, cam) {
    const pick = []; nearTiles(me.x, me.z, radius, t => { for (const w of t.ways) if (w.code <= 3 && LANES[w.mt] && w.box[0] < me.x + radius && w.box[1] > me.x - radius && w.box[2] < me.z + radius && w.box[3] > me.z - radius) pick.push(w); });
    for (let k = 0; k < 12 && pick.length; k++) {
      const w = measure(pick[(Math.random() * pick.length) | 0]); if (w.L < 5) continue;
      const s = Math.random() * w.L, q = at(w, s), d = Math.hypot(q.x - me.x, q.z - me.z); if (d < 45 || d > radius) continue;
      v3.set(q.x, q.y + 1, q.z).project(cam); if (v3.z < 1 && Math.abs(v3.x) < 1.1 && Math.abs(v3.y) < 1.2 && d < radius * 0.75) continue; // не появляться на глазах
      const dir = w.one || Math.random() < 0.5 ? 1 : -1, r = Math.random(), kind = KINDS[share.findIndex(x => r < x)], lane = kind === 'bus' ? 2 : (Math.random() * 3) | 0;
      if (cars.filter(c => c.kind === kind).length >= M[kind].n0) continue;
      const c = { way: w, s, dir, lane, kind, v: 8, pace: 0.78 + Math.random() * 0.2, color: kind === 'bus' ? (Math.random() < 0.5 ? '#3f7fbf' : '#3f9a5a') : kind === 'van' || kind === 'truck' ? '#eef0ee' : COLORS[(Math.random() * COLORS.length) | 0], taxi: kind === 'sedan' && Math.random() < 0.35, roll: 0, steer: 0, brake: 0, pit: 0, blink: Math.random(), plate: (Math.random() * 32) | 0, hold: 0, wait: 0, ghost: 0, beep: 0 };
      if (w.one && LANES[w.mt].length) c.lane %= LANES[w.mt].length;
      c.off = lateral(c); c.x = q.x - q.tz * dir * c.off; c.z = q.z + q.tx * dir * c.off; c.y = q.y; c.yaw = Math.atan2(-q.tx * dir, -q.tz * dir); c.sl = 0;
      if (cars.some(o => Math.hypot(o.x - c.x, o.z - c.z) < 14)) continue;
      if (c.taxi) c.color = '#f4b90d'; { const m = M[kind]; c.hl = m.L; c.hw = m.w / 2; c.mass = { bus: 10500, truck: 4800, van: 2300, suv: 1900, classic: 1100, hatch: 1120 }[kind] || 1400; c.push = null; c.onPush = (dx, dz, h, spin) => { c.push ??= { x: 0, z: 0, w: 0 }; c.push.x += dx; c.push.z += dz; c.push.w = clamp(c.push.w + spin * 0.5, -3, 3); c.v = 0; c.hold = Math.max(c.hold, h > 2 ? 8 : 2); }; }
      c.last = c.yaw; cars.push(c); return;
    }
  }

  function step(c, dt, time, me, car) {
    const m = M[c.kind], fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw); let free = 99, by = '';
    const see = (x, z, r, len, who) => { const a = (x - c.x) * fx + (z - c.z) * fz, b = Math.abs(-(x - c.x) * fz + (z - c.z) * fx); if (a > 0 && a < 45 && b < r + m.w / 2 && a - len - m.L < free) { free = a - len - m.L; by = who; } };
    if (c.ghost > 0) c.ghost -= dt; for (const o of cars) if (o !== c && !(c.ghost > 0 && Math.cos(o.yaw - c.yaw) < 0.85)) see(o.x, o.z, 0.75, Math.abs(Math.cos(o.yaw - c.yaw)) > 0.7 ? M[o.kind].L : 1.2, 'car');
    for (const o of others()) see(o.x, o.z, 0.95, Math.abs(Math.cos(o.yaw - c.yaw)) > 0.7 ? o.hl + 2 : 2.5, 'me');
    if (car.on) see(car.x, car.z, 0.95, Math.abs(Math.cos(car.yaw - c.yaw)) > 0.7 ? 5 : 2.5, 'me');
    if (me.foot) see(me.x, me.z, 0.7, 1, 'me');
    for (const o of crowd.pool) if (o.on && o.s === 'cross') { const q = o.cz, a = (q.x - c.x) * fx + (q.z - c.z) * fz; if (a > 2 && a < 45 && Math.abs(-(q.x - c.x) * fz + (q.z - c.z) * fx) < q.len / 2 && a - m.L - 3.5 < free) { free = Math.max(0, a - m.L - 3.5); by = 'ped'; } } else if (o.on && (o.s === 'flee' || o.s === 'walk')) see(o.x, o.z, 0.1, 0.6, 'ped');
    nearTiles(c.x + fx * 20, c.z + fz * 20, 25, t => { for (const L of t.lights) {
      const a = (L.x - c.x) * fx + (L.z - c.z) * fz; if (a < 0.5 - m.L || a < 0.5 && c.v > 2.5 || a > 45 || Math.cos(L.hd) * fx + Math.sin(L.hd) * fz < 0.75 || Math.abs(-(L.x - c.x) * fz + (L.z - c.z) * fx) > L.len / 2 + 1) continue;
      const s = signal(L, time); if (s === 2 || s === 1 && a < c.v * c.v / 9) continue;
      if (a - m.L - 0.8 < free) { free = a - m.L - 0.8; by = 'light'; }
    } });
    if (c.hold > 0) { c.hold -= dt; free = 0; by = 'hold'; }
    const w = c.way, ahead = at(w, clamp(c.s + c.dir * (6 + c.v), 0, w.L)), bend = Math.max(0, 1 - (ahead.tx * fx + ahead.tz * fz) * c.dir);
    const top = (w.code >= 4 ? w.w < 5.5 ? 5.4 : 7 : limitAt(c.x, c.z) / 3.6 * c.pace) * clamp(1 - bend * 1.6, 0.3, 1) * (c.kind === 'bus' ? 0.85 : 1);
    const want = free < 1.2 ? 0 : Math.min(top, Math.sqrt(5 * (free - 1)));
    const v0 = c.v; c.v += clamp(want - c.v, -8 * dt, 2.4 * dt); if (c.v < 0.05) c.v = 0;
    const acc = (c.v - v0) / Math.max(dt, 1e-3), kk = Math.min(1, dt * 6); c.brake += ((acc < -0.8 || c.v < 0.2 ? 1 : 0) - c.brake) * Math.min(1, dt * 14); c.pit += (clamp(acc, -7, 3) * 0.0045 - c.pit) * kk; c.roll += c.v * dt; c.blink = (c.blink + dt * 1.5) % 1;
    c.wait = c.v < 0.3 && (by === 'car' || by === 'me') ? c.wait + dt : 0; c.beep -= dt;
    if (by === 'car' && c.wait > 6) { c.ghost = 2.5; c.wait = 0; } // разъехаться на перекрёстке без светофора
    if (by === 'me' && c.wait > 3 && c.beep < 0) { c.beep = 5 + Math.random() * 4; horn(Math.hypot(c.x - me.x, c.z - me.z)); }
    c.s += c.dir * c.v * dt;
    if (!c.plan && (c.dir > 0 ? w.L - c.s : c.s) < 24) { const e = at(w, c.dir > 0 ? w.L : 0), o = next(c, e, e.tx * c.dir, e.tz * c.dir); if (o) { const p = at(o[1], clamp(o[3] + o[2] * 3, 0, o[1].L)), cr = (e.tz * p.tx - e.tx * p.tz) * c.dir * o[2]; c.plan = o; c.sig = Math.abs(cr) < 0.5 ? 0 : cr > 0 ? 1 : -1; } } // решаем заранее, чтобы включить поворотник
    if (c.s < 0 || c.s > w.L) {
      const q = at(w, clamp(c.s, 0, w.L)), o = c.plan || next(c, q, q.tx * c.dir, q.tz * c.dir); c.plan = null; c.sigT = c.sig ? 1.6 : 0; c.side = c.sig; c.sig = 0;
      if (o) { c.way = o[1]; c.dir = o[2]; c.s = o[3] + c.dir * 0.1; } else if (!w.one && w.code < 9 && w.L > 12 && Math.hypot(c.x - me.x, c.z - me.z) < 60) { c.dir *= -1; c.s = clamp(c.s, 0, w.L); } else return false; // тупик: вдали от игрока машина просто уезжает
    }
    const q = at(c.way, c.s), goal = lateral(c); c.off += clamp(goal - c.off, -1.4 * dt * Math.max(1, c.v / 4), 1.4 * dt * Math.max(1, c.v / 4));
    const gx = q.x - q.tz * c.dir * c.off, gz = q.z + q.tx * c.dir * c.off, k = Math.min(1, dt * (1.2 + c.v * 0.55));
    const ox = c.x, oz = c.z; c.x += (gx - c.x) * k; c.z += (gz - c.z) * k; c.y += (q.y - c.y) * Math.min(1, dt * 8);
    if (c.push || c.hold > 0) { // после удара машина скользит по асфальту и остаётся там, куда её отбросило
      c.x = ox; c.z = oz; if (c.push) { const P = c.push, sp = Math.hypot(P.x, P.z), f = Math.max(0, 1 - 6.5 * dt / Math.max(sp, 1e-3)); c.x += P.x * dt; c.z += P.z * dt; c.yaw += P.w * dt; P.x *= f; P.z *= f; P.w *= Math.max(0, 1 - dt * 3); if (sp < 0.05 && Math.abs(P.w) < 0.05) c.push = null; } c.last = c.yaw; return true; }
    const mx = c.x - ox, mz = c.z - oz, moved = Math.hypot(mx, mz);
    if (moved > 0.004 && mx * fx + mz * fz > -0.3 * moved) c.yaw = turn(c.yaw, Math.atan2(-mx, -mz), Math.min(1, dt * 7)); else c.yaw = turn(c.yaw, Math.atan2(-q.tx * c.dir, -q.tz * c.dir), Math.min(1, dt * 0.5 * c.v));
    c.sl += (q.sl * c.dir - c.sl) * Math.min(1, dt * 5); if (c.sigT > 0) c.sigT -= dt;
    const dy = Math.atan2(Math.sin(c.yaw - c.last), Math.cos(c.yaw - c.last)) / Math.max(dt, 1e-3); c.last = c.yaw; c.steer += ((c.v > 0.4 ? clamp(Math.atan(dy * m.L * 1.2 / c.v), -0.55, 0.55) : c.steer) - c.steer) * kk;
    return true;
  }

  return {
    cars,
    moving(x, z, r) { for (const c of cars) if (c.v > 1 && Math.hypot(c.x - x, c.z - z) < r) return true; return false; },
    update(dt, time, me, car, cam, busy, night) {
      const want = Math.round(max * busy); let far = null;
      for (let i = cars.length - 1; i >= 0; i--) { const c = cars[i], d = Math.hypot(c.x - me.x, c.z - me.z); if (d > radius + 45 || !step(c, dt, time, me, car)) cars.splice(i, 1); else if (d > radius * 0.8) far = c; }
      if (cars.length < want) spawn(me, cam); else if (cars.length > want + 1 && far) cars.splice(cars.indexOf(far), 1);
      const lit = night > 0.15 ? 1 : 0; for (const k of KINDS) M[k].i = 0; W.alloy.i = W.steel.i = 0; let pn = 0, tn = 0, un = 0, bn = 0;
      if (parking) parking.update(cam.position.x, cam.position.z, dt);
      for (const c of parking ? cars.concat(parking.near) : cars) {
        const m = M[c.kind]; if (m.i >= m.n || Math.hypot(c.x - cam.position.x, c.z - cam.position.z) < m.L + 1.2 && cam.position.y - c.y < m.h + 1) continue; // не закрывать камеру
        quat.setFromEuler(eul.set(Math.atan(c.sl), c.yaw, 0)); mtx.compose(pos.set(c.x, c.y + 0.05, c.z), quat, one);
        if (un < max + 4 + P) { under.setMatrixAt(un++, m2.multiplyMatrices(mtx, stretch.makeScale(m.w, 1, m.L * 2))); if (!c.parked && bn < max + 4) beams.setMatrixAt(bn++, mtx); }
        const wh = W[m.wheel]; eachWheel(m.info, c.steer || 0, c.roll || 0, k => { if (wh.i < wh.instanceMatrix.count) wh.setMatrixAt(wh.i++, m2.multiplyMatrices(mtx, k)); });
        quat.setFromEuler(eul.set(Math.atan(c.sl) + (c.pit || 0), c.yaw, 0)); mtx.compose(pos, quat, one); const side = c.sig || (c.sigT > 0 ? c.side : 0), on = c.blink < 0.55 ? 1 : 0, hz = c.hold > 0 ? on : 0;
        m.mesh.lamp.array.set([c.parked ? 0 : lit, c.brake || 0, side > 0 ? on : hz, side < 0 ? on : hz], m.i * 4); m.mesh.setMatrixAt(m.i, mtx); m.mesh.setColorAt(m.i++, col.set(c.color));
        if (c.taxi) { signs.setMatrixAt(tn, mtx); words.setMatrixAt(tn++, mtx); }
        for (const local of [m.pf, m.pr]) { plates.setMatrixAt(pn, m2.multiplyMatrices(mtx, local)); plates.setColorAt(pn++, col.setRGB((c.plate + 0.5) / 32, 0, 0)); }
      }
      for (const k of KINDS) { const m = M[k]; m.mesh.count = m.i; m.mesh.lamp.needsUpdate = m.mesh.instanceMatrix.needsUpdate = m.mesh.instanceColor.needsUpdate = true; }
      for (const w of [W.alloy, W.steel]) { w.count = w.i; w.instanceMatrix.needsUpdate = true; } under.count = un; beams.count = lit ? bn : 0; under.instanceMatrix.needsUpdate = beams.instanceMatrix.needsUpdate = true; signs.count = words.count = tn; signs.instanceMatrix.needsUpdate = words.instanceMatrix.needsUpdate = true;
      plates.count = pn; plates.instanceMatrix.needsUpdate = true; if (plates.instanceColor) plates.instanceColor.needsUpdate = true;
    },
    // машина в этой точке
    solid: () => (parking ? cars.concat(parking.near) : cars).concat(others()),
    hit(x, z, r = 0) { for (const c of others()) { const fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw), dx = x - c.x, dz = z - c.z; if (Math.abs(dx * fx + dz * fz) < c.hl + r && Math.abs(-dx * fz + dz * fx) < c.hw + r) return c; } for (const c of parking ? cars.concat(parking.near) : cars) { const m = M[c.kind], fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw), dx = x - c.x, dz = z - c.z; if (Math.abs(dx * fx + dz * fz) < m.L + r && Math.abs(-dx * fz + dz * fx) < m.w / 2 + r) return c; } return null; },
    clear() { cars.length = 0; plates.count = under.count = beams.count = W.alloy.count = W.steel.count = signs.count = words.count = 0; for (const k of KINDS) M[k].mesh.count = 0; },
  };
}
