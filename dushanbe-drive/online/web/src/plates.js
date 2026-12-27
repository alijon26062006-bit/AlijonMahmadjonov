// Окно «Номер машины»: свои номера, подбор и покупка. Красоту оценивает econ.js, свободен ли номер и сколько он стоит — решает сервер.
import { PLATE, beauty, plateLevel } from './econ.js'; import { plateImg } from './plate.js';
export const isPlate = i => String(i).startsWith('pl:');
export function install(UI, { I, $, esc, tjs, money }) {
  const P = UI.prototype, num = v => Math.round(v).toLocaleString('ru-RU'), TABS = [['my', 'Мои'], ...[4, 3, 2, 1, 0].map(l => [String(l), PLATE[l][0]])];

  P.plates = async function (sel, tab) {
    const a = this.a, S = a.save; if (!a.net.acc || !S.plates || !S.pl) return this.win('Номер машины', '<div class="bd"><p class="note">Нет связи с сервером. Номера хранятся на сервере, чтобы у двух игроков не было одинаковых.</p></div>', 'n');
    const v = this.gn = { sel: sel || S.plate, tab: tab || 'my', q: '' }, w = this.win('Номер машины', `<div class="bd gnw"><div class="gl"></div><div><label class="gq card">${I('gn')}<input type="text" inputmode="numeric" maxlength="4" placeholder="Свои 4 цифры" autocomplete="off" enterkeyhint="search"></label><div class="gt">${TABS.map(([k, t]) => `<button data-t="${k}">${t}</button>`).join('')}</div><div class="gg"></div></div></div>`), inp = $('input', w); v.w = w;
    inp.addEventListener('input', () => { inp.value = inp.value.replace(/\D/g, ''); v.q = inp.value; if (v.q.length === 4) this.plateList('q'); else if (v.tab === 'q') this.plateList('my'); }); inp.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter') inp.blur(); if (e.key === 'Escape') this.close(); });
    this.tap(w, { '[data-t]': e => { inp.value = v.q = ''; this.plateList(e.dataset.t); } }); this.plateCard(); this.plateList(v.tab);
  };
  // слева: выбранный номер, его оценка и что с ним можно сделать
  P.plateCard = function () {
    const a = this.a, S = a.save, v = this.gn, t = v.sel, l = plateLevel(t), [n, why] = beauty(t), [real, game] = S.pl[l], own = S.plates.includes(t), on = t === S.plate, box = $('.gl', v.w);
    box.innerHTML = `<div class="gp"></div><div class="card gs l${l}"><span><b>${PLATE[l][0]}</b><small>${why}</small></span><em class="num">${n}<small>из 100</small></em><i style="--v:${n}%"></i></div>${on ? '<p class="note">Этот номер стоит на вашей машине. Его видят все игроки.</p>' : own ? '<button class="btn a" data-k="set">Поставить на машину</button>' : `<button class="btn a gbuy" data-k="buy"><span>За игровые деньги<small>${num(game)} сомони в игре</small></span></button>${S.sale && l ? `<button class="btn rbuy" data-k="real"><span>За настоящие деньги<small>${tjs(real)}</small></span></button>` : ''}<p class="note">У вас ${num(S.money)} игровых.</p>`}`;
    $('.gp', box).append(plateImg(t, 300)); this.tap(box, { '[data-k]': e => ({ set: () => this.plateSet(t, e), buy: () => this.plateBuy(t), real: () => this.buyReal('pl:' + t, e) })[e.dataset.k]() });
  };
  // справа: мои номера, подбор по красоте или по своим цифрам
  P.plateList = async function (tab) {
    const a = this.a, v = this.gn, w = v.w, box = $('.gg', w), n = v.n = (v.n || 0) + 1; v.tab = tab; w.querySelectorAll('[data-t]').forEach(b => b.classList.toggle('on', b.dataset.t === tab)); let L = a.save.plates, note = '';
    if (tab !== 'my') { box.innerHTML = '<p class="note">Подбираю…</p>'; const r = await a.ask('plate', tab === 'q' ? { do: 'look', t: v.q } : { do: 'list', l: +tab }); if (!w.isConnected || v.n !== n) return; L = r ? r.list || r.free : []; if (tab !== 'q') L.sort((p, q) => beauty(q)[0] - beauty(p)[0]); note = !r ? 'Не получилось. Попробуйте ещё раз.' : L.length ? '' : tab === 'q' ? 'С этими цифрами свободных номеров нет.' : 'Все номера этого класса заняты.'; }
    box.innerHTML = note ? `<p class="note">${note}</p>` : ''; for (const t of L) { const b = document.createElement('button'); b.dataset.p = t; b.className = t === v.sel ? 'on' : ''; b.append(plateImg(t, 132)); box.append(b); }
    if (tab !== 'my' && tab !== 'q' && L.length) { const b = document.createElement('button'); b.className = 'btn mr2'; b.textContent = 'Показать другие'; box.append(b); }
    this.tap(box, { '[data-p]': e => { v.sel = e.dataset.p; box.querySelectorAll('[data-p]').forEach(q => q.classList.toggle('on', q === e)); this.plateCard(); }, '.mr2': () => this.plateList(tab) }); if (tab !== 'my' && L.length && !L.includes(v.sel)) { v.sel = L[0]; box.firstElementChild.classList.add('on'); this.plateCard(); }
  };
  P.plateSet = async function (t, b) { b.disabled = true; const r = await this.a.ask('plate', { do: 'set', t }); if (r) { this.toast('Номер на машине', t); this.plates(t); } else b.disabled = false; };
  P.plateBuy = function (t) {
    const a = this.a, S = a.save, p = S.pl[plateLevel(t)][1], less = p - S.money, back = () => this.plates(t, String(plateLevel(t)));
    if (less > 0) { const w = this.win('Не хватает игровых денег', `<div class="bd"><p class="note">Номер ${esc(t)} стоит ${num(p)}, у вас ${num(S.money)}. Не хватает ${num(less)}.</p><p class="note" style="margin:10px 0 14px">Заработать можно в такси, гонках, истории и на площадке.</p><button class="btn" data-k="no" style="width:100%">Назад</button></div>`, 'n'); return this.tap(w, { '[data-k]': back }); }
    const w = this.win('Купить номер?', `<div class="bd"><div class="gp"></div><p class="note" style="margin-top:10px">Цена: <b>${num(p)}</b> игровых денег. У вас ${num(S.money)}, останется ${num(S.money - p)}.</p><div class="two" style="margin-top:14px"><button class="btn" data-k="no">Назад</button><button class="btn a" data-k="yes">Купить</button></div></div>`, 'n'); $('.gp', w).append(plateImg(t, 280));
    this.tap(w, { '[data-k]': async e => { if (e.dataset.k === 'no') return back(); e.disabled = true; const r = await a.ask('plate', { do: 'buy', t }); if (!r) return back(); a.snd.coin(); this.plates(t); this.toast(`Номер ${t} ваш`, 'Уже стоит на машине'); } });
  };
  // знак на главном экране и в гараже: нажатие открывает это окно
  P.plateChip = function () { const b = $('.gnb', this.m), S = this.a.save; if (!b) return; if (!S.num || !S.plate) { b.hidden = true; return; } b.append(plateImg(S.plate, 150)); this.tap(this.m, { '.gnb': () => this.plates() }); };
  for (const k of ['home', 'garage']) { const f = P[k]; P[k] = function (...x) { const r = f.apply(this, x); this.plateChip(); return r; }; }
  const close = P.close; P.close = function () { const was = this.gn; this.gn = 0; close.apply(this); if (was && this.a.state === 'menu' && !this.a.show) this.purse(); };
}
