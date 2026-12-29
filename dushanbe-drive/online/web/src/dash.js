// Салон вблизи: живые приборы и внутреннее зеркало. Создаётся один раз, когда игрок впервые смотрит из этой машины; снаружи не рисуется.
import * as T from 'three'; import { U, clamp } from './world.js'; import { GEAR } from './gear.js'; import { paintMat } from './cars.js'; import { seatZ } from './cast.js';

// вид шкал: цифры, стрелки, кольцо; w — ширина щитка, d — сдвиг [вверх, к водителю], t — экран цифрами
const OLDIE = { c: '#e9e6da', n: '#ff4a22', ring: '#8b8d8f' }, AMB = { c: '#ffb25a', n: '#ff5a1e', ring: '#4b4d50' }, VAG = { c: '#f2f2f2', n: '#ff2a1c', ring: '#9aa0a6' }, NEW = { c: '#f4f7fa', n: '#ff3b26', ring: '#b9c0c7' };
const LOOK = { vaz2106: OLDIE, vaz2107: OLDIE, volga: OLDIE, corolla: { ...OLDIE, ring: '#55585a' }, nexia: { ...NEW, ring: '#4b4d50' }, w124: NEW, cls63: { ...NEW, lcd: true }, e34: AMB, x5: AMB, amarok: VAG, passat: VAG, a4: VAG, tesla: { ...NEW, t: 1 } };
export const FIT = { corolla: { up: .3, w: .23 }, tesla: { x: 0, y: .925, w: .37 }, g463: { up: .62, w: .29 }, x5: { up: .8, w: .32 }, rrs: { up: .75, w: .32 }, patrol: { up: .75, w: .32 }, passat: { up: .7, w: .3 }, w124: { up: .65 }, w212: { up: .65 }, cls63: { w: .41, p: [-.396, .958, -.526] } }; // подгонка по машинам: { w, up, back, tilt }
const pics = new Map(), _v = new T.Vector3(), _w = new T.Vector3(), _m = new T.Matrix4();
const A0 = 2.36, A1 = -2.36; // начало и конец шкалы, радианы от верха
export const face = (max, red, k, l) => { // циферблаты: скорость справа, обороты слева
  const c = document.createElement('canvas'); c.width = 768; c.height = 300; const g = c.getContext('2d'); g.fillStyle = '#08090a'; g.beginPath(); g.roundRect(0, 0, 768, 300, 70); g.fill(); g.textAlign = 'center'; g.textBaseline = 'middle';
  const dial = (x, y, r, n, step, sub, lab, cap, hot) => { const q = g.createRadialGradient(x, y, r * .2, x, y, r); q.addColorStop(0, '#15171a'); q.addColorStop(1, '#0a0b0c'); g.fillStyle = q; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); g.lineWidth = r > 60 ? 6 : 3; g.strokeStyle = l.ring; g.stroke(); const N = Math.round(n / step) * sub; for (let i = 0; i <= N; i++) { const v = i * step / sub, a = A0 + (A1 - A0) * v / n, big = i % sub === 0, s = -Math.sin(a), d = -Math.cos(a), h = hot && v >= hot; g.strokeStyle = h ? '#ff3a26' : l.c; g.lineWidth = (big ? 5 : 2) * r / 130; g.beginPath(); g.moveTo(x + s * r * .93, y + d * r * .93); g.lineTo(x + s * r * (big ? .79 : .86), y + d * r * (big ? .79 : .86)); g.stroke(); if (big && lab) { g.fillStyle = h ? '#ff5a44' : l.c; g.font = `600 ${r * .17}px sans-serif`; g.fillText(lab(v), x + s * r * .61, y + d * r * .61); } } if (cap) { g.fillStyle = l.c; g.globalAlpha = .75; g.font = `${r * .12}px sans-serif`; g.fillText(cap, x, y + r * .42); g.globalAlpha = 1; } };
  dial(156, 150, 132, k, 1, 4, v => '' + v, 'x1000 об/мин', red); dial(612, 150, 132, max, 20, 2, v => v % 40 ? '' : '' + v, 'км/ч');
  if (!l.lcd) { dial(384, 176, 58, 1, .5, 2, 0, ''); g.fillStyle = l.c; g.font = '600 22px sans-serif'; g.fillText('0', 344, 222); g.fillText('1', 424, 222); g.font = '18px sans-serif'; g.fillText('бензин', 384, 252); }
  const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 4; return t; };
const hand = (len, w) => { const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute([-w, -len * .2, 0, w, -len * .2, 0, w * .35, len, 0, -w * .35, len, 0], 3)); g.setIndex([0, 1, 2, 0, 2, 3]); return g; };

// У C218 между циферблатами стоит дисплей. Меняется только маленькая текстура цифр.
function lcd(g, u, mat) {
  const canvas = document.createElement('canvas'); canvas.width = 168; canvas.height = 232;
  const ctx = canvas.getContext('2d'), map = new T.CanvasTexture(canvas);
  map.colorSpace = T.SRGBColorSpace;
  const screen = new T.Mesh(new T.PlaneGeometry(canvas.width * u, canvas.height * u), mat({ map }));
  screen.position.z = .003; g.add(screen);
  let lastSpeed, lastGear, lastFuel;
  return {
    map,
    update(D, fuel) {
      const speed = Math.round(Math.abs(D.kmh)), gear = D.box.gear, tank = Math.round(clamp(fuel ?? 1, 0, 1) * 100);
      const mode = gear < 0 ? 'R' : !gear ? 'N' : (D.gm ? 'M' : 'D') + gear;
      if (lastSpeed === speed && lastGear === mode && lastFuel === tank) return;
      lastSpeed = speed; lastGear = mode; lastFuel = tank;
      ctx.fillStyle = '#0b1016'; ctx.fillRect(0, 0, 168, 232);
      ctx.textAlign = 'center'; ctx.fillStyle = '#f3f9ff'; ctx.font = 'bold 82px sans-serif';
      ctx.fillText(speed, 84, 82, 160);
      ctx.fillStyle = '#acccdf'; ctx.font = 'bold 30px sans-serif'; ctx.fillText('км/ч', 84, 118);
      ctx.fillStyle = '#84c8f4'; ctx.font = 'bold 56px sans-serif'; ctx.fillText(mode, 84, 184);
      ctx.fillStyle = '#3d4d55'; ctx.fillRect(10, 204, 148, 12);
      ctx.fillStyle = tank <= 12 ? '#ff852d' : '#e6eff9'; ctx.fillRect(10, 204, 1.48 * tank, 12);
      map.needsUpdate = true;
    }
  };
}

class Dash {
  constructor(cv, spec) { const l = this.l = LOOK[cv.id] || NEW, s = spec, G = GEAR[cv.id], f = this.f = FIT[cv.id] || {}, g = this.g = new T.Group(), W = this.w = f.w || .3, H = W * 300 / 768; this.mats = []; const mat = o => { const m = new T.MeshBasicMaterial({ fog: false, ...o }); m.userData.c = m.color.clone(); this.mats.push(m); return m; }; this.max = Math.ceil(((s.top || 180) + 15) / 20) * 20; this.k = G ? Math.ceil((G.red + 600) / 1000) : 7; this.red = G ? G.red : 6000;
    if (l.lcd) { this.max = 320; this.k = 8; }
    if (l.t) { const c = this.cn = document.createElement('canvas'); c.width = 512; c.height = 256; this.cx = c.getContext('2d'); this.tx = new T.CanvasTexture(c); this.tx.colorSpace = T.SRGBColorSpace; g.add(new T.Mesh(new T.PlaneGeometry(W, W / 2), mat({ map: this.tx }))); }
    else { const key = cv.id; if (!pics.has(key)) pics.set(key, face(this.max, Math.round(this.red / 500) / 2, this.k, l)); g.add(new T.Mesh(new T.PlaneGeometry(W, H), mat({ map: pics.get(key), transparent: true, alphaTest: .5 }))); const u = W / 768, m = mat({ color: l.n }), put = (x, y, r) => { const o = new T.Mesh(hand(r * u, 5 * u * (r > 60 ? 1 : .7)), m); o.position.set((x - 384) * u, (150 - y) * u, .0025); g.add(o); return o; }; const dials = [[156, 150, 112], [612, 150, 112]];
      if (l.lcd) this.lcd = lcd(g, u, mat);
      else dials.push([384, 176, 46]);
      this.n = dials.map(([x, y, r]) => put(x, y, r));
      const hub = new T.Mesh(new T.CircleGeometry(13 * u, 14), mat({ color: '#1b1d20' }));
      for (const [x, y] of dials) { const h = hub.clone(); h.position.set((x - 384) * u, (150 - y) * u, .004); g.add(h); } }
    this.at(cv, s, f, W, H); cv.body.add(g); this.a = [0, 0, 0]; }
  // место щитка: луч из глаз водителя над ступицей руля до панели
  at(cv, s, f, W, H) { const e = s.eye || [-.37, 1.1, .1], z = seatZ(s), sw = s.sw, r = cv.sr || .19; cv.root.updateMatrixWorld(true); const M = cv.body.matrixWorld, I = _m.copy(M).invert(), R = new T.Raycaster(), tx = f.x ?? sw[0], o = new T.Vector3(tx, e[1], z), up = f.up ?? .5; let d = 9; const dir = new T.Vector3(tx, f.y ?? sw[1] + sw[5] * r * up, sw[2] - sw[4] * r * up).sub(o).normalize();
    if (f.p) { this.g.position.set(...f.p); this.g.rotation.x = f.tilt || 0; return; }
    const O = o.clone().applyMatrix4(M); for (const x of [-.4, 0, .4]) for (const y of [-.4, 0, .4]) { const q = o.clone().addScaledVector(dir, .75); q.x += x * W; q.y += y * H; q.applyMatrix4(M).sub(O).normalize(); R.set(O, q); R.far = 2; const h = R.intersectObject(cv.shell[0], false).find(h => h.distance > .3); if (h) d = Math.min(d, _v.copy(h.point).applyMatrix4(I).sub(o).dot(dir)); } if (d > 2) d = Math.abs(sw[2] - z) + .2; d = Math.max(d - .012 - (f.back || 0), Math.hypot(sw[1] - e[1], sw[2] - z) + .05); this.g.position.copy(o).addScaledVector(dir, d); this.g.rotation.set(-Math.asin(clamp(-dir.y, -1, 1)) + (f.tilt || 0), 0, 0); this.d = d; }
  tick(D, fuel, dt) { const n = U.uNight.value, b = .5 + .5 * n; for (const m of this.mats) m.color.copy(m.userData.c).multiplyScalar(b); const v = Math.abs(D.kmh || 0);
    if (this.l.t) { const t = Math.round(v) + '|' + (D.rev ? 'R' : D.speed < .2 && D.bh ? 'P' : 'D') + '|' + Math.round((fuel ?? 1) * 100); if (t === this.t) return; this.t = t; const [a, q, p] = t.split('|'), g = this.cx; g.fillStyle = '#eef1f4'; g.fillRect(0, 0, 512, 256); g.fillStyle = '#14171a'; g.textAlign = 'left'; g.font = '600 120px sans-serif'; g.fillText(a, 34, 142); g.font = '30px sans-serif'; g.fillText('км/ч', 38, 188); g.font = '600 34px sans-serif'; g.fillText(q, 34, 236); g.textAlign = 'right'; g.fillText(p + ' %', 478, 58); g.strokeStyle = '#9aa3ab'; g.lineWidth = 6; g.beginPath(); g.moveTo(330, 236); g.lineTo(372, 96); g.moveTo(478, 236); g.lineTo(436, 96); g.stroke(); g.fillStyle = '#2f6fe0'; g.fillRect(384, 160, 40, 62); this.tx.needsUpdate = true; return; }
    if (this.lcd) this.lcd.update(D, fuel);
    const to = [(D.rpm || 0) * this.red / 1000 / this.k, v / this.max, fuel ?? 1]; for (let i = 0; i < this.n.length; i++) { this.a[i] += (clamp(to[i], 0, 1.03) - this.a[i]) * Math.min(1, dt * [12, 9, 2][i]); this.n[i].rotation.z = A0 + (A1 - A0) * this.a[i]; } }
  dispose() {
    this.g.removeFromParent();
    for (const geometry of new Set(this.g.children.map(o => o.geometry))) geometry.dispose();
    for (const m of this.mats) m.dispose();
    this.lcd?.map.dispose(); this.tx?.dispose(); // общие текстуры шкал остаются в pics
  }
}
// зеркало под крышей, если у модели его нет: корпус и стекло, в которое смотрит камера зеркал
function rear(cv, s) { if (cv.mir.some(q => q[0] === 12) || !s.sw) return; cv.root.updateMatrixWorld(true); const M = cv.body.matrixWorld, I = _m.copy(M).invert(), R = new T.Raycaster(), e = s.eye || [-.37, 1.1, .1], f = FIT[cv.id] || {}; let y = f.my, z = f.mz; const gl = cv.shell.find(o => o.material === cv.gm); if (y === undefined && gl) for (y = s.h - .12; y > e[1] - .05; y -= .02) { const a = new T.Vector3(.02, y, e[2]).applyMatrix4(M); R.set(a, new T.Vector3(0, 0, -1).transformDirection(M)); R.far = 2; const h = R.intersectObjects([gl, cv.shell[0]], false)[0]; if (h && h.object === gl) { z = _v.copy(h.point).applyMatrix4(I).z + .11; y -= .035; break; } } if (z === undefined) return;
  const P = [], N = [], C = [], A = [], B = [], ix = [], box = (w, h, d, zc, c, r, id) => { const g = new T.BoxGeometry(w, h, d), o = P.length / 3, p = g.attributes.position, n = g.attributes.normal; for (let i = 0; i < p.count; i++) { P.push(p.getX(i), p.getY(i), p.getZ(i) + zc); N.push(n.getX(i), n.getY(i), n.getZ(i)); C.push(c, c, c, 1); A.push(r, 0); B.push(0, id); } for (let i = 0; i < g.index.count; i++) ix.push(g.index.getX(i) + o); }; box(.235, .068, .03, 0, .02, .5, 0); box(.03, .03, .1, -.055, .02, .5, 0); box(.219, .054, .002, .0158, .25, .1, 12);
  const g = new T.BufferGeometry(); for (const [k, a, q] of [['position', P, 3], ['normal', N, 3], ['color', C, 4], ['uv2', A, 2], ['uv3', B, 2]]) g.setAttribute(k, new T.Float32BufferAttribute(a, q)); g.setIndex(ix); const m = paintMat(null), u = m.userData.u; for (const k in u) if (cv.u[k]) u[k] = cv.u[k]; const o = new T.Mesh(g, m); o.position.set(0, y, z); o.rotation.set(-.06, -.28 * Math.sign(-e[0] || 1), 0, 'YXZ'); cv.body.add(o); cv.mir = [...cv.mir, [12, [0, y, z]]]; return o; }

export function cabin(cv, on, D, spec, fuel, dt) { let c = cv.cabin; if (!c) { if (!on || !cv.s.sw || !cv.part.steer) return; c = cv.cabin = { d: new Dash(cv, spec), r: rear(cv, spec) }; } if (c.on !== on) { c.on = on; c.d.g.visible = on; if (c.r) c.r.visible = on; } if (on) c.d.tick(D, fuel, dt); }
