// Ручная оплата машин: игрок переводит деньги на карту и присылает чек, машину выдаёт только хозяин после проверки в своём банке.
// Картинка чека сама ничего не открывает: её легко подделать. Выдача — одна на заказ и одна на номер банковской операции.
//   Заказ лежит внутри счёта игрока (a.orders), поэтому статус и машина записываются на диск вместе, одной строкой.
//   shop.json — карта, получатель, связь, свои цены и история их изменений; receipts/ — чеки. В репозиторий это не попадает.
'use strict'; const fs = require('fs'), path = require('path'), crypto = require('crypto');

module.exports = (Bank, OPS, { no, has, fin }) => {
  const NAMES = { wait: 'Ожидает оплаты', check: 'Оплата обрабатывается', paid: 'Оплачено', done: 'Автомобиль выдан', cancel: 'Оплата отменена', reject: 'Оплата отклонена', refund: 'Возврат оформлен' };
  const OPEN = ['wait', 'check'], ABC = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ', code = n => Array.from(crypto.randomBytes(n), b => ABC[b % 32]).join(''), cents = v => Math.round(v * 100);
  const text = (v, n) => String(v === undefined || v === null ? '' : v).replace(/[\u0000-\u001f\u007f<>]/g, ' ').trim().slice(0, n), ref = v => String(v === undefined || v === null ? '' : v).replace(/\s+/g, '').toLowerCase();
  const kind = b => b.length > 12 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff ? 'image/jpeg' : b.length > 12 && b.readUInt32BE(0) === 0x89504e47 ? 'image/png' : b.length > 12 && b.toString('latin1', 0, 4) === 'RIFF' && b.toString('latin1', 8, 12) === 'WEBP' ? 'image/webp' : '';
  const P = Bank.prototype;

  // ---- цены: одна таблица для игры, заказа и админки. По умолчанию из econ.js, свои — из shop.json
  P.tjs = function (i) { const s = this.shop.tjs; return s && has(s, i) ? s[i] : this.E.SHOP[i][1]; };
  P.cost = function (i) { const s = this.shop.game; return s && has(s, i) ? s[i] : this.E.PRICE[i]; };
  P.tables = function () { const tjs = {}, price = {}; for (const i in this.E.SHOP) tjs[i] = this.tjs(i); for (const i in this.E.PRICE) price[i] = this.cost(i); return { tjs, price }; };
  P.saveShop = function () { const t = this.f('shop.tmp'); fs.writeFileSync(t, JSON.stringify(this.shop), { mode: 0o600 }); fs.renameSync(t, this.f('shop.json')); };
  P.payTo = function () { const s = this.shop; return s.card ? { card: s.card, holder: s.holder || '', bank: s.bank || '' } : null; };

  // у каждой выданной машины свой номер владения
  P.owned = function (a, i) { a.own = { ...a.own }; if (!a.own[i]) a.own[i] = code(10); return a.own[i]; };
  P.index = function (a) { for (const x of a.orders || []) { this.sales.set(x.o, { a, x }); if (x.ref) this.refs.set(x.ref, x.o); } };
  P.step = function (x, s, note) { x.s = s; x.log.push([Date.now(), s, note || '']); };
  P.public = function (x) { return { order: x.o, item: x.i, price: x.p, status: x.s, title: NAMES[x.s], at: x.t, why: x.why || '' }; };
  P.opened = function (a, i) { return (a.orders || []).find(x => x.i === i && OPEN.includes(x.s)); };

  // ---- что делает игрок
  P.order = async function (a, i) {
    if (!this.payTo()) no('Приём оплаты пока не настроен'); if (!has(this.E.SHOP, i)) no('Такой машины в магазине нет', 404); if (a.cars.includes(i)) no('Эта машина уже ваша', 409);
    let x = this.opened(a, i); // повторное нажатие не создаёт второй заказ
    if (!x) { if ((a.orders || []).filter(q => OPEN.includes(q.s)).length >= 3) no('Уже есть три незакрытых заказа. Оплатите или отмените один из них'); this.limit('ord ' + a.id, 12); let o; do o = 'DD-' + code(8); while (this.sales.has(o) || this.orders.has(o)); x = { o, i, p: this.tjs(i), s: 'wait', t: Date.now(), n: 0, log: [] }; this.step(x, 'wait', 'заказ создан игроком'); (a.orders || (a.orders = [])).push(x); this.sales.set(o, { a, x }); this.save(a); }
    await this.done(); return { order: this.public(x), pay: this.payTo() };
  };
  P.drop = function (a, o) { const x = (a.orders || []).find(q => q.o === o); if (!x) no('Заказ не найден', 404); if (x.s !== 'wait') no('Отменить можно только заказ, по которому ещё не отправлен чек'); this.step(x, 'cancel', 'отменил игрок'); this.save(a); return { order: this.public(x) }; };
  P.history = function (a) { return { orders: (a.orders || []).slice(-30).reverse().map(x => this.public(x)), bought: (a.bought || []).slice(-30).reverse(), gifts: (a.gifts || []).filter(g => !this.sales.has(g.o)).map(g => ({ order: g.o, item: g.i, price: g.p, at: g.t, back: g.back || 0 })), own: a.own || {}, pay: this.payTo(), support: this.shop.support || '' }; };

  P.receipt = async function (a, o, b) {
    const x = (a.orders || []).find(q => q.o === o); if (!x) no('Заказ не найден', 404); if (this.bad) no('Сервер не может сохранить изменения. Повторите позже', 503);
    if (!['wait', 'check', 'reject'].includes(x.s)) no('К этому заказу чек уже не нужен', 409); if (a.cars.includes(x.i)) no('Эта машина уже ваша', 409); const other = this.opened(a, x.i); if (other && other !== x) no('По этой машине есть другой открытый заказ', 409);
    const t = kind(b); if (!t) no('Нужна картинка чека: JPG, PNG или WebP'); if (x.n >= 5) no('Чек по этому заказу отправлен слишком много раз. Напишите в поддержку', 429);
    fs.mkdirSync(this.f('receipts'), { recursive: true, mode: 0o700 }); const f = this.f('receipts/' + x.o), tmp = f + '.tmp'; fs.writeFileSync(tmp, b, { mode: 0o600 }); fs.renameSync(tmp, f);
    x.n++; x.rc = t; x.why = ''; this.step(x, 'check', 'игрок отправил чек'); this.save(a); await this.done(); return { order: this.public(x) };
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
    if (a.cars.includes(x.i)) no('У игрока уже есть эта машина. Верните деньги и оформите возврат', 409);
    const g = { o: x.o, i: x.i, p: x.p, t: Date.now() }; x.ref = r; this.refs.set(r, x.o); this.step(x, 'paid', `перевод найден в банке, операция ${r}`); a.cars.push(x.i); (a.gifts || (a.gifts = [])).push(g); this.orders.set(x.o, { a, g }); this.step(x, 'done', 'машина выдана, номер владения ' + this.owned(a, x.i));
    for (const y of a.orders) if (y !== x && y.i === x.i && y.s === 'wait') this.step(y, 'cancel', 'машина уже выдана по другому заказу');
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
  P.detail = function (o) { const q = this.find(o), { a, x } = q; return { ...this.row(q), log: x.log.map(([t, s, note]) => ({ t, title: NAMES[s], note })), own: x.s === 'done' && a.own ? a.own[x.i] : '', player: { id: a.num, name: a.name, cars: a.cars, orders: (a.orders || []).map(y => this.public(y)) } }; };
  P.report = function (m = {}) {
    const all = [...this.sales.values()].sort((p, q) => q.x.t - p.x.t), count = {}, models = {}; let revenue = 0, back = 0, buyers = 0;
    for (const k in NAMES) count[k] = 0; for (const { x } of all) count[x.s]++;
    for (const a of this.acc.values()) { let paid = 0; for (const g of a.gifts || []) { if (g.back) { back += cents(g.p); continue; } paid = 1; revenue += cents(g.p); const s = models[g.i] || (models[g.i] = { n: 0, sum: 0 }); s.n++; s.sum += cents(g.p); } buyers += paid; }
    for (const s of Object.values(models)) s.sum /= 100;
    const s = m.status && has(NAMES, m.status) ? all.filter(q => q.x.s === m.status) : all, find = ref(m.q);
    const L = find ? s.filter(q => ref(q.x.o).includes(find) || q.a.num === find || (q.x.ref || '').includes(find)) : s;
    const gifts = [...this.orders.values()].filter(q => !this.sales.has(q.g.o)).sort((p, q) => q.g.t - p.g.t).slice(0, 100).map(q => this.bill(q));
    return { orders: L.slice(0, 200).map(q => this.row(q)), gifts, count, models, revenue: revenue / 100, refunded: back / 100, buyers };
  };
  P.settings = function (m) {
    const card = String(m.card || '').replace(/[\s-]/g, ''); if (card && !/^\d{9,19}$/.test(card)) no('Номер карты: только цифры, от 9 до 19');
    this.shop = { ...this.shop, card, holder: text(m.holder, 40), bank: text(m.bank, 30), support: text(m.support, 80) }; this.saveShop(); return this.setup();
  };
  P.setPrice = function (m) {
    const i = m.item; if (!has(this.E.SHOP, i)) no('Такой машины в магазине нет', 404); const was = { tjs: this.tjs(i), game: this.cost(i) }, now = { ...was };
    if (m.tjs !== undefined) { const v = typeof m.tjs === 'string' ? +m.tjs.replace(',', '.') : m.tjs; if (!fin(v) || v < .5 || v > 1000) no('Цена в сомони: от 0,5 до 1000'); now.tjs = cents(v) / 100; }
    if (m.game !== undefined) { const v = +m.game; if (!Number.isInteger(v) || v < 1 || v > 1e7) no('Игровая цена: целое число от 1'); now.game = v; }
    if (now.tjs !== was.tjs || now.game !== was.game) { this.shop = { ...this.shop, tjs: { ...this.shop.tjs, [i]: now.tjs }, game: { ...this.shop.game, [i]: now.game }, prices: [...(this.shop.prices || []), { t: Date.now(), item: i, was, now }].slice(-500) }; this.saveShop(); }
    return this.setup();
  };
  P.setup = function () { const s = this.shop; return { card: s.card || '', holder: s.holder || '', bank: s.bank || '', support: s.support || '', url: s.url || '', goods: Object.keys(this.E.SHOP).map(i => ({ id: i, name: this.E.SHOP[i][0], tjs: this.tjs(i), game: this.cost(i) })), prices: (s.prices || []).slice(-30).reverse() }; };

  OPS.order = function (a, m) { return this.order(a, m.id); };
  OPS.drop = function (a, m) { return this.drop(a, m.order); };
  OPS.orders = function (a) { return this.history(a); };
};
