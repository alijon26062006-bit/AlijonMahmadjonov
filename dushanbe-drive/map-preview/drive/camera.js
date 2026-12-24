// Камера за рулём: свободный обзор на 360°, приближение двумя пальцами, свободный сдвиг, пять готовых видов.
// Не заходит в дома и под землю; когда мешает стена, подъезжает ближе или поднимается, а не прыгает.
import * as THREE from 'three';
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), PI = Math.PI, wrap = a => Math.atan2(Math.sin(a), Math.cos(a));
export const VIEWS = { third: ['От третьего лица', 0, 0.27, 7.6], rear: ['Сзади', 0, 0.12, 5.4], side: ['Сбоку', -PI / 2, 0.14, 6.4], top: ['Сверху', 0, 1.5, 24], cabin: ['Из салона', 0, 0, 0], free: ['Свободная', 0.7, 0.35, 9] };

export function createCamera({ camera, V, el, active, blocked, ground, box }) {
  const s = { view: 'third', az: 0, el: 0.27, dist: 7.6, tAz: 0, tEl: 0.27, tDist: 7.6, yaw: 0, idle: 9, pan: new THREE.Vector3(), fov: 60, tFov: 60, look: [0, 0], back: true, snap: true, real: 7.6, lift: 0, shake: 0 };
  const goal = new THREE.Vector3(), at = new THREE.Vector3(), smooth = new THREE.Vector3(), dir = new THREE.Vector3(), o = {}, q = new THREE.Quaternion(), e = new THREE.Euler(0, 0, 0, 'YXZ'), last = new THREE.Vector3(); let vy = 0;
  function set(v) { if (!VIEWS[v]) return; const was = s.view; s.view = v; const [, a, b, d] = VIEWS[v]; if (v === 'free' && was !== 'cabin') { s.tAz = s.az; s.tEl = s.el; s.tDist = s.dist; } else { s.tAz = a; s.tEl = b; s.tDist = d; } s.az = s.tAz + wrap(s.az - s.tAz); s.look[0] = s.look[1] = 0; s.pan.set(0, 0, 0); s.idle = 9; if (v === 'cabin' || was === 'cabin') { s.snap = true; s.tFov = v === 'cabin' ? 66 : 60; s.fov = s.tFov; } }
  // ---------- пальцы и мышь ----------
  const P = new Map(); let mid = null, gap = 0;
  const rot = (dx, dy) => { s.idle = 0; if (s.view === 'cabin') { s.look[0] = wrap(s.look[0] - dx * 0.0052 * s.fov / 66); s.look[1] = clamp(s.look[1] - dy * 0.0042, -1.1, 0.9); return; } s.tAz -= dx * 0.0062; s.tEl = clamp(s.tEl + dy * 0.005, -0.06, 1.54); };
  const zoom = k => { s.idle = 0; if (s.view === 'cabin') s.tFov = clamp(s.tFov * k, 32, 88); else s.tDist = clamp(s.tDist * k, 3.4, s.view === 'top' ? 90 : 60); };
  const move = (dx, dy) => { if (s.view !== 'free') return; const k = s.dist * 0.0021, a = s.yaw + s.az, cx = Math.cos(a), cz = -Math.sin(a), fx = -Math.sin(a), fz = -Math.cos(a), up = Math.cos(s.el); s.pan.x += -cx * dx * k + fx * dy * k * (1 - up * 0.6); s.pan.z += -cz * dx * k + fz * dy * k * (1 - up * 0.6); s.pan.y = clamp(s.pan.y + dy * k * up, -0.6, 25); if (s.pan.length() > 45) s.pan.setLength(45); };
  el.addEventListener('pointerdown', ev => { if (!active()) return; ev.preventDefault(); P.set(ev.pointerId, { x: ev.clientX, y: ev.clientY, b: ev.button }); mid = null; });
  addEventListener('pointermove', ev => { const p = P.get(ev.pointerId); if (!p) return; const dx = ev.clientX - p.x, dy = ev.clientY - p.y; p.x = ev.clientX; p.y = ev.clientY; if (!active()) return;
    if (P.size === 1) return p.b === 2 ? move(dx, dy) : rot(dx, dy);
    const [a, b] = [...P.values()], m = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, g = Math.hypot(a.x - b.x, a.y - b.y); if (mid) { if (gap > 20 && g > 20) zoom(clamp(gap / g, 0.8, 1.25)); s.view === 'free' ? move(m.x - mid.x, m.y - mid.y) : rot((m.x - mid.x) * 0.6, (m.y - mid.y) * 0.6); } mid = m; gap = g; });
  const end = ev => { P.delete(ev.pointerId); mid = null; }; addEventListener('pointerup', end); addEventListener('pointercancel', end); addEventListener('blur', () => { P.clear(); mid = null; });
  el.addEventListener('wheel', ev => { if (active()) { ev.preventDefault(); zoom(Math.exp(clamp(ev.deltaY, -120, 120) * 0.0014)); } }, { passive: false }); el.addEventListener('contextmenu', ev => active() && ev.preventDefault());

  const outside = (dx, dz) => { const a = Math.abs(dx * box.rx + dz * box.rz) || 1e-3, b = Math.abs(dx * box.fx + dz * box.fz) || 1e-3; return Math.min((box.hw + 0.75) / a, (box.hl + 0.75) / b); }; // сколько идти от середины машины, чтобы выйти из кузова
  function update(dt, eye) { // eye — место глаз водителя в мире
    if (P.size) s.idle = 0; else s.idle += dt; const v = V.st.speed, yaw = V.yaw; V.origin(o); const k = 1 - Math.exp(-dt * 9);
    if (s.snap) { s.yaw = yaw; s.real = s.tDist; } else s.yaw += wrap(yaw - s.yaw) * (1 - Math.exp(-dt * (s.view === 'top' ? 2.2 : 4.5)));
    if (s.back && s.idle > 2.2 && Math.abs(v) > 2.5 && s.view !== 'free') { const [, a, b] = VIEWS[s.view], r = 1 - Math.exp(-dt * 1.6); if (s.view === 'cabin') { s.look[0] += -s.look[0] * r * 1.6; s.look[1] += -s.look[1] * r * 1.6; } else { s.tAz = a + wrap(s.tAz - a) * (1 - r); s.tEl += (b - s.tEl) * r; } }
    s.az += (s.tAz - s.az) * k; s.el += (s.tEl - s.el) * k; s.dist += (s.tDist - s.dist) * k; s.fov += (s.tFov + (s.view === 'cabin' ? 0 : clamp(Math.abs(v) - 12, 0, 25) * 0.32) - s.fov) * k; if (Math.abs(camera.fov - s.fov) > 0.02) { camera.fov = s.fov; camera.updateProjectionMatrix(); }
    if (s.view === 'cabin') { camera.position.copy(eye); q.set(V.q.x, V.q.y, V.q.z, V.q.w); camera.quaternion.copy(q).multiply(q.setFromEuler(e.set(s.look[1] - 0.05, s.look[0], 0))); s.snap = false; last.copy(camera.position); return; }
    // середина машины; по высоте камера не повторяет каждую кочку
    vy = s.snap ? o.y : vy + (o.y - vy) * (1 - Math.exp(-dt * 7)); const ahead = s.view === 'top' ? 0 : clamp(v * 0.03, -0.4, 1) * Math.max(0, Math.cos(s.az)); at.set(o.x - Math.sin(yaw) * ahead + s.pan.x, vy + V.spec.H * 0.72 + s.pan.y, o.z - Math.cos(yaw) * ahead + s.pan.z);
    // стена между камерой и машиной: ближе, а если места совсем нет — выше
    const a = s.yaw + s.az; let el2 = Math.min(1.54, s.el), free = 0, need = 0, want = s.dist; for (let i = 0; i < 7; i++) { const c = Math.cos(el2), dx = Math.sin(a), dz = Math.cos(a); need = s.pan.lengthSq() > 9 ? 1.2 : Math.min(outside(dx, dz) / Math.max(0.25, c), 6); free = want; for (const f of blocked(at.x, at.z, dx, dz, want * c + 0.5)) { const h = at.y + f.d / Math.max(c, 0.05) * Math.sin(el2); if (h < f.top) free = Math.min(free, (f.d - 0.45) / Math.max(c, 0.05)); } if (free >= need || el2 >= 1.5) break; el2 = Math.min(1.5, el2 + 0.18); }
    s.lift += (Math.max(0, el2 - s.el) - s.lift) * (1 - Math.exp(-dt * (el2 - s.el > s.lift ? 10 : 1.5))); const d = Math.max(free, Math.min(need, 3)); s.real = d < s.real ? s.real + (d - s.real) * (1 - Math.exp(-dt * 22)) : s.real + (d - s.real) * (1 - Math.exp(-dt * 3)); if (s.snap) { s.real = d; s.lift = Math.max(0, el2 - s.el); }
    const E = Math.min(1.54, s.el + s.lift), c = Math.cos(E); goal.set(at.x + Math.sin(a) * c * s.real, at.y + Math.sin(E) * s.real, at.z + Math.cos(a) * c * s.real); const g = ground(goal.x, goal.z, goal.y - 1) + 0.4; if (goal.y < g) goal.y = g;
    camera.position.copy(goal); if (E > 1.35) camera.up.set(-Math.sin(a), 0, -Math.cos(a)); else camera.up.set(0, 1, 0); camera.lookAt(at); camera.up.set(0, 1, 0);
    if (s.shake > 0.001) { s.shake *= Math.exp(-dt * 7); camera.position.y += Math.sin(performance.now() * 0.09) * s.shake * 0.12; camera.rotateZ(Math.sin(performance.now() * 0.07) * s.shake * 0.02); }
    s.snap = false; last.copy(camera.position);
  }
  return { s, set, update, rot, zoom, move, snap: () => { s.snap = true; }, shake: k => { s.shake = Math.min(1, s.shake + k); }, pointers: P };
}
