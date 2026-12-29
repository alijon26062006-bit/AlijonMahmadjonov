// Мотор, сцепление и коробка. Передаточные числа и обороты — близкие к типичным для таких машин, наш подбор, не паспорт.
import { clamp, mix } from './world.js';
// g — передачи, r — задняя, f — главная пара, red — предел оборотов, cyl — цилиндры, box: 'm' механика, 'a' автомат, 'e' электро; ratio — руль к колёсам, lock — предельный угол колёс, soft — мягкость подвески, snd — [яркость, громкость] выхлопа
export const GEAR = {
  vaz2106: { g: [3.24, 1.98, 1.29, 1], r: 3.34, f: 3.9, red: 6000, idle: 850, cyl: 4, box: 'm', ratio: 16.4, lock: .6, soft: 1.15 }, vaz2107: { g: [3.67, 2.1, 1.36, 1, .82], r: 3.53, f: 3.9, red: 6000, idle: 850, cyl: 4, box: 'm', ratio: 16.4, lock: .6, soft: 1.12 },
  nexia: { g: [3.55, 1.95, 1.28, .89, .71], r: 3.33, f: 3.94, red: 6200, idle: 850, cyl: 4, box: 'm', ratio: 18, lock: .6, soft: 1 }, volga: { g: [3.5, 2.26, 1.45, 1], r: 3.54, f: 4.1, red: 5000, idle: 650, cyl: 4, box: 'm', ratio: 19, lock: .62, soft: 1.45 },
  corolla: { g: [3.55, 1.9, 1.31, .97, .82], r: 3.25, f: 3.72, red: 6200, idle: 800, cyl: 4, box: 'm', ratio: 18, lock: .62, soft: 1.05 }, w124: { g: [3.68, 2.41, 1.44, 1], r: 5.14, f: 3.27, red: 6200, idle: 700, cyl: 6, box: 'a', ratio: 15.3, lock: .7, soft: 1.1 },
  tucson: { g: [4.21, 2.64, 1.8, 1.39, 1, .77], r: 3.39, f: 3.4, red: 6400, idle: 700, cyl: 4, box: 'a', ratio: 15, lock: .62, soft: 1.1 }, e34: { g: [4.2, 2.49, 1.66, 1.24, 1], r: 3.89, f: 3.23, red: 6500, idle: 750, cyl: 6, box: 'm', ratio: 16.4, lock: .66, soft: .9 },
  amarok: { g: [4.71, 3.14, 2.11, 1.67, 1.29, 1, .84, .67], r: 3.3, f: 3.7, red: 4600, idle: 750, cyl: 4, box: 'a', ratio: 16, lock: .6, soft: 1.15 }, tesla: { g: [1], r: 1, f: 9, eff: .92, red: 17900, idle: 0, cyl: 0, box: 'e', ratio: 10.3, lock: .6, soft: .72 },
  w212: { g: [4.38, 2.86, 1.92, 1.37, 1, .82, .73], r: 3.42, f: 2.82, red: 6400, idle: 650, cyl: 8, box: 'a', ratio: 14.5, lock: .68, soft: .85 },
  cls63: { g: [4.38, 2.86, 1.92, 1.37, 1, .82, .73], r: 3.42, f: 2.65, red: 6400, idle: 700, cyl: 8, box: 'a', ratio: 14.2, lock: .65, soft: .79 },
  passat: { g: [3.78, 2.18, 1.43, 1.08, .88], r: 3.45, f: 3.98, red: 6500, idle: 800, cyl: 4, box: 'm', snd: [.9, .85], ratio: 15.8, lock: .62, soft: 1.02 },
  a4: { g: [3.66, 2.1, 1.45, 1.05, .82], r: 4.1, f: 3.9, red: 6500, idle: 750, cyl: 6, box: 'a', snd: [1.1, .95], ratio: 16.2, lock: .62, soft: .95 }, patrol: { g: [4.89, 3.17, 2.03, 1.41, 1, .86, .77], r: 4.04, f: 3.36, red: 6000, idle: 650, cyl: 8, box: 'a', snd: [1.15, 1.15], ratio: 19, lock: .62, soft: 1.3 },
  g463: { g: [4.38, 2.86, 1.92, 1.37, 1, .82, .73], r: 3.42, f: 4.38, red: 6200, idle: 650, cyl: 8, box: 'a', snd: [1.3, 1.2], ratio: 19.5, lock: .56, soft: 1.25 }, rrs: { g: [4.71, 3.14, 2.11, 1.67, 1.29, 1, .84, .67], r: 3.3, f: 3.31, red: 6500, idle: 650, cyl: 8, box: 'a', snd: [.95, 1], ratio: 16.5, lock: .62, soft: 1.12 },
  w222: { g: [4.38, 2.86, 1.92, 1.37, 1, .82, .73], r: 3.42, f: 2.65, red: 6200, idle: 600, cyl: 8, box: 'a', snd: [.6, .6], ratio: 15.5, lock: .7, soft: 1.08 }, x5: { g: [5, 3.2, 2.14, 1.72, 1.31, 1, .82, .64], r: 3.48, f: 3.15, red: 7000, idle: 700, cyl: 8, box: 'a', snd: [1.5, 1.25], ratio: 14.2, lock: .62, soft: .78 } };
const DEF = { ...GEAR.nexia };
const curve = x => clamp(.62 + 1.5 * x - 1.28 * x * x, .2, 1.06); // момент по доле оборотов: горб посередине
// Настройка гидротрансформатора: время смены под тягой, стартовые обороты,
// отклик педали (секунды) и доля оборотов для кикдауна. Игровые значения.
const AUTO = {
  w124: { shift: .38, launch: 2150, response: .105, kick: .79 },
  w212: { shift: .21, launch: 2600, response: .055, kick: .88 },
  cls63: { shift: .16, launch: 2800, response: .05, kick: .89 },
  w222: { shift: .29, launch: 2000, response: .09, kick: .81 },
  g463: { shift: .32, launch: 2350, response: .075, kick: .84 }
};
const smooth = t => t * t * (3 - 2 * t);

export class Box {
  constructor(spec) { this.set(spec); }
  set(spec) { const G = this.G = GEAR[spec.id] || DEF; this.s = spec; this.auto = AUTO[spec.id]; let p = 0; for (let x = .2; x <= 1; x += .02) p = Math.max(p, curve(x) * x); this.Tm = spec.power * 1000 * .92 / (p * G.red * Math.PI / 30); this.reset(); }
  reset(mode) { this.n = this.G.idle; this.gear = mode === 2 ? 0 : 1; this.sh = 0; this.on = true; this.stall = 0; this.ev = []; this.wait = 0; this.c = 1; this.st = this.throttle = this.load = 0; this.change = null; this.limited = false; this.reverse = false; }
  get frac() { return this.n / this.G.red; }
  ratio(g = this.gear) { return g > 0 ? this.G.g[g - 1] * this.G.f : g < 0 ? -this.G.r * this.G.f : 0; }
  rest(mode) { this.reset(mode); }
  automatic(wn, gas, slip) {
    const a = this.auto, G = this.G, rpm = wn * this.ratio();
    if (this.gear <= 0 || this.sh || this.wait || slip >= .5) return;
    let to = this.gear;
    const up = G.red * mix(.37, .965, gas ** 1.5);
    if (rpm > up && to < G.g.length && (gas > .03 || rpm > .97 * G.red)) {
      to++;
    } else if (to > 1 && rpm < G.red * mix(.19, .59, gas ** 2)) {
      // При резком газе пропускаем ступени, но не попадаем на отсечку.
      const max = Math.min(up * .93, G.red * a.kick);
      while (to > 1 && wn * this.ratio(to - 1) < max) {
        to--;
        if (gas < .8) break;
      }
    }
    if (to === this.gear) return;
    const down = to < this.gear, duration = a.shift * (down ? 1.12 : 1);
    this.change = { from: this.n, down, duration };
    this.sh = duration;
    this.wait = duration + .24;
    this.gear = to;
    this.ev.push(down ? 'down' : 'up');
  }
  // Общая фаза для тахометра, тяги и звука. Муфты частично перекрываются.
  converter(dt, lock, gas, wrong) {
    const G = this.G, a = this.auto, shift = this.change;
    const launch = mix(G.idle, a.launch, gas);
    const coupling = clamp(lock / a.launch, 0, 1);
    const target = wrong ? launch : Math.max(lock, launch) + gas * 160 * (1 - coupling);
    this.c = 1;
    this.load = gas;
    if (shift && this.sh) {
      const t = 1 - this.sh / shift.duration;
      const cut = Math.sin(Math.PI * t) ** 2;
      this.c = 1 - .78 * cut;
      this.load = gas * (1 - .94 * cut);
      if (shift.down) this.load += .32 * cut * gas;
      this.n = mix(shift.from, target, smooth(t));
    } else {
      this.change = null;
      this.n += (target - this.n) * (1 - Math.exp(-dt * mix(9, 28, coupling)));
    }
    if (lock > G.red) this.limited = true;
    if (lock < G.red * .975) this.limited = false;
    if (this.limited) this.load = 0;
    return launch;
  }
  // Переключение рукой: с педалью сцепления — только с выжатой.
  want(d, mode, pedal, v) { const N = this.G.g.length, to = clamp(this.gear + d, -1, N); if (to === this.gear) return; if (mode === 2 && this.G.box !== 'e' && pedal < .6) { this.ev.push('grind'); return; } if (to < 0 && v > 1.5 || to > 0 && v < -1.5) { this.ev.push('grind'); return; } this.change = null; this.gear = to; this.sh = mode === 2 ? .06 : .24; this.ev.push(d > 0 ? 'up' : 'down'); }
  // v — скорость вперёд, gas 0..1, pedal — сцепление; возвращает тягу на колёсах, Н
  step(dt, v, gas, mode, pedal, slip, eng, br) {
    const G = this.G, s = this.s, el = G.box === 'e', N = G.g.length; this.sh = Math.max(0, this.sh - dt); this.wait = Math.max(0, this.wait - dt); const wn = Math.abs(v) / s.r * 30 / Math.PI;
    const auto = this.auto && !mode && this.on;
    if (auto) {
      if (this.reverse !== (this.gear < 0)) {
        this.reverse = this.gear < 0;
        this.throttle = 0;
        this.change = null;
        this.sh = this.wait = 0;
      }
      // Одинаковая педаль на телефоне, клавиатуре и геймпаде.
      if (br > .05 && this.gear > 0) gas = this.throttle = 0;
      // Выбор ступени по запросу водителя, момент по открытию дросселя.
      this.automatic(wn, gas, slip);
      const tau = gas > this.throttle ? this.auto.response : .034;
      this.throttle += (gas - this.throttle) * (1 - Math.exp(-dt / tau));
      gas = this.throttle < .01 ? 0 : this.throttle;
    } else {
      this.throttle = gas;
      this.change = null;
      this.limited = false;
    }
    this.load = !auto && this.sh ? gas * .45 : gas;
    if (!auto && !mode && this.gear > 0 && N > 1 && !this.sh && !this.wait) { // автомат: чем сильнее газ, тем выше держим обороты
      const cur = wn * this.ratio(), up = G.red * mix(.42, .955, gas ** 1.5), dn = G.red * mix(.2, .52, gas ** 1.5); if (cur > up && this.gear < N && slip < .5 && (gas > .02 || cur > G.red * .9)) { this.gear++; this.sh = G.box === 'a' ? .14 : .26; this.wait = .45; this.ev.push('up'); } else if (this.gear > 1 && cur < dn && wn * this.ratio(this.gear - 1) < G.red * .88) { this.gear--; this.sh = G.box === 'a' ? .1 : .18; this.wait = .3; this.ev.push('down'); } }
    let c = this.c;
    if (!auto) {
      let target = this.gear === 0 ? 0 : 1;
      if (mode === 2 && !el) target *= 1 - clamp((pedal - .25) / .5, 0, 1);
      if (this.sh > 0) target *= .12;
      c = this.c += clamp(target - c, -dt * 9, dt * (mode === 2 ? 5 : 7));
    }
    const k = Math.abs(this.ratio()), lock = wn * k, wrong = this.gear > 0 && v < -.5 || this.gear < 0 && v > .5; if (!this.on && (mode !== 2 || (pedal > .6 || !this.gear) && gas > .1)) { this.st = (this.st || 0) + dt; if (this.st > (mode === 2 ? .75 : 0)) { this.on = true; this.st = 0; this.ev.push('start'); } } if (!this.on) { this.n = mix(this.n, c > .5 && Math.abs(v) > 3 ? lock : 0, dt * 6); if (c > .6 && Math.abs(v) > 3.5 && !el) { this.on = true; this.ev.push('start'); } return -Math.sign(v) * c * (Math.abs(v) > .2 ? 1 : 0) * this.Tm * .16 * k / s.r; }
    let launch;
    if (auto) {
      launch = this.converter(dt, lock, gas, wrong);
      c = this.c;
    } else {
      const free = G.idle + gas * (G.red * .98 - G.idle); launch = el ? 0 : G.idle + gas * (G.red * .42 - G.idle); const tgt = c > .06 ? mix(free, Math.max(wrong ? launch : lock, launch), clamp(c * 1.6, 0, 1)) : free; this.n += (tgt - this.n) * (1 - Math.exp(-dt * (c > .5 ? 16 : tgt > this.n ? 5.5 : 2.6))); if (el) this.n = lock;
    }
    if (mode === 2 && !el && c > .7 && lock < G.idle * .42 && gas < .22) { this.stall += dt; if (this.stall > .28) { this.on = false; this.stall = 0; this.ev.push('stall'); return 0; } } else this.stall = 0;
    const x = clamp(this.n / G.red, 0, 1.1);
    let T = 0;
    if (gas > .02 && !this.limited && (el || lock <= G.red * 1.01)) {
      const gain = auto ? 1 + .35 * clamp(1 - lock / launch, 0, 1)
        : G.box === 'a' && lock < launch ? 1.35 : 1;
      const t = el ? Math.min(1, .36 / Math.max(.02, x)) * 1.05
        : curve(Math.max(x, G.box === 'a' ? .34 : .25)) * gain;
      T = this.Tm * t * gas * eng;
    }
    if (el) T *= 2.9; // электромотор тянет с нуля
    const eb = c > .3 && lock > G.idle * 1.05 ? this.Tm * (.07 + .17 * clamp(lock / G.red, 0, 1.5)) * (1 - gas) : 0, dir = this.gear < 0 ? -1 : 1; const in1 = 1.05 + .0024 * k * k * (el ? .35 : 1); // часть силы уходит на раскрутку самого мотора и колёс
    return (T * dir * c * (G.eff || .8) / in1 - Math.sign(v) * eb * c) * k / s.r;
  }
}
