// Машины города: едут по настоящим дорогам в своей полосе, стоят на красный, пропускают пешеходов и игрока.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { turn } from './people.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const LANES = { 1: [1.75], 2: [1.75, 5.25], 3: [1.75, 5.25, 8.75], 4: [0], 5: [-1.75, 1.75], 6: [-3.5, 0, 3.5] }; // вправо от оси
const COLORS = ['#f2f3f3', '#f2f3f3', '#e4e6e8', '#c3c7ca', '#b5babd', '#8d9296', '#3a3d41', '#1d1f22', '#7a1f22', '#28466e', '#c9b896'];

function paint(geo, hex) {
  const g = geo.index ? geo.toNonIndexed() : geo, c = new THREE.Color(hex), n = g.attributes.position.count, a = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) a.set([c.r, c.g, c.b], i * 3);
  g.setAttribute('color', new THREE.BufferAttribute(a, 3)); g.deleteAttribute('uv'); return g;
}
const box = (w, h, d, x, y, z, c) => paint(new THREE.BoxGeometry(w, h, d).translate(x, y, z), c);
function side(points, width, hex, k = 1, y0 = 0, y1 = 1) { // боковой силуэт (вперёд, вверх), кверху уже
  const s = new THREE.Shape(points.map(p => new THREE.Vector2(...p))), b = 0.05;
  const g = new THREE.ExtrudeGeometry(s, { depth: width - b * 2, bevelEnabled: true, bevelSize: b, bevelThickness: b, bevelSegments: 1 }).translate(0, 0, b - width / 2).rotateY(Math.PI / 2), p = g.attributes.position;
  for (let i = 0; i < p.count; i++) p.setX(i, p.getX(i) * (1 - (1 - k) * clamp((p.getY(i) - y0) / (y1 - y0), 0, 1)));
  g.computeVertexNormals(); return paint(g, hex);
}
function model(kind) { // нос смотрит в -z; белое красится цветом машины
  const W = '#ffffff', G = '#141b21', T = '#17181a', body = [], glow = [];
  let L, w, h;
  const wheels = (zs, r, x) => { for (const z of zs) for (const s of [-x, x]) { body.push(paint(new THREE.CylinderGeometry(r, r, 0.24, 14).rotateZ(Math.PI / 2).translate(s, r, z), T)); body.push(paint(new THREE.CylinderGeometry(r * 0.58, r * 0.58, 0.26, 10).rotateZ(Math.PI / 2).translate(s, r, z), '#9aa0a5')); } };
  if (kind === 'bus') {
    L = 5.6; w = 2.5; h = 3; body.push(box(w, 1.25, L * 2, 0, 1.0, 0, W), box(w * 0.98, 1.05, L * 1.985, 0, 2.1, 0, G), box(w, 0.4, L * 2, 0, 2.8, 0, W)); wheels([-3.6, 3.2], 0.48, 1.14);
    for (const z of [-4, -2, 0, 2, 4]) body.push(box(w * 0.99, 1.05, 0.12, 0, 2.1, z, W));
  } else if (kind === 'van') { // маршрутка
    L = 2.6; w = 1.95; h = 2.3; body.push(side([[2.55, 0.4], [2.6, 0.95], [1.75, 1.2], [-2.5, 1.2], [-2.55, 0.4]], w, W), side([[1.8, 1.15], [1.15, 2.02], [-2.45, 2.02], [-2.5, 1.15]], w * 0.97, G, 0.9, 1.15, 2.1), side([[1.2, 1.98], [1.0, 2.2], [-2.4, 2.2], [-2.46, 1.98]], w * 0.92, W, 0.94, 1.98, 2.2)); wheels([-1.7, 1.6], 0.36, 0.86);
    for (const z of [-0.6, 0.6, 1.75]) body.push(box(w * 0.93, 0.86, 0.1, 0, 1.58, z, W));
  } else {
    const suv = kind === 'suv', u = suv ? 0.22 : 0; L = suv ? 2.3 : 2.2; w = suv ? 1.9 : 1.8; h = 1.45 + u;
    body.push(side([[L - 0.1, 0.32 + u / 2], [L, 0.6 + u], [L - 0.35, 0.8 + u], [0.95, 0.92 + u], [suv ? -L + 0.05 : -1.5, 0.95 + u], [-L + 0.06, 0.86 + u], [-L, 0.4 + u / 2]], w, W));
    const back = suv ? [[-2.0, 1.45 + u], [-2.2, 0.93 + u]] : kind === 'hatch' ? [[-1.55, 1.36], [-2.0, 0.93]] : [[-0.85, 1.38], [-1.6, 0.93]];
    body.push(side([[1.0, 0.9 + u], [0.22, 1.38 + u], ...back], w * 0.9, G, 0.8, 0.95 + u, 1.45 + u), side([[0.25, 1.36 + u], [0.05, 1.45 + u], [back[0][0] + 0.1, 1.45 + u], [back[0][0], 1.36 + u]], w * 0.76, W));
    wheels([-1.38, 1.36], suv ? 0.38 : 0.33, w / 2 - 0.1);
  }
  body.push(box(w * 0.86, 0.14, 0.1, 0, 0.42, -L, T), box(w * 0.86, 0.14, 0.1, 0, 0.42, L, T), box(0.5, 0.12, 0.04, 0, 0.55, L + 0.06, '#f4f4f0'));
  const y = kind === 'bus' ? 0.85 : kind === 'van' ? 0.8 : kind === 'suv' ? 0.86 : 0.66;
  for (const s of [-1, 1]) glow.push(box(0.36, 0.13, 0.12, s * w * 0.36, y, -L - 0.02, '#fff3cf'), box(0.34, 0.14, 0.12, s * w * 0.37, y + 0.08, L + 0.02, '#c4170c'));
  return { body: mergeGeometries(body), glow: mergeGeometries(glow), L, w, h };
}

export function createTraffic({ scene, nearTiles, signal, crowd, max, radius, limitAt, horn }) {
  const KINDS = ['sedan', 'hatch', 'suv', 'van', 'bus'], share = [0.44, 0.7, 0.86, 0.96, 1];
  const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.32, metalness: 0.25 }), glowMat = new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false });
  const M = {}; for (const k of KINDS) {
    const m = model(k), n = Math.max(3, Math.ceil(max * (k === 'bus' ? 0.2 : k === 'van' ? 0.3 : 0.6)));
    m.mesh = new THREE.InstancedMesh(m.body, mat, n); m.lamps = new THREE.InstancedMesh(m.glow, glowMat, n); m.n = n;
    for (const q of [m.mesh, m.lamps]) { q.frustumCulled = false; q.count = 0; scene.add(q); }
    m.mesh.castShadow = m.mesh.receiveShadow = true; m.mesh.setColorAt(0, new THREE.Color('#fff')); M[k] = m;
  }
  const cars = [], mtx = new THREE.Matrix4(), quat = new THREE.Quaternion(), eul = new THREE.Euler(0, 0, 0, 'YXZ'), one = new THREE.Vector3(1, 1, 1), pos = new THREE.Vector3(), v3 = new THREE.Vector3(), col = new THREE.Color();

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
      if (cars.filter(c => c.kind === kind).length >= M[kind].n) continue;
      const c = { way: w, s, dir, lane, kind, v: 8, pace: 0.78 + Math.random() * 0.2, color: kind === 'bus' ? '#3f7fbf' : kind === 'van' ? '#eef0ee' : COLORS[(Math.random() * COLORS.length) | 0], hold: 0, wait: 0, ghost: 0, beep: 0 };
      if (w.one && LANES[w.mt].length) c.lane %= LANES[w.mt].length;
      c.off = lateral(c); c.x = q.x - q.tz * dir * c.off; c.z = q.z + q.tx * dir * c.off; c.y = q.y; c.yaw = Math.atan2(-q.tx * dir, -q.tz * dir); c.sl = 0;
      if (cars.some(o => Math.hypot(o.x - c.x, o.z - c.z) < 14)) continue;
      cars.push(c); return;
    }
  }

  function step(c, dt, time, me, car) {
    const m = M[c.kind], fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw); let free = 99, by = '';
    const see = (x, z, r, len, who) => { const a = (x - c.x) * fx + (z - c.z) * fz, b = Math.abs(-(x - c.x) * fz + (z - c.z) * fx); if (a > 0 && a < 45 && b < r + m.w / 2 && a - len - m.L < free) { free = a - len - m.L; by = who; } };
    if (c.ghost > 0) c.ghost -= dt; for (const o of cars) if (o !== c && !(c.ghost > 0 && Math.cos(o.yaw - c.yaw) < 0.85)) see(o.x, o.z, 0.75, Math.abs(Math.cos(o.yaw - c.yaw)) > 0.7 ? M[o.kind].L : 1.2, 'car');
    if (car.on) see(car.x, car.z, 0.95, Math.abs(Math.cos(car.yaw - c.yaw)) > 0.7 ? 5 : 2.5, 'me');
    if (me.foot) see(me.x, me.z, 0.7, 1, 'me');
    for (const o of crowd.pool) if (o.on && o.s === 'cross') { const q = o.cz, a = (q.x - c.x) * fx + (q.z - c.z) * fz; if (a > 2 && a < 45 && Math.abs(-(q.x - c.x) * fz + (q.z - c.z) * fx) < q.len / 2 && a - m.L - 3.5 < free) { free = Math.max(0, a - m.L - 3.5); by = 'ped'; } } else if (o.on && (o.s === 'flee' || o.s === 'walk')) see(o.x, o.z, 0.1, 0.6, 'ped');
    nearTiles(c.x + fx * 20, c.z + fz * 20, 25, t => { for (const L of t.lights) {
      const a = (L.x - c.x) * fx + (L.z - c.z) * fz; if (a < 0.5 || a > 45 || Math.cos(L.hd) * fx + Math.sin(L.hd) * fz < 0.75 || Math.abs(-(L.x - c.x) * fz + (L.z - c.z) * fx) > L.len / 2 + 1) continue;
      const s = signal(L.phase, time); if (s === 2 || s === 1 && a < c.v * c.v / 9) continue;
      if (a - m.L - 0.8 < free) { free = a - m.L - 0.8; by = 'light'; }
    } });
    if (c.hold > 0) { c.hold -= dt; free = 0; by = 'hold'; }
    const w = c.way, ahead = at(w, clamp(c.s + c.dir * (6 + c.v), 0, w.L)), bend = Math.max(0, 1 - (ahead.tx * fx + ahead.tz * fz) * c.dir);
    const top = (w.code >= 4 ? 7 : limitAt(c.x, c.z) / 3.6 * c.pace) * clamp(1 - bend * 1.6, 0.3, 1) * (c.kind === 'bus' ? 0.85 : 1);
    const want = free < 1.2 ? 0 : Math.min(top, Math.sqrt(5 * (free - 1)));
    c.v += clamp(want - c.v, -8 * dt, 2.4 * dt); if (c.v < 0.05) c.v = 0;
    c.wait = c.v < 0.3 && (by === 'car' || by === 'me') ? c.wait + dt : 0; c.beep -= dt;
    if (by === 'car' && c.wait > 6) { c.ghost = 2.5; c.wait = 0; } // разъехаться на перекрёстке без светофора
    if (by === 'me' && c.wait > 3 && c.beep < 0) { c.beep = 5 + Math.random() * 4; horn(Math.hypot(c.x - me.x, c.z - me.z)); }
    c.s += c.dir * c.v * dt;
    if (c.s < 0 || c.s > w.L) {
      const q = at(w, clamp(c.s, 0, w.L)), o = next(c, q, q.tx * c.dir, q.tz * c.dir);
      if (o) { c.way = o[1]; c.dir = o[2]; c.s = o[3] + c.dir * 0.1; } else if (!w.one && w.code < 9 && w.L > 12) { c.dir *= -1; c.s = clamp(c.s, 0, w.L); } else return false;
    }
    const q = at(c.way, c.s), goal = lateral(c); c.off += clamp(goal - c.off, -1.4 * dt * Math.max(1, c.v / 4), 1.4 * dt * Math.max(1, c.v / 4));
    const gx = q.x - q.tz * c.dir * c.off, gz = q.z + q.tx * c.dir * c.off, k = Math.min(1, dt * (1.2 + c.v * 0.55));
    const ox = c.x, oz = c.z; c.x += (gx - c.x) * k; c.z += (gz - c.z) * k; c.y += (q.y - c.y) * Math.min(1, dt * 8);
    const mx = c.x - ox, mz = c.z - oz, moved = Math.hypot(mx, mz);
    if (moved > 0.004 && mx * fx + mz * fz > -0.3 * moved) c.yaw = turn(c.yaw, Math.atan2(-mx, -mz), Math.min(1, dt * 7)); else c.yaw = turn(c.yaw, Math.atan2(-q.tx * c.dir, -q.tz * c.dir), Math.min(1, dt * 0.5 * c.v));
    c.sl += (q.sl * c.dir - c.sl) * Math.min(1, dt * 5);
    return true;
  }

  return {
    cars,
    update(dt, time, me, car, cam, busy, night) {
      const want = Math.round(max * busy); let far = null;
      for (let i = cars.length - 1; i >= 0; i--) { const c = cars[i], d = Math.hypot(c.x - me.x, c.z - me.z); if (d > radius + 45 || !step(c, dt, time, me, car)) cars.splice(i, 1); else if (d > radius * 0.8) far = c; }
      if (cars.length < want) spawn(me, cam); else if (cars.length > want + 1 && far) cars.splice(cars.indexOf(far), 1);
      glowMat.color.setScalar(0.55 + night * 0.9);
      for (const k of KINDS) M[k].i = 0;
      for (const c of cars) {
        const m = M[c.kind]; if (m.i >= m.n || Math.hypot(c.x - cam.position.x, c.z - cam.position.z) < m.L + 1.2 && cam.position.y - c.y < m.h + 1) continue; // не закрывать камеру
        quat.setFromEuler(eul.set(Math.atan(c.sl), c.yaw, 0)); mtx.compose(pos.set(c.x, c.y + 0.05, c.z), quat, one);
        m.mesh.setMatrixAt(m.i, mtx); m.lamps.setMatrixAt(m.i, mtx); m.mesh.setColorAt(m.i++, col.set(c.color));
      }
      for (const k of KINDS) { const m = M[k]; m.mesh.count = m.lamps.count = m.i; m.mesh.instanceMatrix.needsUpdate = m.lamps.instanceMatrix.needsUpdate = m.mesh.instanceColor.needsUpdate = true; }
    },
    // машина в этой точке
    hit(x, z, r = 0) { for (const c of cars) { const m = M[c.kind], fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw), dx = x - c.x, dz = z - c.z; if (Math.abs(dx * fx + dz * fz) < m.L + r && Math.abs(-dx * fz + dz * fx) < m.w / 2 + r) return c; } return null; },
    clear() { cars.length = 0; for (const k of KINDS) M[k].mesh.count = M[k].lamps.count = 0; },
  };
}
