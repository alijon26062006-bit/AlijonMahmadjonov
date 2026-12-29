// Гараж: только свои машины. Состояние, бак и повреждения у каждой свои; обслуживание, краску и улучшения считает сервер.
import { fixCost } from './skill.js'; import { CARS, PAINTS } from './cars.js'; import { clamp } from './world.js'; import { tuned, TOP, TANK } from './econ.js';
export function install(UI, { I, $, esc, money, nid }) {
  const P = UI.prototype;
  P.condOf = function (id) { const S = this.a.save; return id === S.car ? [S.fuel, S.dmg] : (S.cond || {})[id] || [1, 0]; };
  P.meter = (n, v, t, c = '') => `<div class="mr1 ${c}"><span>${n}</span><b class="num">${t}</b><i style="--v:${clamp(v, .02, 1) * 100}%"></i></div>`;
  // три полосы хода — одни и те же в гараже и в магазине
  P.ride3 = function (c) { return this.meter('Скорость', (c.top - 120) / 160, `${Math.round(c.top)} км/ч`) + this.meter('Разгон', c.power / c.mass * 4.4, `${Math.round(c.power * 1.36)} л. с.`) + this.meter('Дорога', (c.grip - .8) / .5, c.grip >= 1.18 ? 'отлично' : c.grip >= 1.08 ? 'хорошо' : 'скользит'); };
  P.showCar = function (id) { const a = this.a; if (a.spec.id === id || this.gset === id) return; this.gset = id; a.setCar(id).finally(() => { if (this.gset === id) this.gset = 0; }).then(() => { if (a.state === 'menu') a.place(...a.st); }); };
  P.garage = function (id) {
    const a = this.a, S = a.save; if (a.state !== 'menu') return; if (id && !S.cars.includes(id)) return this.store('cars', id); this.salonOff(); a.dress = 0; const sel = this.gsel = id || (S.cars.includes(this.gsel) && this.at === 'garage' ? this.gsel : S.car), c0 = CARS.find(q => q.id === sel), U = (S.up || {})[sel] || [0, 0, 0], c = tuned(c0, U), [f, d] = this.condOf(sel), up = U[0] + U[1] + U[2], cost = Math.ceil((1 - f) * TANK) + fixCost(S, d); this.sh = .23; this.showCar(sel);
    this.page('garage', 'side1', `<div class="top"><button class="chip bk">${I('l')}Лобби</button><span class="chips"><button class="chip cls-view" aria-haspopup="dialog" aria-label="Посмотреть Mercedes AMG CLS в 3D"><span>Mercedes </span>CLS <b>3D</b></button><button class="chip my">Мои покупки</button><button class="chip num bal">${I('wal')}${money(S.money)}</button></span></div>
      <div class="car"><div class="hx">«${esc(c.name.toUpperCase())}»</div><p class="cn">${esc(c.kind)}</p><button class="gnb" aria-label="Номер машины"></button></div>
      <div class="gar"><div class="paints">${PAINTS.map(([n, h], i) => `<button data-p="${i}" aria-label="${n}" class="${a.paintOf(sel) === i ? 'on' : ''}" style="background:${h}"></button>`).join('')}</div><div class="gb3"><button class="btn see">${I('eye')}Осмотр 360°</button><button class="btn sin">${I('man')}За рулём</button><button class="btn tn">${I('fix')}Улучшить</button></div></div>
      <div class="side"><div class="list keepy">${S.cars.map(i => { const q = CARS.find(k => k.id === i), [, w] = this.condOf(i); return `<button data-c="${i}" class="${i === sel ? 'on' : ''}"><span>${esc(q.name)}<small>${esc(q.kind)} · ${Math.round(tuned(q, (S.up || {})[i]).top)} км/ч</small></span><b class="num">${i === S.car ? 'выбрана' : w > .01 ? `повреждена ${Math.round(w * 100)}%` : ''}</b></button>`; }).join('')}<button class="more1">${I('plus')}<span>Купить ещё машину<small>В магазине ${CARS.length - S.cars.length}</small></span></button></div>
      <div class="card spc">${this.ride3(c)}${this.meter('Кузов', 1 - d, d > .01 ? `повреждён ${Math.round(d * 100)}%` : 'целый', d > .4 ? 'bad' : '')}${this.meter('Бензин', f, `${Math.round(f * 100)}%`, f < .15 ? 'bad' : '')}${this.meter('Улучшения', up / (TOP * 3), `${up} из ${TOP * 3}`)}</div>
      ${cost ? `<button class="btn srv">${I('fuel')}Заправить и починить · ${money(cost)}</button>` : ''}<div class="two"><button class="btn use" ${sel === S.car ? 'disabled' : ''}>${sel === S.car ? 'Выбрана' : 'Выбрать'}</button><button class="btn a out">Выехать</button></div></div>`, () => this.garage(this.gsel));
    this.tap(this.m, { '.bk': () => this.home(), '.cls-view': () => this.clsView(), '.my': () => this.purchases(), '.bal': () => this.wallet(), '[data-c]': e => this.garage(e.dataset.c), '.more1': () => this.store('cars'), '[data-p]': e => { a.repaint(+e.dataset.p, sel); this.garage(sel); }, '.see': () => this.salon(sel), '.sin': () => this.salon(sel, 'in'), '.tn': () => this.tune(sel), '.srv': e => this.serve(sel, cost, e), '.use': () => { a.pickCar(sel); this.garage(sel); }, '.out': () => this.driveOut(sel) }); this.plateChip(); const q = $('.list .on', this.m); q && q.scrollIntoView({ block: 'nearest' });
  };
  // Выставочная модель загружается только по запросу. Закрытие окна удаляет iframe.
  P.clsView = function () {
    const title = 'Mercedes AMG CLS', offline = navigator.onLine === false;
    const body = offline
      ? '<div class="bd"><p class="note" role="status">Для просмотра машины в 3D подключитесь к интернету.</p><button class="btn retry">Повторить</button></div>'
      : `<iframe title="${title} | Quartz Creative" src="https://sketchfab.com/models/88b9a904632e42d18254aa6bf5f43344/embed?autostart=1&amp;dnt=1" allow="autoplay; fullscreen; xr-spatial-tracking" allowfullscreen referrerpolicy="strict-origin"></iframe>`;
    const w = this.win(`${title} <small>Lionsharp Studios</small>`, body, offline ? 'n cls-viewer' : 'w cls-viewer');
    w.setAttribute('role', 'dialog');
    w.setAttribute('aria-label', title);
    if (offline) this.tap(w, { '.retry': () => this.clsView() });
    $('.cl', w).focus({ preventScroll: true });
  };
  P.serve = async function (id, cost, b) { const a = this.a, S = a.save, was = S.car; if (S.money < cost) return this.short('Обслуживание', cost); b.disabled = true; if (id !== was) await a.pickCar(id); const r = await a.ask('serve', a.worn()); if (r) { S.fuel = 1; S.dmg = 0; S.hurt = null; a.d.dmg = 0; a.d.hurt = null; a.cv.mend(); a.store(); a.snd.coin(); } if (id !== was) a.pickCar(was); this.garage(id); if (r) this.toast('Машина готова', '−' + money(r.pay)); };
  P.driveOut = async function (id) { const a = this.a; if (a.save.car !== id) await a.pickCar(id); if (!['drive', 'taxi'].includes(this.mode)) this.mode = 'drive'; await this.start(); };
  // денег не хватило: сколько ещё нужно и где их взять прямо сейчас
  P.short = function (what, price) {
    const a = this.a, S = a.save, w = this.win('Не хватает денег', `<div class="bd"><p class="note">${esc(what)}: ${money(price)}. У вас ${money(S.money)}, не хватает <b>${money(price - S.money)}</b>.</p><div class="tiles w2x" style="margin-top:12px">${this.tile('taxi', 'Такси', S.nolic ? 'нужны права' : 'плата за каждую поездку', 'taxi')}${this.tile('flag', 'Гонка', 'приз за место', 'race')}${this.tile('book', 'История', 'награда за серию', 'story')}${this.tile('test', 'Экзамены', S.pdd && S.yard ? 'уже сданы' : 'награда за сдачу', 'test')}</div>${S.sale && S.coin ? '<button class="btn" data-k="coins" style="width:100%;margin-top:9px">Купить игровые сомони</button>' : ''}</div>`, 'n');
    this.tap(w, { '[data-k]': e => { const k = e.dataset.k; if (k === 'coins') { this.close(); return this.store('coins'); } if (k === 'taxi') { if (S.nolic) return this.center(); this.close(); this.mode = 'taxi'; return this.start(); } ({ race: () => this.race(), story: () => this.story(), test: () => this.center() })[k](); } });
  };
}
