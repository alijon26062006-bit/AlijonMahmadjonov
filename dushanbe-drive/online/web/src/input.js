// Управление: клавиатура, геймпад и экран. Круглый руль крутят пальцем за обод; вместо него в настройках есть стрелки и наклон телефона.
import { clamp } from './world.js';
class Key { // нажимная кнопка
  constructor(inp, el, n, f) { this.i = inp; this.el = el; this.n = n; this.f = f; this.ids = new Set(); el.addEventListener('pointerdown', e => { this.ids.add(e.pointerId); try { el.setPointerCapture(e.pointerId); } catch { /* палец уже убрали */ } this.down(e); e.preventDefault(); }); el.addEventListener('pointermove', e => this.ids.has(e.pointerId) && this.move(e)); for (const q of ['pointerup', 'pointercancel', 'lostpointercapture']) el.addEventListener(q, e => { if (this.ids.delete(e.pointerId) && !this.ids.size) this.up(); }); }
  down() { this.set(1); } move() {} up() { this.set(0); }
  set(v) { this.i.t[this.n] = v; this.el.classList.toggle('on', !!v); this.f && this.f(v); }
  off() { if (!this.ids.size) return; this.ids.clear(); this.up(); }
}
class Arrow extends Key { // стрелка руля: палец можно вести в сторону
  constructor(inp, el, n, k) { super(inp, el, n); this.k = k; }
  down(e) { this.x0 = this.i.xy(e)[0]; this.i.t.an = null; this.set(1); } up() { this.i.t.an = null; this.set(0); }
  move(e) { const d = this.i.xy(e)[0] - this.x0; if (this.i.t.an !== null || Math.abs(d) > 12) this.i.t.an = clamp(this.k - d / 60, -1, 1); }
}
const TURN = 2.27; // круглый руль: от прямо до упора 130° — столько большой палец проходит без перехвата
class Wheel extends Key { // круглый руль: палец ведёт обод, куда повернули — туда сразу и колёса
  constructor(inp, el) { super(inp, el, 'wheel'); this.m = el.firstElementChild; this.ang = 0; this.id = null; inp.wh = this; }
  get lim() { return TURN / (this.i.a.save.set.sens || 1); }
  at(e) { const r = this.el.getBoundingClientRect(), c = this.i.xy({ clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }), q = this.i.xy(e); this.R = r.width / 2; return [q[0] - c[0], q[1] - c[1]]; }
  down(e) { if (this.ids.size > 1) return; this.id = e.pointerId; this.p = this.at(e); this.el.classList.add('on'); this.put(); }
  move(e) { if (e.pointerId !== this.id) return; const q = this.at(e), p = this.p, r = Math.hypot(...p) * Math.hypot(...q), m = this.R * this.R * .2, x = p[0] * q[1] - p[1] * q[0]; this.ang = clamp(this.ang - (r > m ? Math.atan2(x, p[0] * q[0] + p[1] * q[1]) : x / m), -this.lim, this.lim); this.p = q; this.put(); } // у самой середины угол скачет: там считаем по ходу пальца
  put() { const f = this.ang / this.lim; this.i.t.an = Math.sign(f) * Math.pow(Math.abs(f), 1.15) / (this.i.a.save.set.sens || 1); }
  up() { this.id = null; this.i.t.an = null; this.el.classList.remove('on'); }
  show(s) { if (this.id === null) this.ang = Math.sign(s) * Math.pow(Math.abs(s), 1 / 1.15) * this.lim; const d = Math.round(this.ang * -573) / 10; if (d !== this.d) { this.d = d; this.m.style.transform = `rotate(${d}deg)`; } } // отпустили — руль сам возвращается; клавиши и наклон его тоже крутят
}
class Stick extends Key { // джойстик пешехода
  down(e) { this.move(e); } up() { this.i.j = [0, 0]; this.el.firstElementChild.style.transform = ''; }
  move(e) { const r = this.el.getBoundingClientRect(), c = this.i.xy({ clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }), q = this.i.xy(e), x = q[0] - c[0], y = q[1] - c[1], k = 1 / Math.max(44, Math.hypot(x, y)), K = 44 * k; this.i.j = [x * k, y * k]; this.el.firstElementChild.style.transform = `translate(${x * K}px, ${y * K}px)`; }
}
export class Input {
  constructor(app) { this.a = app; this.keys = []; this.k = {}; this.o = { steer: 0, gas: 0, brake: 0, hand: 0, boost: 0 }; this.t = { l: 0, r: 0, gas: 0, brake: 0, hand: 0, boost: 0, an: null }; this.j = [0, 0]; this.on = {}; this.look = [0, 0]; const M = { ArrowLeft: 'l', KeyA: 'l', ArrowRight: 'r', KeyD: 'r', ArrowUp: 'u', KeyW: 'u', ArrowDown: 'd', KeyS: 'd', Space: 'sp', ShiftLeft: 'sh', ShiftRight: 'sh', KeyJ: 'cl' };
    addEventListener('keydown', e => { if (e.target.tagName === 'INPUT') return; if (M[e.code]) { this.k[M[e.code]] = 1; e.preventDefault(); } if (!e.repeat) this.on[e.code]?.(); }); addEventListener('keyup', e => { if (M[e.code]) this.k[M[e.code]] = 0; this.on['up' + e.code]?.(); }); addEventListener('blur', () => this.free()); addEventListener('pointerdown', e => { if (e.isPrimary && e.pointerType === 'touch') this.let(); }, true); // первый палец на пустом экране: всё, что числится нажатым, — забытое
    const c = app.canvas; let id = null, p = null; c.addEventListener('pointerdown', e => { id = e.pointerId; p = this.xy(e); c.setPointerCapture(id); }); c.addEventListener('pointermove', e => { if (e.pointerId !== id) return; const q = this.xy(e); this.look[0] += q[0] - p[0]; this.look[1] += q[1] - p[1]; this.lookT = performance.now(); p = q; }); for (const n of ['pointerup', 'pointercancel']) c.addEventListener(n, e => { if (e.pointerId === id) id = null; }); }
  xy(e) { return this.a.rot ? [e.clientY, innerWidth - e.clientX] : [e.clientX, e.clientY]; } free() { this.let(); this.k = {}; Object.assign(this.t, { l: 0, r: 0, gas: 0, brake: 0, hand: 0, boost: 0, an: null }); this.j = [0, 0]; }
  // кнопки экрана: каждая сама знает, какие пальцы на ней, и умеет отпуститься
  add(k) { this.keys = this.keys.filter(q => q.el.isConnected); this.keys.push(k); }
  hold(el, n, f) { this.add(new Key(this, el, n, f)); } steer(l, r) { this.add(new Arrow(this, l, 'l', 1)); this.add(new Arrow(this, r, 'r', -1)); } joy(el) { this.add(new Stick(this, el)); }
  wheel(el) { this.add(new Wheel(this, el)); }
  let() { for (const k of this.keys) k.off(); }
  // руль наклоном телефона: куда смотрит небо в плоскости экрана. Возвращает −1…1 или null
  async tiltOn(on) { if (!on) { this.tl = null; if (this.mo) removeEventListener('devicemotion', this.mo); this.mo = null; return true; } const E = window.DeviceMotionEvent; if (!E) return false; if (E.requestPermission) { try { if (await E.requestPermission() !== 'granted') return false; } catch { return false; } } if (this.mo) return true; const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) ? -1 : 1; this.mo = e => { const g = e.accelerationIncludingGravity; if (!g || g.x === null) return; const x = g.x * ios, y = g.y * ios, o = this.a.rot ? 90 : (screen.orientation ? screen.orientation.angle : window.orientation || 0), [u, r] = o === 90 ? [x, -y] : o === 270 || o === -90 ? [-x, y] : o === 180 ? [-y, -x] : [y, x]; if (Math.hypot(u, r) < 2.5) return; const f = Math.atan2(-r, u), k = Math.sign(f) * Math.max(0, Math.abs(f) - .035) / .52; this.tl = clamp((this.tl || 0) * .6 - clamp(k, -1, 1) * .4, -1, 1); }; addEventListener('devicemotion', this.mo); return true; }
  pad() { return (navigator.getGamepads?.() || []).find?.(x => x && x.axes.length > 1); }
  read(dt, sens = 1) { const o = this.o, k = this.k, t = this.t, p = this.pad(); let an = t.an ?? (this.tl !== undefined && this.tl !== null && !t.l && !t.r && !k.l && !k.r ? this.tl : null), s = (k.l || t.l ? 1 : 0) - (k.r || t.r ? 1 : 0), g = k.u || t.gas ? 1 : 0, b = k.d || t.brake ? 1 : 0, h = k.sp || t.hand ? 1 : 0, n = k.sh || t.boost ? 1 : 0; if (p) { const x = p.axes[0]; if (Math.abs(x) > .08) an = -Math.sign(x) * Math.pow(Math.abs(x), 1.4); g = Math.max(g, p.buttons[7]?.value || 0); b = Math.max(b, p.buttons[6]?.value || 0); h = h || p.buttons[0]?.pressed ? 1 : 0; n = n || p.buttons[1]?.pressed ? 1 : 0; } if (an !== null) o.steer = clamp(an * sens, -1, 1); else { const v = (s ? 6.5 - 3 * clamp((this.a.d?.speed || 0) / 30, 0, 1) : 6) * sens; o.steer += clamp(s - o.steer, -dt * v, dt * v); } o.fast = an !== null ? 1 : 0; if (this.wh?.el.isConnected) this.wh.show(o.steer); o.gas = g; o.brake = b; o.hand = h; o.boost = n; const cl = k.cl || t.clutch || (p && p.buttons[4]?.pressed) ? 1 : 0; o.clutch = clamp((o.clutch || 0) + clamp(cl - (o.clutch || 0), -dt * 2.6, dt * 9), 0, 1); return o; }
  walk() { const k = this.k, p = this.pad(); let x = (k.r ? 1 : 0) - (k.l ? 1 : 0) + this.j[0], y = (k.d ? 1 : 0) - (k.u ? 1 : 0) + this.j[1]; if (p) { if (Math.abs(p.axes[0]) > .15) x += p.axes[0]; if (Math.abs(p.axes[1]) > .15) y += p.axes[1]; } const d = Math.hypot(x, y); return d > 1 ? [x / d, y / d] : [x, y]; }
}
