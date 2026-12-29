// Салон машин: осмотр со всех сторон, покупка за игровые или настоящие деньги, оплата переводом с чеком и «Мои покупки».
// Дополняет интерфейс игры; цены, заказы и выдачу решает только сервер.
import { CARS } from './cars.js'; import { GEAR } from './gear.js'; import { clamp } from './world.js'; import { isPlate } from './plates.js';

export function install(UI, { I, $, esc, tjs, money, nid }) {
  const P = UI.prototype, car = id => CARS.find(q => q.id === id) || CARS[0], title = i => P.nameOf(i), cost = (S, c) => S.tjs && S.tjs[c.id];
  const num = v => Math.round(v).toLocaleString('ru-RU'), date = t => new Date(t).toLocaleDateString('ru', { day: 'numeric', month: 'short' });
  P.carTitle = c => esc((c.id === 'cls63' ? 'CLS 63 AMG' : c.name).toUpperCase());
  const VIEWS = [['34', 'Снаружи', -2.5, .2], ['front', 'Спереди', 0, .1], ['side', 'Сбоку', -Math.PI / 2, .08], ['back', 'Сзади', Math.PI, .14], ['top', 'Сверху', -Math.PI / 2, 1.45], ['in', 'За рулём', 0, -.12]];
  const specs = c => { const G = GEAR[c.id], hp = Math.round(c.power * 1.36); return [['Макс. скорость', `${c.top} км/ч`], ['Двигатель', G.cyl ? `${G.cyl} цил., ${hp} л. с.` : `электро, ${hp} л. с.`], ['Коробка', G.box === 'e' ? 'без передач' : `${G.box === 'a' ? 'автомат' : 'механика'}, ${G.g.length} ст.`], ['Привод', ['передний', 'задний', 'полный'][c.rear]]]; };

  // кнопки покупки: одни и те же в гараже и в салоне
  P.clsAvailable = function (id) {
    const S = this.a.save;
    return id === 'cls63' && S.clsUntil === 0 && !S.cars.includes(id);
  };
  P.trialTime = function () {
    const min = Math.ceil(this.a.clsLeft() / 60000);
    return min >= 60 ? `${Math.floor(min / 60)} ч ${min % 60} мин` : `${min} мин`;
  };
  P.trialClock = function () { return `<span class="num" data-cls-time>${this.trialTime()}</span>`; };
  P.buyButtons = function (id) {
    const S = this.a.save, c = car(id), r = S.sale && cost(S, c);
    if (this.clsAvailable(id)) return `<button class="btn cls-trial">Бесплатно на 24 ч</button><button class="btn a gbuy"><span>Купить навсегда<small>${num(c.price)} игровых сомони</small></span></button>`;
    if (c.price === 0) return '<button class="btn a gbuy">Забрать бесплатно</button>';
    return `<button class="btn a gbuy"><span>Купить за игровые деньги<small>${num(c.price)} игровых</small></span></button>${r ? `<button class="btn rbuy"><span>Купить за настоящие деньги<small>${tjs(r)}</small></span></button>` : ''}`;
  };
  P.bindBuy = function (root, id) { this.tap(root, { '.cls-trial': () => this.tryCLS(), '.gbuy': () => this.buyGame(id), '.rbuy': e => this.buyReal(id, e) }); };
  P.buyReal = async function (id, b) { b.disabled = true; const r = await this.a.ask('order', { id }); b.disabled = false; if (r) this.payWin(r.order, r.pay); };

  // оплата: перевод на карту и чек. Других способов нет, поэтому и не показываются
  P.payWin = function (o, pay) {
    const a = this.a, plt = isPlate(o.item), coin = /^coin/.test(o.item), S = a.save, card = pay ? pay.card.replace(/(.{4})(?=.)/g, '$1 ') : '', sent = o.status === 'check', can = ['wait', 'check', 'reject'].includes(o.status) && pay;
    const head = `<div class="card po"><span>${esc(title(o.item))} · заказ ${esc(o.order)}</span><b class="num">${tjs(o.price)}</b><i class="os ${o.status}">${esc(o.title)}</i></div>`;
    const details = can && !sent ? `<div class="myid card"><b class="num">${esc(card)}</b><button class="btn" data-k="copy">Скопировать</button></div><p class="note">${[pay.holder, pay.bank].filter(Boolean).map(esc).join(' · ')}<br>Если банк даёт написать комментарий, укажите <b>${esc(o.order)}</b>.</p>` : '';
    const how = sent ? '<p class="note">Чек отправлен. Перевод проверят в банке и ' + (coin ? 'деньги зачислят на ваш игровой счёт.' : plt ? 'поставят номер на вашу машину. До решения он закреплён за вами.' : 'выдадут машину — она сама появится в гараже.') + ' Можно играть дальше.</p>'
      : `${o.status === 'reject' ? `<p class="note bad">Причина: ${esc(o.why)}</p>` : ''}<p class="note">1. Переведите <b>точно ${tjs(o.price)}</b> на эту карту.</p><p class="note">2. Приложите чек — снимок экрана из приложения банка. ${coin ? 'Игровые сомони зачислят, когда перевод найдётся в банке.' : plt ? 'Номер выдадут, когда деньги найдутся в банке; до чека он ждёт вас сутки.' : 'Машину выдадут, когда деньги найдутся в банке.'} Если вам нет 18 лет, сначала спросите родителей.</p>${S.google || S.login ? '' : '<p class="note warn2">Аккаунт гостевой: если потеряете телефон, покупка останется на нём. Лучше сначала сохранить аккаунт в профиле.</p>'}`;
    const w = this.win('Оплата переводом', `<div class="bd pay"><div>${head}${details}</div><div>${how}${can ? `<input type="file" accept="image/*" hidden><button class="btn ${sent ? '' : 'a'}" data-k="file">${sent ? 'Отправить другой чек' : 'Приложить чек'}</button>` : ''}<div class="two">${o.status === 'wait' ? '<button class="btn" data-k="drop">Отменить заказ</button>' : ''}<button class="btn" data-k="list">Мои покупки</button></div></div></div>`);
    const inp = $('input[type=file]', w); inp && inp.addEventListener('change', () => inp.files[0] && this.sendReceipt(o, pay, inp.files[0], $('[data-k=file]', w)));
    this.tap(w, { '[data-k=file]': () => inp.click(), '[data-k=list]': () => this.purchases(), '[data-k=drop]': async e => { if (!e.dataset.sure) { e.dataset.sure = 1; e.textContent = 'Точно отменить?'; return; } const r = await a.ask('drop', { order: o.order }); if (r) this.payWin(r.order, pay); },
      '[data-k=copy]': async e => { let ok = 0; try { await navigator.clipboard.writeText(pay.card); ok = 1; } catch { const q = document.createRange(), s = getSelection(); q.selectNodeContents($('.myid b', w)); s.removeAllRanges(); s.addRange(q); } e.textContent = ok ? 'Скопировано' : 'Номер выделен'; } });
  };
  P.sendReceipt = async function (o, pay, file, b) {
    const a = this.a, was = b.textContent; b.disabled = true; b.textContent = 'Отправляю…';
    try {
      let img; try { img = await createImageBitmap(file); } catch { throw new Error('Не получилось открыть картинку. Сделайте снимок экрана и выберите его'); }
      const k = Math.min(1, 1600 / Math.max(img.width, img.height)), cv = document.createElement('canvas'); cv.width = Math.round(img.width * k); cv.height = Math.round(img.height * k); cv.getContext('2d').drawImage(img, 0, 0, cv.width, cv.height);
      const blob = await new Promise(q => cv.toBlob(q, 'image/jpeg', .85)); let j;
      try { j = await (await fetch(location.pathname.replace(/[^/]*$/, '') + 'api/receipt', { method: 'POST', headers: { 'X-Auth': a.net.key(), 'X-Order': o.order, 'Content-Type': 'image/jpeg' }, body: blob })).json(); } catch { throw new Error('Нет связи. Заказ сохранён — отправьте чек ещё раз'); }
      if (!j.ok) throw new Error(j.error); if (b.isConnected) this.payWin(j.order, pay); else this.toast('Чек отправлен', 'Ждите проверки');
    } catch (e) { b.disabled = false; b.textContent = was; this.toast('Чек не отправлен', e.message); }
  };
  // всё, что куплено: название, дата, цена, валюта, состояние и номер операции
  P.purchases = async function () {
    const a = this.a, r = await a.ask('orders'); if (!r) return; const row = (t, p, s, x = '') => `<div class="card rm pu"><span><b>${esc(t)}</b><small class="muted">${s}</small></span><span class="pr"><b class="num">${p}</b>${x}</span></div>`, st = (c, t) => `<i class="os ${c}">${t}</i>`;
    const L = [...r.orders.map(o => [o.at, row(title(o.item), tjs(o.price), `${date(o.at)} · настоящие деньги · ${esc(o.order)}${o.why && o.status === 'reject' ? '<br>' + esc(o.why) : ''}`, ['wait', 'check', 'reject'].includes(o.status) ? `${st(o.status, esc(o.title))}<button class="btn" data-o="${esc(o.order)}">Открыть</button>` : st(o.status, esc(o.title)))]),
      ...r.bought.map(g => [g.at, row(title(g.item), money(g.price), `${date(g.at)} · игровые деньги${g.o ? ' · ' + esc(g.o) : ''}`, st('done', 'Получено'))]), ...r.gifts.filter(g => !r.orders.some(o => o.order === g.order)).map(g => [g.at, row(title(g.item), tjs(g.price), `${date(g.at)} · настоящие деньги · ${esc(g.order)}`, st(g.back ? 'refund' : 'done', g.back ? 'Возврат' : 'Получено'))])].sort((p, q) => q[0] - p[0]).map(q => q[1]), own = Object.entries(r.own).map(([i, n]) => `${esc(title(i))}: ${esc(n)}`);
    const w = this.win('Мои покупки', `<div class="bd">${L.join('') || '<p class="note">Покупок пока нет.</p>'}<button class="btn" data-k="back" style="width:100%;margin-top:10px">Восстановить покупки</button><p class="note" role="status" id="rst"></p>${own.length ? `<p class="note" style="margin-top:12px">Номера владения<br>${own.join('<br>')}</p>` : ''}<p class="note" style="margin-top:12px">${r.support ? `Вопросы по оплате и возврату: <b>${esc(r.support)}</b>. ` : ''}Назовите номер операции и ваш ID ${nid(a.save.num || '')}. <button class="lnk" data-k="help">Написать в поддержку</button></p></div>`);
    this.tap(w, { '[data-o]': e => this.payWin(r.orders.find(o => o.order === e.dataset.o), r.pay), '[data-k=help]': () => this.help(null, 'pay'), '[data-k=back]': async e => { e.disabled = true; const q = await a.ask('restore'); e.disabled = false; if (!q || !w.isConnected) return; $('#rst', w).textContent = q.back.length ? `Возвращено: ${q.back.map(title).join(', ')}.` : `Всё купленное уже у вас.${q.wait ? ` Ждут проверки перевода: ${q.wait}.` : ''}`; } });
  };

  // ---- осмотр
  P.salon = function (id, view = '34') {
    const a = this.a, v = VIEWS.find(q => q[0] === view); if (this.at !== 'garage' && this.at !== 'shop') this.at = 'shop'; if (this.at === 'garage') this.gsel = id; else this.csel = id;
    if (!a.show) { a.show = { id, yaw: v[2], pitch: v[3], zoom: 1, view, open: {} }; this.fillWas = a.fill.position.clone(); }
    this.m.className = 'scr on salon'; this.salonDraw();
    if (a.spec.id !== id && this.gset !== id) { this.gset = id; a.setCar(id).finally(() => { this.gset = 0; }).then(() => { a.place(...a.st); if (a.show) this.salonDraw(); }); }
  };
  P.salonOff = function () {
    const a = this.a, s = a.show; if (!s) return; a.show = null; this.m.classList.remove('salon'); for (const k in s.open) a.cv.open(k, 0); if (this.fillWas) a.fill.position.copy(this.fillWas); a.cam.near = .12; a.cam.updateProjectionMatrix();
  };
  P.salonDraw = function () {
    const a = this.a, S = a.save, s = a.show, c = car(s.id), has = S.cars.includes(c.id), here = a.spec.id === c.id, cv = a.cv;
    const parts = here ? [['doors', 'Двери', ['dl', 'dr', 'rdl', 'rdr']], ['hood', 'Капот', ['hood']], ['trunk', 'Багажник', ['trunk']]]
      .map(([k, t, L]) => [k, t, L.filter(q => cv.has(q))]).filter(q => q[2].length) : [];
    this.m.innerHTML = `<div class="pad" aria-label="Проведите, чтобы повернуть; двумя пальцами — приблизить"></div>
      <div class="top"><button class="chip bk">${I('l')}Назад</button><span class="chip num">${I('wal')}${money(S.money)}</span></div>
      <div class="car"><div class="hx">«${this.carTitle(c)}»</div><p class="cn">${esc(c.kind)}</p></div>
      <div class="info card">${specs(c).map(([k, v]) => `<div><span>${k}</span><b class="num">${v}</b></div>`).join('')}<small>${c.id === 'cls63' && S.clsUntil > 0 ? 'Пробная поездка · ' + this.trialClock() : 'Характеристики игровые'}</small></div>
      <div class="deal">${has ? '<button class="btn a use">Выбрать эту машину</button>' : this.buyButtons(c.id)}</div>
      <div class="bar"><div>${VIEWS.map(([k, t]) => `<button data-v="${k}" class="${s.view === k ? 'on' : ''}">${t}</button>`).join('')}</div>${parts.length ? `<div>${parts.map(([k, t, L]) => `<button data-o="${L.join(' ')}" class="${L.some(q => s.open[q]) ? 'on' : ''}">${t}</button>`).join('')}</div>` : ''}</div>`;
    this.tap(this.m, { '.bk': () => this.at === 'shop' ? this.store('cars', c.id) : this.garage(c.id), '.use': () => { a.pickCar(c.id); this.home(); },
      '[data-v]': e => { const v = VIEWS.find(q => q[0] === e.dataset.v); Object.assign(s, { view: v[0], yaw: v[2], pitch: v[3], zoom: 1 }); this.m.querySelectorAll('[data-v]').forEach(q => q.classList.toggle('on', q === e)); },
      '[data-o]': e => { const on = !e.classList.contains('on'); e.classList.toggle('on', on); for (const k of e.dataset.o.split(' ')) { s.open[k] = on; cv.open(k, on ? 1 : 0); } } });
    this.bindBuy(this.m, c.id); this.salonPad($('.pad', this.m));
  };
  // палец поворачивает, два пальца и колесо мыши приближают
  P.salonPad = function (el) {
    const a = this.a, pts = new Map(), gap = () => { const [p, q] = [...pts.values()]; return Math.hypot(p[0] - q[0], p[1] - q[1]); };
    const zoom = k => { const s = a.show; if (s) s.zoom = clamp(s.zoom * k, .55, 1.35); };
    el.addEventListener('pointerdown', e => { el.setPointerCapture(e.pointerId); pts.set(e.pointerId, a.inp.xy(e)); e.preventDefault(); });
    el.addEventListener('pointermove', e => {
      const s = a.show, p = pts.get(e.pointerId); if (!p || !s) return; const q = a.inp.xy(e), was = pts.size === 2 ? gap() : 0; pts.set(e.pointerId, q);
      if (pts.size === 2) { const now = gap(); if (now > 4) zoom(was / now); return; }
      const inside = s.view === 'in'; s.yaw += (q[0] - p[0]) / 120 * (inside ? 1 : -1); s.pitch = clamp(s.pitch + (q[1] - p[1]) / 220, inside ? -.6 : .02, inside ? .5 : 1.45);
      if (!inside && s.view) { s.view = ''; this.m.querySelectorAll('[data-v]').forEach(b => b.classList.remove('on')); }
    });
    for (const n of ['pointerup', 'pointercancel', 'lostpointercapture']) el.addEventListener(n, e => pts.delete(e.pointerId));
    el.addEventListener('wheel', e => { zoom(e.deltaY > 0 ? 1.08 : .92); e.preventDefault(); }, { passive: false });
  };
  // после закрытия окна кнопки должны сразу показывать, что машина уже ваша
  const close = P.close; P.close = function () { close.apply(this); if (this.a.show) this.salonDraw(); };
}
