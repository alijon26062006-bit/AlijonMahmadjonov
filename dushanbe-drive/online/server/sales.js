// Ручная оплата машин: игрок переводит деньги на карту и присылает чек, машину выдаёт только хозяин после проверки в своём банке.
// Картинка чека сама ничего не открывает: её легко подделать. Выдача — одна на заказ и одна на номер банковской операции.
//   Заказ лежит внутри счёта игрока (a.orders), поэтому статус и машина записываются на диск вместе, одной строкой.
//   shop.json — карта, получатель, связь, свои цены и история их изменений; receipts/ — чеки. В репозиторий это не попадает.
'use strict'; const fs = require('fs'), path = require('path'), crypto = require('crypto');

module.exports = (Bank, OPS, { no, has, fin }) => {
  const isPl = i => typeof i === 'string' && i.startsWith('pl:'), pl = i => i.slice(3); // номер машины в заказах и подарках пишется как «pl:7000V01»
  const NAMES = { wait: 'Ожидает оплаты', check: 'Оплата обрабатывается', paid: 'Оплачено', done: 'Автомобиль выдан', cancel: 'Оплата отменена', reject: 'Оплата отклонена', refund: 'Возврат оформлен' };
  const title = (x, s) => s === 'done' && isPl(x.i) ? 'Номер выдан' : s === 'done' && /^coin/.test(x.i) ? 'Деньги зачислены' : NAMES[s];
  const OPEN = ['wait', 'check'], ABC = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ', code = n => Array.from(crypto.randomBytes(n), b => ABC[b % 32]).join(''), cents = v => Math.round(v * 100);
  const text = (v, n) => String(v === undefined || v === null ? '' : v).replace(/[\u0000-\u001f\u007f<>]/g, ' ').trim().slice(0, n), ref = v => String(v === undefined || v === null ? '' : v).replace(/\s+/g, '').toLowerCase();
  const kind = b => b.length > 12 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff ? 'image/jpeg' : b.length > 12 && b.readUInt32BE(0) === 0x89504e47 ? 'image/png' : b.length > 12 && b.toString('latin1', 0, 4) === 'RIFF' && b.toString('latin1', 8, 12) === 'WEBP' ? 'image/webp' : '';
  const P = Bank.prototype;

  // ---- цены: одна таблица для игры, заказа и админки. По умолчанию из econ.js, свои — из shop.json
  P.slot = function (i) { return isPl(i) ? 'plate' + this.E.plateLevel(pl(i)) : i; }; // цена у номеров одна на весь класс
  P.base = function (k) { const E = this.E, m = /^plate([0-4])$/.exec(k); if (this.coin(k)) return E.COINS[k]; return m ? E.PLATE[m[1]].slice(1) : [has(E.SHOP, k) ? E.SHOP[k][1] : 0, E.PRICE[k]]; };
  P.tjs = function (i) { const s = this.shop.tjs, k = this.slot(i); return s && has(s, k) ? s[k] : this.base(k)[0]; };
  P.cost = function (i) { const s = this.shop.game, k = this.slot(i); return s && has(s, k) ? s[k] : this.base(k)[1]; };
  P.coin = function (i) { return has(this.E.COINS, i); }; // игровые деньги за настоящие: их можно брать сколько угодно раз
  P.tables = function () { const tjs = {}, price = {}, coin = {}; for (const i in this.E.COINS) coin[i] = [this.tjs(i), this.E.COINS[i][1]]; for (const i in this.E.SHOP) tjs[i] = this.tjs(i); for (const i in this.E.PRICE) price[i] = this.cost(i); return { tjs, price, coin, deal: this.E.deal(), pl: this.E.PLATE.map((q, l) => [this.tjs('plate' + l), this.cost('plate' + l)]) }; };

  // ---- номера машин: каждый номер в игре один. Обычный выдаётся сразу, красивый продаётся
  const DAY = 864e5, rnd = () => crypto.randomBytes(4).readUInt32BE(0) / 4294967296;
  P.mint = function (a) { let t = a.plates[0]; if (!t) { do t = this.E.somePlate(0, rnd); while (this.plates.has(t)); a.plates.push(t); this.plates.set(t, a); } a.plate = t; };
  P.held = function (h) { return !!h && (h.x.s === 'check' || h.x.s === 'wait' && Date.now() - h.x.t < DAY); }; // пока заказ оплачивают, номер ждёт сутки, а после чека — до решения
  P.taken = function (t, a) { const o = this.plates.get(t), h = this.holds.get(t); return !!o && o !== a || !!h && h.a !== a && this.held(h); };
  P.hold = function (a, x) { if (isPl(x.i) && OPEN.includes(x.s) && !this.taken(pl(x.i), a)) this.holds.set(pl(x.i), { a, x }); };
  P.onSale = function (i) { return isPl(i) ? this.E.plateOk(pl(i)) && this.E.plateLevel(pl(i)) > 0 : has(this.E.SHOP, i) || this.coin(i); };
  P.owns = function (a, i) { return isPl(i) ? a.plates.includes(pl(i)) : !this.coin(i) && a.cars.includes(i); };
  P.grant = function (a, i, v, o) { if (this.coin(i)) return this.cash(a, v, 'coin', o); if (!isPl(i)) return a.cars.push(i); const t = pl(i); a.plates.push(t); a.plate = t; this.plates.set(t, a); this.holds.delete(t); };
  P.strip = function (a, i, g) { if (this.coin(i)) { const m = Math.min(a.money, g.v || 0); if (m) this.cash(a, -m, 'coin-', g.o); return; } if (isPl(i)) { const t = pl(i); a.plates = a.plates.filter(q => q !== t); this.plates.delete(t); if (a.plate === t) this.mint(a); return; } a.cars = a.cars.filter(c => c !== i); if (a.car === i) this.wheel(a, 'vaz2106'); if (a.cond) delete a.cond[i]; };
  P.offers = function (a, l) { const E = this.E, L = new Set(), put = t => { if (!this.plates.has(t) && !this.taken(t, a)) L.add(t); }; for (let k = 0; k < 200 && L.size < 12; k++) put(E.somePlate(l, rnd)); if (l) for (let n = 1; n < 1e4 && L.size < 12; n++) { const d = String(n).padStart(4, '0'); if (E.plateLevel(d) === l) for (const q of E.LETTERS) if (L.size < 12) put(d + q + E.REGION); } return [...L]; };
  const W = i => /^coin/.test(i) ? { mine: '', open: 'По этому набору есть другой открытый заказ', has: '', done: 'деньги зачислены', other: '' } : isPl(i) ? { mine: 'Этот номер уже ваш', open: 'По этому номеру есть другой открытый заказ', has: 'У игрока уже есть этот номер. Верните деньги и оформите возврат', done: 'номер выдан', other: 'номер уже выдан по другому заказу' } : { mine: 'Эта машина уже ваша', open: 'По этой машине есть другой открытый заказ', has: 'У игрока уже есть эта машина. Верните деньги и оформите возврат', done: 'машина выдана', other: 'машина уже выдана по другому заказу' };
  P.saveShop = function () { const t = this.f('shop.tmp'); fs.writeFileSync(t, JSON.stringify(this.shop), { mode: 0o600 }); fs.renameSync(t, this.f('shop.json')); };
  P.payTo = function () { const s = this.shop; return s.card ? { card: s.card, holder: s.holder || '', bank: s.bank || '' } : null; };

  // у каждой выданной машины свой номер владения
  P.owned = function (a, i) { if (this.coin(i)) return 'нет'; a.own = { ...a.own }; if (!a.own[i]) a.own[i] = code(10); return a.own[i]; };
  P.index = function (a) { for (const x of a.orders || []) { this.sales.set(x.o, { a, x }); if (x.ref) this.refs.set(x.ref, x.o); this.hold(a, x); } };
  P.step = function (x, s, note) { x.s = s; x.log.push([Date.now(), s, note || '']); };
  P.public = function (x) { return { order: x.o, item: x.i, price: x.p, status: x.s, title: title(x, x.s), at: x.t, why: x.why || '' }; };
  P.opened = function (a, i) { return (a.orders || []).find(x => x.i === i && OPEN.includes(x.s)); };

  // ---- что делает игрок
  P.order = async function (a, i) {
    if (!this.payTo()) no('Приём оплаты пока не настроен'); if (!this.onSale(i)) no(isPl(i) ? 'Этот номер за настоящие деньги не продаётся' : 'Такого товара в магазине нет', 404); if (this.owns(a, i)) no(W(i).mine, 409); if (isPl(i) && this.taken(pl(i), a)) no('Этот номер уже занят. Выберите другой', 409);
    let x = this.opened(a, i); // повторное нажатие не создаёт второй заказ
    if (!x) { if ((a.orders || []).filter(q => OPEN.includes(q.s)).length >= 3) no('Уже есть три незакрытых заказа. Оплатите или отмените один из них'); this.limit('ord ' + a.id, 12); let o; do o = 'DD-' + code(8); while (this.sales.has(o) || this.orders.has(o)); x = { o, i, p: this.tjs(i), s: 'wait', t: Date.now(), n: 0, log: [], ...(this.coin(i) ? { v: this.E.COINS[i][1] } : {}) }; this.step(x, 'wait', 'заказ создан игроком'); (a.orders || (a.orders = [])).push(x); this.sales.set(o, { a, x }); this.hold(a, x); this.save(a); } else if (isPl(i) && x.s === 'wait') { x.t = Date.now(); this.hold(a, x); this.save(a); }
    await this.done(); return { order: this.public(x), pay: this.payTo() };
  };
  P.drop = function (a, o) { const x = (a.orders || []).find(q => q.o === o); if (!x) no('Заказ не найден', 404); if (x.s !== 'wait') no('Отменить можно только заказ, по которому ещё не отправлен чек'); this.step(x, 'cancel', 'отменил игрок'); this.save(a); return { order: this.public(x) }; };
  P.history = function (a) { return { orders: (a.orders || []).slice(-30).reverse().map(x => this.public(x)), bought: (a.bought || []).slice(-30).reverse(), gifts: (a.gifts || []).filter(g => !this.sales.has(g.o)).map(g => ({ order: g.o, item: g.i, price: g.p, at: g.t, back: g.back || 0 })), own: a.own || {}, pay: this.payTo(), support: this.shop.support || '' }; };

  P.receipt = async function (a, o, b) {
    const x = (a.orders || []).find(q => q.o === o); if (!x) no('Заказ не найден', 404); if (this.bad) no('Сервер не может сохранить изменения. Повторите позже', 503);
    if (!['wait', 'check', 'reject'].includes(x.s)) no('К этому заказу чек уже не нужен', 409); if (this.owns(a, x.i)) no(W(x.i).mine, 409); const other = this.opened(a, x.i); if (other && other !== x) no(W(x.i).open, 409); if (isPl(x.i) && this.taken(pl(x.i), a)) no('Бронь закончилась, и этот номер занял другой игрок. Не переводите деньги, а если уже перевели — напишите в поддержку', 409);
    const t = kind(b); if (!t) no('Нужна картинка чека: JPG, PNG или WebP'); if (x.n >= 5) no('Чек по этому заказу отправлен слишком много раз. Напишите в поддержку', 429);
    fs.mkdirSync(this.f('receipts'), { recursive: true, mode: 0o700 }); const f = this.f('receipts/' + x.o), tmp = f + '.tmp'; fs.writeFileSync(tmp, b, { mode: 0o600 }); fs.renameSync(tmp, f);
    x.n++; x.rc = t; x.why = ''; this.step(x, 'check', 'игрок отправил чек'); this.hold(a, x); this.save(a); await this.done(); return { order: this.public(x) };
  };

  // ---- что делает хозяин. Всё идемпотентно: повторный запрос вторую машину не выдаёт
  P.find = function (o) { const q = this.sales.get(String(o || '')); if (!q) no('Заказа с таким номером нет', 404); if (this.bad) no('Сервер не может сохранить изменения. Повторите позже', 503); return q; };
  P.row = function ({ a, x }) { return { ...this.public(x), id: a.num, name: a.name, ref: x.ref || '', receipt: !!x.rc }; };
  P.settle = async function (q) { if (this.dirty.size || this.busy) await this.done(); return { a: q.a, r: this.row(q) }; };

  P.confirm = async function (m) {
    const q = this.find(m.order), { a, x } = q, r = ref(m.ref), sum = typeof m.amount === 'string' ? +m.amount.replace(',', '.') : m.amount;
    if (!/^[\p{L}\p{N}._\/-]{4,64}$/u.test(r)) no('Введите номер операции из приложения вашего банка (от 4 знаков)');
    if (x.s === 'done' && x.ref === r) return { again: 1, ...await this.settle(q) };
    if (!['wait', 'check', 'reject', 'cancel'].includes(x.s)) no(`Нельзя подтвердить: заказ в статусе «${NAMES[x.s]}»`, 409);
    if ((this.refs.has(r) && this.refs.get(r) !== x.o) || [...this.orders.keys()].some(k => k !== x.o && ref(k) === r)) no('Этот номер операции уже использован для другой покупки', 409);
    if (!fin(sum) || cents(sum) !== cents(x.p)) no(`Сумма не совпадает: по заказу ${x.p} сомони`, 409);
    if (this.owns(a, x.i)) no(W(x.i).has, 409); if (isPl(x.i) && this.taken(pl(x.i), a)) no('Этот номер уже занят другим игроком. Верните деньги и оформите возврат', 409);
    const g = { o: x.o, i: x.i, p: x.p, t: Date.now(), ...(x.v ? { v: x.v } : {}) }; x.ref = r; this.refs.set(r, x.o); this.step(x, 'paid', `перевод найден в банке, операция ${r}`); this.grant(a, x.i, x.v, x.o); (a.gifts || (a.gifts = [])).push(g); this.orders.set(x.o, { a, g }); this.step(x, 'done', W(x.i).done + (x.v ? '' : ', номер владения ' + this.owned(a, x.i)));
    if (!x.v) for (const y of a.orders) if (y !== x && y.i === x.i && y.s === 'wait') this.step(y, 'cancel', W(x.i).other);
    this.tell(a, 'car', x.i); this.notes.push({ t: g.t, id: a.id, k: 'shop', m: 0, b: a.money, x: `${x.o} ${x.i} ${x.p} ${r}` }); this.save(a); return this.settle(q);
  };
  P.reject = async function (m) {
    const q = this.find(m.order), { a, x } = q; if (x.s === 'reject') return { again: 1, ...await this.settle(q) }; if (!OPEN.includes(x.s)) no(`Нельзя отклонить: заказ в статусе «${NAMES[x.s]}»`, 409);
    const why = text(m.reason, 160); if (why.length < 3) no('Напишите причину: игрок её увидит'); x.why = why; this.step(x, 'reject', why); this.tell(a, 'no', x.i); this.save(a); return this.settle(q);
  };
  P.refund = async function (m) {
    const q = this.find(m.order), { a, x } = q; if (x.s === 'refund') return { again: 1, ...await this.settle(q) }; const why = text(m.note, 160); if (why.length < 3) no('Напишите, почему и как вернули деньги');
    if (x.s === 'done') await this.back({ order: x.o }, why); else if (['check', 'reject', 'cancel'].includes(x.s)) { this.step(x, 'refund', why); this.save(a); } else no(`Возврат невозможен: заказ в статусе «${NAMES[x.s]}»`, 409);
    x.why = why; this.save(a); return this.settle(q);
  };
  P.picture = function (o) { const { x } = this.find(o); if (!x.rc) no('Чек не прислан', 404); return { type: x.rc, data: fs.readFileSync(this.f('receipts/' + x.o)) }; };
  P.detail = function (o) { const q = this.find(o), { a, x } = q; return { ...this.row(q), log: x.log.map(([t, s, note]) => ({ t, title: title(x, s), note })), own: x.s === 'done' && a.own ? a.own[x.i] : '', player: { id: a.num, name: a.name, cars: a.cars, plate: a.plate, plates: a.plates, orders: (a.orders || []).map(y => this.public(y)) } }; };
  P.report = function (m = {}) {
    const all = [...this.sales.values()].sort((p, q) => q.x.t - p.x.t), count = {}, models = {}; let revenue = 0, back = 0, buyers = 0;
    for (const k in NAMES) count[k] = 0; for (const { x } of all) count[x.s]++;
    for (const a of this.acc.values()) { let paid = 0; for (const g of a.gifts || []) { if (g.back) { back += cents(g.p); continue; } paid = 1; revenue += cents(g.p); const i = isPl(g.i) ? 'plate' : g.i, s = models[i] || (models[i] = { n: 0, sum: 0 }); s.n++; s.sum += cents(g.p); } buyers += paid; }
    for (const s of Object.values(models)) s.sum /= 100;
    const s = m.status && has(NAMES, m.status) ? all.filter(q => q.x.s === m.status) : all, find = ref(m.q);
    const L = find ? s.filter(q => ref(q.x.o).includes(find) || q.a.num === find || (q.x.ref || '').includes(find)) : s;
    const gifts = [...this.orders.values()].filter(q => !this.sales.has(q.g.o)).sort((p, q) => q.g.t - p.g.t).slice(0, 100).map(q => this.bill(q));
    return { orders: L.slice(0, 200).map(q => this.row(q)), gifts, count, models, revenue: revenue / 100, refunded: back / 100, buyers };
  };
  P.settings = function (m) {
    const card = String(m.card || '').replace(/[\s-]/g, ''); if (card && !/^\d{9,19}$/.test(card)) no('Номер карты: только цифры, от 9 до 19'); const gid = m.google === undefined ? this.shop.google || '' : text(m.google, 120); if (gid && !/^[\w-]{10,100}\.apps\.googleusercontent\.com$/.test(gid)) no('Google Client ID должен заканчиваться на .apps.googleusercontent.com');
    this.shop = { ...this.shop, card, holder: text(m.holder, 40), bank: text(m.bank, 30), support: text(m.support, 80), google: gid }; this.saveShop(); return this.setup();
  };
  P.setPrice = function (m) {
    const i = m.item; if (!has(this.E.SHOP, i) && !this.coin(i) && !/^plate[1-4]$/.test(i)) no('Такой машины в магазине нет', 404); const was = { tjs: this.tjs(i), game: this.cost(i) }, now = { ...was };
    if (m.tjs !== undefined) { const v = typeof m.tjs === 'string' ? +m.tjs.replace(',', '.') : m.tjs; if (!fin(v) || v < .5 || v > 1000) no('Цена в сомони: от 0,5 до 1000'); now.tjs = cents(v) / 100; }
    if (m.game !== undefined && !this.coin(i)) { const v = +m.game; if (!Number.isInteger(v) || v < 1 || v > 1e7) no('Игровая цена: целое число от 1'); now.game = v; }
    if (now.tjs !== was.tjs || now.game !== was.game) { this.shop = { ...this.shop, tjs: { ...this.shop.tjs, [i]: now.tjs }, game: { ...this.shop.game, [i]: now.game }, prices: [...(this.shop.prices || []), { t: Date.now(), item: i, was, now }].slice(-500) }; this.saveShop(); }
    return this.setup();
  };
  P.setup = function () { const s = this.shop; return { card: s.card || '', holder: s.holder || '', bank: s.bank || '', support: s.support || '', url: s.url || '', google: s.google || '', posts: (s.posts || []).slice().reverse(), goods: Object.keys(this.E.SHOP).map(i => ({ id: i, name: this.E.SHOP[i][0], tjs: this.tjs(i), game: this.cost(i) })).concat(this.E.PLATE.map((q, l) => ({ id: 'plate' + l, name: `Номер «${q[0]}»`, tjs: this.tjs('plate' + l), game: this.cost('plate' + l) })).slice(1)).concat(Object.keys(this.E.COINS).map(i => ({ id: i, name: `${this.E.COINS[i][1]} игровых`, tjs: this.tjs(i), game: this.E.COINS[i][1], fix: 1 }))), prices: (s.prices || []).slice(-30).reverse() }; };

  // мои номера: поставить, подобрать, купить за игровые деньги
  OPS.plate = function (a, m) {
    const E = this.E, t = String(m.t || '').toUpperCase(), i = 'pl:' + t; if (m.do === 'list') return { list: this.offers(a, Math.min(4, Math.max(0, m.l | 0))) };
    if (m.do === 'look') { if (!/^\d{4}$/.test(t)) no('Введите четыре цифры'); return { free: [...E.LETTERS].map(q => t + q + E.REGION).filter(q => E.plateOk(q) && !this.plates.has(q) && !this.taken(q, a)) }; }
    if (!E.plateOk(t)) no('Такого номера не бывает'); if (m.do === 'set') { if (!a.plates.includes(t)) no('Этот номер не ваш'); a.plate = t; this.save(a); return { set: t }; }
    if (m.do !== 'buy') no('Обновите страницу'); if (this.owns(a, i)) no(W(i).mine); if (this.taken(t, a)) no('Этот номер уже занят. Выберите другой'); if (a.plates.length >= 40) no('У вас уже 40 номеров, больше нельзя'); const x = this.opened(a, i); if (x && x.s === 'check') no('По этому номеру проверяется ваш перевод. Дождитесь ответа, чтобы не заплатить дважды');
    const p = this.cost(i); this.cash(a, -p, 'plate', t); if (x) this.step(x, 'cancel', 'номер куплен за игровые деньги'); this.grant(a, i); a.bought = (a.bought || []).concat({ item: i, price: p, at: Date.now(), own: this.owned(a, i), o: this.txid }).slice(-60); return { got: t };
  };
  OPS.order = function (a, m) { return this.order(a, m.id); };
  OPS.drop = function (a, m) { return this.drop(a, m.order); };
  OPS.orders = function (a) { return this.history(a); };
};
