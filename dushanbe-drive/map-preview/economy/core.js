// Ядро экономики: принимает команду игрока, проверяет её и сам считает деньги, опыт и должность.
// Один и тот же код работает на сервере (там он главный) и в браузере, когда сервера нет (одиночный режим).
// Игрок присылает только намерение и ответ на шаг. Сумму, опыт и должность прислать нельзя: таких полей нет.
import { DAY, START, DEBT, UNIT, PRICE, SELL, HOMES, CARS, ITEMS, BAG, REG, PARTS, partCost, xpFor, levelOf, XP_HOUR, STEPS, LIMIT, SHIFT, TIRED, PARK, MISS, BIZ } from './config.js';
import { JOBS, go, shuffle, one } from './jobs.js';

export class Refuse extends Error {}
const no = t => { throw new Refuse(t); }, clamp = (v, a, b) => Math.max(a, Math.min(b, v)), dist = (a, b) => Math.hypot(a.x - b.x, a.z - b.z), fin = v => Number.isFinite(v) ? v : no('Неверные данные');
const full = () => Object.fromEntries(Object.keys(PARTS).map(k => [k, 100]));
export const FINE = { speed1: 1.5, speed2: 2.5, red: 4, ped: 1, lane: 1, oneway: 1, lights: 1, park: 1, crash: 4, hit: 12.5, leave: 6, walk: 0.5 }; // показателей, как в LAWS (life.js)
export const ACH = { first: 'Первая зарплата', shift: 'Полная смена', perfect: 'Работа без ошибок', hundred: 'Сто заданий', car: 'Своя машина', benz: 'Первый Mercedes', boss: 'Своё дело', rank3: 'Старший специалист', two: 'Две профессии', saver: 'Тысяча в кошельке' };

export const fresh = (now = 0) => ({ v: 1, money: START, xp: 0, rep: 50, lic: false, home: 0, cars: {}, use: null, tank: 25, cur: null, jobs: {}, shift: null, task: null, quiz: null, fines: [], no: 1, paid: [], live: 0, rentAt: 0, seen: now, pos: null, posAt: 0, miss: 0, flags: 0, biz: [], ach: {}, hist: [], total: { earned: 0, spent: 0 } });

export const bagSize = S => Object.values(S.bag || {}).reduce((s, n) => s + n, 0);
export function takeItem(S, id, n) { S.bag[id] -= n; if (!(S.bag[id] > 0)) delete S.bag[id]; }

// То, что можно показать игроку: без правильных ответов
export function view(S) {
  const { task, quiz, flags, ...o } = S;
  return { ...o, level: levelOf(S.xp), need: [xpFor(levelOf(S.xp)), xpFor(levelOf(S.xp) + 1)], tired: tired(S, S.seen),
    task: task && { id: task.id, job: task.job, title: task.title, who: task.who, i: task.i, steps: task.steps.map(({ key, ...s }) => s), asked: task.asked, late: task.late, client: task.client ? { n: task.client.n } : null },
    quiz: quiz && { job: quiz.job, kind: quiz.kind, i: quiz.i, n: quiz.list.length, good: quiz.good, q: quiz.list[quiz.i]?.q, opts: quiz.list[quiz.i]?.opts } };
}
const worked = (S, now) => S.paid.reduce((s, p) => s + (now - p[0] < 864e5 ? p[1] : 0), 0);
const tired = (S, now) => { const w = worked(S, now); let k = 1; for (const [s, v] of TIRED) if (w >= s) k = v; return k; };

// env: { now — время мс, r — случайность 0…1, world: { pois, stops }, boss — чужой бизнес, где работает игрок, client — живой заказчик }
export function act(old, cmd, a = {}, env) {
  let S = structuredClone(old), log = [];
  const { now, r } = env; let out = null;
  const flag = () => { if (now - (S.flagAt || 0) >= 6e4) { S.flags++; S.flagAt = now; } }; // отметка раз в минуту: повтор из-за плохой связи — не обман
  const cash = (n, kind, note = '') => { n = Math.round(n); if (!n) return; S.money += n; log.push({ n, kind, note }); if (n > 0) S.total.earned += n; else S.total.spent -= n; };
  const pay = (n, kind, note) => { n = Math.ceil(n); if (S.money < n) no(`Не хватает денег: нужно ${n} сомони`); cash(-n, kind, note); };
  const note = t => { S.hist.unshift([now, t]); S.hist.length = Math.min(S.hist.length, 40); }, got = k => { if (!S.ach[k]) { S.ach[k] = now; (out ??= {}).ach = ACH[k]; } };
  const lvl = () => levelOf(S.xp), J = id => S.jobs[id] ??= { done: 0, q: 0, rank: 0, xp: 0, cert: false, sum: 0 };
  const jobOf = id => Object.hasOwn(JOBS, id) ? JOBS[id] : no('Нет такой профессии');

  // время жизни в игре: паузы дольше 5 минут не считаются
  S.live += clamp(now - S.seen, 0, 3e5) / 1000; S.seen = now;
  const rent = () => { const h = HOMES[S.home].rent, c = Object.keys(S.cars).reduce((s, k) => s + CARS[k].day, 0); if (S.money > DEBT) { cash(-h, 'rent', HOMES[S.home].n); cash(-c, 'carday', 'Страховка и налог на машину'); } S.rentAt = S.live; return h + c; };
  if (S.live - S.rentAt > DAY * 1.5) rent();
  if (S.task && now - S.task.born > 40 * 6e4) drop('Задание просрочено');
  if (S.shift && now - S.shift.t > SHIFT.max * 1000 && !S.task) endShift();

  function place(p) { // где игрок: быстрее машины перемещаться нельзя
    if (!p || p.x === undefined) return S.pos || no('Неизвестно, где вы'); const q = { x: fin(+p.x), z: fin(+p.z) };
    if (S.pos && dist(S.pos, q) > (now - S.posAt) / 1000 * LIMIT.car + 350) { flag(); no('Место не совпадает с пройденным путём'); }
    S.pos = q; S.posAt = now; return q;
  }
  function endShift() { const s = S.shift; if (!s) return; let bonus = 0; if (s.n >= SHIFT.n) { bonus = Math.round(s.sum * SHIFT.bonus); cash(bonus, 'bonus', 'Премия за полную смену'); got('shift'); } S.shift = null; (out ??= {}).shift = { n: s.n, sum: s.sum, bonus }; note(`Смена окончена: ${s.n} заданий, ${s.sum + bonus} сомони`); }
  function fire(why) { note(`${JOBS[S.cur]?.n}: ${why}`); S.cur = null; S.shift = null; S.task = null; S.miss = 0; }
  function drop(why) { S.task = null; S.miss++; S.rep = clamp(S.rep - 2, 0, 100); if (S.miss >= MISS) { fire('уволен за прогулы'); S.rep = clamp(S.rep - 6, 0, 100); (out ??= {}).fired = true; } (out ??= {}).dropped = why; }
  function may(j) { // условия приёма
    if (lvl() < j.level) no(`Нужен уровень ${j.level}, у вас ${lvl()}`); if (j.lic && !S.lic) no('Нужны игровые права'); if (j.rep && S.rep < j.rep) no(`Нужна репутация ${j.rep}, у вас ${Math.round(S.rep)}`);
    if (j.lic && S.fines.length > 3) no('Больше трёх неоплаченных штрафов'); if (j.course && !J(j.id).cert) no(`Сначала пройдите курс за ${j.course} сомони`);
  }
  function begin(kind, j, n) { S.quiz = { job: j.id, kind, i: 0, good: 0, list: shuffle(j.quiz, r).slice(0, n).map(([q, ok, ...bad]) => { const opts = shuffle([ok, ...bad], r); return { q, opts, a: opts.indexOf(ok) }; }) }; }
  const next = o => { const s = STEPS[o.rank + 1]; return s && o.done >= s.done && o.q >= s.q ? s : null; };

  function make(j, at, client) {
    const w = env.world, P = w.pois.filter(p => /[а-яё]{3}/i.test(p.n)), near = (p, lo, hi, cats) => { const l = P.filter(q => (!cats || cats.includes(q.c)) && (d => d >= lo && d <= hi)(dist(p, q))); return l.length ? { ...one(l, r) } : null; };
    const stop = (p, lo, hi, not, dir) => { const l = w.stops.filter(q => { const d = dist(p, q); return d >= lo && d <= hi && !not.some(n => dist(n, q) < 120) && (!dir || (q.x - p.x) * dir[0] + (q.z - p.z) * dir[1] > 0); }); return l.length ? { ...one(l, r) } : null; };
    const o = J(j.id), has = !!S.use, job = S.shift?.place, by = j.by === 'foot' && has && j.id === 'courier' && a.car ? 'car' : j.by;
    const c = { r, at, near, stop, by, has, rank: o.rank, client, work: job, arrived: p => dist(at, p) < 70 };
    if (j.place && !c.work) { const l = P.filter(p => p.c === j.place).sort((x, y) => dist(at, x) - dist(at, y)); c.work = { ...l[0] }; }
    const t = j.make(c); if (t.work && S.shift) S.shift.place = { x: t.work.x, z: t.work.z, n: t.work.n };
    S.no++; S.task = { id: S.no, job: j.id, ...t, work: undefined, client: client || null, i: 0, born: now, t: now, q: [], asked: [], sec: Math.round(t.steps.reduce((s, v) => s + v.s, 0)), own: j.by === 'car' && has && !j.fake && a.own !== false };
  }

  function finish() {
    const T = S.task, j = JOBS[T.job], o = J(T.job), wsum = T.q.reduce((s, q) => s + q[1], 0) || 1, Q = T.q.reduce((s, q) => s + q[0] * q[1], 0) / wsum, real = (now - T.born) / 1000;
    const sec = Math.min(T.sec, real * 2), rush = real < T.sec * 0.2, k = rush ? 0 : tired(S, now), base = j.rate * sec / 3600 * STEPS[o.rank].pay * (0.55 + 0.45 * Q) * k; // платят за честное время: мгновенно сделанное стоит мало
    let sum = base; if (T.job === 'taxi' && !T.own) sum *= 1 - PARK; if (env.boss) sum *= clamp(env.boss.mult, 0.8, 1.6); const tips = Q > 0.8 ? T.tips < 1 ? base * T.tips : T.tips * k : 0;
    if (rush) S.flags++; sum = Math.floor(sum + r()); const kind = env.boss ? 'bosswage' : T.client && !T.client.self ? 'service' : 'wage'; if (!T.client?.self) { cash(sum, kind, `${j.n}: ${T.title}`); if (tips >= 1) cash(tips, 'tips', 'Чаевые'); }
    const was = lvl(), xp = Math.round(XP_HOUR * sec / 3600 * (0.6 + 0.5 * Q) * (rush ? 0 : Math.max(k, 0.5))); S.xp += xp; o.xp += xp; if (!rush) o.done++; o.sum += sum; o.q = o.done <= 1 ? Q : o.done < 10 ? o.q + (Q - o.q) / o.done : o.q * 0.9 + Q * 0.1;
    S.rep = clamp(S.rep + (Q > 0.85 ? 1 : Q < 0.4 ? -2 : 0), 0, 100); S.miss = 0; S.paid = S.paid.filter(p => now - p[0] < 864e5); S.paid.push([now, Math.round(sec)]); if (S.shift) { S.shift.n++; S.shift.sum += sum; }
    if (T.client?.self) for (const [id, c] of Object.entries(S.cars)) if (id === S.use) c.parts[T.part] = Math.round(clamp(60 + 40 * Q, c.parts[T.part], 100));
    let up = null; const n = next(o); if (n && !n.exam && lvl() >= j.level + n.lvl) { o.rank++; up = j.ranks[o.rank]; note(`Повышение: ${up}`); }
    S.task = null; out = { ...out, done: { title: T.title, sum: T.client?.self ? 0 : sum, tips: T.client?.self ? 0 : Math.round(tips), q: Q, stars: Math.round(1 + 4 * Q), xp, level: lvl() > was ? lvl() : null, up, exam: !!(n && n.exam), rush, tired: k < 1 && !rush, sec: Math.round(sec), base: Math.round(base), client: T.client, part: T.part } };
    if (!S.ach.first) got('first'); if (Q > 0.99) got('perfect'); if (o.rank >= 3) got('rank3'); if (Object.values(S.jobs).reduce((s, v) => s + v.done, 0) >= 100) got('hundred'); if (Object.values(S.jobs).filter(v => v.done).length > 1) got('two'); if (S.money >= 1000) got('saver');
  }

  const biz = () => S.biz.find(b => b.id === a.id) || no('Нет такого бизнеса');
  const C = {
    hello() { if (now - (S.helloAt || 0) > 12e4 && a.x !== undefined) { S.pos = { x: fin(+a.x), z: fin(+a.z) }; S.posAt = now; S.helloAt = now; } },
    // --- работа ---
    course() { const j = jobOf(a.job); if (!j.course) no('Курс не нужен'); if (J(j.id).cert) no('Курс уже пройден'); if (lvl() < j.level) no(`Нужен уровень ${j.level}`); pay(j.course, 'course', j.n); J(j.id).cert = true; note(`Курс пройден: ${j.n}`); out = { learn: j.quiz.map(q => [q[0], q[1]]) }; },
    interview() { const j = jobOf(a.job); if (j.biz) no('Предпринимателя никто не нанимает: откройте своё дело'); const o = J(j.id); if (S.cur === j.id) { const n = next(o); if (!n) no('Для повышения нужно больше заданий и оценка выше'); if (lvl() < j.level + n.lvl) no(`Для повышения нужен уровень ${j.level + n.lvl}`); if (now < (o.wait || 0)) no('Следующая попытка через минуту'); return begin('up', j, 5); }
      may(j); if (S.shift) no('Сначала закончите смену'); if (now < (o.wait || 0)) no('Следующая попытка через минуту'); if (o.done) { S.cur = j.id; S.miss = 0; return note(`Вернулись на работу: ${j.n}`); } begin('hire', j, 4); },
    answer() { const z = S.quiz || no('Собеседования нет'), q = z.list[z.i], ok = +a.i === q.a; if (ok) z.good++; z.i++; out = { ok, right: q.opts[q.a] }; if (z.i < z.list.length) return; const j = JOBS[z.job], o = J(z.job), pass = z.good >= z.list.length - 1; S.quiz = null; out.end = true; out.pass = pass; out.good = z.good; out.n = z.list.length;
      if (!pass) { o.wait = now + 6e4; return; } if (z.kind === 'up') { o.rank++; out.up = j.ranks[o.rank]; note(`Повышение: ${out.up}`); } else { may(j); S.cur = j.id; S.miss = 0; note(`Приняты на работу: ${j.n}`); } },
    stopquiz() { S.quiz = null; },
    quit() { if (!S.cur) no('Вы нигде не работаете'); if (S.task) drop('Ушли посреди задания'); if (S.shift) endShift(); if (S.cur) note(`Уволились: ${JOBS[S.cur].n}`); S.cur = null; },
    shift() { if (a.on === false) { if (S.task) drop('Смена прервана'); return endShift(); } const j = JOBS[S.cur] || no('Сначала устройтесь на работу'); if (S.shift) no('Смена уже идёт'); if (j.lic && !S.lic) no('Права приостановлены'); S.shift = { job: j.id, t: now, n: 0, sum: 0 }; },
    task() { const j = JOBS[S.cur] || no('Сначала устройтесь на работу'); if (S.task) no('Задание уже есть'); if (j.lic && !S.lic) no('Права приостановлены'); if (!S.shift) S.shift = { job: j.id, t: now, n: 0, sum: 0 }; if (S.use && j.by === 'car' && a.own !== false && S.tank < -3) no('Бак пуст: заправьтесь'); make(j, place(a), env.client); },
    selfrepair() { const j = JOBS.mechanic, o = J('mechanic'); if (S.task) no('Сначала закончите задание'); if (!o.cert || o.done < 3) no('Чинить самому можно после трёх ремонтов на работе'); if (!S.use) no('Нет своей машины'); if (!Object.hasOwn(PARTS, a.part)) no('Нет такой детали'); const c = S.cars[S.use]; if (c.parts[a.part] > 95) no('Деталь в порядке'); pay(partCost(S.use, a.part, c.parts[a.part]) * 0.5, 'parts', PARTS[a.part][0]); make(j, place(a), { self: true, n: 'вы', car: CARS[S.use].n, part: a.part }); },
    probe() { const T = S.task || no('Задания нет'), s = T.steps[T.i]; if (s?.k !== 'probe') no('Сейчас нечего проверять'); const i = +a.i; if (!(i in s.key.say)) no('Нет такой проверки'); if (!T.asked.includes(i)) { if (T.asked.length >= s.max) no('Проверок больше нет'); T.asked.push(i); } out = { say: s.key.say[i], left: s.max - T.asked.length }; },
    step() {
      const T = S.task || no('Задания нет'), s = T.steps[T.i], was = (now - T.t) / 1000, soon = m => { if (was < m) { flag(); no('Слишком быстро'); } }; let q = 1, w = s.w ?? 1, right = null, why = s.key?.why || '';
      if (a.i !== undefined && +a.i !== T.i) no('Этот шаг уже сдан');
      if (s.k === 'go') {
        soon(s.d / LIMIT[s.by] - 1); const p = place(a); if (dist(p, s.at) > (s.exact || 0) + 45) no('Вы ещё не на месте'); const st = a.st || {};
        if (s.late) q = was <= s.late ? 1 : clamp(1 - (was - s.late) / s.late, 0.2, 1); if (s.exact) q *= dist(p, s.at) <= s.exact ? 1 : 0.7; if (s.ride) q = clamp(q - 0.35 * clamp(+st.hits || 0, 0, 5) - 0.25 * clamp(+st.fines || 0, 0, 5) - (s.wish === 'calm' && st.over ? 0.35 : 0) - (s.wish === 'quiet' && st.jerk ? 0.3 : 0), 0, 1);
        if (!s.late && !s.exact && !s.ride) w = 0; if (T.own && s.by === 'car') S.tank = clamp(S.tank - s.d / 1000 * CARS[S.use].use, -5, 80);
      } else if (s.k === 'hold') { soon(s.sec - 1.2); w = 0.3; } else if (s.k === 'probe') { if (!T.asked.length) no('Сначала выберите проверку'); w = 0; }
      else if (s.k === 'aim') { soon(0.45 * s.n); const v = Array.isArray(a.v) ? a.v : []; if (v.length !== s.n) no('Неверные данные'); q = v.reduce((t, x) => t + clamp(+x || 0, 0, 1), 0) / s.n; w = 0.7; }
      else {
        soon(0.6); const K = s.key.a;
        if (s.k === 'pick') { q = +a.v === K ? 1 : 0; right = s.opts[K]; } else if (s.k === 'num') { const v = fin(+a.v); q = v === K ? 1 : Math.abs(v - K) <= Math.max(1, Math.abs(K) * 0.05) ? 0.4 : 0; right = `${K} ${s.unit}`; }
        else if (s.k === 'multi') { const v = [...new Set((Array.isArray(a.v) ? a.v : []).map(Number))]; const miss = K.filter(i => !v.includes(i)).length, extra = v.filter(i => !K.includes(i)).length; q = clamp(1 - (miss + extra) / K.length, 0, 1); right = K.map(i => s.opts[i]).join(', '); }
        else if (s.k === 'seq') { const v = Array.isArray(a.v) ? a.v.map(Number) : []; q = K.filter((i, n) => v[n] === i).length / K.length; if (q < 1) q *= 0.7; right = K.map(i => s.opts[i]).join(' → '); }
      }
      T.q.push([q, w]); T.i++; T.t = now; T.asked = []; out = { ok: q > 0.99, q, right, why }; if (T.i >= T.steps.length) finish();
    },
    odd() { const p = place(a), w = env.world.pois.some(q => q.c === 5 && dist(p, q) < 60); if (!w) no('Подработка — только в кафе'); if (S.task) no('Сначала закончите задание'); if (now - (S.oddAt || 0) < 12e5) no('Смены в кафе пока разобраны. Приходите позже'); S.oddAt = now; cash(30, 'wage', 'Подработка в кафе'); S.xp += 40; got('first'); }, // раз в 20 минут, без должности
    deed() { const n = { yield: 1, aid: 1, help: 3 }[a.kind]; if (!n) no('Нет такого'); S.deeds ??= {}; if (now - (S.deeds[a.kind] || 0) < 12e4) return; S.deeds[a.kind] = now; S.rep = clamp(S.rep + n, 0, 100); }, // доброе дело: немного и не чаще раза в две минуты
    cancel() { if (!S.task) no('Задания нет'); if (S.task.client?.self) { S.task = null; return; } drop('Задание отменено'); },
    // --- покупки ---
    buy() { const p = Object.hasOwn(PRICE, a.what) ? PRICE[a.what] : no('Этого нет в продаже'); const n = a.what === 'fuel' ? clamp(Math.floor(fin(+a.n)), 1, 80) : 1; pay(p * n, a.what === 'fuel' ? 'fuel' : 'life', a.what); if (a.what === 'fuel') S.tank = clamp(S.tank + n, 0, 80); if (a.what === 'exam') S.examAt = now; if (a.what === 'bus' && a.x !== undefined) { S.pos = { x: fin(+a.x), z: fin(+a.z) }; S.posAt = now; } },
    shop() { // купить вещь в сумку: только рядом с нужным местом
      const it = Object.hasOwn(ITEMS, a.item) ? ITEMS[a.item] : no('Этого нет в продаже'), n = clamp(Math.floor(fin(+(a.n ?? 1))), 1, 10), p = place(a); if (!env.world.pois.some(q => q.c === it.at && dist(p, q) < 70)) no('Подойдите к магазину'); if (bagSize(S) + n > BAG) no(`В сумке место для ${BAG} вещей`);
      pay(it.price * n, 'shop', it.n); (S.bag ??= {})[a.item] = (S.bag[a.item] || 0) + n; },
    useitem() { const it = Object.hasOwn(ITEMS, a.item) && S.bag?.[a.item] > 0 ? ITEMS[a.item] : no('Этой вещи нет в сумке'); if (it.fuel) { if (!S.use) no('Нет своей машины'); S.tank = clamp(S.tank + it.fuel, 0, 80); }
      if (it.part) { const c = S.cars[S.use] || no('Нет своей машины'), k = Object.keys(c.parts).sort((x, y) => c.parts[x] - c.parts[y])[0]; if (c.parts[k] > 95) no('Машина в порядке'); c.parts[k] = clamp(c.parts[k] + it.part, 0, 100); } takeItem(S, a.item, 1); out = { item: a.item, food: it.food || 0, energy: it.energy || 0, mood: it.mood || 0, health: it.health || 0, fuel: it.fuel || 0 }; },
    dropitem() { if (!(Object.hasOwn(ITEMS, a.item) && S.bag?.[a.item] > 0)) no('Этой вещи нет в сумке'); takeItem(S, a.item, 1); },
    ward() { cash(-Math.min(PRICE.ward, Math.max(0, S.money - DEBT)), 'life', 'Больница'); S.helloAt = 0; },
    tow() { cash(-Math.min(PRICE.tow, Math.max(0, S.money - DEBT)), 'fuel', 'Привезли бензин'); S.tank = Math.max(S.tank, 8); },
    day() { if (S.live - S.rentAt < 60 && S.rentAt) return; out = { rent: rent() }; },
    license() { if (S.lic) return; if (!S.examAt || now - S.examAt < 9e4) no('Экзамен не сдан'); S.examAt = 0; S.lic = true; note('Получены игровые права'); }, unlicense() { S.lic = false; if (S.shift && JOBS[S.shift.job].lic) { S.task = null; endShift(); } },
    fine() { const u = Object.hasOwn(FINE, a.law) ? FINE[a.law] : no('Нет такого нарушения'); const f = { no: ++S.no, law: a.law, sum: Math.round(u * UNIT), t: now }; S.fines.push(f); if (S.fines.length > 40) S.fines.shift(); S.rep = clamp(S.rep - 2, 0, 100); out = f; },
    payfine() { const f = S.fines.find(v => v.no === +a.no) || no('Штраф уже оплачен'); pay(f.sum, 'fine', f.law); S.fines = S.fines.filter(v => v !== f); },
    home() { const h = HOMES[+a.k] || no('Нет такого жилья'); if (+a.k <= S.home) no('У вас уже не хуже'); if (lvl() < h.level) no(`Нужен уровень ${h.level}`); pay(h.first, 'home', h.n); S.home = +a.k; note('Новое жильё: ' + h.n); },
    help() { const o = { gift: 1 }[a.kind]; if (!o) no('Нет такого'); if (now - (S.helpAt || 0) < 12e5) no('Уже помогали недавно'); S.helpAt = now; cash(15, 'help', 'Благодарность за помощь'); },
    // --- машины ---
    buycar() { const c = Object.hasOwn(CARS, a.id) ? CARS[a.id] : no('Нет такой машины'); if (S.cars[a.id]) no('Такая машина у вас уже есть'); if (Object.keys(S.cars).length >= 3) no('В гараже три места: сначала продайте машину'); if (!S.lic) no('Сначала получите игровые права'); if (lvl() < c.level) no(`Нужен уровень ${c.level}, у вас ${lvl()}`); pay(c.price, 'car', c.n); pay(c.price * REG, 'reg', 'Оформление машины'); S.cars[a.id] = { parts: full(), km: 0 }; S.use = a.id; S.tank = 25; got('car'); if (/^w/.test(a.id)) got('benz'); note('Куплена машина: ' + c.n); },
    sellcar() { const c = Object.hasOwn(S.cars, a.id) ? S.cars[a.id] : no('Это не ваша машина'); if (S.task) no('Сначала закончите задание'); const v = Object.values(c.parts), k = v.reduce((s, x) => s + x, 0) / v.length / 100; cash(CARS[a.id].price * SELL * (0.4 + 0.6 * k), 'sellcar', CARS[a.id].n); delete S.cars[a.id]; if (S.use === a.id) S.use = Object.keys(S.cars)[0] || null; note('Продана машина: ' + CARS[a.id].n); },
    usecar() { if (a.id && !Object.hasOwn(S.cars, a.id)) no('Это не ваша машина'); if (S.task) no('Сначала закончите задание'); S.use = a.id || null; },
    wear() { const c = S.cars[S.use]; if (!c) return; for (const k in PARTS) c.parts[k] = clamp(c.parts[k] - clamp(+a.d?.[k] || 0, 0, 100), 0, 100); c.km += clamp(+a.km || 0, 0, 50); },
    repair() { const c = S.cars[S.use] || no('Нет своей машины'), l = a.part === 'all' ? Object.keys(PARTS) : Object.hasOwn(PARTS, a.part) ? [a.part] : no('Нет такой детали'); pay(l.reduce((s, k) => s + partCost(S.use, k, c.parts[k]), 0) * 1.25, 'repair', 'Автосервис'); for (const k of l) c.parts[k] = 100; },
    // --- своё дело ---
    openbiz() { const b = Object.hasOwn(BIZ, a.type) ? BIZ[a.type] : no('Нет такого дела'); if (lvl() < b.level) no(`Нужен уровень ${b.level}, у вас ${lvl()}`); if (S.biz.length >= 3) no('Больше трёх дел сразу не удержать'); pay(b.cost, 'biz', b.n); const n = Math.round(b.need * 1.5); S.biz.push({ id: ++S.no, type: a.type, name: String(a.name || b.n).replace(/[<>&"]/g, '').slice(0, 24), t: now, stock: n, price: b.price, staff: [], gear: 100, lvl: 1, ads: 0, rep: 50, cash: 0, sum: { rev: 0, wage: 0, rent: 0, buy: 0, sold: 0, lost: 0 }, ev: null, evAt: now + 15e5, closed: false }); J('owner').done++; got('boss'); note('Открыто дело: ' + b.n); },
    stock() { const b = biz(), T = BIZ[b.type], n = clamp(Math.floor(fin(+a.n)), 1, 5000), room = store(b) - b.stock; if (n > room) no(`На складе место только для ${Math.max(0, Math.floor(room))}`); const c = Math.ceil(n * T.unit * (n > T.need * 2 ? 0.94 : 1)); fund(b, c, T.what); b.stock += n; b.sum.buy += c; },
    price() { const b = biz(), T = BIZ[b.type]; b.price = clamp(Math.round(fin(+a.n)), Math.ceil(T.unit * 0.8), T.price * 3); },
    hire() { const b = biz(), T = BIZ[b.type]; if (b.staff.length >= 2 + b.lvl * 2) no('Нет места для ещё одного работника'); const skill = clamp(Math.round(fin(+a.skill)), 30, 90); b.staff.push({ id: ++S.no, n: one(['Анвар', 'Фаридун', 'Сабрина', 'Тахмина', 'Искандар', 'Наргис', 'Комрон', 'Заррина'], r), skill, wage: Math.round(T.wage * (0.65 + skill / 180)), mood: 70 }); },
    wage() { const b = biz(), s = b.staff.find(v => v.id === +a.who) || no('Нет такого работника'); s.wage = clamp(Math.round(fin(+a.n)), Math.round(BIZ[b.type].wage * 0.5), BIZ[b.type].wage * 3); },
    fire() { const b = biz(), n = b.staff.length; b.staff = b.staff.filter(v => v.id !== +a.who); if (n === b.staff.length) no('Нет такого работника'); b.rep = clamp(b.rep - 1, 0, 100); },
    ads() { const b = biz(), T = BIZ[b.type], c = Math.round(T.need * T.price * 0.035) + 8; if (b.ads > now) no('Реклама уже идёт'); fund(b, c, 'Реклама'); b.ads = now + 36e5; },
    gear() { const b = biz(), T = BIZ[b.type]; if (b.gear > 95) no('Оборудование в порядке'); fund(b, T.cost * 0.05 * (100 - b.gear) / 100, 'Обслуживание'); b.gear = 100; },
    grow() { const b = biz(), T = BIZ[b.type]; if (b.lvl >= 4) no('Дальше расширять некуда'); fund(b, T.cost * 0.55 * b.lvl, 'Расширение'); b.lvl++; note(`${b.name}: расширение до уровня ${b.lvl}`); },
    event() { const b = biz(); if (!b.ev) no('Проблем нет'); const o = EVENTS[b.ev.k].o[+a.i] || no('Нет такого решения'); fund(b, o[1] * 0.35 * BIZ[b.type].cost, o[0]); b.rep = clamp(b.rep + o[2], 0, 100); b.gear = clamp(b.gear + (o[3] || 0), 0, 100); b.ev = null; out = { ok: o[2] > 0, why: o[4] }; },
    take() { const b = biz(); const n = clamp(Math.floor(fin(+a.n)), 0, Math.max(0, Math.floor(b.cash))); if (!n) no('В кассе пусто'); b.cash -= n; cash(n, 'profit', b.name); J('owner').sum += n; },
    put() { const b = biz(), n = Math.floor(fin(+a.n)); if (n < 1) no('Неверная сумма'); pay(n, 'invest', b.name); b.cash += n; b.closed = false; },
    closebiz() { const b = biz(), T = BIZ[b.type]; cash(T.cost * 0.4 + Math.max(0, b.cash) + b.stock * T.unit * 0.4, 'sellbiz', b.name); S.biz = S.biz.filter(v => v !== b); note('Дело продано: ' + b.name); },
    bizzes() { },
  };
  function fund(b, n, what) { n = Math.ceil(n); if (!n) return; if (b.cash >= n) b.cash -= n; else { const own = n - Math.max(0, Math.floor(b.cash)); pay(own, 'invest', `${b.name}: ${what}`); b.cash -= n - own; } }
  for (const b of S.biz) tick(b, now, r);
  // отказ не отменяет того, что случилось само: прошло время, кончилась смена, списана плата за жильё
  const calm = structuredClone(S), done = log.length;
  try { if (!Object.hasOwn(C, cmd)) no('Нет такой команды'); C[cmd](); } catch (e) { if (!(e instanceof Refuse)) throw e; calm.flags = S.flags; if (S.flagAt) calm.flagAt = S.flagAt; return { S: calm, log: log.slice(0, done), out: null, err: e.message }; }
  if (S.biz.length) { const o = J('owner'), p = o.sum; o.rank = Math.min(5, (p > 1500) + (p > 6000) + (p > 20000) + (p > 60000) + (p > 150000)); }
  return { S, log, out };
}

// --- как живёт бизнес между заходами ---
export const store = b => Math.ceil(BIZ[b.type].need * 4 * (1 + 0.6 * (b.lvl - 1)));
export const EVENTS = { // вопрос, решения: [текст, цена (доля стоимости дела), репутация, оборудование, пояснение]
  queue: { t: 'Очередь и недовольные покупатели', o: [['Скидка и извинения', 0.004, 6, 0, 'Люди оценили честность'], ['Сделать вид, что всё хорошо', 0, -9, 0, 'Плохие отзывы расходятся быстро']] },
  broken: { t: 'Сломалось оборудование', o: [['Вызвать мастера', 0.012, 3, 25, 'Работа не остановилась'], ['Чинить самому кое-как', 0.002, -3, 5, 'Сломается снова']] },
  check: { t: 'Пришла проверка (игровая)', o: [['Показать все бумаги и исправить замечания', 0.006, 5, 0, 'Замечаний больше нет'], ['Попробовать «договориться»', 0.02, -14, 0, 'Проверяющий отказался и записал нарушение']] },
  late: { t: 'Поставщик задержал товар', o: [['Доплатить за срочную доставку', 0.007, 4, 0, 'Полки полные'], ['Ждать', 0, -5, 0, 'Часть покупателей ушла']] },
  staff: { t: 'Работник просит выходной', o: [['Отпустить и заплатить', 0.003, 4, 0, 'Команда вам доверяет'], ['Отказать', 0, -4, 0, 'Настроение в команде упало']] },
};
export function tick(b, now, r = Math.random) {
  const T = BIZ[b.type]; let left = clamp((now - b.t) / 36e5, 0, 10); b.t = now; if (b.closed) return;
  while (left > 1e-6) { const h = Math.min(left, 0.25); left -= h;
    const want = T.need * (T.price / b.price) ** 1.7 * (0.5 + b.rep / 100) * (b.ads > now ? 1.35 : 1) * (1 + 0.45 * (b.lvl - 1)) * h, cap = b.staff.reduce((s, p) => s + T.cap * (0.55 + p.skill / 140) * (0.7 + p.mood / 230), 0) * (b.gear > 25 ? 0.55 + 0.45 * b.gear / 100 : 0.3) * h, sold = Math.min(want, cap, b.stock);
    b.stock -= sold; if (T.rot) b.stock *= 1 - T.rot * h; const wage = b.staff.reduce((s, p) => s + p.wage, 0) * h, rent = T.rent * (1 + 0.5 * (b.lvl - 1)) * h; b.cash += sold * b.price - wage - rent;
    Object.assign(b.sum, { rev: b.sum.rev + sold * b.price, wage: b.sum.wage + wage, rent: b.sum.rent + rent, sold: b.sum.sold + sold, lost: b.sum.lost + want - sold });
    b.gear = clamp(b.gear - (T.wear || 1) * (sold > 0 ? 2.4 : 0.4) * h, 0, 100); b.rep = clamp(b.rep + (sold >= want * 0.92 ? 2.2 : -5 * (1 - sold / (want || 1))) * h + (b.price > T.price * 1.35 ? -3 * h : 0), 0, 100);
    for (const p of b.staff) p.mood = clamp(p.mood + ((p.wage / (T.wage * (0.65 + p.skill / 180)) - 0.97) * 30 + (cap < want ? -1.5 : 0.5)) * h, 0, 100); b.staff = b.staff.filter(p => p.mood > 12);
    if (b.cash < -T.cost * 0.08) { b.closed = true; b.staff = []; b.rep = clamp(b.rep - 10, 0, 100); break; }
  }
  if (b.ev && now > b.ev.until) { b.rep = clamp(b.rep - 8, 0, 100); b.ev = null; }
  if (!b.ev && now > b.evAt) { b.ev = { k: one(Object.keys(EVENTS), r), until: now + 72e5 }; b.evAt = now + 24e5 + r() * 24e5; }
}
export { go, JOBS, STEPS, BIZ, CARS, HOMES, PRICE, PARTS, partCost, LIMIT };
