// Жизнь и законы в игре: время суток, силы, деньги, работа, права, штрафы.
// Нормы и размеры взысканий — из Кодекса РТ об административных правонарушениях (текст Национального центра
// законодательства, ncz.tj, поправки до 2025 года; закон № 2237 от 16.02.2026 ещё не учтён). Деньги, баллы и документы — игровые, юридической силы не имеют.
import { getProfile, saveProfile, fullName, lifeKey } from './profile.js';
import { server } from './net/server.js';
import { createEconomy } from './economy/client.js';
import { createWork } from './work.js';
import { UNIT, HOMES, CARS, PRICE, PARTS, ITEMS, BAG } from './economy/config.js';

const RATE = 0.5; // сколько игровых минут проходит за секунду: сутки — 48 минут
const OPEN = { 2: [8, 22], 5: [8, 23], 6: [7, 22], 12: [7, 23], 0: [7, 23] }; // часы работы

// Люди, которые звонят герою. go — цепочка мест: 'home' или номер категории
const CALLS = [
  { who: 'Мама', text: 'Купи, пожалуйста, хлеб и занеси домой. Я соскучилась.', from: 9, to: 20, go: [[6, 'Купить хлеб'], ['home', 'К маме']], buy: 'bread', mood: 15, rep: 1, end: 'Мама рада. Вас накормили', food: 40 },
  { who: 'Бабушка', text: 'Кончились лекарства, а мне тяжело идти. Поможешь?', from: 8, to: 20, go: [[2, 'Купить лекарство'], ['home', 'К бабушке']], buy: 'medicine', mood: 18, rep: 3, end: 'Бабушке легче. Вы молодец' },
  { who: 'Фаррух, друг', text: 'Я приехал, стою с сумками. Подъедешь за мной?', from: 7, to: 23, go: [[10, 'Встретить Фарруха'], [3, 'Довезти Фарруха']], mood: 12, rep: 1, pay: true, end: 'Фаррух добрался и оставил деньги на бензин', car: true },
  { who: 'Сосед дядя Карим', text: 'Привезли мебель, один не подниму. Зайдёшь помочь?', from: 9, to: 20, go: [['home', 'Помочь соседу']], mood: 8, rep: 3, energy: -15, food: 25, end: 'Мебель занесли. Сосед угостил пловом' },
  { who: 'Мадина, подруга', text: 'Хорошая погода. Погуляем в парке?', from: 10, to: 21, go: [[12, 'Прогулка с Мадиной']], mood: 22, end: 'Отлично погуляли' },
  { who: 'Двоюродный брат', text: 'Сегодня той! Приходи, будет вся семья.', from: 11, to: 20, go: [[6, 'Купить подарок'], [5, 'На той']], buy: 'gift', mood: 30, rep: 5, food: 100, end: 'Большой праздник, вся семья вместе' },
];

// law — как написано в кодексе, u — сколько показателей берёт игра (середина), p — игровые баллы
export const LAWS = {
  speed1: { n: 'Превышение скорости на 10–30 км/ч', art: 'ст. 325, ч. 1', law: 'от 1 до 2 показателей', u: 1.5, p: 1 },
  speed2: { n: 'Превышение скорости больше чем на 30 км/ч', art: 'ст. 325, ч. 2', law: 'от 2 до 3 показателей', u: 2.5, p: 3 },
  red: { n: 'Проезд на красный свет', art: 'ст. 318', law: 'от 3 до 5 показателей', u: 4, p: 3 },
  ped: { n: 'Не пропустили пешехода на переходе', art: 'ст. 324', law: '1 показатель', u: 1, p: 3 },
  lane: { n: 'Езда по встречной полосе', art: 'ст. 324 (разметка дорог)', law: '1 показатель', u: 1, p: 3 },
  oneway: { n: 'Езда навстречу по односторонней дороге', art: 'ст. 324 (дорожные знаки)', law: '1 показатель', u: 1, p: 3 },
  lights: { n: 'Езда в темноте без фар', art: 'ст. 324', law: '1 показатель', u: 1, p: 1 },
  park: { n: 'Остановка на пешеходном переходе', art: 'ст. 324', law: '1 показатель', u: 1, p: 1 },
  crash: { n: 'Авария с повреждением имущества', art: 'ст. 333, ч. 1', law: 'от 3 до 5 показателей или лишение прав на 3–6 месяцев', u: 4, p: 2 },
  hit: { n: 'Наезд на пешехода', art: 'ст. 333, ч. 3', law: 'от 10 до 15 показателей или лишение прав (при лёгком вреде здоровью)', u: 12.5, p: 6 },
  leave: { n: 'Уехали с места аварии', art: 'ст. 334', law: 'от 5 до 7 показателей или лишение прав от 6 месяцев до 1 года', u: 6, p: 5 },
  walk: { n: 'Переход дороги в неположенном месте', art: 'ст. 340, ч. 1', law: 'предупреждение или половина показателя', u: 0.5, p: 0 },
};
const MORE_LAWS = [ // в игре — причина, почему так нельзя или не получится
  { n: 'Езда без права на вождение', art: 'ст. 336, ч. 1', law: '250 показателей', game: 'Без прав можно ездить только с инструктором' },
  { n: 'Езда в состоянии опьянения', art: 'ст. 332', law: '300 показателей или арест на 15 суток с лишением прав на 5 лет', game: 'В игре такой возможности нет' },
  { n: 'Водитель не взял с собой документы', art: 'ст. 338, ч. 1', law: 'предупреждение', game: 'Права всегда лежат в телефоне героя' },
];

const QUIZ = [ // первый ответ верный, при показе порядок перемешивается
  ['Горит красный, дорога пустая. Что делать?', ['Стоять и ждать зелёного', 'Проехать осторожно', 'Посигналить и проехать'], 'Неподчинение сигналу светофора — ст. 318: от 3 до 5 показателей.'],
  ['На переходе идёт человек, вы подъезжаете. Ваши действия?', ['Остановиться и пропустить', 'Объехать его', 'Посигналить, чтобы поторопился'], 'Несоблюдение правил пешеходных переходов — ст. 324.'],
  ['С какого превышения скорости кодекс назначает штраф?', ['От 10 км/ч', 'От 30 км/ч', 'От 50 км/ч'], 'Ст. 325: ч. 1 — от 10 до 30 км/ч, ч. 2 — больше 30 км/ч.'],
  ['Стемнело. Что обязательно включить?', ['Фары', 'Музыку', 'Аварийные огни'], 'Осветительные приборы в тёмное время — ст. 324.'],
  ['Вы задели чужую машину. Что делать?', ['Остаться на месте аварии', 'Уехать, если никто не видел', 'Уехать и вернуться завтра'], 'Оставление места происшествия — ст. 334: до лишения прав.'],
  ['Можно ли ехать по тротуару, чтобы объехать пробку?', ['Нет', 'Да, если медленно', 'Да, если нет людей'], 'Движение по тротуарам запрещает ст. 324.'],
  ['Сзади скорая с сиреной. Что делать?', ['Уступить ей дорогу', 'Ехать как ехали', 'Ускориться, чтобы не мешать'], 'Не пропустить транспорт с преимуществом — ст. 318.'],
  ['Где нельзя останавливать машину?', ['На перекрёстке и пешеходном переходе', 'На стоянке', 'Во дворе своего дома'], 'Остановка в зоне перекрёстков и переходов — ст. 324.'],
  ['Друг без прав просит дать порулить. Ваш ответ?', ['Нет, это запрещено', 'Да, если рядом сижу я', 'Да, если дорога пустая'], 'Передача руля человеку без прав — ст. 336, ч. 2: 200 показателей и лишение прав на 5 лет.'],
  ['Что грозит за руль в состоянии опьянения?', ['300 показателей или арест с лишением прав на 5 лет', 'Только предупреждение', 'Штраф в 1 показатель'], 'Ст. 332.'],
  ['Где пешеходу переходить улицу?', ['По пешеходному переходу', 'Где ближе', 'Где меньше машин'], 'Переход в неустановленном месте — ст. 340.'],
  ['На дороге затор. Можно объехать его по встречной?', ['Нет', 'Да, если быстро', 'Да, с включёнными фарами'], 'Выезд на встречную при заторе — ст. 325, ч. 4: от 5 до 7 показателей.'],
];

const fresh = () => ({ v: 1, mood: 70, nextCall: 0, lastCall: -1, name: '', no: 100000 + Math.floor(Math.random() * 900000), t: 8 * 60, food: 85, energy: 100, health: 100, rep: 50, fuel: 25, park: 30, home: null, warned: 0, yields: 0,
  lic: { theory: false, ok: false, stop: false, no: 0, day: 0, pts: 0 }, fines: [], jobs: { taxi: 0, courier: 0, earned: 0 } });

export function createLife(g) { // g — то, что даёт игра: $, st, walker, pois, crowd, toast…
  const { $, st, walker, toast } = g, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const KEY = lifeKey(), net = server.on, EPOCH = Date.UTC(2026, 0, 1), cityT = () => (g.serverNow() - EPOCH) / 1000 * RATE; // в сетевой игре время города одно на всех
  let S = fresh(), before = null, sentAt = performance.now();
  try { const old = JSON.parse(localStorage.getItem(KEY)); before = old?.v === 1 ? old : null; if (before) S = { ...S, ...old, lic: { ...S.lic, ...old.lic }, jobs: { ...S.jobs, ...old.jobs } }; } catch { /* нет сохранения */ }
  const who = getProfile(); if (who) { S.name = fullName(who); if (who.move) S.home = null; } // новый дом герой займёт, когда выйдет на улицу
  if (net) { S.d0 ??= Math.floor(cityT() / 1440); S.t = cityT() - S.d0 * 1440; }
  const pass = m => { if (!net) S.t += m; }; // «прошло время»: в общем городе оно идёт само
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch { /* хранилище закрыто */ } if (net && performance.now() - sentAt > 20000) push(); };
  const push = keep => { sentAt = performance.now(); return server.call('save', { life: S }, { keep }); };
  addEventListener('pagehide', () => { save(); if (net) push(true); }); document.addEventListener('visibilitychange', () => { if (document.hidden && net) push(true); });
  // деньги, опыт, должность, машины и бизнес — в экономике; здесь только силы, время и дорога
  const E = createEconomy({ pois: g.pois, old: before && 'money' in before ? before : null, name: fullName(who || {}) || S.name || 'Житель', changed: () => { if (open) later(); } }), buy = async (what, more = {}) => { const o = await E.run('buy', { what, ...more }); if (!o.ok) toast(o.err, true); return o.ok; };
  for (const k of ['money', 'place', 'own', 'useOwn', 'car']) delete S[k]; if (!E.online) S.lic.ok = S.lic.ok && E.S.lic; const deed = kind => E.run('deed', { kind });

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const day = () => Math.floor(S.t / 1440) + 1, hour = () => S.t / 60 % 24, dark = () => hour() >= 19 || hour() < 6;
  const hhmm = (t = S.t) => String(Math.floor(t / 60 % 24)).padStart(2, '0') + ':' + String(Math.floor(t % 60)).padStart(2, '0');
  const sum = n => `${Math.round(n).toLocaleString('ru-RU')} сомони`, unpaid = () => E.S.fines;
  const learner = () => !S.lic.ok || S.lic.stop;
  const gotOwn = () => W.mine(), tank = () => gotOwn() ? 'fuel' : 'park';
  let learn = false, exam = null, lamps = false, scene = null, limit = 60, last = {}, clock = 0, saveIn = 5, tab = 'life', open = false, quiz = null, act = null;

  // --- ограничения скорости: Правила дорожного движения РТ, Постановление Правительства № 323 от 29.06.2017 (mmih.tj, документ 129930) ---
  // п. 132: в населённом пункте не больше 60, в жилых зонах и дворах не больше 20; п. 134: знак 3.24 меняет предел — такие участки взяты с карты
  const ZONE = 20;
  const lim = new Map(); let base = 60;
  g.limits.then(d => { base = limit = d.def; for (let i = 0; i < d.p.length; i += 3) { const k = Math.floor(d.p[i] / 20) + ',' + Math.floor(d.p[i + 1] / 20); lim.get(k)?.push(i) ?? lim.set(k, [i]); } lim.p = d.p; }).catch(e => console.warn('скорости', e));
  function limitAt(x, z) {
    let best = 12, v = base; const p = lim.p; if (!p) return v;
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (const i of lim.get((Math.floor(x / 20) + a) + ',' + (Math.floor(z / 20) + b)) || []) { const d = Math.hypot(p[i] - x, p[i + 1] - z); if (d < best) { best = d; v = p[i + 2]; } }
    let near = 1.5, yard = false; g.nearTiles(x, z, 2, t => { for (const s of t.roadGrid?.get(Math.floor(x / 16) + ',' + Math.floor(z / 16)) || []) { if (s[8] > 5) continue; const dx = s[3] - s[0], dz = s[4] - s[1], k = clamp(((x - s[0]) * dx + (z - s[1]) * dz) / (dx * dx + dz * dz || 1), 0, 1), d = Math.hypot(s[0] + dx * k - x, s[1] + dz * k - z) - s[6]; if (d < near) { near = d; yard = s[8] === 5 || s[8] === 4 && s[6] < 2.75; } } }); // чья это дорога: двор и жилая зона или улица
    return yard ? Math.min(v, ZONE) : v;
  }

  // --- где машина относительно дороги ---
  function lane(x, z, y, fx, fz) {
    let best = 1e9, r = null, junction = false;
    g.nearTiles(x, z, 2, t => { for (const s of t.roadGrid.get(Math.floor(x / 16) + ',' + Math.floor(z / 16)) || []) {
      if (s[8] > 4) continue;
      const dx = s[3] - s[0], dz = s[4] - s[1], L = Math.hypot(dx, dz); if (L < 0.1) continue;
      const k = clamp(((x - s[0]) * dx + (z - s[1]) * dz) / (L * L), 0, 1), ox = x - s[0] - dx * k, oz = z - s[1] - dz * k, d = Math.hypot(ox, oz);
      if (d > s[6] || Math.abs(s[2] + (s[5] - s[2]) * k - y) > 3) continue;
      if (s[7] < 1 || s[7] > 6) { junction = true; continue; }
      if (d < best) { best = d; r = { mt: s[7], w: s[6] * 2, dir: (dx * fx + dz * fz) / L, off: ox * -fz + oz * fx, side: Math.sign(ox * dz - oz * dx) }; }
    } });
    return junction ? null : r;
  }
  const zebras = (x, z, r) => { const out = []; g.nearTiles(x, z, r, t => { for (const q of t.zebras) if (Math.abs(q.x - x) < r && Math.abs(q.z - z) < r) out.push(q); }); return out; };

  // --- нарушения ---
  function violate(id, detail = '') {
    if (clock - (last[id] ?? -99) < (id === 'speed1' || id === 'speed2' ? 20 : 10)) return false;
    last[id] = clock; const L = LAWS[id];
    if (id !== 'walk' && learn) { // с инструктором: без штрафа, но ошибка на экзамене считается
      if (exam) { exam.bad++; if (exam.bad > 1) { exam = null; g.cancel(); ticket(L, 'Экзамен не сдан: две ошибки. Попробуйте ещё раз', detail); return true; } }
      ticket(L, exam ? 'Ошибка на экзамене: 1 из 1 допустимой' : 'Инструктор: с правами был бы штраф', detail); return true;
    }
    if (id === 'walk' && S.warned < 1) { S.warned++; ticket(L, 'Предупреждение. В следующий раз — штраф', detail); return true; }
    const f = { id, sum: Math.round(L.u * UNIT), t: S.t, at: g.streetAt(g.me().x, g.me().z), detail, paid: false }; W.fined(); E.run('fine', { law: id }).then(o => { if (o.out) f.no = o.out.no; badge(); });
    S.fines.unshift(f); if (S.fines.length > 40) S.fines.length = 40;
    S.lic.pts = Math.min(10, S.lic.pts + L.p); S.lastBad = day();
    let text = `Штраф ${sum(f.sum)}` + (L.p ? ` · баллов ${S.lic.pts} из 10` : '');
    if (S.lic.pts >= 10 && !S.lic.stop) { S.lic.stop = true; S.lic.theory = false; E.run('unlicense'); learn = false; text = 'Набрано 10 баллов. Права приостановлены: сдайте экзамен заново'; }
    ticket(L, text, detail); save(); return true;
  }
  // камера: снимает сразу, без ожидания
  function radar() { const kmh = Math.abs(st.v) * 3.6; if (kmh <= limit + 10) return false; over = 0; violate(kmh > limit + 30 ? 'speed2' : 'speed1', `Камера: ${Math.round(kmh)} км/ч, разрешено ${limit}`); return true; }
  let ticketTimer = 0;
  function ticket(L, text, detail) {
    $('ticket').innerHTML = `<b>${esc(L.n)}</b>${detail ? `<span>${esc(detail)}</span>` : ''}<span>${esc(text)}</span><small>Кодекс об адм. правонарушениях, ${esc(L.art)}</small>`;
    $('ticket').hidden = false; clearTimeout(ticketTimer); ticketTimer = setTimeout(() => { $('ticket').hidden = true; }, 6500); badge();
  }
  $('ticket').onclick = () => { $('ticket').hidden = true; show('fines'); };

  let over = 0, was = 60, wrong = 0, dim = 0, prev = null;
  function road(dt) {  // правила для водителя, каждый шаг игры
    const v = Math.abs(st.v), kmh = v * 3.6, fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw), s = Math.sign(st.v) || 1;
    if (limit < was) over = -4; was = limit; over = kmh > limit + 10 ? over + dt : Math.min(over, 0); // въехал в зону с меньшим пределом — есть время притормозить
    if (over > 2) { over = 0; violate(kmh > limit + 30 ? 'speed2' : 'speed1', `${Math.round(kmh)} км/ч, разрешено ${limit}`); }
    const l = v > 3 && st.v > 0 ? lane(st.x, st.z, st.y, fx, fz) : null, against = l && l.mt >= 4 ? l.dir < -0.85 : l && Math.abs(l.dir) > 0.85 && l.off < -1.2;
    wrong = against ? wrong + dt : 0;
    if (wrong > (l?.mt === 1 ? 4 : 2)) { wrong = 0; violate(l.mt >= 4 ? 'oneway' : 'lane'); }
    dim = dark() && !lamps && v > 3 ? dim + dt : 0; if (dim > 20) { dim = 0; violate('lights'); }
    // проехал переход, по которому шёл человек
    if (v > 2) for (const o of g.crowd.pool) {
      const q = o.cz; if (!o.on || !q || o.s !== 'cross') continue;
      const a = (q.x - st.x) * fx * s + (q.z - st.z) * fz * s, b = -(o.x - st.x) * fz + (o.z - st.z) * fx;
      if (a < 0 && a > -v * dt - 0.3 && Math.abs(b) < 4.5) violate('ped');
      }
    if (scene && Math.hypot(scene.x - st.x, scene.z - st.z) > 70) { leaveScene(); }
  }
  function leaveScene() { const k = scene.kind; scene = null; violate('leave', k === 'car' ? 'Аварию не оформили' : 'Помощь пострадавшему не вызвана'); }
  // --- пешеходы переходят перед машиной ---
  function callWalkers() {
    if (g.mode() !== 'drive' || st.v < 3 || g.crowd.pool.filter(o => o.on && o.cz).length > 1) return;
    const fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw);
    for (const q of zebras(st.x, st.z, 95)) {
      const a = (q.x - st.x) * fx + (q.z - st.z) * fz, b = -(q.x - st.x) * fz + (q.z - st.z) * fx;
      if (a < 30 + st.v || a > 90 || Math.abs(b) > 10 || clock - (q.used ?? -99) < 45 || Math.abs(q.dx * fx + q.dz * fz) > 0.6) continue;
      q.used = clock; if (Math.random() > 0.6) continue;
      let light = null; g.nearTiles(q.x, q.z, 25, t => { for (const L of t.lights) if (Math.hypot(L.x - q.x, L.z - q.z) < 22 && Math.cos(L.hd) * fx + Math.sin(L.hd) * fz > 0.7) light = L; });
      // у светофора идёт, только когда машинам красный и хватит времени; без светофора — когда машина ещё далеко
      g.crowd.cross(q, () => light ? g.pedGreen(light, g.time()) && g.signal(light, g.time() + Math.min(9, q.len / 1.3)) === 0 && !g.carsNear(q.x, q.z, 22) : true);
      return;
    }
  }
  const events = {
    scare(o) { if (g.mode() === 'drive') violate('ped', 'Человеку пришлось отбежать'); },
    hit(o) { if (g.mode() !== 'drive' || clock - (last.hit ?? -99) < 10) return; scene = { x: st.x, z: st.z }; st.v *= 0.4; violate('hit', 'Остановитесь и вызовите скорую'); },
    crossed(o) { if (o.kind && g.mode() === 'drive') { deed('yield'); if (S.yields++ < 3) toast('Вы пропустили пешехода: репутация +1'); } },
  };
  function bump(v) { // удар о чужую машину
    if (clock - (last.crash ?? -99) < 4) return;
    W.damage(v); if (v > 8) S.health = clamp(S.health - (v - 8) * 3, 5, 100);
    scene = { x: st.x, z: st.z, kind: 'car' }; violate('crash', 'Остановитесь и оформите аварию');
  }
  function crash(v) {
    if (v < 4 || clock - (last.crash ?? -99) < 4) return;
    W.damage(v); violate('crash', gotOwn() ? `Кузов: ${Math.round(W.part('body'))}%` : 'Машину чинит владелец');
  }

  // --- жизнь ---
  let feet = 0;
  let zin = null;
  function redWalk() { // переход со светофором: пока машинам горит зелёный, пешеходам — красный человечек
    let on = null;
    for (const q of zebras(walker.x, walker.z, 14)) { const dx = walker.x - q.x, dz = walker.z - q.z, k = dx * q.dx + dz * q.dz; if (Math.abs(k) < q.len / 2 - 0.3 && Math.abs(-dx * q.dz + dz * q.dx) < 2.6) { on = q; on.k = k; } }
    if (!on) { zin = null; return; }
    if (on.light === undefined) { on.light = null; g.nearTiles(on.x, on.z, 30, t => { for (const L of t.lights) { const dx = on.x - L.x, dz = on.z - L.z, c = Math.cos(L.hd), s = Math.sin(L.hd), f = dx * c + dz * s; if (f > 0 && f < 10 && Math.abs(-dx * s + dz * c) < on.len && Math.abs(on.dx * c + on.dz * s) < 0.4) on.light = L; } }); }
    if (!on.light) return;
    if (!zin || zin.q !== on) zin = { q: on, k0: on.k, done: false };
    if (!zin.done && Math.abs(on.k - zin.k0) > 3 && g.signal(on.light, g.time()) === 2) { zin.done = true; violate('walk', 'Красный сигнал для пешеходов: дождитесь зелёного человечка'); }
  }
  function onFoot() { // пеший переход дороги: пересёк ось широкой улицы вне перехода
    const l = lane(walker.x, walker.z, walker.y, 0, 1);
    if (l && l.w > 7 && prev && prev !== l.side && clock - feet < 1.5 && !zebras(walker.x, walker.z, 9).length) violate('walk', 'Перейдите по «зебре» или через подземный переход');
    redWalk();
    prev = l ? l.side : null; if (l) feet = clock;
  }
  function step(dt) {
    clock += dt; const mins = dt * RATE; S.t += mins; if (net) { const d = cityT() - S.d0 * 1440 - S.t; S.t += Math.abs(d) > 5 ? d : d * Math.min(1, dt); } dt = mins; // дальше dt — игровые минуты
    const drive = g.mode() === 'drive', v = drive ? Math.abs(st.v) : walker.v, real = dt / RATE;
    S.mood = clamp(S.mood - dt * 0.03, 0, 100);
    S.food = clamp(S.food - dt * (v > 2.6 && !drive ? 0.17 : 0.1), 0, 100);
    S.energy = clamp(S.energy - dt * (v > 2.6 && !drive ? 0.16 : 0.085) * (S.mood < 25 ? 1.4 : 1), 0, 100);
    S.health = clamp(S.health + dt * (!S.food ? -0.12 : S.food > 50 && S.energy > 30 ? 0.03 : 0), 0, 100);
    W.track(real); if (drive) { const k = tank(); S[k] = Math.max(0, S[k] - v * real * (k === 'fuel' ? CARS[E.S.use].use / 1000 : 0.0003)); road(real); } else if (g.mode() === 'walk' && !g.riding()) { onFoot(); if (scene && Math.hypot(scene.x - walker.x, scene.z - walker.z) > 70) { leaveScene(); } }
    if (Math.floor(S.t / 1440) > Math.floor((S.t - dt) / 1440)) midnight();
    if ((saveIn -= real) < 0) { saveIn = 5; save(); }
    if (S.health <= 0) faint();
  }
  function midnight() { E.run('day').then(o => { if (o.out) toast(`Новый день. ${HOMES[E.S.home].n}: −${o.out.rent} сомони`); }); if (S.lastBad !== day() - 1 && S.lic.pts) S.lic.pts--; }
  function faint() {
    const p = near(1); S.health = 60; S.food = Math.max(S.food, 60); S.energy = Math.max(S.energy, 60); E.run('ward').then(() => E.run('hello', me())); pass(180);
    if (p) { g.teleport(p); g.enterRoom('hospital', { ward: true }); } toast('Вам стало плохо от голода. Больница вас подлечила', true); save();
  }
  const near = c => { const m = g.me(); let b = 1e9, r = null; for (const p of g.pois) if (p.c === c) { const d = Math.hypot(p.rx - m.x, p.rz - m.z); if (d < b) { b = d; r = p; } } return r; };
  const me = () => { const m = g.me(); return { x: m.x, z: m.z }; };
  const until7 = () => { const h = hour(); return Math.ceil(((h < 7 ? 7 : 31) - h) * 60) + 1; };
  let fading = false;
  function skip(text, mins, fn) { // затемнение: прошло время
    if (fading) return; fading = true; $('fade').textContent = text; $('fade').hidden = false; requestAnimationFrame(() => $('fade').classList.add('on'));
    setTimeout(() => { const d0 = day(); pass(mins); for (let d = d0; d < day(); d++) midnight(); fn(); g.crowd.clear(); save(); tick(); }, 450);
    setTimeout(() => { $('fade').classList.remove('on'); setTimeout(() => { $('fade').hidden = true; fading = false; }, 450); }, 1500);
  }
  const sleep = () => skip('Вы спите…', until7(), wake), fill = o => { for (const k of ['food', 'energy', 'mood', 'health']) if (o[k]) S[k] = clamp(S[k] + o[k], 0, 100); if (o.fuel) S.fuel = clamp(S.fuel + o.fuel, 0, 80); };
  const wake = () => { S.energy = 100; S.mood = clamp(S.mood + 5 + E.S.home * 8, 0, 100); S.food = clamp(S.food - 20, 10, 100); S.health = clamp(S.health + 15, 0, 100); toast(`Вы выспались. ${hhmm()}, день ${day()}`); save(); };

  function findAct() { // что можно сделать прямо здесь — одна кнопка
    if (g.mode() === 'room') return roomAct();
    const m = g.me(), drive = g.mode() === 'drive', at = (p, r) => Math.min(Math.hypot(p.rx - m.x, p.rz - m.z), Math.hypot(p.x - m.x, p.z - m.z)) < r;
    if (scene?.kind === 'car' && Math.abs(st.v) < 1) return ['Оформить аварию', () => { scene = null; pass(20); toast('Дорожная служба оформила аварию. Можно ехать'); }];
    if (scene && Math.abs(st.v) < 1) return ['Вызвать скорую', () => { scene = null; deed('aid'); toast('Скорая едет. Вы поступили правильно'); }];
    if (drive && Math.abs(st.v) > 1) return null;
    if (drive && S[tank()] <= 0) return [gotOwn() ? `Привезти бензин · ${PRICE.tow}` : 'Попросить бензин у парка', async () => { if (gotOwn()) await E.run('tow'); S[tank()] = 8; }];
    const doors = W.action(); if (doors) return doors;
    const goal = g.target();
    if (!drive && goal && g.stage() >= 3 && !exam && Math.hypot(goal.rx - m.x, goal.rz - m.z) > 450 && g.stopNear(m.x, m.z, 16)) { const far = Math.hypot(goal.rx - m.x, goal.rz - m.z); return [`Автобус · ${PRICE.bus}`, async () => { if (await buy('bus', { x: goal.rx, z: goal.rz })) skip('Вы едете на автобусе…', Math.round(10 + far / 320), () => g.teleport(goal)); }]; }
    if (S.home && !drive && at({ ...S.home, rx: S.home.x, rz: S.home.z }, 16)) return ['Войти домой', () => g.enterRoom('home' + E.S.home)];
    const need = [[8, drive && S[tank()] < 36, () => { if (!gotOwn()) return ['Заправить · платит парк', () => { S.park = 40; toast('Полный бак за счёт парка'); }]; const n = Math.max(1, Math.min(Math.ceil(40 - S.fuel), Math.floor(Math.max(0, E.S.money) / PRICE.fuel))); return [`Заправить ${n} л · ${Math.ceil(n * PRICE.fuel)}`, async () => { if (await buy('fuel', { n })) { S.fuel = Math.min(40, S.fuel + n); toast(`Залито ${n} л. В баке ${Math.round(S.fuel)} л`); } }]; }],
      [5, !drive, () => ['Войти в кафе', () => g.enterRoom('cafe')]],
      [6, !drive && S.food < 70, () => [`Купить еду · ${PRICE.snack}`, async () => { if (await buy('snack')) { S.food = clamp(S.food + 30, 0, 100); toast('Перекусили'); } }]],
      [1, !drive, () => ['Войти в больницу', () => g.enterRoom('hospital')]],
      [2, !drive && S.health < 95, () => [`Купить лекарство · ${PRICE.medicine}`, async () => { if (await buy('medicine')) { S.health = clamp(S.health + 25, 0, 100); toast('Стало лучше'); } }]],
      [3, !drive && (S.energy < 60 || dark()), () => [`Номер до утра · ${PRICE.hotel}`, async () => { if (await buy('hotel')) sleep(); }]],
      ...[12, 0].map(c => [c, !drive && S.mood < 80, () => ['Погулять час', () => skip('Вы гуляете…', 60, () => { S.mood = clamp(S.mood + 20, 0, 100); toast('Настроение лучше'); })]])];
    let best = 24, hit = null; // ближайшее из подходящих мест
    for (const [c, ok, make] of need) if (ok) for (const p of g.pois) if (p.c === c) { const d = Math.min(Math.hypot(p.rx - m.x, p.rz - m.z), Math.hypot(p.x - m.x, p.z - m.z)); if (d < best) { best = d; hit = [c, make]; } }
    if (hit) { const o = OPEN[hit[0]]; return !o || hour() >= o[0] && hour() < o[1] ? hit[1]() : [`Закрыто до ${o[0]}:00`, () => {}]; }
    return null;
  }
  let doing = false; const press = async () => { if (doing || !act) return; doing = true; try { await act[1](); } finally { doing = false; } tick(); }; // деньги списывает экономика: второе нажатие ждёт первое
  $('btnAct').onclick = press;

  let hints = {};
  const hint = (k, on, text) => { if (!on) hints[k] = 0; else if (!hints[k]) { hints[k] = 1; toast(text, true); } };
  // значки нужд: видны, только когда что-то на исходе
  const NEED = { food: '<path d="M7 3v7a2 2 0 0 0 4 0V3M9 3v18M17 3c-2 2-3 5-3 8h3v10"/>', energy: '<path d="M13 2L5 14h6l-1 8 8-12h-6z"/>', health: '<path d="M12 20s-7-4.6-7-10a4 4 0 0 1 7-2.5A4 4 0 0 1 19 10c0 5.4-7 10-7 10z"/>', mood: '<circle cx="12" cy="12" r="9"/><path d="M8.5 15.5c2-1.600 5-1.600 7 0M9 10h.01M15 10h.01"/>', fuel: '<path d="M5 21V5a2 2 0 0 1 2-2h5a2 2 0 0 1 2 2v16M4 21h11M7 8h5M14 11h2a2 2 0 0 1 2 2v4a1.5 1.5 0 0 0 3 0V9l-3-3"/>', car: '<path d="M14.5 6a4 4 0 0 0 5 5L11 19.5a2.100 2.100 0 0 1-3-3L16.5 8"/>' };
  let needsKey = '';
  const worst = () => Math.min(...Object.keys(PARTS).map(k => W.part(k)));
  function needs(drive) {
    const list = [['food', S.food, 35, 'Сытость'], ['energy', S.energy, 30, 'Силы'], ['health', S.health, 40, 'Здоровье'], ['mood', S.mood, 25, 'Настроение']];
    if (drive) list.push(['fuel', S[tank()] / 40 * 100, 25, 'Бензин'], ['car', worst(), 40, 'Состояние машины']);
    const low = list.filter(n => n[1] < n[2]), key = low.map(n => n[0] + Math.round(n[1])).join();
    $('fuel').style.setProperty('--f', clamp(S[tank()] / 40 * 100, 0, 100).toFixed(0) + '%'); $('fuel').classList.toggle('low', S[tank()] < 10);
    if (key === needsKey) return; needsKey = key; $('needs').hidden = !low.length;
    $('needs').innerHTML = low.map(n => `<span class="need${n[1] < n[2] / 2 ? ' bad' : ''}" title="${n[3]}"><svg viewBox="0 0 24 24" aria-hidden="true">${NEED[n[0]]}</svg><span aria-label="${n[3]}">${Math.max(0, Math.round(n[1]))}%</span></span>`).join('');
  }
  function tick() { // раз в 0,4 с
    const drive = g.mode() === 'drive', m = g.me();
    if (!S.home && g.mode() === 'walk') {
      S.home = { n: 'Дом: комната в общежитии', x: Math.round(walker.x), z: Math.round(walker.z) }; const p = getProfile();
      if (p?.move && p.home) { S.home = { n: 'Дом: комната в общежитии', x: p.home.x, z: p.home.z }; S.addr = [p.home.label, p.home.no].filter(Boolean).join(', '); saveProfile({ ...p, move: false }); save(); }
    }
    limit = drive ? limitAt(st.x, st.z) : limit;
    $('limit').hidden = !drive; $('limit').textContent = limit; $('limit').classList.toggle('over', drive && Math.abs(st.v) * 3.6 > limit + 1);
    $('clock').textContent = hhmm();
    if (S.food > 0 && S.health <= 0) S.health = 1;
    act = open ? null : findAct(); $('btnAct').hidden = !act; if (act) $('btnAct').textContent = act[0];
    $('btnLight').hidden = !(drive && (dark() || lamps)); $('btnLight').setAttribute('aria-pressed', lamps);
    hint('food', S.food < 20, 'Вы голодны. Найдите кафе: телефон → «Где поесть»'); hint('energy', S.energy < 15, 'Вы устали. Идите домой спать'); hint('fuel', drive && S[tank()] < 5, 'Бензин кончается. Нужна заправка'); hint('dark', drive && dark() && !lamps, 'Стемнело. Включите фары');
    for (const o of g.crowd.pool) if (o.on && o.cz && o.s === 'cross' && Math.abs(st.v) < 2 && Math.hypot(o.cz.x - st.x, o.cz.z - st.z) < 30) o.kind = true;
    callWalkers(); W.tick(); badge(); phoneCall(); needs(drive);
    hint('mood', S.mood < 20, 'Настроение на нуле. Погуляйте в парке или помогите близким');
    if (open && tab === 'life' && !quiz) $('meters') && ($('meters').innerHTML = meters());
  }
  function badge() { const n = unpaid().length; $('badge').hidden = !n; $('badge').textContent = n; }

  // --- работа ---
  // --- звонки близких ---
  let call = null, callEnds = 0;
  function phoneCall() {
    if (call) { if (clock > callEnds) answer(false); return; }
    if (!S.nextCall) S.nextCall = S.t + 25;
    if (S.t < S.nextCall || open || choice || work || W.open || E.S.task || busyRoom || fading || g.busy() || exam || scene || g.mode() === 'drive' && Math.abs(st.v) > 1.5) return;
    const h = hour(), list = CALLS.map((c, i) => [c, i]).filter(([c, i]) => i !== S.lastCall && h >= c.from && h < c.to && E.S.money >= (c.buy ? PRICE[c.buy] : 0) && (!c.car || !learner())); if (!list.length) { S.nextCall = S.t + 60; return; }
    const [c, i] = list[Math.floor(Math.random() * list.length)]; call = c; S.lastCall = i; callEnds = clock + 25; g.sound.ring();
    $('callWho').textContent = c.who; $('callText').textContent = c.text; $('call').hidden = false;
  }
  function answer(yes) {
    const c = call; call = null; $('call').hidden = true; S.nextCall = S.t + 200 + Math.random() * 160; if (!c) return;
    if (!yes) { S.mood = clamp(S.mood - 3, 0, 100); return; }
    const go = i => {
      const [where, label] = c.go[i], m = g.me(), p = where === 'home' ? homePlace() : i ? g.randomPoi(m.x, m.z, 200, 3000, [where]) || near(where) : near(where); if (!p) return;
      g.mission(label, p, async () => {
        if (i === 0 && c.buy) { if (!await buy(c.buy)) return; toast(`Куплено: −${PRICE[c.buy]} сомони`); }
        if (i + 1 < c.go.length) return go(i + 1);
        S.mood = clamp(S.mood + c.mood, 0, 100); if (c.rep) deed('help'); S.food = clamp(S.food + (c.food || 0), 0, 100); S.energy = clamp(S.energy + (c.energy || 0), 0, 100); if (c.pay) E.run('help', { kind: 'gift' }); toast(c.end); save();
      });
    };
    go(0); toast(`${c.who}: спасибо, жду!`);
  }
  $('callYes').onclick = () => answer(true); $('callNo').onclick = () => answer(false);
  const homePlace = () => S.home && { n: HOMES[E.S.home].n, x: S.home.x, z: S.home.z, rx: S.home.x, rz: S.home.z };
  function shift() { // дойти до кафе; сама смена — внутри, у стойки
    const p = near(5); if (!p) return; const h = hour(); if (h < 8 || h > 18) return toast('Смены в кафе — с 8:00 до 18:00', true); if (S.energy < 40) return toast('Вы слишком устали для смены', true);
    hide(); g.mission('На смену', p, () => { g.enterRoom('cafe'); toast('Подойдите к стойке и начните смену'); }); toast('Идите на работу: ' + p.n);
  }

  // --- внутри: дом, кафе, больница (rooms.js) ---
  const DISH = [['Плов', 'plov', 70, 'plov'], ['Шурбо', 'shurbo', 50, 'plov'], ['Самбуса', 'sambusa', 25, 'plov'], ['Лепёшка и чай', 'tea', 15, 'tea']];
  let work = null, booked = false, choice = false, busyRoom = false;
  function choose(title, list) { // список действий: меню, врач
    choice = !!title; $('choice').hidden = !choice; if (!choice) return; $('choiceTitle').textContent = title; const box = $('choiceList'); box.innerHTML = '';
    for (const [label, fn] of list) { const b = document.createElement('button'); b.textContent = label; b.onclick = fn; box.appendChild(b); }
  }
  function menu() { choose('Что закажете?', [...DISH.map(d => [`${d[0]} · ${PRICE[d[1]]}`, () => dine(d)]), ['Встать', () => { choose(); g.rooms.stand(); }]]); }
  async function dine([name, what, food, kind]) {
    if (busyRoom) return; const r = g.rooms, s = r.me.seat; if (!s) return; busyRoom = true; if (!await buy(what)) { busyRoom = false; return; } choose(); r.me.lock = true;
    const take = r.dish(kind, s), at = r.room; toast(name + '. Приятного аппетита!'); r.stand(); r.sit(s, 'eat');
    setTimeout(() => { busyRoom = false; r.me.lock = false; if (r.room !== at) return; take(); pass(15); S.food = clamp(S.food + food, 0, 100); S.energy = clamp(S.energy + 5, 0, 100); S.mood = clamp(S.mood + 6, 0, 100); r.stand(); r.sit(s); toast('Вкусно!'); if (g.mode() === 'room') menu(); save(); }, 5000);
  }
  function startShift() {
    const h = hour(); if (h < 8 || h >= 18.5) return toast('Смены в кафе — с 8:00 до 18:00', true); if (S.energy < 40) return toast('Вы слишком устали для смены', true);
    work = { n: 0, hands: false }; toast('Смена началась: разнесите 3 заказа гостям');
  }
  function shiftAct() {
    const r = g.rooms, T = r.room.serve[work.n], m = r.me;
    if (!work.hands) { r.mark(null); return r.near()?.id === 'counter' ? ['Взять заказ', () => { work.hands = true; r.carry(true); r.mark(T, 0.85); }] : r.near()?.id === 'door' ? ['Уйти со смены', out] : null; }
    return Math.hypot(T.x - m.x, T.z - m.z) < 1.45 ? ['Подать на стол', () => {
      r.carry(false); r.mark(null); r.dish('plov', { x: T.x, z: T.z + 0.3, table: T }); work.hands = false; if (++work.n < r.room.serve.length) return toast(`Подано ${work.n} из 3. Вернитесь к стойке`);
      work = null; skip('Смена идёт, 4 часа…', 240, () => { S.energy = clamp(S.energy - 35, 0, 100); S.food = clamp(S.food - 5, 0, 100); S.jobs.shifts = (S.jobs.shifts || 0) + 1; E.run('odd', me()).then(o => toast(o.ok ? 'Подработка окончена: +30 сомони' : o.err, !o.ok)); });
    }] : null;
  }
  const out = () => g.leaveRoom();
  function leftRoom() { if (work) toast('Вы ушли со смены. Деньги платят только за полную', true); work = null; booked = false; busyRoom = false; g.rooms.me.lock = false; choose(); }
  function doctor(s) {
    const r = g.rooms, at = r.room, why = S.food < 40 ? 'Вы мало едите. Ешьте вовремя' : S.energy < 40 ? 'Вам нужен сон' : S.mood < 30 ? 'Больше отдыхайте и гуляйте' : 'Всё заживёт. Берегите себя';
    booked = false; busyRoom = true; r.mark(null); r.sit(s); r.me.lock = true; toast('Врач осматривает вас…');
    setTimeout(() => { busyRoom = false; r.me.lock = false; if (r.room !== at) return; S.health = 100; pass(20); toast(`Врач: «${why}». Вы здоровы`); save(); }, 4000);
  }
  function lieDown(s, then) { // сначала видно, как герой лёг, потом темнеет
    const r = g.rooms, at = r.room; busyRoom = true; r.lie(s.lie, true); r.me.lock = true;
    setTimeout(() => { busyRoom = false; r.me.lock = false; if (r.room === at) then(); }, 1100);
  }
  function roomAct() {
    const r = g.rooms, k = r.kind, m = r.me, sitting = m.pose === 'sit' || m.pose === 'eat';
    if (k === 'cafe' && (hour() < OPEN[5][0] || hour() >= OPEN[5][1])) { out(); toast('Кафе закрывается до 8:00'); return null; }
    if (choice && !sitting) choose();
    if (busyRoom || fading) return null;
    if (work) return shiftAct();
    if (sitting && k === 'cafe') { if (!choice) menu(); return null; }
    if (m.pose) return ['Встать', () => r.stand()];
    const s = r.near(); if (!s) return null;
    if (s.id === 'door') return ['Выйти на улицу', out];
    if (s.id === 'seat') { if (s.seat.table === 'doctor') return booked ? ['Сесть к врачу', () => doctor(s.seat)] : null; return [k === 'cafe' ? 'Сесть за стол' : 'Сесть', () => r.sit(s.seat)]; }
    if (s.id === 'bed') return S.energy < 70 || dark() ? ['Спать до утра', () => lieDown(s, () => skip('Вы спите…', until7(), () => { wake(); r.stand(); }))] : ['Прилечь на час', () => lieDown(s, () => skip('Вы отдыхаете…', 60, () => { S.energy = clamp(S.energy + 12, 0, 100); toast('Немного отдохнули'); }))];
    if (s.id === 'kitchen') return S.food < 85 ? [`Приготовить еду · ${PRICE.cook}`, async () => { if (await buy('cook')) skip('Вы готовите…', 30, () => { S.food = clamp(S.food + 45, 0, 100); toast('Домашняя еда: сытно и недорого'); }); }] : null;
    if (s.id === 'shower') return S.washed === day() ? null : ['Принять душ', () => skip('Вы в душе…', 15, () => { S.washed = day(); S.mood = clamp(S.mood + 8, 0, 100); S.energy = clamp(S.energy + 5, 0, 100); toast('Свежесть! Настроение лучше'); })];
    if (s.id === 'counter') return ['Подработать · +30', startShift];
    if (s.id === 'desk') return booked ? null : S.health < 95 ? [`Записаться к врачу · ${PRICE.doctor}`, async () => { if (!await buy('doctor')) return; booked = true; r.mark(r.room.doctorSeat); toast('Вас ждёт врач: кабинет справа'); }] : ['Спросить о здоровье', () => toast('Регистратура: вы здоровы. Приходите, если заболеете')];
    return null;
  }
  const dress = () => g.setCar(W.vehicle());
  const W = createWork(g, { E, hour, learner, show: (t, keep) => { if (!keep) W.reset(); show(t); $('screen').scrollTop = 0; }, hide: () => hide(), redraw: () => { if (open && tab !== 'docs') { const y = $('screen').scrollTop; show(); $('screen').scrollTop = y; } }, dress, changed: () => save(), joy: () => { S.mood = clamp(S.mood + 30, 0, 100); S.fuel = 25; },
    fit: n => S.energy > n * 2 && S.health > 15, tire: (n, sec) => { S.energy = clamp(S.energy - n - sec / 120, 0, 100); S.food = clamp(S.food - sec / 240, 0, 100); S.jobs.done = (S.jobs.done || 0) + 1; }, world: () => { for (const f of E.S.fx || []) { if (f.k === 'heal') S.health = clamp(S.health + f.v, 0, 100); if (f.k === 'food') S.food = clamp(S.food + f.v, 0, 100); } if (E.S.fx?.length) E.social('seen'); badge(); } });
  E.start(me()).then(o => { if (o?.err) toast(o.err, true); S.lic.ok = E.S.lic; if (S.lic.ok && !S.lic.no) S.lic.no = 200000 + Math.floor(Math.random() * 700000); W.resume(); dress(); });

  // --- права: теория и практика ---
  const shuffle = a => { a = [...a]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  function startQuiz() { quiz = { list: shuffle(QUIZ).slice(0, 8), i: 0, good: 0, said: null }; ask(); show('docs'); }
  function ask() { const q = quiz.list[quiz.i]; quiz.opts = q && shuffle(q[1]); quiz.said = null; }
  let paying = false;
  async function startExam() {
    if (g.mode() !== 'drive') { learn = true; return toast('Сядьте в машину и снова нажмите «Экзамен в городе»', true); }
    if (paying || exam) return; paying = true; const ok = await buy('exam'); paying = false; if (!ok || g.mode() !== 'drive') return;
    learn = true; exam = { n: 0, bad: 0 }; const go = () => {
      const p = g.randomPoi(st.x, st.z, 250, 900) || g.randomPoi(st.x, st.z, 100, 4000);
      g.mission(`Экзамен ${exam.n + 1} из 3`, p, () => { if (!exam) return; if (++exam.n < 3) { toast('Хорошо. Едем дальше'); go(); } else passed(); });
    };
    go(); hide(); toast('Экзамен: три точки, допускается одна ошибка');
  }
  async function passed() {
    exam = null; const o = await E.run('license'); if (!o.ok) return toast(o.err, true); Object.assign(S.lic, { ok: true, stop: false, theory: true, no: 200000 + Math.floor(Math.random() * 700000), day: day(), pts: 0 }); learn = false; save();
    toast('Экзамен сдан! Вы получили права категории B. Теперь доступно такси'); badge();
  }

  // --- телефон героя ---
  const bar = (n, v, t) => `<div class="m"><span>${n}</span><i><b style="width:${Math.round(v)}%" class="${v < 20 ? 'low' : ''}"></b></i><span>${t ?? Math.round(v)}</span></div>`;
  const meters = () => `<p class="big">${sum(E.S.money)} <small>уровень ${E.S.level} · день ${day()}, ${hhmm()}</small></p>` + bar('Сытость', S.food) + bar('Силы', S.energy) + bar('Настроение', S.mood) + bar('Здоровье', S.health) + bar('Репутация', E.S.rep) + bar('Бензин', S[tank()] / 0.4, Math.round(S[tank()]) + ' л') + bar('Машина', worst());
  const btn = (a, t, cls = '') => `<button data-a="${a}" class="${cls}">${t}</button>`;
  const VIEWS = {
    life: () => `<div id="meters">${meters()}</div><div class="row">${btn('home', 'Домой')}${btn('go5', 'Где поесть')}${btn('go8', 'Заправка')}${btn('go1', 'Больница')}${btn('go12', 'Парк')}${btn('car', `Подать машину · ${PRICE.callcar}`)}</div>
      <article><b>Дом: ${HOMES[E.S.home].n.toLowerCase()}</b><p>Плата ${HOMES[E.S.home].rent} в день. ${E.S.home < 2 ? 'Чем лучше дом, тем лучше отдых. Новое жильё будет там, где вы сейчас стоите.' : 'Это ваш собственный дом.'}</p>${[1, 2].filter(k => k > E.S.home).map(k => btn('home' + k, `${k === 1 ? 'Снять' : 'Купить'} квартиру здесь · ${HOMES[k].first.toLocaleString('ru-RU')}` + (E.S.level < HOMES[k].level ? `, уровень ${HOMES[k].level}` : ''))).join('')}</article>
      <div class="row">${btn('sound', g.sound.on ? 'Звук: включён' : 'Звук: выключен')}</div>`,
    work: () => W.views.work(), cars: () => W.views.cars(), biz: () => W.views.biz(), people: () => W.views.people(), bag: () => bagView(), bank: () => W.views.bank(),
    docs: () => quiz ? quizView() : `${S.lic.ok && !S.lic.stop ? `<article class="doc"><small>Игровые водительские права</small><p><b>${esc(S.name || 'Житель города')}</b><br>№ ${S.lic.no} · категория B · выданы в день ${S.lic.day}<br>Баллы за нарушения: ${S.lic.pts} из 10</p></article>`
    : `<article><b>Автошкола «Старт»</b><p>${S.lic.stop ? 'Права приостановлены. Нужно сдать экзамен заново.' : 'Прав пока нет. За езду без них закон назначает 250 показателей (ст. 336), поэтому за руль — с инструктором.'}</p>
        <ol><li class="${learn ? 'ok' : ''}">Учёба: ездите с инструктором, он подскажет ошибки ${btn('learn', 'Учебная езда')}</li><li class="${S.lic.theory ? 'ok' : ''}">Тест: 8 вопросов, нужно 7 верных ${S.lic.theory ? 'Сдан' : btn('quiz', 'Сдать тест', 'gold')}</li><li>Экзамен в городе: 3 точки, одна ошибка допустима ${S.lic.theory ? btn('exam', `Экзамен в городе · ${PRICE.exam}`, 'gold') : ''}</li></ol></article>`}
      <article class="doc"><small>Игровое удостоверение жителя</small><label>Имя<input id="heroName" maxlength="24" value="${esc(S.name)}" placeholder="Как вас зовут?" autocomplete="off"></label><p>№ ${S.no} · репутация ${Math.round(E.S.rep)}</p></article>
      <article class="doc"><small>Игровая карточка машины</small><p><b>${gotOwn() ? CARS[E.S.use].n : 'Служебная машина'}</b> · владелец: ${gotOwn() ? esc(S.name || 'вы') : 'организация'}<br>Состояние ${Math.round(worst())}%, бензин ${Math.round(S[tank()])} л</p></article><p class="note">Это документы внутри игры. Настоящими документами они не являются.</p>`,
    fines: () => { const u = [...unpaid()].reverse(), all = u.reduce((a, f) => a + f.sum, 0), seen = new Set(u.map(f => f.no)), info = f => S.fines.find(v => v.no === f.no) || { id: f.law, t: S.t }, art = (f, no) => { const L = LAWS[f.id]; return `<article class="${no ? '' : 'paid'}"><b>${esc(L.n)}</b><p>${f.detail ? esc(f.detail) + '<br>' : ''}${esc(f.at || 'Улица без названия')} · день ${Math.floor(f.t / 1440) + 1}, ${hhmm(f.t)}</p><small>${esc(L.art)}. По закону: ${esc(L.law)}</small>${no ? btn('pay' + no.no, `Оплатить · ${no.sum}`) : '<p>Оплачен</p>'}</article>`; };
      return (u.length ? `<div class="row">${btn('payall', `Оплатить всё · ${all}`, 'gold')}</div>` : '') + (u.length || S.fines.length ? u.map(f => art(info(f), f)).join('') + S.fines.filter(f => !seen.has(f.no)).slice(0, 15).map(f => art(f)).join('') : '<p>Штрафов нет. Так держать!</p>') + '<p class="note">Штрафы игровые: настоящих денег и последствий нет.</p>'; },
    laws: () => `<p>Правила в игре взяты из Кодекса Республики Таджикистан об административных правонарушениях. Один «показатель для расчётов» здесь равен ${UNIT} сомони (в жизни — 78 в 2026 году: игра сжимает штрафы так же, как доход), игра берёт середину вилки.</p>` + [...Object.values(LAWS).map(L => ({ ...L, game: `${Math.max(1, Math.round(L.u * UNIT))} сомони` + (L.p ? `, баллы: ${L.p}` : '') })), ...MORE_LAWS].map(L => `<article><b>${esc(L.n)}</b><p>${esc(L.art)}: ${esc(L.law)}.</p><small>В игре: ${esc(L.game)}</small></article>`).join('') + '<p class="note">Источник: текст кодекса на сайте Национального центра законодательства, ncz.tj, с поправками до 2025 года. В феврале 2026 года часть дорожных статей изменил закон № 2237: его полный текст мы пока не получили, поэтому сегодняшние штрафы могут отличаться, прежде всего за красный свет. Ограничения скорости — с карты OpenStreetMap; на участках без отметки игра берёт 60 км/ч. Баллы придуманы для игры, в кодексе их нет. Это игра, а не юридическая консультация.</p>',
  };
  function bagView() { // вещи: лежат на сервере вместе с деньгами, купить можно только у нужного места
    const have = Object.entries(E.S.bag || {}), n = have.reduce((a, [, k]) => a + k, 0), m = g.me(), what = it => [it.food && `сытость +${it.food}`, it.energy && `силы +${it.energy}`, it.mood && `настроение +${it.mood}`, it.health && `здоровье +${it.health}`, it.fuel && `бензин +${it.fuel} л`, it.part && `худшая деталь +${it.part}%`].filter(Boolean).join(', '), is = k => g.pois.some(p => p.c === k && Math.hypot(p.rx - m.x, p.rz - m.z) < 65);
    const shops = [[6, 'Магазин'], [2, 'Аптека'], [8, 'Заправка']]; return `<p class="big">Сумка <small>${n} из ${BAG}</small></p>${have.length ? have.map(([k, c]) => `<article><b>${ITEMS[k].n}${c > 1 ? ' × ' + c : ''}</b><p>${what(ITEMS[k])}</p><div class="row">${btn('use:' + k, 'Использовать', 'gold')}${btn('drop:' + k, 'Выбросить')}</div></article>`).join('') : '<p>Пока пусто. Вещи продаются в магазинах, аптеках и на заправках.</p>'}
      ${shops.filter(([c]) => is(c) && g.mode() !== 'room').map(([c, t]) => `<h4>${t}: можно купить здесь</h4>${Object.entries(ITEMS).filter(([, i]) => i.at === c).map(([k, i]) => `<article><b>${i.n}</b><p>${what(i)}</p>${btn('shop:' + k, `Купить · ${i.price}`)}</article>`).join('')}`).join('')}<h4>Показать дорогу</h4><div class="row">${shops.map(([c, t]) => btn('go' + c, t)).join('')}</div>${E.online ? '<p class="note">Подарить или продать вещь другому игроку можно в списке игроков.</p>' : ''}`;
  }
  function quizView() {
    if (quiz.i >= quiz.list.length) { const ok = quiz.good >= 7; return `<article><b>${ok ? 'Тест сдан' : 'Тест не сдан'}</b><p>Верных ответов: ${quiz.good} из ${quiz.list.length}.${ok ? ' Остался экзамен в городе.' : ' Нужно 7. Прочитайте вкладку «Законы» и попробуйте снова.'}</p>${ok ? btn('exam', 'Экзамен в городе', 'gold') : btn('quiz', 'Попробовать снова', 'gold')}${btn('quit', 'Закрыть')}</article>`; }
    const q = quiz.list[quiz.i];
    return `<article class="quiz"><small>Вопрос ${quiz.i + 1} из ${quiz.list.length}</small><b>${esc(q[0])}</b>` + quiz.opts.map((o, i) => `<button data-a="ans${i}" ${quiz.said !== null ? 'disabled' : ''} class="${quiz.said === null ? '' : o === q[1][0] ? 'right' : i === quiz.said ? 'wrong' : ''}">${esc(o)}</button>`).join('') + (quiz.said !== null ? `<p>${esc(q[2])}</p>${btn('next', 'Дальше', 'gold')}` : '') + '</article>';
  }
  function show(t = tab) {
    if (t === 'bank' && net) E.refresh().then(() => { if (open && tab === 'bank' && document.activeElement?.tagName !== 'INPUT') show(); });
    if (g.mode() === 'drive' && Math.abs(st.v) > 1.5) return toast('За рулём телефон нельзя. Сначала остановитесь', true);
    tab = t; open = true; $('phone').hidden = false; $('btnPhone').setAttribute('aria-expanded', true); document.body.classList.add('phone');
    for (const b of $('tabs').children) b.setAttribute('aria-selected', b.dataset.t === t);
    $('screen').innerHTML = VIEWS[t](); const i = $('heroName'); if (i && net) { i.readOnly = true; i.title = 'Имя меняется в профиле на главном экране'; } else if (i) i.oninput = () => { S.name = i.value.trim(); save(); const p = getProfile(), [first, ...last] = S.name.split(' '); if (p && first) saveProfile({ ...p, first, last: last.join(' ') }); };
  }
  let soon = 0; const later = () => { cancelAnimationFrame(soon); soon = requestAnimationFrame(() => { if (open && ['work', 'cars', 'biz', 'people'].includes(tab) && document.activeElement?.tagName !== 'INPUT') { const y = $('screen').scrollTop; show(); $('screen').scrollTop = y; } }); };
  function hide() { open = false; quiz = null; $('phone').hidden = true; $('btnPhone').setAttribute('aria-expanded', false); document.body.classList.remove('phone'); }
  $('btnPhone').onclick = () => open ? hide() : show();
  $('btnHang').onclick = hide;
  $('tabs').onclick = e => { const t = e.target.closest('button')?.dataset.t; if (t) { quiz = null; W.reset(); show(t); $('screen').scrollTop = 0; } };
  $('screen').onclick = e => {
    const a = e.target.closest('button')?.dataset.a; if (!a) return; if (a.startsWith('w:')) return W.click(a.slice(2));
    if (a.startsWith('ans')) { quiz.said = +a.slice(3); if (quiz.opts[quiz.said] === quiz.list[quiz.i][1][0]) quiz.good++; return show(); }
    if (a === 'next') { quiz.i++; ask(); if (quiz.i >= quiz.list.length && quiz.good >= 7) { S.lic.theory = true; save(); } return show(); }
    if (a === 'quit') { quiz = null; return show(); }
    if (a === 'quiz') return startQuiz();
    if (a === 'exam') { quiz = null; startExam(); return g.mode() !== 'drive' && hide(); }
    if (a === 'learn') { learn = true; hide(); return g.sit(); }
    if (a === 'docs') return show('docs');
    if (a === 'home') { hide(); return S.home && g.setDestination(homePlace()); }
    if (a === 'home1' || a === 'home2') { const k = +a[4]; if (g.mode() !== 'walk') return toast('Выйдите на улицу и встаньте у нужного дома', true); return E.run('home', { k }).then(o => { if (!o.ok) return toast(o.err, true); S.home = { x: Math.round(walker.x), z: Math.round(walker.z) }; S.addr = g.streetAt(S.home.x, S.home.z) || ''; S.mood = clamp(S.mood + 25, 0, 100); toast(k === 2 ? 'Поздравляем! Это ваша квартира' : 'Квартира снята. Теперь ваш дом здесь'); save(); show(); }); }
    if (a === 'sound') { g.sound.toggle(); return show(); }
    if (/^(shop|use|drop):/.test(a)) { const [k, item] = a.split(':'); return E.run({ shop: 'shop', use: 'useitem', drop: 'dropitem' }[k], { item, ...me() }).then(o => { if (!o.ok) toast(o.err, true); else if (k === 'use') { fill(o.out); toast(ITEMS[item].n + ': использовано'); } save(); show(); }); }
    if (a.startsWith('go')) { const p = near(+a.slice(2)); hide(); return p && g.setDestination(p); }
    if (a === 'car') return buy('callcar').then(ok => { if (ok) { hide(); g.bringCar(); toast('Машину подали'); } });
    if (a === 'payall' || a.startsWith('pay')) return (async () => { for (const f of a === 'payall' ? [...unpaid()] : unpaid().filter(f => 'pay' + f.no === a)) { const o = await E.run('payfine', { no: f.no }); if (!o.ok) { toast(o.err, true); break; } } badge(); show(); })();
    save(); badge(); show();
  };
  setTimeout(dress);
  const light = on => { lamps = on ?? !lamps; g.setLamps(lamps); $('btnLight').setAttribute('aria-pressed', lamps); };
  $('btnLight').onclick = () => light();
  addEventListener('keydown', e => { if (e.target.tagName === 'INPUT' || e.repeat || g.mode() === 'orbit') return; if (e.code === 'KeyL' && g.mode() === 'drive') light(); else if (e.code === 'KeyP') open ? hide() : show(); else if (e.code === (g.mode() === 'drive' ? 'KeyG' : 'KeyE')) press(); else if (e.code === 'Escape' && open) hide(); });

  return {
    get S() { return S; }, step, tick, leftRoom, radar, violate, crash, bump, answer, get call() { return call; }, homePlace, shift, events, E, W, show, hide, hour, save, push, limitAt, lane, light, get exam() { return exam; }, get clock() { return clock; },
    maySit() { if (!learner() || learn) return true; show('docs'); toast('Прав пока нет: начните с учебной езды'); return false; },
    left() { if (zebras(st.x, st.z, 12).some(q => Math.abs((st.x - q.x) * q.dz - (st.z - q.z) * q.dx) < 3.4 && Math.abs((st.x - q.x) * q.dx + (st.z - q.z) * q.dz) < q.len / 2)) violate('park'); },
    cancelled() { exam = null; }, get fuel() { return S[tank()]; }, get car() { return worst(); }, part: k => W.part(k),
    power: () => S[tank()] <= 0 ? 0 : (k => k < 12 ? 0.35 : k < 50 ? 0.6 + k * 0.008 : 1)(W.part('engine')), canRun: () => S.energy > 5,
    reset() { S = fresh(); learn = false; exam = null; save(); },
  };
}
