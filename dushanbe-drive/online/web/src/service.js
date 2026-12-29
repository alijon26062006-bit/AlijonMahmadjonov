// Служебная машина с экипажем: общий предок ГАИ (patrol.js) и скорой (rescue.js).
// Здесь всё, что у них одинаково: приехать по улице, подойти к двери, вернуться, уехать, показать машину и человека. Разговор и правила — у наследников.
import { clamp, mix, U } from './world.js'; import { obb } from './hit.js';
export const wrap = a => Math.atan2(Math.sin(a), Math.cos(a)), dist = (a, b, x, z) => Math.hypot(a - x, b - z);
export const side = (P, r, f) => [P[0] + Math.cos(P[2]) * r - Math.sin(P[2]) * f, P[1] - Math.sin(P[2]) * r - Math.cos(P[2]) * f]; // точка у машины: вправо r, вперёд f
export class Service {
  hz = 7; glow = 6; pace = 2.1; reach = -1.5; // мигалка: частота и яркость; шаг человека, м/с; его дверь
  constructor(a, st) { this.a = a; this.st = st; this.pos = [0, 0, 0]; this.v = 0; this.sp = 0; this.p = []; this.k = 0; this.u = 0; this.own = 0; }
  get hold() { return this.st === 'talk'; } // держит машину игрока на месте
  get solid() { return false; } // можно ли в неё врезаться
  get gap() { return dist(this.pos[0], this.pos[1], this.a.d.x, this.a.d.z); } // до машины игрока, м
  get ahead() { const D = this.a.d, x = this.pos[0] - D.x, z = this.pos[1] - D.z, sn = Math.sin(D.yaw), cs = Math.cos(D.yaw); return [-x * sn - z * cs, x * cs - z * sn]; } // где она от игрока: вперёд, вправо
  get tgt() { return this.a.d; } // к кому едем
  hide() { if (this.view) this.view.root.visible = this.man.root.visible = false; }
  // Тело для столкновений. Если машины уже пересеклись, твёрдой она станет, только когда разойдутся: запереть игрока нельзя
  body() { if (!this.ok || !this.view.root.visible || !this.solid) { this.own = 0; return null; } const [x, z, y] = this.pos, b = { cx: x, cz: z, cyaw: y, x, z, yaw: y, vx: 0, vz: 0, kind: 1, hl: this.s.L / 2, hw: this.s.w / 2, mass: 2600, pat: 1 }; if (!this.own) { if (obb(this.a.d, b)) return null; this.own = 1; } return b; }
  // дорога к игроку: по улицам сзади, до 190 м
  arrive() { const F = this.a.flow, D = this.tgt, n = F.near(D.x, D.z, D.yaw, 60, 4) || F.near(D.x, D.z, undefined, 200, 4); if (!n) return false; let [e, s] = n; s = Math.max(2, s - 6.5); const pts = []; let left = 190; for (let g = 0; g < 14 && left > 0; g++) { for (let k = s; k > 0 && left > 0; k -= 2.5, left -= 2.5) { const p = F.at(e, k, e.off.at(-1), []); pts.push([p[0], p[1]]); } const pr = F.D.filter(q => q.b === e.a && q.a !== e.b && q.code <= 4).sort((x, y) => x.code - y.code || y.len - x.len)[0]; if (!pr) break; e = pr; s = e.len; } if (pts.length < 8) return false; this.p = pts.reverse(); this.k = 0; this.v = 12; const a = this.p[0], b = this.p[1]; this.pos = [a[0], a[1], Math.atan2(-(b[0] - a[0]), -(b[1] - a[1]))]; return true; }
  // дорога прочь: по улице вперёд, 260 м
  depart() { const P = this.pos, F = this.a.flow, f = F.near(P[0], P[1], P[2], 60, 4), o = []; if (!f) return false; let [q, s] = f, l = 0; for (let g = 0; g < 8 && l < 260; g++) { for (; s < q.len; s += 3, l += 3) { const p = F.at(q, s, q.off[0], []); o.push([p[0], p[1]]); } const nx = F.out[q.b].filter(z => z.b !== q.a).sort((x, y) => x.code - y.code)[0]; if (!nx) break; q = nx; s = 0; } if (o.length < 5) return false; this.p = o; this.k = Math.min(3, o.length - 1); return true; }
  get left() { const L = this.p; let r = 0; for (let i = Math.max(1, this.k); i < L.length; i++) r += dist(...L[i - 1], ...L[i]); return r; } // сколько осталось по дороге
  ride(dt, want) { const P = this.pos, L = this.p; this.v += clamp(want - this.v, -7 * dt, 4 * dt); const go = this.v * dt; while (this.k < L.length - 1 && dist(P[0], P[1], ...L[this.k]) < go + .9) this.k++; this.move(dt, L[this.k], go, 1.8, .4); }
  move(dt, g, go, turn, near = 0) { const P = this.pos, d = dist(P[0], P[1], ...g); if (d <= near) return; P[2] += clamp(wrap(Math.atan2(-(g[0] - P[0]), -(g[1] - P[1])) - P[2]), -turn * dt, turn * dt); P[0] += (g[0] - P[0]) / (d || 1) * Math.min(go, d); P[1] += (g[1] - P[1]) / (d || 1) * Math.min(go, d); }
  // человек идёт от своей двери к двери игрока; если его машина впереди — вокруг капота, а не сквозь машину
  route() { const D = this.a.d, E = [D.x, D.z, D.yaw], s = side(this.pos, this.reach, .3), e = side(E, -(D.hw + .75), .25); this.way = this.ahead[0] > D.hl ? [s, side(E, -(D.hw + .75), D.hl + .9), e] : [s, e]; this.u = 0; }
  retreat() { this.way = [this.m.slice(0, 2), ...this.way.slice(0, -1).reverse()]; this.u = 0; }
  // шаг по пути; true — дошёл
  walk(dt) { const w = this.way; let L = 0; for (let i = 1; i < w.length; i++) L += dist(...w[i - 1], ...w[i]); this.step = clamp(L / 13, this.pace, 3.6); this.u = Math.min(L, this.u + dt * this.step); let r = this.u, i = 1; for (; i < w.length - 1; i++) { const d = dist(...w[i - 1], ...w[i]); if (r <= d) break; r -= d; } const a = w[i - 1], b = w[i], k = clamp(r / (dist(...a, ...b) || 1), 0, 1); this.m = [mix(a[0], b[0], k), mix(a[1], b[1], k), Math.atan2(-(b[0] - a[0]), -(b[1] - a[1]))]; return this.u >= L; }
  face() { const D = this.a.d; this.m[2] = Math.atan2(-(D.x - this.m[0]), -(D.z - this.m[1])); }
  // окно разговора: если его закрыл кто-то другой, вернуть — иначе машина осталась бы на месте без кнопок
  ask(f) { this.redo = f; f(); }
  keep() { const d = this.a.ui.dl; if (this.redo && !(d && d.isConnected)) this.redo(); }
  // машина на дороге: уклон, колёса, фары, мигалка
  paint(dt, t, on, stop) { const P = this.pos, w = this.a.world, V = this.view, sn = Math.sin(P[2]) * 1.4, cs = Math.cos(P[2]) * 1.4; V.root.position.set(P[0], w.ground(P[0], P[1]), P[1]); V.root.rotation.set(Math.atan2(w.ground(P[0] - sn, P[1] - cs) - w.ground(P[0] + sn, P[1] + cs), 2.8), P[2], 0, 'YXZ'); this.sp -= this.v / this.s.r * dt; V.wheels.forEach(q => { q.spin.rotation.x = this.sp; }); V.lamps(U.uNight.value > .3 || on, stop, 0); const f = Math.floor(t * this.hz); this.bar.forEach((o, i) => { o.material.emissiveIntensity = on && (f + i & 1) ? this.glow : 0; }); }
  stand(dt, act = 0) { const m = this.m, o = this.man; o.root.position.set(m[0], this.a.world.ground(m[0], m[1]), m[1]); o.root.rotation.y = m[2]; o.update(dt, this.st === 'walk' || this.st === 'back' ? this.step : 0, act); }
}
