// Поток машин: улицы, полосы, светофоры, водители. Без графики: тот же файл считает движение на сервере, чтобы у всех на дороге было одно и то же.
export const DIM = { vaz2106: [4.15, 1.61], vaz2107: [4.15, 1.62], hatch: [4.13, 1.78], w124: [4.79, 1.77], suv: [4.74, 1.92], w210: [4.9, 1.82], sedan: [4.75, 1.86], w212: [4.95, 1.88], van: [5, 1.9], bus: [10.4, 2.5] };
export const KIND = Object.keys(DIM), MIX = ['hatch', 'hatch', 'hatch', 'sedan', 'sedan', 'w124', 'w210', 'suv', 'suv', 'vaz2107', 'vaz2106', 'w212', 'van', 'bus'];
export const LIMIT = [60, 60, 60, 40, 20], CYCLE = 50, clamp = (v, a, b) => v < a ? a : v > b ? b : v; // км/ч по виду улицы
const HALF = CYCLE / 2, wrap = a => Math.atan2(Math.sin(a), Math.cos(a));
// светофор: 0 красный, 1 жёлтый, 2 зелёный; ax — ось улицы. Отсчёт одинаков у всех: он идёт от времени сервера
export const lamp = (ax, t) => { const p = ((t + (ax ? HALF : 0)) % CYCLE + CYCLE) % CYCLE; return p < 19 ? 2 : p < 22 ? 1 : p > CYCLE - 1.5 ? 1 : 0; };
export const left = (ax, t) => { const p = ((t + (ax ? HALF : 0)) % CYCLE + CYCLE) % CYCLE; return Math.ceil(p < 19 ? 19 - p : p < 22 ? 22 - p : CYCLE - p); };

export class Flow {
  constructor(map, rnd = Math.random) {
    this.map = map; this.r = rnd; this.cars = []; this.t = 0; this.id = 0; this.grid = new Map(); const D = this.D = [], out = this.out = map.nodes.map(() => []);
    this.sig = new Set(map.signals.flatMap(([x, z]) => map.nodes.map((n, i) => [Math.hypot(n[0] - x, n[1] - z), i]).filter(d => d[0] < 16).map(d => d[1])));
    for (const [a, b, code, w, one, name, p] of map.edges) for (const dir of one ? [1] : [1, -1]) {
      const n = p.length / 2, P = [], S = [0]; for (let i = 0; i < n; i++) { const k = dir > 0 ? i : n - 1 - i; P.push([p[k * 2], p[k * 2 + 1]]); } for (let i = 1; i < n; i++) S.push(S[i - 1] + Math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]));
      const len = S[n - 1]; if (len < 1) continue; const half = one ? w : w / 2, L = Math.max(1, Math.floor(half / 3.3)), A = dir > 0 ? a : b, B = dir > 0 ? b : a, q = P[n - 1], r = P[Math.max(0, n - 2)];
      const e = { P, S, len, code, a: A, b: B, w, one, name, lim: LIMIT[code], off: Array.from({ length: L }, (_, i) => (one ? -w / 2 : 0) + (i + .5) * half / L), sig: this.sig.has(B) && !this.sig.has(A), ax: Math.abs(q[0] - r[0]) > Math.abs(q[1] - r[1]) ? 1 : 0, i: D.length, mid: [] }; if (!one) { if (dir > 0) this._tw = e; else { e.twin = this._tw.i; this._tw.twin = e.i; } } D.push(e); out[A].push(e);
    }
    this.junctions();
    for (const e of D) if (e.code <= 3 && e.len > 12) for (let s = 6; s < e.len; s += 20) { const p = this.at(e, s, 0), k = this.key(p[0], p[1]); let l = this.grid.get(k); l || this.grid.set(k, l = []); l.push([e, s, p[0], p[1]]); }
  }
  // перекрёстки: где кончается полоса, где «зебра» и стоп-линия, кто уступает
  junctions() {
    const D = this.D, inn = this.inn = this.map.nodes.map(() => []); for (const e of D) inn[e.b].push(e); const dirAt = (e, end) => { const p = this.at(e, end ? Math.max(0, e.len - Math.min(8, e.len / 2)) : Math.min(8, e.len / 2), 0, []); return end ? [p[2], p[3]] : [-p[2], -p[3]]; }; // куда смотрит улица, подходя к узлу
    const arms = this.map.nodes.map((_, i) => { const l = [], seen = new Set(); for (const [L, end] of [[inn[i], 1], [this.out[i], 0]]) for (const e of L) { const k = e.twin === undefined ? e.i : Math.min(e.i, e.twin); if (seen.has(k + '_' + (e.a === e.b ? end : 0))) continue; seen.add(k + '_' + (e.a === e.b ? end : 0)); l.push({ e, d: dirAt(e, end), k }); } return l; });
    const side = (e, node, end) => { const L = arms[node], me = e.twin === undefined ? e.i : Math.min(e.i, e.twin), d = dirAt(e, end); let cut = 0, top = 9; for (const a of L) { if (a.k === me) continue; const c = a.d[0] * d[0] + a.d[1] * d[1], sn = Math.abs(a.d[0] * d[1] - a.d[1] * d[0]); if (sn < .42) { if (c > 0) cut = Math.max(cut, 3); continue; } if (a.e.code <= 3 || e.code >= a.e.code) { cut = Math.max(cut, a.e.w / 2 / Math.max(.6, sn) + (a.e.code === 4 ? .5 : 1.2)); top = Math.min(top, a.e.code); } } return [cut, top]; };
    for (const e of D) { const [c1, t1] = side(e, e.b, 1), [c0, t0] = side(e, e.a, 0); e.cut1 = Math.min(c1, e.len * .45); e.cut0 = Math.min(c0, e.len * .45); const room = e.len - e.cut0 - e.cut1, z = (t, node) => e.code <= 3 && (this.sig.has(node) ? t <= 3 : e.code <= 2 ? t <= 2 : t <= 1) ? 1 : 0; e.zeb1 = z(t1, e.b); e.zeb0 = z(t0, e.a); if (room < 16) { if (e.sig) e.zeb0 = 0; else e.zeb1 = e.zeb0 = 0; } if (e.sig && t1 > 3) e.sig = false; e.stop = e.sig ? e.len - e.cut1 - (e.zeb1 ? 6.3 : 1.5) : e.len; e.prio = t1 === 9 || e.sig ? 0 : e.code < t1 ? 1 : e.code > t1 ? -1 : 0; }
    for (const e of D) if (e.twin !== undefined && e.twin > e.i || e.one) { const t = e.twin === undefined ? null : D[e.twin]; if (t) { e.zeb1 = t.zeb0 = e.zeb1 || t.zeb0; e.zeb0 = t.zeb1 = e.zeb0 || t.zeb1; } if (e.code <= 2 && e.len > 300) for (let n = Math.floor(e.len / 260), k = 1; k <= n; k++) { const s = e.len * k / (n + 1); e.mid.push(s); t && t.mid.push(e.len - s); } }
    for (const e of D) if (e.sig) e.stop = e.len - e.cut1 - (e.zeb1 ? 6.3 : 1.5);
  }
  key(x, z) { return Math.floor(x / 100) * 1000 + Math.floor(z / 100); }
  at(e, s, off, o = []) { const S = e.S; let a = 1, b = S.length - 1; while (a < b) { const m = a + b >> 1; S[m] < s ? a = m + 1 : b = m; } const p = e.P[a - 1], q = e.P[a], L = S[a] - S[a - 1] || 1, t = (s - S[a - 1]) / L, dx = (q[0] - p[0]) / L, dz = (q[1] - p[1]) / L; o[0] = p[0] + (q[0] - p[0]) * t - dz * off; o[1] = p[1] + (q[1] - p[1]) * t + dx * off; o[2] = dx; o[3] = dz; return o; }
  // ближайшая улица к точке: [улица, метр, расстояние]; dir — предпочесть попутную сторону
  near(x, z, yaw, max = 60, code = 4) { let best = null, m = 1e9; for (const e of this.D) { if (e.code > code) continue; for (let i = 1; i < e.P.length; i++) { const a = e.P[i - 1], b = e.P[i]; if (Math.min(a[0], b[0]) - max > x || Math.max(a[0], b[0]) + max < x || Math.min(a[1], b[1]) - max > z || Math.max(a[1], b[1]) + max < z) continue; const dx = b[0] - a[0], dz = b[1] - a[1], L2 = dx * dx + dz * dz || 1, t = clamp(((x - a[0]) * dx + (z - a[1]) * dz) / L2, 0, 1), d = Math.hypot(a[0] + dx * t - x, a[1] + dz * t - z), L = Math.sqrt(L2), c = yaw === undefined ? 0 : (-Math.sin(yaw) * dx - Math.cos(yaw) * dz) / L; const cost = d + (yaw === undefined ? 0 : (1 - c) * 3); if (d < max && cost < m) { m = cost; best = [e, e.S[i - 1] + t * L, d, c]; } } } return best; }

  spawn(f, far, close) {
    const r = this.r; for (let k = 0; k < 6; k++) { const a = r() * 6.283, d = close + r() * (far - close), l = this.grid.get(this.key(f.x + Math.cos(a) * d, f.z + Math.sin(a) * d)); if (!l) continue; const [e, s, x, z] = l[r() * l.length | 0]; if (r() > [1, 1, .8, .45][e.code]) continue; if (this.busy && this.busy(x, z, close)) continue; const lane = r() * e.off.length | 0, p = this.at(e, s, e.off[lane]); if (this.cars.some(c => Math.abs(c.x - p[0]) < 14 && Math.abs(c.z - p[1]) < 14)) continue;
      const kind = MIX[r() * MIX.length | 0], S = DIM[kind]; this.cars.push({ n: this.id = this.id % 65000 + 1, id: kind, x: p[0], z: p[1], yaw: Math.atan2(-p[2], -p[3]), e, s, lane, off: e.off[lane], v: e.lim / 3.6 * .7, k: .78 + r() * .32, tint: r() * 11 | 0, hl: S[0] / 2, hw: S[1] / 2, mass: kind === 'bus' ? 9000 : kind === 'van' ? 2100 : 1250, vx: 0, vz: 0, r: 0, loose: 0, brake: 0, next: this.turn(e), wait: 0, free: 0 }); return true; } return false; }
  turn(e) { const l = this.out[e.b].filter(n => n.b !== e.a || this.out[e.b].length === 1); if (!l.length) return null; const p = this.at(e, e.len, 0), w = l.map(n => { const q = this.at(n, 0, 0); return Math.max(.05, p[2] * q[2] + p[3] * q[3] + .35) * (n.code <= 3 ? 1 : .06); }); let k = this.r() * w.reduce((a, b) => a + b, 0); for (let i = 0; i < l.length; i++) if ((k -= w[i]) <= 0) return l[i]; return l[0]; }

  // шаг времени: players — кто в городе ({x, z}), bodies — все, кого надо объезжать (машины игроков и пешеходы)
  tick(dt, players, bodies, o = {}) {
    this.t += dt; const far = o.far || 260, close = o.near || 95, max = o.max || 28, C = this.cars, B = this.B = new Map(), put = c => { const k = Math.floor(c.x / 50) * 4096 + Math.floor(c.z / 50); let l = B.get(k); l || B.set(k, l = []); l.push(c); };
    this.busy = (x, z, d) => players.some(p => Math.hypot(p.x - x, p.z - z) < d); if (C.length < (o.cap || 600)) for (const p of players) { let n = 0; for (const c of C) if (Math.abs(c.x - p.x) < far && Math.abs(c.z - p.z) < far) n++; if (n < max) { this.spawn(p, far, close); if (n < max * .6) this.spawn(p, far, close); } }
    for (const c of C) put(c); for (const b of bodies) put(b);
    for (let i = C.length - 1; i >= 0; i--) { const c = C[i]; let D = 1e9; for (const p of players) D = Math.min(D, Math.hypot(p.x - c.x, p.z - c.z)); if (D > far + 60 || c.dead) { C.splice(i, 1); continue; } this.move(c, dt, D); }
  }
  move(c, dt, D) {
    if (c.loose > 0) return this.slide(c, dt, D); const e = c.e, n = c.next, look = 3.5 + c.v * .45, q = c.s + look, p = q <= e.len || !n ? this.at(e, Math.min(q, e.len), c.off, _p) : this.at(n, Math.min(q - e.len, n.len), n.off[Math.min(c.lane, n.off.length - 1)], _p), d = wrap(Math.atan2(-(p[0] - c.x), -(p[1] - c.z)) - c.yaw), sn = Math.sin(c.yaw), cs = Math.cos(c.yaw);
    let vt = e.lim / 3.6 * c.k; if (Math.abs(d) > .12) vt = Math.min(vt, Math.max(3.6, 10 - Math.abs(d) * 9)); if (n && e.len - c.s < 22) { const a = this.at(e, e.len, 0, _q), b = this.at(n, 0, 0, _r); if (a[2] * b[2] + a[3] * b[3] < .8) vt = Math.min(vt, 4.5 + Math.max(0, e.len - c.s) * .22); }
    let gap = 1e9, gv = 0; if (e.sig) { const st = e.stop - .6 - c.hl - c.s, g = lamp(e.ax, this.t); if (st > -1.5 && (g === 0 || g === 1 && st > c.v * 1.1)) gap = Math.max(0, st); }
    if (c.free > 0) c.free -= dt; else { const kx = Math.floor(c.x / 50), kz = Math.floor(c.z / 50); for (let i = -1; i < 2; i++) for (let j = -1; j < 2; j++) for (const o of this.B.get((kx + i) * 4096 + kz + j) || []) { if (o === c) continue; const ox = o.x - c.x, oz = o.z - c.z, f = -ox * sn - oz * cs; if (f < .5 || f > 48) continue; const l = ox * cs - oz * sn - f * Math.sin(-d) * .6, side = Math.abs(Math.sin(o.yaw - c.yaw)) > .5; if (Math.abs(l) < c.hw + (side ? Math.min(o.hl, o.hw * 1.6) : o.hw) + (o.foot ? .7 : .2)) { const G = f - c.hl - (side ? o.hw : o.hl) - 1.4; if (G < gap) { gap = Math.max(0, G); gv = Math.max(0, -o.vx * sn - o.vz * cs); } } } }
    if (gap < 60) vt = Math.min(vt, gv + Math.sqrt(Math.max(0, gap - .6) * 5.6)); const a = clamp((vt - c.v) * 2, -7.5, 2.2); c.v = Math.max(0, c.v + a * dt); c.brake = a < -.8 || c.v < .3 ? 1 : 0; c.wait = c.v < .3 ? c.wait + dt : 0;
    if (c.wait > 7 && !(e.sig && lamp(e.ax, this.t) !== 2)) { if (c.wait > 25 && D > 70) c.dead = 1; else { c.free = 2.5; c.wait = 2; } }
    c.yaw += clamp(d * 2.6, -1.1, 1.1) * clamp(c.v / 3, 0, 1) * dt; c.r = 0; c.vx = -Math.sin(c.yaw) * c.v; c.vz = -Math.cos(c.yaw) * c.v; c.x += c.vx * dt; c.z += c.vz * dt; c.s += c.v * dt * clamp(1 + (look - Math.hypot(p[0] - c.x, p[1] - c.z)) * .25, .3, 1.8);
    c.turn = 0; if (n && e.len - c.s < 40) { const a2 = this.at(e, e.len, 0, _q), b2 = this.at(n, 0, 0, _r), cr = a2[2] * b2[3] - a2[3] * b2[2]; if (Math.abs(cr) > .5) c.turn = cr > 0 ? 1 : -1; }
    if (c.s >= e.len) { if (!n) { c.dead = 1; return; } c.s -= e.len; c.e = n; c.lane = Math.min(c.lane, n.off.length - 1); c.off = n.off[c.lane]; c.next = this.turn(n); }
  }
  slide(c, dt, D) { // после удара машину несёт
    c.loose -= dt; const sn = Math.sin(c.yaw), cs = Math.cos(c.yaw); let f = -c.vx * sn - c.vz * cs, u = c.vx * cs - c.vz * sn; f *= Math.exp(-dt * .8); u *= Math.exp(-dt * 3.5); c.vx = -sn * f + cs * u; c.vz = -cs * f - sn * u; c.r *= Math.exp(-dt * 1.5); c.x += c.vx * dt; c.z += c.vz * dt; c.yaw += c.r * dt; c.brake = 1; c.v = Math.max(0, f); if (c.loose > 0) return; c.vx = c.vz = c.r = 0;
    const p = this.at(c.e, clamp(c.s, 0, c.e.len), c.off); if (Math.hypot(p[0] - c.x, p[1] - c.z) > 9 || Math.cos(c.yaw - Math.atan2(-p[2], -p[3])) < .2) { c.loose = 3; c.lost = (c.lost || 0) + 1; if (c.lost > 6 && D > 40 || c.lost > 20) c.dead = 1; } }
  bump(c, vx, vz, r) { c.loose = clamp(1 + Math.hypot(vx - c.vx, vz - c.vz) * .25, 1, 5); c.vx = vx; c.vz = vz; c.r = r; }

  // кратчайший путь: список улиц; от (e, s) до точки
  route(from, to) { const [e0, s0] = from, [e1, s1] = to; if (e0 === e1 && s1 >= s0) return [e0]; const H = [], g = new Map(), T = e1.a, tx = this.map.nodes[T], h = n => Math.hypot(this.map.nodes[n][0] - tx[0], this.map.nodes[n][1] - tx[1]) / 17, push = (f, n) => { H.push([f, n]); let i = H.length - 1; while (i) { const p = i - 1 >> 1; if (H[p][0] <= H[i][0]) break; [H[p], H[i]] = [H[i], H[p]]; i = p; } }, pop = () => { const r = H[0], l = H.pop(); if (H.length) { H[0] = l; let i = 0; for (;;) { let m = i; for (const k of [i * 2 + 1, i * 2 + 2]) if (k < H.length && H[k][0] < H[m][0]) m = k; if (m === i) break; [H[m], H[i]] = [H[i], H[m]]; i = m; } } return r; };
    g.set(e0.b, [(e0.len - s0) / 12, e0]); push(h(e0.b), e0.b); const done = new Set(); while (H.length) { const [, n] = pop(); if (done.has(n)) continue; done.add(n); if (n === T) break; const [c, via] = g.get(n); for (const e of this.out[n]) { const back = e.b === via.a && via.b === n; const d = c + e.len / (e.lim / 3.6 * .8) + (back ? 25 : 0) + (e.code === 4 ? 6 : 0), q = g.get(e.b); if (!q || d < q[0]) { g.set(e.b, [d, e]); push(d + h(e.b), e.b); } } }
    if (!g.has(T)) return null; const L = [e1]; let n = T; for (let i = 0; i < 4000; i++) { const e = g.get(n)[1]; L.push(e); if (e === e0) break; n = e.a; } return L.reverse(); }
}
const _p = [], _q = [], _r = [];
