// Парковки: контуры — настоящие, из OpenStreetMap; ряды мест рассчитаны по их размеру (tools/build_tiles.py).
// Стоящие машины рисует traffic.js вместе с потоком: тут решается только, где и какая стоит.
import * as THREE from 'three';
import { roadDetail } from './surface.js';

const COLORS = ['#f2f3f3', '#f2f3f3', '#e4e6e8', '#c3c7ca', '#b5babd', '#8d9296', '#3a3d41', '#1d1f22', '#7a1f22', '#28466e', '#c9b896'], KINDS = ['sedan', 'sedan', 'classic', 'classic', 'hatch', 'hatch', 'suv', 'suv', 'van'], DM = 0.1;
const hash = (a, b) => { const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return s - Math.floor(s); };

export function createParking({ H, models, nearTiles, MOBILE }) {
  const lay = o => ({ polygonOffset: true, polygonOffsetFactor: o, polygonOffsetUnits: o * 2 }), px = new THREE.DataTexture(new Uint8Array([74, 75, 77, 255]), 1, 1); px.colorSpace = THREE.SRGBColorSpace; px.needsUpdate = true;
  const asphalt = roadDetail(new THREE.MeshStandardMaterial({ map: px, roughness: 0.95, side: THREE.DoubleSide, ...lay(-2) })), paint = new THREE.MeshStandardMaterial({ color: '#d9d9d4', roughness: 0.8, side: THREE.DoubleSide, ...lay(-5) }), LIFT = 0.035;
  const geo = (pos, idx) => { const g = new THREE.BufferGeometry(), n = new Float32Array(pos.length); for (let i = 1; i < n.length; i += 3) n[i] = 1; g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('normal', new THREE.BufferAttribute(n, 3)); g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(pos.length / 3 * 2), 2)); if (idx) g.setIndex(idx); return g; };
  const near = [], MAX = MOBILE ? 20 : 44, R = MOBILE ? 85 : 170; let wait = 0;

  function build(tile, a, group, clear) {
    tile.parked = []; tile.psigns = [];
    if (a.k_xy) { const pos = []; for (let i = 0; i < a.k_xy.length; i += 2) { const x = tile.ox + a.k_xy[i] * DM, z = tile.oz + a.k_xy[i + 1] * DM; pos.push(x, H(x, z) + LIFT, z); } const m = new THREE.Mesh(geo(pos), asphalt); m.receiveShadow = true; group.add(m); tile.lots = pos; }
    if (a.k_p) for (let i = 0; i < a.k_p.length; i += 3) tile.psigns.push([tile.ox + a.k_p[i] * DM, tile.oz + a.k_p[i + 1] * DM, a.k_p[i + 2] / 10000]);
    if (!a.k_s) return;
    const pos = [], idx = [], line = (x, z, dx, dz, l, w) => { const k = pos.length / 3, ex = dx * l / 2, ez = dz * l / 2, wx = -dz * w / 2, wz = dx * w / 2; for (const [s, t] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { const X = x + ex * s + wx * t, Z = z + ez * s + wz * t; pos.push(X, H(X, Z) + LIFT + 0.004, Z); } idx.push(k, k + 1, k + 2, k, k + 2, k + 3); };
    for (let i = 0; i < a.k_s.length; i += 3) {
      const x = tile.ox + a.k_s[i] * DM, z = tile.oz + a.k_s[i + 1] * DM, r = a.k_s[i + 2] / 10000, fx = Math.cos(r), fz = Math.sin(r), h = hash(Math.round(x * 2), Math.round(z * 2)), busy = 0.35 + 0.4 * hash(Math.floor(x / 90), Math.floor(z / 90)); // нос смотрит от проезда
      if (clear?.(x, z)) continue;
      for (const s of [-1, 1]) line(x - fz * 1.25 * s, z + fx * 1.25 * s, fx, fz, 5, 0.1); line(x + fx * 2.5, z + fz * 2.5, -fz, fx, 2.6, 0.1);
      if (h > busy) continue; const kind = KINDS[Math.floor(hash(x, z + 7) * KINDS.length)], m = models.kinds[kind].info, back = hash(z, x) < 0.3 ? Math.PI : 0, j = (hash(x + 3, z) - 0.5) * 0.3, L = m.L;
      const cx = x - fz * j + fx * (h - 0.4) * 0.5, cz = z + fx * j + fz * (h - 0.4) * 0.5, yaw = Math.atan2(-fx, -fz) + back + (hash(x, z + 1) - 0.5) * 0.07, dx = -Math.sin(yaw), dz = -Math.cos(yaw), dy = H(cx + dx * L, cz + dz * L) - H(cx - dx * L, cz - dz * L);
      const c = { x: cx, z: cz, y: H(cx, cz) + LIFT - 0.03, yaw, sl: dy / (2 * L), kind, color: COLORS[Math.floor(hash(z + 5, x) * COLORS.length)], plate: Math.floor(hash(x + 9, z) * 32), v: 0, hl: L, hw: m.w / 2, mass: { van: 2300, suv: 1900, classic: 1100, hatch: 1120 }[kind] || 1400, push: null, parked: true };
      c.onPush = (px, pz, hit, spin) => { c.push ??= { x: 0, z: 0, w: 0 }; c.push.x += px; c.push.z += pz; c.push.w = Math.max(-3, Math.min(3, c.push.w + spin * 0.5)); }; tile.parked.push(c);
    }
    const m = new THREE.Mesh(geo(pos, idx), paint); m.receiveShadow = true; group.add(m);
  }
  return {
    near, max: MAX, build,
    // ближайшие стоящие машины; список меняется несколько раз в секунду
    update(x, z, dt) {
      for (const c of near) if (c.push) { const p = c.push, sp = Math.hypot(p.x, p.z), f = Math.max(0, 1 - 6.5 * dt / Math.max(sp, 1e-3)); c.x += p.x * dt; c.z += p.z * dt; c.y = H(c.x, c.z); c.yaw += p.w * dt; p.x *= f; p.z *= f; p.w *= Math.max(0, 1 - dt * 3); if (sp < 0.05 && Math.abs(p.w) < 0.05) c.push = null; }
      if ((wait -= dt) > 0) return; wait = 0.3; const all = []; nearTiles(x, z, R, t => { for (const c of t.parked || []) { const d = Math.hypot(c.x - x, c.z - z); if (d < R) all.push([d, c]); } }); all.sort((p, q) => p[0] - q[0]); near.length = 0; for (let i = 0; i < Math.min(MAX, all.length); i++) near.push(all[i][1]);
    },
  };
}
