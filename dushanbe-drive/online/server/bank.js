// Счета игроков: деньги, машины, опыт, история. Всё решает сервер, игра только просит. Хранится в папке данных, без сторонних пакетов.
//   log.jsonl — каждое изменение отдельной строкой, сначала на диск и только потом ответ игроку; snap.jsonl — все счета целиком;
//   ledger-ГГГГ-ММ.jsonl — движение денег для разбора жалоб; backup/ — копии за 14 дней
'use strict'; const fs = require('fs'), path = require('path'), crypto = require('crypto');
const sha = s => crypto.createHash('sha256').update(s).digest('base64').slice(0, 32), clamp = (v, a, b) => v < a ? a : v > b ? b : v, fin = v => typeof v === 'number' && isFinite(v), day = () => new Date(Date.now() + 18e6).toISOString().slice(0, 10), dist = (a, b, x, z) => Math.hypot(a - x, b - z);
const has = (o, k) => typeof k === 'string' && Object.prototype.hasOwnProperty.call(o, k);
class No extends Error { } const no = (t, code) => { const e = new No(t); e.code = code || 400; throw e; };
const scrypt = (p, s) => new Promise((ok, bad) => crypto.scrypt(p, s, 32, { N: 16384, r: 8, p: 1 }, (e, k) => e ? bad(e) : ok(k)));
const pack = async p => { const s = crypto.randomBytes(16); return s.toString('base64') + ':' + (await scrypt(p, s)).toString('base64'); }, same = async (p, h) => { const [s, k] = String(h).split(':'), a = Buffer.from(k || '', 'base64'), b = await scrypt(p, Buffer.from(s, 'base64')); return a.length === b.length && crypto.timingSafeEqual(a, b); };
const FACE = /^[mf][1-4](\.\d){0,7}$/, name = s => String(s || '').replace(/[^\p{L}\p{N} ._-]/gu, '').trim().slice(0, 16);

// номер игрока: 8 цифр вразброс, последняя проверочная — опечатка в одной цифре не попадёт к чужому человеку
const luhn = s => { let n = 0; for (let i = 0; i < s.length; i++) { let d = +s[s.length - 1 - i]; if (i % 2 === 0) { d *= 2; if (d > 9) d -= 9; } n += d; } return String((10 - n % 10) % 10); }, digits = v => String(v === undefined || v === null ? '' : v).replace(/[\s-]/g, ''), idOk = s => /^[1-9]\d{7}$/.test(s) && luhn(s.slice(0, 7)) === s[7];
const rnd = n => crypto.randomBytes(4).readUInt32BE(0) % n;

// Разные записи IPv6 и IPv4-mapped адреса не дают повторный тест-драйв.
// Адрес берётся только из соединения, в снимок и журнал попадает отпечаток.
const { isIP } = require('node:net');
function clsAddress(ip) {
  if (!isIP(ip) || ip.includes('%')) return null;
  if (isIP(ip) === 6) {
    ip = new URL('http://[' + ip + ']/').hostname.slice(1, -1);
    if (ip.startsWith('::ffff:')) {
      const [a, b] = ip.slice(7).split(':').map(n => parseInt(n, 16));
      ip = [a >> 8, a & 255, b >> 8, b & 255].join('.');
    }
  }
  return sha('cls63:' + ip);
}

class Bank {
  // E — цены (econ.js), EP — серии истории, places — места карты, tracks — трассы, road(x, z) — точка на дороге у места
  constructor(dir, { E, EP, places, tracks, road }) { Object.assign(this, { dir, E, EP, places, tracks, road }); this.acc = new Map(); this.clsIps = new Set(); this.keys = new Map(); this.logins = new Map(); this.subs = new Map(); this.nonces = new Map(); this.passes = new Map(); this.on = () => false; this.nums = new Map(); this.plates = new Map(); this.holds = new Map(); this.orders = new Map(); this.sales = new Map(); this.refs = new Map(); this.shop = {}; this.seq = 0; this.dirty = new Set(); this.notes = []; this.wait = []; this.busy = false; this.bad = false; this.tries = new Map(); fs.mkdirSync(path.join(dir, 'backup'), { recursive: true }); this.load(); this.snap(); this.open(); this.t1 = setInterval(() => this.flush(), 120); this.t2 = setInterval(() => { this.tries.clear(); if (this.size > 48e6 || this.day !== day()) this.snap(); }, 9e5); }
  f(n) { return path.join(this.dir, n); }
  put(a) { this.acc.set(a.id, a); if (a.clsIp) this.clsIps.add(a.clsIp); for (const k of a.keys) this.keys.set(k, a); if (a.login) this.logins.set(a.login, a); for (const w in a.ln) this.subs.set(w + ':' + a.ln[w].s, a); if (!a.num) a.num = this.num(); this.nums.set(a.num, a); for (const t of a.plates || (a.plates = [])) this.plates.set(t, a); for (const g of a.gifts || []) this.orders.set(g.o, { a, g }); this.index(a); }
  num() { for (;;) { const s = String(1000000 + rnd(9000000)), n = s + luhn(s); if (!this.nums.has(n)) return n; } }
  load() { // снимок, затем журнал; недописанная при сбое последняя строка отбрасывается
    const read = (n, fn) => { let s; try { s = fs.readFileSync(this.f(n), 'utf8'); } catch (e) { if (e.code === 'ENOENT') return; throw e; } const L = s.split('\n'); L.forEach((l, i) => { if (!l) return; let o; try { o = JSON.parse(l); } catch (e) { if (i >= L.length - 1) return console.log('счета: последняя строка', n, 'не дописана, пропускаю'); throw new Error(`счета: испорчена строка ${i + 1} в ${n}`); } fn(o); }); };
    const raw = new Map(); let base = 0; read('snap.jsonl', o => { if (o.seq !== undefined) base = this.seq = o.seq; else raw.set(o.id, o); }); read('log.jsonl', o => { if (o.q <= base) return; this.seq = o.q; for (const a of o.a) raw.set(a.id, a); }); const L = [...raw.values()]; L.filter(a => a.num).forEach(a => this.put(a)); L.filter(a => !a.num).forEach(a => this.put(a)); for (const a of L) if (!a.plate) this.mint(a); } // у старых счетов номера ещё нет: получат после тех, у кого есть
  prune() { const n = Date.now() - 90 * 864e5; for (const a of this.acc.values()) if (a.seen < n && !a.clsIp && !a.login && !(a.ln && a.ln.google) && !(a.wear && a.wear.length) && !(a.tks && a.tks.length) && !(a.gifts && a.gifts.length) && !(a.orders && a.orders.length) && a.played < 30 && a.cars.length < 2 && a.money === this.E.START) { this.acc.delete(a.id); this.nums.delete(a.num); for (const t of a.plates) this.plates.delete(t); for (const k of a.keys) this.keys.delete(k); } } // открыл игру один раз и три месяца не был
  snap() { if (this.busy || this.dirty.size || this.bad) return; this.prune(); const t = this.f('snap.tmp'), fd = fs.openSync(t, 'w'); try { fs.writeSync(fd, JSON.stringify({ seq: this.seq }) + '\n'); let b = ''; for (const a of this.acc.values()) { b += JSON.stringify(a, (k, v) => k === 'live' ? undefined : v) + '\n'; if (b.length > 1e6) { fs.writeSync(fd, b); b = ''; } } fs.writeSync(fd, b); fs.fsyncSync(fd); } finally { fs.closeSync(fd); } fs.renameSync(t, this.f('snap.jsonl')); fs.writeFileSync(this.f('log.jsonl'), ''); this.size = 0; this.day = day(); // снимок уже на диске, журнал можно начинать заново
    fs.copyFileSync(this.f('snap.jsonl'), this.f('backup/' + this.day + '.jsonl')); const L = fs.readdirSync(this.f('backup')).filter(n => /^\d{4}-\d\d-\d\d\.jsonl$/.test(n)).sort(); for (const n of L.slice(0, -14)) fs.unlinkSync(this.f('backup/' + n)); }
  save(a) { this.dirty.add(a); }
  done() { return new Promise((ok, bad) => { if (this.bad) return bad(new No('Сервер не может сохранить изменения. Попробуйте позже')); this.wait.push(ok); }); }
  body() { this.seq++; const A = [...this.dirty], N = this.notes; this.dirty = new Set(); this.notes = []; return [JSON.stringify({ q: this.seq, t: Date.now(), a: A, l: N }, (k, v) => k === 'live' ? undefined : v) + '\n', N.length ? N.map(n => JSON.stringify(n)).join('\n') + '\n' : '']; }
  flush(sync) { // всё накопленное — одной строкой: перевод между двумя игроками либо записан целиком, либо не записан
    if (this.busy && !sync) return; if (!this.stuck && !this.dirty.size) { const w = this.wait.splice(0); w.forEach(f => f()); return; }
    if (sync) { if (!this.stuck && !this.dirty.size) return; if (this.dirty.size) { const [b, n] = this.body(); this.stuck = [(this.stuck ? this.stuck[0] : '') + b, (this.stuck ? this.stuck[1] : '') + n]; } const fd = fs.openSync(this.f('log.jsonl'), 'a'); fs.writeSync(fd, this.stuck[0]); fs.fsyncSync(fd); fs.closeSync(fd); if (this.stuck[1]) fs.appendFileSync(this.f('ledger-' + day().slice(0, 7) + '.jsonl'), this.stuck[1]); this.stuck = null; return; }
    this.busy = true; const w = this.wait.splice(0); if (!this.stuck) this.stuck = this.body(); const [b, n] = this.stuck, at = this.size;
    fs.open(this.f('log.jsonl'), 'a', (e, fd) => { const end = e2 => { const fail = e2 || null; if (fail) { if (!this.bad) console.error('счета: запись не удалась,', fail.message); this.bad = true; this.wait.unshift(...w); this.busy = false; return; } if (this.bad) console.log('счета: запись снова работает'); this.bad = false; this.stuck = null; this.size = at + Buffer.byteLength(b); this.busy = false; if (n) fs.appendFile(this.f('ledger-' + day().slice(0, 7) + '.jsonl'), n, e3 => e3 && console.error('счета: ledger', e3.message)); w.forEach(f => f()); }; if (e) return end(e);
      fs.ftruncate(fd, at, e0 => { if (e0) return fs.close(fd, () => end(e0)); fs.write(fd, b, (e1, k) => { if (e1 || k < Buffer.byteLength(b)) return fs.close(fd, () => end(e1 || new Error('диск заполнен'))); fs.fdatasync(fd, e2 => fs.close(fd, () => end(e2))); }); }); }); }
  async close() { clearInterval(this.t1); clearInterval(this.t2); while (this.busy) await new Promise(q => setTimeout(q, 5)); this.flush(true); }

  // ---- деньги
  cash(a, m, why, x) { m = Math.round(m); if (!fin(m)) throw new Error('счета: не число, ' + why); if (a.money + m < 0) no('Не хватает денег'); a.money += m; this.notes.push({ t: Date.now(), id: a.id, k: why, m, b: a.money, ...(x ? { x } : {}), o: this.tx(a, why, m, x) }); this.save(a); return m; }
  today(a) { if (!a.day || a.day.d !== day()) a.day = { d: day(), m: 0, r: 0, y: 0, s: 0 }; return a.day; }
  earn(a, m, xp, why, x) { const D = this.today(a), k = clamp(this.E.CAP - D.m, 0, Math.round(m)); D.m += k; a.xp += xp; this.cash(a, k, why, x); return k; }

  // ---- вход: у каждого телефона свой ключ, на сервере лежит только его отпечаток
  make(key, m) { const E = this.E, a = { id: crypto.randomBytes(9).toString('base64').replace(/[+/]/g, 'x'), keys: [key], login: '', pass: '', rec: '', name: name(m.n), face: FACE.test(m.a) ? E.fit(m.a) : 'm1', car: 'vaz2106', cars: ['vaz2106'], paint: { vaz2106: m.p >= 0 && m.p < 8 ? m.p | 0 : 0 }, money: E.START, xp: 0, km: 0, played: 0, fuel: 1, dmg: 0, fines: [], points: 0, story: 0, pdd: 0, yard: 0, best: {}, up: {}, gifts: [], news: [], made: Date.now(), seen: Date.now() }; this.put(a); this.mint(a); this.notes.push({ t: Date.now(), id: a.id, k: 'start', m: E.START, b: E.START, o: this.tx(a, 'start', E.START) }); this.save(a); return a; } // номер игрока сразу на диске: его уже можно отдать магазину
  auth(m, ip) { if (typeof m.auth !== 'string' || !/^[\w-]{32,64}$/.test(m.auth)) return null; const k = sha(m.auth), old = this.keys.get(k); if (!old && m.know) return { new: 1 }; const a = old || (this.limit('new ' + ip, 300), this.make(k, m)), b = this.shut(a); if (b) return { ban: b }; this.came(a, old ? 'key' : 'new', String(m.d || '').replace(/[^\p{L}\p{N} .,()-]/gu, '').slice(0, 40)); a.seen = Date.now(); a.live = a.live || {}; return a; }
  trialKey(a, ip) {
    if (a.clsIp || a.clsUntil) return null;
    const key = clsAddress(ip);
    return key && !this.clsIps.has(key) ? key : null;
  }
  // Проверка и резервирование выполняются синхронно до записи на диск.
  reserveTrial(a, ip) {
    const key = this.trialKey(a, ip);
    if (!key) return false;
    a.clsIp = key;
    this.clsIps.add(key);
    a.clsUntil = Date.now() + 86400000;
    return true;
  }
  // Сутки для прежних бесплатных владельцев начинаются только при входе.
  trialLogin(a, ip) {
    this.expireTrial(a);
    if (a.clsPaid || a.clsUntil || a.clsIp || !a.cars.includes('cls63')) return;
    const bought = a.bought || [];
    if (bought.some(b => b.item === 'cls63' && b.price > 0) ||
        (a.gifts || []).some(g => g.i === 'cls63' && !g.back)) {
      a.clsPaid = true;
      this.save(a);
      return;
    }
    // Бесплатный чек не должен вернуть машину через «Восстановить покупки».
    a.bought = bought.filter(b => b.item !== 'cls63');
    if (a.own) delete a.own.cls63;
    if (!this.reserveTrial(a, ip)) {
      this.strip(a, 'cls63');
      a.clsUntil = -1;
    }
    this.save(a);
  }
  // Срок хранится в счёте. После покупки право постоянное, а IP уже использован.
  trialStatus(a, ip) {
    if (a.cars.includes('cls63')) return a.clsUntil > 0 ? a.clsUntil : 0;
    return this.trialKey(a, ip) ? 0 : -1;
  }
  expireTrial(a, now = Date.now()) {
    if (!(a.clsUntil > 0 && a.clsUntil <= now)) return false;
    this.strip(a, 'cls63');
    a.clsUntil = -1;
    this.save(a);
    return true;
  }
  view(a, all, ip) { const v = { clsUntil: this.trialStatus(a, ip), ...(a.clsUntil > 0 ? { clsNow: Date.now() } : {}), num: a.num, up: a.up || {}, news: a.news || [], shop: this.shop.url || '', sale: this.shop.card ? 1 : 0, ...this.tables(), login: a.login, google: a.ln && a.ln.google ? a.ln.google.m || 'Google' : '', wear: a.wear || [], bag: a.bag || {}, asks: (a.fq || []).length, post: ((this.shop.posts || []).slice(-1)[0] || { t: 0 }).t, name: a.name, face: a.face, car: a.car, cars: a.cars, plate: a.plate, plates: a.plates, paint: a.paint, money: a.money, xp: a.xp, km: Math.round(a.km * 10) / 10, played: Math.round(a.played), fines: a.fines, points: a.points, nolic: a.nolic || 0, law: a.law || [], story: a.story, pdd: a.pdd, yard: a.yard, best: a.best }; if (all) { v.cond = a.cond || {}; if (a.job && Date.now() - a.job.t < 864e5 && !a.nolic) v.job = { fd: a.job.o.fd, st: a.job.o.st, to: a.job.o.to, from: a.job.o.from, pay: a.job.o.pay }; v.fuel = a.fuel; v.dmg = a.dmg; } return v; }
  limit(k, n) { const v = (this.tries.get(k) || 0) + 1; this.tries.set(k, v); if (v > n) no('Слишком много попыток. Подождите 15 минут', 429); }

  // ---- где игрок: сервер сам считает пройденный путь, прыжки через город в него не идут
  move(a, s, dt) { const L = a.live, p = L.p; L.bud = Math.min(240, (L.bud === undefined ? 0 : L.bud) + 80 * dt); if (p) { const d = Math.min(L.bud, dist(p[0], p[1], s[0], s[1])); L.bud -= d; L.odo = (L.odo || 0) + d; if (s[8] === 0) a.km += d / 1000; } a.played += Math.min(dt, 2); if (a.points > 0 && !a.nolic && s[8] === 0 && Math.hypot(s[3], s[4]) > 3) { a.cl = (a.cl || 0) + Math.min(dt, 2); if (a.cl >= this.E.CLEAN) { a.cl = 0; a.points--; this.save(a); } } L.p = [s[0], s[1]]; if (L.run && !L.run.p) L.run.p = L.p; L.v = Math.hypot(s[3], s[4]); L.foot = s[8]; L.at = Date.now(); }
  here(a, x, z, r) { const L = a.live; return !!L.p && Date.now() - L.at < 4000 && dist(L.p[0], L.p[1], x, z) <= r; }
  job(a, o) { const { st, fx, fz, tx, tz, pay, from, to, who, fd, lim } = o; a.job = { t: Date.now(), o: { st, fx, fz, tx, tz, pay, from, to, who, ...(fd ? { fd, lim } : {}) } }; this.save(a); }
  mark(a) { return { odo: a.live.odo || 0, at: Date.now(), p: a.live.p }; }
  drove(a, w, m, vmax = 45) { return (a.live.odo || 0) - w.odo >= m * .8 - 30 && Date.now() - w.at >= m / vmax * 1000 - 3000; } // проехал ли m метров на самом деле

  // ---- магазин за настоящие деньги: отдельный сайт или бот. Знает секретный ключ и выдаёт машину на номер игрока
  open() { const f = this.f('shop.key'); try { this.key = fs.readFileSync(f, 'utf8').trim(); } catch (e) { if (e.code !== 'ENOENT') throw e; } if (!/^[\w-]{24,}$/.test(this.key || '')) { this.key = crypto.randomBytes(24).toString('hex'); fs.writeFileSync(f, this.key + '\n', { mode: 0o600 }); } try { this.shop = JSON.parse(fs.readFileSync(this.f('shop.json'), 'utf8')); } catch (e) { if (e.code !== 'ENOENT') console.error('магазин: shop.json не читается,', e.message); } }
  lock(k, ip) { const t = 'shop ' + ip, n = this.tries.get(t) || 0; if (n >= 10) no('Слишком много попыток. Подождите 15 минут', 429); const h = s => crypto.createHash('sha256').update(String(s)).digest(); if (typeof k !== 'string' || !crypto.timingSafeEqual(h(k), h(this.key))) { this.tries.set(t, n + 1); no('Неверный ключ магазина', 401); } }
  who(num) { const s = digits(num); if (!idOk(s)) no('В ID ошибка: проверьте цифры', 400); const a = this.nums.get(s); if (!a) no('Игрока с таким ID нет', 404); return a; }
  goods() { return Object.keys(this.E.SHOP).map(id => ({ id, name: this.E.SHOP[id][0], price: this.tjs(id) })); }
  player(num) { const a = this.who(num), m = Date.now() - 30 * 864e5; return { id: a.num, name: a.name, cars: a.cars, plate: a.plate, plates: a.plates, can: Object.keys(this.E.SHOP).filter(k => !a.cars.includes(k)), month: Math.round((a.gifts || []).reduce((s, g) => s + (g.back || g.t < m ? 0 : g.p), 0) * 100) / 100 }; } // month — сколько сомони потрачено за 30 дней
  async give(m) { const E = this.E, a = this.who(m.id), o = typeof m.order === 'string' || fin(m.order) ? String(m.order) : '', i = m.item; if (this.bad) no('Сервер не может сохранить изменения. Повторите позже', 503); if (!has(E.SHOP, i)) no('Такой машины в магазине нет', 404); if (!/^[\w.:-]{3,64}$/.test(o)) no('Нужен номер заказа: от 3 до 64 латинских букв и цифр', 400); if (m.paid !== undefined && !(fin(m.paid) && m.paid >= 0 && m.paid <= 1000)) no('Сумма указана неверно', 400);
    const old = this.orders.get(o); if (old) { if (old.a !== a || old.g.i !== i) no('Этот номер заказа уже использован для другой покупки', 409); if (old.g.back) no('Этот заказ отменён', 409); if (this.dirty.size || this.busy) await this.done(); return { again: 1, a, r: this.bill(old) }; } // магазин повторил запрос: вторую машину не выдаём
    if (this.sales.has(o)) no('Это номер заказа из игры: подтвердите его в разделе заказов', 409); if (a.cars.includes(i)) no('Эта машина у игрока уже есть', 409); const g = { o, i, p: m.paid === undefined ? this.tjs(i) : m.paid, t: Date.now() }; a.cars.push(i); this.owned(a, i); (a.gifts || (a.gifts = [])).push(g); this.tell(a, 'car', i); this.orders.set(o, { a, g }); this.notes.push({ t: g.t, id: a.id, k: 'shop', m: 0, b: a.money, x: o + ' ' + i + ' ' + g.p }); this.save(a); await this.done(); return { a, r: this.bill({ a, g }) }; }
  async back(m, why) { const q = this.orders.get(String(m.order || '')); if (!q) no('Заказа с таким номером нет', 404); if (this.bad) no('Сервер не может сохранить изменения. Повторите позже', 503); const { a, g } = q; if (!g.back) { g.back = Date.now(); this.strip(a, g.i, g); this.tell(a, 'back', g.i); if (a.own) delete a.own[g.i]; const s = this.sales.get(g.o); if (s && s.x.s === 'done') this.step(s.x, 'refund', why || 'отмена через ключ магазина'); this.notes.push({ t: g.back, id: a.id, k: 'shop-', m: 0, b: a.money, x: g.o + ' ' + g.i }); this.save(a); } if (this.dirty.size || this.busy) await this.done(); return { a, r: this.bill(q) }; }
  tell(a, k, i) { a.news = (a.news || []).concat({ k, i, t: Date.now() }).slice(-12); }
  bill({ a, g }) { return { order: g.o, id: a.num, name: a.name, item: g.i, price: g.p, at: g.t, ...(g.back ? { back: g.back } : {}) }; }
  bills() { return [...this.orders.values()].sort((a, b) => b.g.t - a.g.t).slice(0, 100).map(q => this.bill(q)); }
  link(u) { u = String(u || '').trim(); if (u && !/^https:\/\/[^\s"'<>\\]{4,200}$/.test(u)) no('Адрес должен начинаться с https://', 400); this.shop = { ...this.shop, url: u }; const t = this.f('shop.tmp'); fs.writeFileSync(t, JSON.stringify(this.shop)); fs.renameSync(t, this.f('shop.json')); return { url: u }; }

  // ---- просьбы игры. Возвращают ответ; деньги и машины меняются только здесь
  async op(c, m) { const a = c.acc, f = has(OPS, m.op) && OPS[m.op]; if (!f) no('Обновите страницу'); if (this.bad) no('Сервер не может сохранить изменения. Попробуйте позже'); const r = await f.call(this, a, m, c) || {}; if (this.dirty.size || this.busy) await this.done(); return r; }
}

const OPS = {
  st(a, m) { sync(a, m); this.save(a); }, // бак и повреждения считает телефон: бензина не может стать больше, а поломок меньше
  trial(a, m, c) {
    if (m.id !== 'cls63') no('Для этой машины нет тест-драйва');
    if (a.cars.includes(m.id)) no('Машина уже в гараже');
    if (!this.reserveTrial(a, c.ip)) no('Тест-драйв уже использован на этом аккаунте или IP');
    a.cars.push(m.id);
    this.wheel(a, m.id);
    this.save(a);
    return { got: m.id, clsUntil: a.clsUntil };
  },
  buy(a, m) { const p = has(this.E.PRICE, m.id) ? this.cost(m.id) : undefined; if (p === undefined) no('Такой машины нет'); if (m.id === 'cls63' && !(p > 0)) no('Цена машины не задана'); if (a.cars.includes(m.id)) no('Эта машина уже ваша'); const x = this.opened(a, m.id); if (x && x.s === 'check') no('По этой машине проверяется ваш перевод. Дождитесь ответа, чтобы не заплатить дважды'); this.cash(a, -p, 'buy', m.id); if (m.id === 'cls63') a.clsPaid = true; a.cars.push(m.id); this.wheel(a, m.id); if (x) this.step(x, 'cancel', 'машина куплена за игровые деньги'); a.bought = (a.bought || []).concat({ item: m.id, price: p, at: Date.now(), own: this.owned(a, m.id), o: this.txid }).slice(-60); return { got: m.id }; },
  tune(a, m) { if (m.id === 'cls63' && a.clsUntil > 0) no('Улучшения доступны после покупки машины'); const E = this.E, k = E.PARTS.indexOf(m.k); if (k < 0 || !a.cars.includes(m.id)) no('Этой машины у вас нет'); const u = a.up && has(a.up, m.id) ? a.up[m.id] : [0, 0, 0], l = u[k]; if (l >= E.TOP) no('Лучше уже некуда'); this.cash(a, -E.tune(m.id, k, l), 'tune', m.id + ' ' + m.k + (l + 1)); a.up = { ...a.up, [m.id]: u.map((v, i) => i === k ? v + 1 : v) }; return { lvl: l + 1 }; },
  seen(a, m) { a.news = (a.news || []).filter(n => !(n.t <= m.t)); this.save(a); }, // новости магазина показаны
  fuel(a, m) { sync(a, m); const E = this.E, c = Math.ceil((1 - a.fuel) * E.TANK); if (c < 1) no('Бак полный'); if (!this.places.some(p => p[1] === 8 && this.here(a, p[2], p[3], 45))) no('Подъезжайте к заправке'); if (a.money < 1) no('Не хватает денег'); const k = Math.min(1, a.money / c), pay = Math.round(c * k); this.cash(a, -pay, 'fuel'); a.fuel = Math.min(1, a.fuel + (1 - a.fuel) * k); return { pay, fuel: a.fuel }; },
  can(a, m) { sync(a, m); if (a.fuel > .02) no('Бензин ещё есть'); const pay = Math.min(a.money, this.E.CAN); this.cash(a, -pay, 'can'); a.fuel = .2; return { pay, fuel: .2 }; },
  fix(a, m) { sync(a, m); const c = Math.ceil(a.dmg * this.E.REPAIR); if (!c) no('Машина целая'); if (a.money < c) no(`Ремонт стоит ${c} сом.`); this.cash(a, -c, 'fix'); a.dmg = 0; return { pay: c, dmg: 0 }; },
  // нарушение: сумму, скидку и баллы считает сервер. На 12 баллах права забирают
  fine(a, m) { const E = this.E, F = has(E.FINE, m.k) && E.FINE[m.k], n = Date.now(); if (!F) no('Такого штрафа нет'); const r = E.again((a.law || []).concat(a.fines), m.k, n) ? 1 : 0, f = { n: F[0], c: F[1], t: n, w: name(m.w), k: m.k, ...(r ? { r } : {}) }, now = m.now && !r ? E.due(f, n) : F[1]; if (m.now) this.cash(a, -now, 'fine', m.k); else { a.fines.push(f); if (a.fines.length > 60) { a.fines[1].c += a.fines[0].c; a.fines.shift(); } }
    a.law = (a.law || []).filter(q => n - q.t < 6048e5).concat({ k: m.k, t: n }).slice(-40); a.cl = 0; const had = !a.nolic; if (had) { a.points = Math.min(E.LIM, a.points + F[2]); if (a.points >= E.LIM) a.nolic = { t: n, s: 0 }; } this.save(a); return { pay: m.now ? now : 0, c: F[1], due: E.due(f, n), p: F[2], again: r, lost: had && a.nolic ? 1 : 0 }; },
  pay(a) { const E = this.E, n = Date.now(), c = a.fines.reduce((s, f) => s + E.due(f, n), 0); if (!c) no('Штрафов нет'); this.cash(a, -c, 'fines'); a.fines = []; return { pay: c }; },
  // вернуть права: медосмотр, короткий тест, площадка — по порядку и не быстрее, чем это возможно
  lic(a, m) { const q = a.nolic, n = Date.now(), L = a.live, S = ['med', 'pdd']; if (!q) no('Права у вас на месте'); if (m.do === 'go') { L.lic = { k: m.k, t: n }; return {}; } if (S[q.s] !== m.k) no('Сначала предыдущий шаг'); if (!L.lic || L.lic.k !== m.k || n - L.lic.t < 8000) no('Не засчитано: слишком быстро'); L.lic = null; if ((m.ok | 0) < 4) return { pass: 0 }; a.nolic = { t: q.t, s: q.s + 1 }; this.save(a); return { pass: 1 }; },

  // такси: заказ придумывает сервер, он же проверяет посадку, дорогу и высадку
  taxi(a, m, c) { const L = a.live, E = this.E, o = L.order, n = Date.now(), P = this.places; if (!L.p || n - L.at > 4000) no('Нет связи с городом'); if (a.nolic && m.do !== 'stop') no('Без прав работать в такси нельзя. Верните их в тестовом центре');
    if (m.do === 'new') { if (o && o.st) return {}; if (n - (L.nt || 0) < 3000) return {}; L.nt = n; const [x, z] = L.p, cafe = P.some(p => { const d = dist(x, z, p[2], p[3]); return p[1] === 5 && d > 120 && d < 1300; }), fd = cafe && Math.random() < .4, A = P.filter(p => { const d = dist(x, z, p[2], p[3]); return d > 120 && d < 1300 && (!fd || p[1] === 5); }), f = A[Math.random() * A.length | 0], B = f ? P.filter(p => { const d = dist(f[2], f[3], p[2], p[3]); return d > 500 && d < (fd ? 2800 : 4200) && (!fd || p[1] !== 5); }) : [], t = B[Math.random() * B.length | 0]; if (!t) return {}; L.order = { id: ++this.oid || (this.oid = 1), st: 0, till: n + 25000, fx: f[2], fz: f[3], tx: t[2], tz: t[3], pay: E.ride(dist(f[2], f[3], t[2], t[3])), from: f[0], to: t[0], ...(fd ? { fd: 1, lim: E.hot(dist(f[2], f[3], t[2], t[3])) } : {}) }; return { o: { ...(fd ? { fd: 1, lim: L.order.lim } : {}), id: L.order.id, from: f[0], fx: f[2], fz: f[3], to: t[0], tx: t[2], tz: t[3], pay: L.order.pay } }; }
    if (m.do === 'stop') { L.order = null; if (a.job) { a.job = 0; this.save(a); } return {}; }
    // незаконченный заказ ждёт сутки: можно закрыть игру и довезти потом
    if (m.do === 'back') { const j = a.job, give = q => ({ o: { id: q.id, st: q.st, fd: q.fd, lim: q.lim, from: q.from, to: q.to, fx: q.fx, fz: q.fz, tx: q.tx, tz: q.tz, pay: q.pay, who: q.who, ago: q.st === 2 ? Math.round((n - q.t) / 1000) : 0 } }); if (o && o.real) no('Сначала закончите заказ'); if (!j || n - j.t > 864e5) { a.job = 0; no('Заказ уже отменён'); }
      if (o && o.st) return give(o); // перезашёл сразу: тот же заказ, путь и время не обнуляются
      const q = L.order = { ...j.o, id: ++this.oid || (this.oid = 1) }; if (q.st === 2) { q.t = q.t0 = j.t; q.w = this.mark(a); q.len = dist(...L.p, ...(this.road(q.tx, q.tz) || [q.tx, q.tz])); } return give(q); }
    if (m.do === 'real') { const p = c.pal(m.p), q = p && p.acc.live.ask; if (o && o.st) no('Сначала закончите заказ'); if (!q || q.drv || n - q.at > 40000) no('Заказ уже взяли'); q.drv = a.id; L.order = { id: ++this.oid || (this.oid = 1), st: 1, real: p.acc, ask: q, fx: q.x, fz: q.z, tx: q.tx, tz: q.tz, pay: q.pay }; return { took: p.id, id: L.order.id }; }
    if (!o || o.id !== m.id) no('Заказ устарел'); if (m.do === 'take') { if (o.st || n > o.till) no('Заказ устарел'); o.st = 1; o.who = name(m.who) || 'Клиент'; this.job(a, o); return {}; }
    const slow = L.v < 3 && L.foot === 0, near = (x, z) => { const p = this.road(x, z); return p && this.here(a, p[0], p[1], 30) || this.here(a, x, z, 30); };
    if (m.do === 'in') { if (o.st !== 1 || !slow || !near(o.fx, o.fz)) no(o.fd ? 'Подъезжайте к кафе' : 'Подъезжайте к пассажиру'); if (o.real && !(o.real.live.p && dist(...o.real.live.p, ...L.p) < 25)) no('Пассажира ещё нет рядом'); o.st = 2; o.t = n; o.w = this.mark(a); o.len = dist(...L.p, ...(this.road(o.tx, o.tz) || [o.tx, o.tz])); if (!o.real) this.job(a, o); return {}; }
    if (m.do === 'out') { if (o.st !== 2 || !slow || !near(o.tx, o.tz)) no(o.fd ? 'Довезите заказ до адреса' : 'Довезите пассажира до места'); if (!this.drove(a, o.w, o.len) || o.t0 && n - o.t0 < dist(o.fx, o.fz, o.tx, o.tz) / 45 * 1000 - 3000) no('Поездка не засчитана: слишком быстро'); L.order = null; a.job = 0;
      if (o.real) { const b = o.real; b.live.ask = null; if (!(b.live.p && Date.now() - b.live.at < 4000 && dist(...b.live.p, ...L.p) < 25)) no('Пассажир вышел раньше, оплаты нет'); const s = Math.min(o.pay, b.money); this.cash(b, -s, 'ride', a.id); this.cash(a, s, 'taxi+', b.id); a.xp += E.RIDE_XP; return { pay: s, tip: 0, paid: b }; }
      if (a.points > 0 && !a.nolic && !(a.law || []).some(q => q.t > (o.t || 0))) { a.points--; a.cl = 0; } const warm = o.fd && n - o.t < o.lim * 1000, tip = o.fd ? warm ? Math.round(o.pay * E.HOT) : 0 : m.good ? Math.round(o.pay * E.TIP) : 0, g = this.earn(a, o.pay + tip, E.RIDE_XP, 'taxi'); return { pay: g, tip, warm: o.fd ? warm ? 1 : 0 : undefined, cap: g < o.pay + tip }; } no('Обновите страницу'); },
  ask(a, m) { const L = a.live, p = this.places.find(q => q[0] === m.t && Math.abs(q[2] - m.x) < 2 && Math.abs(q[3] - m.z) < 2); if (!L.p || !p) no('Выберите место на карте'); const pay = this.E.call(dist(...L.p, p[2], p[3])); if (a.money < pay) no(`Поездка стоит ${pay} сом.`); L.ask = { at: Date.now(), x: L.p[0], z: L.p[1], tx: p[2], tz: p[3], to: p[0], pay }; return { pay, call: { f: name(m.f) || 'Игрок', x: Math.round(L.p[0]), z: Math.round(L.p[1]), t: p[0], u: p[2], v: p[3], c: pay } }; },

  race(a, m) { const L = a.live, E = this.E, T = has(this.tracks, m.key) && this.tracks[m.key]; if (m.do === 'go') { if (!T) no('Такой трассы нет'); const l = clamp(m.laps | 0, 1, 5); L.run = { k: 'race', key: m.key, laps: l, len: T.L * l, bots: clamp(m.bots | 0, 0, 9), ...this.mark(a) }; return {}; }
    const r = L.run; if (!r || r.k !== 'race') no('Гонка не засчитана: прервалась связь'); L.run = null; if (!this.drove(a, r, r.len, 62) || !this.here(a, T0(this.tracks[r.key])[0], T0(this.tracks[r.key])[1], 160)) no('Гонка не засчитана: трасса пройдена не полностью'); const D = this.today(a), pos = clamp(m.pos | 0, 1, r.bots + 1), k = ++D.r > E.RACES ? 1 / 3 : 1, t = clamp(+m.ms / 1000 || 0, r.len / 75, 9000), key = r.key + r.laps, rec = !a.best[key] || t < a.best[key]; if (rec) a.best[key] = Math.round(t * 1000) / 1000; const xp = E.raceXp(pos); return { pay: this.earn(a, E.prize(r.len, pos, !r.bots) * k, xp, 'race', key + ':' + pos), xp, rec, less: k < 1 }; },

  story(a, m) { const L = a.live, n = m.i | 0, e = this.EP[n]; if (!e || n > a.story) no('Эта серия ещё закрыта'); if (m.do === 'go') { L.run = { k: 'story', i: n, s: 0, ...this.mark(a), p: null }; return {}; } const r = L.run; if (!r || r.k !== 'story' || r.i !== n) no('Серия не засчитана: прервалась связь');
    if (m.do === 'step') { const s = e.steps[m.s | 0]; if (!s || m.s < r.s) no('Серия не засчитана'); for (let i = r.s; i < m.s; i++) if (e.steps[i].go || e.steps[i].race) no('Серия не засчитана: пропущен шаг'); if (s.go) { const p = this.places.find(q => q[0] === s.go) || this.places[0], q = this.road(p[2], p[3]) || [p[2], p[3]]; if (!this.here(a, q[0], q[1], 40)) no('Серия не засчитана: вы не на месте'); if (!this.drove(a, r, r.p ? dist(...r.p, ...q) : 0)) no('Серия не засчитана: слишком быстро'); } if (s.race && Date.now() - r.at < 45000) no('Серия не засчитана'); Object.assign(r, this.mark(a)); r.s = (m.s | 0) + 1; return {}; }
    if (m.do !== 'done') no('Обновите страницу'); if (e.steps.slice(r.s).some(s => s.go || s.race)) no('Серия не засчитана: пропущен шаг'); L.run = null; const first = a.story <= n, D = this.today(a); if (first) a.story = n + 1; else if (++D.s > 6) return { pay: this.earn(a, 0, 5, 'story', n) }; return { pay: this.earn(a, first ? e.pay : e.pay / 4, first ? 25 : 5, 'story', n), first }; },

  exam(a, m) { const L = a.live, E = this.E; if (m.do === 'go') { L.ex = Date.now(); return {}; } const ok = clamp(m.ok | 0, 0, 20); if (!L.ex || Date.now() - L.ex < 30000) no('Экзамен не засчитан: слишком быстро'); L.ex = 0; if (ok < 18) return { pay: 0 }; const first = !a.pdd; a.pdd = Math.max(a.pdd, ok); this.save(a); return { pay: first ? this.earn(a, E.EXAM[0], E.EXAM[1], 'exam') : 0 }; },
  yard(a, m) { const L = a.live, E = this.E; if (m.do === 'go') { L.run = { k: 'yard', ...this.mark(a) }; return {}; } const r = L.run; if (!r || r.k !== 'yard') no('Площадка не засчитана: прервалась связь'); L.run = null; if (Date.now() - r.at < 40000 || (L.odo || 0) - r.odo < 60) no('Площадка не засчитана: слишком быстро'); const D = this.today(a); if (m.exam && a.nolic && a.nolic.s === 2) { a.nolic = 0; a.points = 0; a.cl = 0; this.save(a); return { pay: 0, back: 1 }; } if (m.exam && !a.yard) { a.yard = 1; return { pay: this.earn(a, ...E.YARD, 'yard') }; } if (++D.y > E.YARDS) return { pay: 0 }; return { pay: this.earn(a, ...(m.exam ? E.YARD2 : E.LESSON), 'yard') }; },

  // ---- логин и пароль: чтобы открыть свой гараж на другом телефоне
  async reg(a, m, c) { const l = login(m.login), p = word(m.pass); this.limit('reg ' + c.ip, 12); if (a.login) no('Аккаунт уже сохранён'); if (this.logins.has(l)) no('Этот логин занят, придумайте другой'); this.logins.set(l, a); const code = crypto.randomBytes(5).toString('hex').toUpperCase(); try { const [h, r] = [await pack(p), await pack(code)]; if (a.login) no('Аккаунт уже сохранён'); a.login = l; a.pass = h; a.rec = r; } catch (e) { if (a.login !== l) this.logins.delete(l); throw e; } this.save(a); return { code }; },
  async in(a, m, c) { const l = login(m.login), p = String(m.pass || '').slice(0, 100); this.limit('l ' + l, 8); this.limit('i ' + c.ip, 60); const b = this.logins.get(l), h = b && b.pass || DUMMY; if (!await same(p, h) || !b || !b.pass) no('Неверный логин или пароль'); this.tries.delete('l ' + l); return this.swap(a, b, c); },
  async rec(a, m, c) { const l = login(m.login), p = word(m.pass), code = String(m.code || '').replace(/[^0-9a-f]/gi, '').toUpperCase(); this.limit('l ' + l, 8); this.limit('i ' + c.ip, 60); const b = this.logins.get(l); if (!await same(code, b && b.rec || DUMMY) || !b) no('Неверный логин или код'); const n = crypto.randomBytes(5).toString('hex').toUpperCase(); b.pass = await pack(p); b.rec = await pack(n); for (const k of b.keys) if (k !== c.key) this.keys.delete(k); b.keys = b.keys.filter(k => k === c.key); return { ...this.swap(a, b, c), code: n }; },
  async word(a, m, c) { if (!a.login) no('Сначала сохраните аккаунт'); const p = word(m.pass); this.limit('l ' + a.login, 8); if (!await same(String(m.old || '').slice(0, 100), a.pass)) no('Старый пароль неверный'); a.pass = await pack(p); for (const k of a.keys) if (k !== c.key) this.keys.delete(k); a.keys = [c.key]; this.save(a); return {}; },
  exit(a, m, c) { if (!a.login && !(a.ln && a.ln.google)) no('Сначала сохраните аккаунт, иначе гараж пропадёт'); a.keys = a.keys.filter(k => k !== c.key); this.keys.delete(c.key); this.save(a); return { bye: 1 }; }
};
Bank.prototype.swap = function (a, b, c) { if (a === b) return {}; a.keys = a.keys.filter(k => k !== c.key); this.save(a); if (!b.keys.includes(c.key)) b.keys.push(c.key); while (b.keys.length > 8) this.keys.delete(b.keys.shift()); this.keys.set(c.key, b); this.save(b); return { swap: b }; };
const T0 = t => t.pts[0], DUMMY = 'AAAAAAAAAAAAAAAAAAAAAA==:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=';
const login = s => { s = String(s || '').trim().toLowerCase(); if (!/^[a-z0-9_.-]{3,20}$/.test(s)) no('Логин: от 3 до 20 латинских букв и цифр'); return s; }, word = s => { s = String(s || ''); if (s.length < 6 || s.length > 100) no('Пароль: не короче 6 знаков'); return s; };
const sync = (a, m) => { if (fin(m.f)) a.fuel = clamp(Math.min(a.fuel, m.f), 0, 1); if (fin(m.d)) a.dmg = clamp(Math.max(a.dmg, m.d), 0, 1); };
require('./sales.js')(Bank, OPS, { no, has, fin });
require('./people.js')(Bank, OPS, { no, has, fin, sha, name, FACE, pack, same, word, login, sync, DUMMY });
module.exports = { Bank, No, name, FACE };
