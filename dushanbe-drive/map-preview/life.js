// Жизнь и законы в игре: время суток, силы, деньги, работа, права, штрафы.
// Нормы и размеры взысканий — из Кодекса РТ об административных правонарушениях (текст Национального центра
// законодательства, ncz.tj, поправки до 2025 года; закон № 2237 от 16.02.2026 ещё не учтён). Деньги, баллы и документы — игровые, юридической силы не имеют.
import { getProfile, saveProfile, fullName } from './profile.js';

const UNIT = 5; // один «показатель для расчётов» из закона = 5 игровых танга
const KEY = 'dd-life-1';
const RATE = 0.5; // сколько игровых минут проходит за секунду: сутки — 48 минут
const HOMES = [{ n: 'Комната в общежитии', rent: 10 }, { n: 'Съёмная квартира', rent: 25, first: 50 }, { n: 'Своя квартира', rent: 4, first: 1500 }];
const CARS = { varzob: { n: '«Варзоб», с пробегом', cost: 350, kind: 'hatch', color: '#e9ebec', power: 1 }, pamir: { n: '«Памир-1», новый', cost: 1200, kind: 'suv', color: '#1f2a36', power: 1.2 } };
const OPEN = { 2: [8, 22], 5: [8, 23], 6: [7, 22], 12: [7, 23], 0: [7, 23] }; // часы работы

// Люди, которые звонят герою. go — цепочка мест: 'home' или номер категории
const CALLS = [
  { who: 'Мама', text: 'Купи, пожалуйста, хлеб и занеси домой. Я соскучилась.', from: 9, to: 20, go: [[6, 'Купить хлеб'], ['home', 'К маме']], cost: 2, mood: 15, rep: 1, end: 'Мама рада. Вас накормили', food: 40 },
  { who: 'Бабушка', text: 'Кончились лекарства, а мне тяжело идти. Поможешь?', from: 8, to: 20, go: [[2, 'Купить лекарство'], ['home', 'К бабушке']], cost: 5, mood: 18, rep: 3, end: 'Бабушке легче. Вы молодец' },
  { who: 'Фаррух, друг', text: 'Я приехал, стою с сумками. Подъедешь за мной?', from: 7, to: 23, go: [[10, 'Встретить Фарруха'], [3, 'Довезти Фарруха']], cost: 0, mood: 12, rep: 1, pay: 4, end: 'Фаррух добрался и оставил деньги на бензин', car: true },
  { who: 'Сосед дядя Карим', text: 'Привезли мебель, один не подниму. Зайдёшь помочь?', from: 9, to: 20, go: [['home', 'Помочь соседу']], cost: 0, mood: 8, rep: 3, energy: -15, food: 25, end: 'Мебель занесли. Сосед угостил пловом' },
  { who: 'Мадина, подруга', text: 'Хорошая погода. Погуляем в парке?', from: 10, to: 21, go: [[12, 'Прогулка с Мадиной']], cost: 0, mood: 22, end: 'Отлично погуляли' },
  { who: 'Двоюродный брат', text: 'Сегодня той! Приходи, будет вся семья.', from: 11, to: 20, go: [[6, 'Купить подарок'], [5, 'На той']], cost: 15, mood: 30, rep: 5, food: 100, end: 'Большой праздник, вся семья вместе' },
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

const fresh = () => ({ v: 1, mood: 70, place: 0, own: null, useOwn: false, nextCall: 0, lastCall: -1, name: '', no: 100000 + Math.floor(Math.random() * 900000), money: 60, t: 8 * 60, food: 85, energy: 100, health: 100, rep: 50, fuel: 20, car: 100, home: null, warned: 0, yields: 0,
  lic: { theory: false, ok: false, stop: false, no: 0, day: 0, pts: 0 }, fines: [], jobs: { taxi: 0, courier: 0, earned: 0 } });

export function createLife(g) { // g — то, что даёт игра: $, st, walker, pois, crowd, toast…
  const { $, st, walker, toast } = g, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  let S = fresh();
  try { const old = JSON.parse(localStorage.getItem(KEY)); if (old?.v === 1) S = { ...S, ...old, lic: { ...S.lic, ...old.lic }, jobs: { ...S.jobs, ...old.jobs } }; } catch { /* нет сохранения */ }
  const who = getProfile(); if (who) { S.name = fullName(who); if (who.move) S.home = null; } // новый дом герой займёт, когда выйдет на улицу
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch { /* хранилище закрыто */ } };
  addEventListener('pagehide', save);

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const day = () => Math.floor(S.t / 1440) + 1, hour = () => S.t / 60 % 24, dark = () => hour() >= 19 || hour() < 6;
  const hhmm = (t = S.t) => String(Math.floor(t / 60 % 24)).padStart(2, '0') + ':' + String(Math.floor(t % 60)).padStart(2, '0');
  const sum = n => `${n} танга`, unpaid = () => S.fines.filter(f => !f.paid);
  const learner = () => !S.lic.ok || S.lic.stop;
  const gotOwn = () => S.own && S.useOwn;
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
    const f = { id, sum: Math.max(1, Math.round(L.u * UNIT)), t: S.t, at: g.streetAt(g.me().x, g.me().z), detail, paid: false };
    S.fines.unshift(f); if (S.fines.length > 40) S.fines.length = 40;
    S.rep = clamp(S.rep - 2 - L.p, 0, 100); S.lic.pts = Math.min(10, S.lic.pts + L.p); S.lastBad = day();
    let text = `Штраф ${sum(f.sum)}` + (L.p ? ` · баллов ${S.lic.pts} из 10` : '');
    if (S.lic.pts >= 10 && !S.lic.stop) { S.lic.stop = true; S.lic.theory = false; learn = false; text = 'Набрано 10 баллов. Права приостановлены: сдайте экзамен заново'; }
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
    crossed(o) { if (o.kind && g.mode() === 'drive') { S.rep = clamp(S.rep + 1, 0, 100); if (S.yields++ < 3) toast('Вы пропустили пешехода: репутация +1'); } },
  };
  function bump(v) { // удар о чужую машину
    if (clock - (last.crash ?? -99) < 4) return;
    S.car = clamp(S.car - v * 1.6, 0, 100); if (v > 8) S.health = clamp(S.health - (v - 8) * 3, 5, 100);
    scene = { x: st.x, z: st.z, kind: 'car' }; violate('crash', 'Остановитесь и оформите аварию');
  }
  function crash(v) {
    if (v < 4 || clock - (last.crash ?? -99) < 4) return;
    S.car = clamp(S.car - v * 1.4, 0, 100); violate('crash', `Состояние машины ${Math.round(S.car)}%`);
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
    clock += dt; const mins = dt * RATE; S.t += mins; dt = mins; // дальше dt — игровые минуты
    const drive = g.mode() === 'drive', v = drive ? Math.abs(st.v) : walker.v, real = dt / RATE;
    S.mood = clamp(S.mood - dt * 0.03, 0, 100);
    S.food = clamp(S.food - dt * (v > 2.6 && !drive ? 0.17 : 0.1), 0, 100);
    S.energy = clamp(S.energy - dt * (v > 2.6 && !drive ? 0.16 : 0.085) * (S.mood < 25 ? 1.4 : 1), 0, 100);
    S.health = clamp(S.health + dt * (!S.food ? -0.12 : S.food > 50 && S.energy > 30 ? 0.03 : 0), 0, 100);
    if (drive) { S.fuel = Math.max(0, S.fuel - v * real * 0.0006); road(real); } else if (g.mode() === 'walk') { onFoot(); if (scene && Math.hypot(scene.x - walker.x, scene.z - walker.z) > 70) { leaveScene(); } }
    if (Math.floor(S.t / 1440) > Math.floor((S.t - dt) / 1440)) midnight();
    if ((saveIn -= real) < 0) { saveIn = 5; save(); }
    if (S.health <= 0) faint();
  }
  function midnight() { S.money -= HOMES[S.place].rent; if (S.lastBad !== day() - 1 && S.lic.pts) S.lic.pts--; toast(`Новый день. ${HOMES[S.place].n}: −${HOMES[S.place].rent} танга`); }
  function faint() {
    const p = near(1); S.health = 60; S.food = Math.max(S.food, 60); S.energy = Math.max(S.energy, 60); S.money -= 30; S.t += 180;
    if (p) { g.teleport(p); g.enterRoom('hospital', { ward: true }); } toast('Вам стало плохо от голода. Больница вас подлечила: −30 танга', true); save();
  }
  const near = c => { const m = g.me(); let b = 1e9, r = null; for (const p of g.pois) if (p.c === c) { const d = Math.hypot(p.rx - m.x, p.rz - m.z); if (d < b) { b = d; r = p; } } return r; };
  const pay = n => { if (S.money < n) { toast(`Не хватает денег: нужно ${n} танга`, true); return false; } S.money -= n; return true; };
  const until7 = () => { const h = hour(); return Math.ceil(((h < 7 ? 7 : 31) - h) * 60) + 1; };
  let fading = false;
  function skip(text, mins, fn) { // затемнение: прошло время
    if (fading) return; fading = true; $('fade').textContent = text; $('fade').hidden = false; requestAnimationFrame(() => $('fade').classList.add('on'));
    setTimeout(() => { const d0 = day(); S.t += mins; for (let d = d0; d < day(); d++) midnight(); fn(); g.crowd.clear(); save(); tick(); }, 450);
    setTimeout(() => { $('fade').classList.remove('on'); setTimeout(() => { $('fade').hidden = true; fading = false; }, 450); }, 1500);
  }
  const sleep = () => skip('Вы спите…', until7(), wake);
  const wake = () => { S.energy = 100; S.mood = clamp(S.mood + 5 + S.place * 8, 0, 100); S.food = clamp(S.food - 20, 10, 100); S.health = clamp(S.health + 15, 0, 100); toast(`Вы выспались. ${hhmm()}, день ${day()}`); save(); };

  function findAct() { // что можно сделать прямо здесь — одна кнопка
    if (g.mode() === 'room') return roomAct();
    const m = g.me(), drive = g.mode() === 'drive', at = (p, r) => Math.min(Math.hypot(p.rx - m.x, p.rz - m.z), Math.hypot(p.x - m.x, p.z - m.z)) < r;
    if (scene?.kind === 'car' && Math.abs(st.v) < 1) return ['Оформить аварию', () => { scene = null; S.t += 20; toast('Дорожная служба оформила аварию. Можно ехать'); }];
    if (scene && Math.abs(st.v) < 1) return ['Вызвать скорую', () => { scene = null; S.rep = clamp(S.rep + 1, 0, 100); toast('Скорая едет. Вы поступили правильно'); }];
    if (drive && Math.abs(st.v) > 1) return null;
    if (drive && S.fuel <= 0) return ['Привезти бензин · 15', () => { if (S.money < 15) toast('Денег мало: 15 танга записаны в долг'); S.money -= 15; S.fuel = 8; }];
    const goal = g.target();
    if (!drive && goal && g.stage() >= 3 && !exam && Math.hypot(goal.rx - m.x, goal.rz - m.z) > 450 && g.stopNear(m.x, m.z, 16)) { const far = Math.hypot(goal.rx - m.x, goal.rz - m.z); return ['Автобус · 2', () => { if (pay(2)) skip('Вы едете на автобусе…', Math.round(10 + far / 320), () => g.teleport(goal)); }]; }
    if (S.home && !drive && at({ ...S.home, rx: S.home.x, rz: S.home.z }, 16)) return ['Войти домой', () => g.enterRoom('home' + S.place)];
    const need = [[8, drive && S.fuel < 36, () => { const n = Math.min(Math.ceil(40 - S.fuel), Math.max(0, S.money)); return [`Заправить · ${n || 1}`, () => { if (pay(n || 1)) { S.fuel = Math.min(40, S.fuel + n); toast(`Залито ${n} л. В баке ${Math.round(S.fuel)} л`); } }]; }],
      [5, !drive, () => ['Войти в кафе', () => g.enterRoom('cafe')]],
      [6, !drive && S.food < 70, () => ['Купить еду · 4', () => { if (pay(4)) { S.food = clamp(S.food + 30, 0, 100); toast('Перекусили'); } }]],
      [1, !drive, () => ['Войти в больницу', () => g.enterRoom('hospital')]],
      [2, !drive && S.health < 95, () => ['Купить лекарство · 5', () => { if (pay(5)) { S.health = clamp(S.health + 25, 0, 100); toast('Стало лучше'); } }]],
      [3, !drive && (S.energy < 60 || dark()), () => ['Номер до утра · 20', () => { if (pay(20)) sleep(); }]],
      ...[12, 0].map(c => [c, !drive && S.mood < 80, () => ['Погулять час', () => skip('Вы гуляете…', 60, () => { S.mood = clamp(S.mood + 20, 0, 100); toast('Настроение лучше'); })]])];
    let best = 24, hit = null; // ближайшее из подходящих мест
    for (const [c, ok, make] of need) if (ok) for (const p of g.pois) if (p.c === c) { const d = Math.min(Math.hypot(p.rx - m.x, p.rz - m.z), Math.hypot(p.x - m.x, p.z - m.z)); if (d < best) { best = d; hit = [c, make]; } }
    if (hit) { const o = OPEN[hit[0]]; return !o || hour() >= o[0] && hour() < o[1] ? hit[1]() : [`Закрыто до ${o[0]}:00`, () => {}]; }
    return null;
  }
  $('btnAct').onclick = () => { act?.[1](); tick(); };

  let hints = {};
  const hint = (k, on, text) => { if (!on) hints[k] = 0; else if (!hints[k]) { hints[k] = 1; toast(text, true); } };
  // значки нужд: видны, только когда что-то на исходе
  const NEED = { food: '<path d="M7 3v7a2 2 0 0 0 4 0V3M9 3v18M17 3c-2 2-3 5-3 8h3v10"/>', energy: '<path d="M13 2L5 14h6l-1 8 8-12h-6z"/>', health: '<path d="M12 20s-7-4.6-7-10a4 4 0 0 1 7-2.5A4 4 0 0 1 19 10c0 5.4-7 10-7 10z"/>', mood: '<circle cx="12" cy="12" r="9"/><path d="M8.5 15.5c2-1.600 5-1.600 7 0M9 10h.01M15 10h.01"/>', fuel: '<path d="M5 21V5a2 2 0 0 1 2-2h5a2 2 0 0 1 2 2v16M4 21h11M7 8h5M14 11h2a2 2 0 0 1 2 2v4a1.5 1.5 0 0 0 3 0V9l-3-3"/>', car: '<path d="M14.5 6a4 4 0 0 0 5 5L11 19.5a2.100 2.100 0 0 1-3-3L16.5 8"/>' };
  let needsKey = '';
  function needs(drive) {
    const list = [['food', S.food, 35, 'Сытость'], ['energy', S.energy, 30, 'Силы'], ['health', S.health, 40, 'Здоровье'], ['mood', S.mood, 25, 'Настроение']];
    if (drive) list.push(['fuel', S.fuel / 40 * 100, 25, 'Бензин'], ['car', S.car, 40, 'Состояние машины']);
    const low = list.filter(n => n[1] < n[2]), key = low.map(n => n[0] + Math.round(n[1])).join();
    $('fuel').style.setProperty('--f', clamp(S.fuel / 40 * 100, 0, 100).toFixed(0) + '%'); $('fuel').classList.toggle('low', S.fuel < 10);
    if (key === needsKey) return; needsKey = key; $('needs').hidden = !low.length;
    $('needs').innerHTML = low.map(n => `<span class="need${n[1] < n[2] / 2 ? ' bad' : ''}" title="${n[3]}"><svg viewBox="0 0 24 24" aria-hidden="true">${NEED[n[0]]}</svg><span aria-label="${n[3]}">${Math.max(0, Math.round(n[1]))}%</span></span>`).join('');
  }
  function tick() { // раз в 0,4 с
    const drive = g.mode() === 'drive', m = g.me();
    if (!S.home && g.mode() === 'walk') {
      S.home = { n: 'Дом: комната в общежитии', x: Math.round(walker.x), z: Math.round(walker.z) }; const p = getProfile();
      if (p?.move) { S.addr = [p.home.label, p.home.no].filter(Boolean).join(', '); saveProfile({ ...p, move: false }); save(); }
    }
    limit = drive ? limitAt(st.x, st.z) : limit;
    $('limit').hidden = !drive; $('limit').textContent = limit; $('limit').classList.toggle('over', drive && Math.abs(st.v) * 3.6 > limit + 1);
    $('clock').textContent = hhmm();
    if (S.food > 0 && S.health <= 0) S.health = 1;
    act = open ? null : findAct(); $('btnAct').hidden = !act; if (act) $('btnAct').textContent = act[0];
    $('btnLight').hidden = !(drive && (dark() || lamps)); $('btnLight').setAttribute('aria-pressed', lamps);
    hint('food', S.food < 20, 'Вы голодны. Найдите кафе: телефон → «Где поесть»'); hint('energy', S.energy < 15, 'Вы устали. Идите домой спать'); hint('fuel', drive && S.fuel < 5, 'Бензин кончается. Нужна заправка'); hint('dark', drive && dark() && !lamps, 'Стемнело. Включите фары');
    for (const o of g.crowd.pool) if (o.on && o.cz && o.s === 'cross' && Math.abs(st.v) < 2 && Math.hypot(o.cz.x - st.x, o.cz.z - st.z) < 30) o.kind = true;
    callWalkers(); badge(); phoneCall(); needs(drive);
    hint('mood', S.mood < 20, 'Настроение на нуле. Погуляйте в парке или помогите близким');
    if (open && tab === 'life' && !quiz) $('meters') && ($('meters').innerHTML = meters());
  }
  function badge() { const n = unpaid().length; $('badge').hidden = !n; $('badge').textContent = n; }

  // --- работа ---
  function taxiOk() {
    if (learner()) return toast('Такси — только с правами. Пока можно работать курьером', true), false;
    if (unpaid().length > 3) return toast('Больше трёх неоплаченных штрафов. Сначала оплатите их', true), show('fines'), false;
    return true;
  }
  function courier() {
    const m = g.me(), a = g.randomPoi(m.x, m.z, 60, 500, [5, 6]) || g.randomPoi(m.x, m.z, 60, 1500);
    if (!a) return toast('Рядом нет заказов', true);
    g.mission('За посылкой', a, () => {
      const b = g.randomPoi(a.rx, a.rz, 180, 800) || g.randomPoi(a.rx, a.rz, 100, 3000), km = Math.hypot(b.rx - a.rx, b.rz - a.rz) / 1000, fee = Math.round(5 + km * 10);
      g.mission('Доставка', b, () => { S.jobs.courier++; earn(fee); toast(`Посылка доставлена: +${fee} танга`); }); toast('Посылка у вас. Несите: ' + b.n);
    });
    toast('Работа курьером. Заберите посылку: ' + a.n);
  }
  // --- звонки близких ---
  let call = null, callEnds = 0;
  function phoneCall() {
    if (call) { if (clock > callEnds) answer(false); return; }
    if (!S.nextCall) S.nextCall = S.t + 25;
    if (S.t < S.nextCall || open || choice || work || busyRoom || fading || g.busy() || exam || scene || g.mode() === 'drive' && Math.abs(st.v) > 1.5) return;
    const h = hour(), list = CALLS.map((c, i) => [c, i]).filter(([c, i]) => i !== S.lastCall && h >= c.from && h < c.to && S.money >= c.cost && (!c.car || !learner())); if (!list.length) { S.nextCall = S.t + 60; return; }
    const [c, i] = list[Math.floor(Math.random() * list.length)]; call = c; S.lastCall = i; callEnds = clock + 25; g.sound.ring();
    $('callWho').textContent = c.who; $('callText').textContent = c.text; $('call').hidden = false;
  }
  function answer(yes) {
    const c = call; call = null; $('call').hidden = true; S.nextCall = S.t + 200 + Math.random() * 160; if (!c) return;
    if (!yes) { S.mood = clamp(S.mood - 3, 0, 100); return; }
    const go = i => {
      const [where, label] = c.go[i], m = g.me(), p = where === 'home' ? homePlace() : i ? g.randomPoi(m.x, m.z, 200, 3000, [where]) || near(where) : near(where); if (!p) return;
      g.mission(label, p, () => {
        if (i === 0 && c.cost) { S.money -= c.cost; toast(`Куплено: −${c.cost} танга`); }
        if (i + 1 < c.go.length) return go(i + 1);
        S.mood = clamp(S.mood + c.mood, 0, 100); S.rep = clamp(S.rep + (c.rep || 0), 0, 100); S.food = clamp(S.food + (c.food || 0), 0, 100); S.energy = clamp(S.energy + (c.energy || 0), 0, 100); S.money += c.pay || 0; toast(c.end); save();
      });
    };
    go(0); toast(`${c.who}: спасибо, жду!`);
  }
  $('callYes').onclick = () => answer(true); $('callNo').onclick = () => answer(false);
  const homePlace = () => S.home && { n: HOMES[S.place].n, x: S.home.x, z: S.home.z, rx: S.home.x, rz: S.home.z };
  function shift() { // дойти до кафе; сама смена — внутри, у стойки
    const p = near(5); if (!p) return; const h = hour(); if (h < 8 || h > 18) return toast('Смены в кафе — с 8:00 до 18:00', true); if (S.energy < 40) return toast('Вы слишком устали для смены', true);
    hide(); g.mission('На смену', p, () => { g.enterRoom('cafe'); toast('Подойдите к стойке и начните смену'); }); toast('Идите на работу: ' + p.n);
  }

  // --- внутри: дом, кафе, больница (rooms.js) ---
  const DISH = [['Плов', 8, 70, 'plov'], ['Шурбо', 6, 50, 'plov'], ['Самбуса', 3, 25, 'plov'], ['Лепёшка и чай', 2, 15, 'tea']];
  let work = null, booked = false, choice = false, busyRoom = false;
  function choose(title, list) { // список действий: меню, врач
    choice = !!title; $('choice').hidden = !choice; if (!choice) return; $('choiceTitle').textContent = title; const box = $('choiceList'); box.innerHTML = '';
    for (const [label, fn] of list) { const b = document.createElement('button'); b.textContent = label; b.onclick = fn; box.appendChild(b); }
  }
  function menu() { choose('Что закажете?', [...DISH.map(d => [`${d[0]} · ${d[1]}`, () => dine(d)]), ['Встать', () => { choose(); g.rooms.stand(); }]]); }
  function dine([name, cost, food, kind]) {
    if (busyRoom || !pay(cost)) return; const r = g.rooms, s = r.me.seat; if (!s) return; choose(); busyRoom = true; r.me.lock = true;
    const take = r.dish(kind, s), at = r.room; toast(name + '. Приятного аппетита!'); r.stand(); r.sit(s, 'eat');
    setTimeout(() => { busyRoom = false; r.me.lock = false; if (r.room !== at) return; take(); S.t += 15; S.food = clamp(S.food + food, 0, 100); S.energy = clamp(S.energy + 5, 0, 100); S.mood = clamp(S.mood + 6, 0, 100); r.stand(); r.sit(s); toast('Вкусно!'); if (g.mode() === 'room') menu(); save(); }, 5000);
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
      work = null; skip('Смена идёт, 4 часа…', 240, () => { S.energy = clamp(S.energy - 35, 0, 100); S.food = clamp(S.food - 5, 0, 100); S.jobs.shifts = (S.jobs.shifts || 0) + 1; earn(26); toast('Смена окончена: +26 танга'); });
    }] : null;
  }
  const out = () => g.leaveRoom();
  function leftRoom() { if (work) toast('Вы ушли со смены. Деньги платят только за полную', true); work = null; booked = false; busyRoom = false; g.rooms.me.lock = false; choose(); }
  function doctor(s) {
    const r = g.rooms, at = r.room, why = S.food < 40 ? 'Вы мало едите. Ешьте вовремя' : S.energy < 40 ? 'Вам нужен сон' : S.mood < 30 ? 'Больше отдыхайте и гуляйте' : 'Всё заживёт. Берегите себя';
    booked = false; busyRoom = true; r.mark(null); r.sit(s); r.me.lock = true; toast('Врач осматривает вас…');
    setTimeout(() => { busyRoom = false; r.me.lock = false; if (r.room !== at) return; S.health = 100; S.t += 20; toast(`Врач: «${why}». Вы здоровы`); save(); }, 4000);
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
    if (s.id === 'kitchen') return S.food < 85 ? ['Приготовить еду · 2', () => { if (pay(2)) skip('Вы готовите…', 30, () => { S.food = clamp(S.food + 45, 0, 100); toast('Домашняя еда: сытно и недорого'); }); }] : null;
    if (s.id === 'shower') return S.washed === day() ? null : ['Принять душ', () => skip('Вы в душе…', 15, () => { S.washed = day(); S.mood = clamp(S.mood + 8, 0, 100); S.energy = clamp(S.energy + 5, 0, 100); toast('Свежесть! Настроение лучше'); })];
    if (s.id === 'counter') return ['Начать смену · +26', startShift];
    if (s.id === 'desk') return booked ? null : S.health < 95 ? ['Записаться к врачу · 12', () => { if (!pay(12)) return; booked = true; r.mark(r.room.doctorSeat); toast('Вас ждёт врач: кабинет справа'); }] : ['Спросить о здоровье', () => toast('Регистратура: вы здоровы. Приходите, если заболеете')];
    return null;
  }
  function dress() { g.setCar(gotOwn() ? CARS[S.own] : null); }
  function earn(n) { S.money += n; S.jobs.earned += n; S.rep = clamp(S.rep + 1, 0, 100); save(); }

  // --- права: теория и практика ---
  const shuffle = a => { a = [...a]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
  function startQuiz() { quiz = { list: shuffle(QUIZ).slice(0, 8), i: 0, good: 0, said: null }; ask(); show('docs'); }
  function ask() { const q = quiz.list[quiz.i]; quiz.opts = q && shuffle(q[1]); quiz.said = null; }
  function startExam() {
    if (g.mode() !== 'drive') { learn = true; return toast('Сядьте в машину и снова нажмите «Экзамен в городе»', true); }
    learn = true; exam = { n: 0, bad: 0 }; const go = () => {
      const p = g.randomPoi(st.x, st.z, 250, 900) || g.randomPoi(st.x, st.z, 100, 4000);
      g.mission(`Экзамен ${exam.n + 1} из 3`, p, () => { if (!exam) return; if (++exam.n < 3) { toast('Хорошо. Едем дальше'); go(); } else passed(); });
    };
    go(); hide(); toast('Экзамен: три точки, допускается одна ошибка');
  }
  function passed() {
    exam = null; Object.assign(S.lic, { ok: true, stop: false, theory: true, no: 200000 + Math.floor(Math.random() * 700000), day: day(), pts: 0 }); learn = false; save();
    toast('Экзамен сдан! Вы получили права категории B. Теперь доступно такси'); badge();
  }

  // --- телефон героя ---
  const bar = (n, v, t) => `<div class="m"><span>${n}</span><i><b style="width:${Math.round(v)}%" class="${v < 20 ? 'low' : ''}"></b></i><span>${t ?? Math.round(v)}</span></div>`;
  const meters = () => `<p class="big">${sum(S.money)} <small>день ${day()}, ${hhmm()}</small></p>` + bar('Сытость', S.food) + bar('Силы', S.energy) + bar('Настроение', S.mood) + bar('Здоровье', S.health) + bar('Репутация', S.rep) + bar('Бензин', S.fuel / 0.4, Math.round(S.fuel) + ' л') + bar('Машина', S.car);
  const btn = (a, t, cls = '') => `<button data-a="${a}" class="${cls}">${t}</button>`;
  const VIEWS = {
    life: () => `<div id="meters">${meters()}</div><div class="row">${btn('home', 'Домой')}${btn('go5', 'Где поесть')}${btn('go8', 'Заправка')}${btn('go1', 'Больница')}${btn('go12', 'Парк')}${btn('car', 'Подать машину · 5')}${S.car < 95 ? btn('fix', `Починить машину · ${fixCost()}`) : ''}</div>
      <article><b>Дом: ${HOMES[S.place].n.toLowerCase()}</b><p>Плата ${HOMES[S.place].rent} танга в день. ${S.place < 2 ? 'Чем лучше дом, тем лучше отдых. Новое жильё будет там, где вы сейчас стоите.' : 'Это ваш собственный дом.'}</p>${S.place < 1 ? btn('home1', 'Снять квартиру здесь · 50') : ''}${S.place < 2 ? btn('home2', 'Купить квартиру здесь · 1500') : ''}</article>
      <article><b>Своя машина</b><p>${S.own ? CARS[S.own].n + '. Весь заработок такси — ваш.' : 'Пока вы ездите на машине таксопарка и отдаёте ему 30%.'}</p>${Object.entries(CARS).filter(([k]) => k !== S.own).map(([k, c]) => btn('buy_' + k, `Купить ${c.n} · ${c.cost}`)).join('')}${S.own ? btn('swap', S.useOwn ? 'Взять такси таксопарка' : 'Ехать на своей') : ''}</article>
      <div class="row">${btn('sound', g.sound.on ? 'Звук: включён' : 'Звук: выключен')}</div>`,
    work: () => `<p>Заработано: <b>${sum(S.jobs.earned)}</b>. Поездок такси: ${S.jobs.taxi}, доставок: ${S.jobs.courier}.</p>
      <article><b>Курьер</b><p>Пешком: забрать посылку и отнести. Права не нужны.</p>${btn('courier', 'Начать доставку', 'gold')}</article>
      <article><b>Смена в кафе</b><p>4 часа работы, 26 танга. Приходите с 8:00 до 18:00.</p>${btn('shift', 'Пойти на смену')}</article>
      <article><b>Такси</b><p>${learner() ? 'Нужны права. Сдайте экзамен во вкладке «Документы».' : gotOwn() ? 'Возите пассажиров на своей машине: весь заработок ваш.' : 'Машину даёт таксопарк и забирает 30% с поездки.'}</p>${learner() ? btn('docs', 'Получить права') : btn('taxi', 'Взять заказ', 'gold')}</article>`,
    docs: () => quiz ? quizView() : `${S.lic.ok && !S.lic.stop ? `<article class="doc"><small>Игровые водительские права</small><p><b>${esc(S.name || 'Житель города')}</b><br>№ ${S.lic.no} · категория B · выданы в день ${S.lic.day}<br>Баллы за нарушения: ${S.lic.pts} из 10</p></article>`
    : `<article><b>Автошкола «Старт»</b><p>${S.lic.stop ? 'Права приостановлены. Нужно сдать экзамен заново.' : 'Прав пока нет. За езду без них закон назначает 250 показателей (ст. 336), поэтому за руль — с инструктором.'}</p>
        <ol><li class="${learn ? 'ok' : ''}">Учёба: ездите с инструктором, он подскажет ошибки ${btn('learn', 'Учебная езда')}</li><li class="${S.lic.theory ? 'ok' : ''}">Тест: 8 вопросов, нужно 7 верных ${S.lic.theory ? 'Сдан' : btn('quiz', 'Сдать тест', 'gold')}</li><li>Экзамен в городе: 3 точки, одна ошибка допустима ${S.lic.theory ? btn('exam', 'Экзамен в городе', 'gold') : ''}</li></ol></article>`}
      <article class="doc"><small>Игровое удостоверение жителя</small><label>Имя<input id="heroName" maxlength="24" value="${esc(S.name)}" placeholder="Как вас зовут?" autocomplete="off"></label><p>№ ${S.no} · репутация ${Math.round(S.rep)}</p></article>
      <article class="doc"><small>Игровая карточка машины</small><p><b>${gotOwn() ? CARS[S.own].n : 'Такси'}</b> · владелец: ${gotOwn() ? esc(S.name || 'вы') : 'таксопарк «Дусти»'}<br>Состояние ${Math.round(S.car)}%, бензин ${Math.round(S.fuel)} л</p></article><p class="note">Это документы внутри игры. Настоящими документами они не являются.</p>`,
    fines: () => { const u = unpaid(), all = u.reduce((a, f) => a + f.sum, 0);
      return (u.length ? `<div class="row">${btn('payall', `Оплатить всё · ${all}`, 'gold')}</div>` : '') + (S.fines.length ? S.fines.map((f, i) => { const L = LAWS[f.id]; return `<article class="${f.paid ? 'paid' : ''}"><b>${esc(L.n)}</b><p>${f.detail ? esc(f.detail) + '<br>' : ''}${esc(f.at || 'Улица без названия')} · день ${Math.floor(f.t / 1440) + 1}, ${hhmm(f.t)}</p><small>${esc(L.art)}. По закону: ${esc(L.law)}</small>${f.paid ? '<p>Оплачен</p>' : btn('pay' + i, `Оплатить · ${f.sum}`)}</article>`; }).join('') : '<p>Штрафов нет. Так держать!</p>') + '<p class="note">Штрафы игровые: настоящих денег и последствий нет.</p>'; },
    laws: () => `<p>Правила в игре взяты из Кодекса Республики Таджикистан об административных правонарушениях. Один «показатель для расчётов» здесь равен ${UNIT} танга, игра берёт середину вилки.</p>` + [...Object.values(LAWS).map(L => ({ ...L, game: `${Math.max(1, Math.round(L.u * UNIT))} танга` + (L.p ? `, баллы: ${L.p}` : '') })), ...MORE_LAWS].map(L => `<article><b>${esc(L.n)}</b><p>${esc(L.art)}: ${esc(L.law)}.</p><small>В игре: ${esc(L.game)}</small></article>`).join('') + '<p class="note">Источник: текст кодекса на сайте Национального центра законодательства, ncz.tj, с поправками до 2025 года. В феврале 2026 года часть дорожных статей изменил закон № 2237: его полный текст мы пока не получили, поэтому сегодняшние штрафы могут отличаться, прежде всего за красный свет. Ограничения скорости — с карты OpenStreetMap; на участках без отметки игра берёт 60 км/ч. Баллы придуманы для игры, в кодексе их нет. Это игра, а не юридическая консультация.</p>',
  };
  const fixCost = () => Math.ceil((100 - S.car) * 0.4);
  function quizView() {
    if (quiz.i >= quiz.list.length) { const ok = quiz.good >= 7; return `<article><b>${ok ? 'Тест сдан' : 'Тест не сдан'}</b><p>Верных ответов: ${quiz.good} из ${quiz.list.length}.${ok ? ' Остался экзамен в городе.' : ' Нужно 7. Прочитайте вкладку «Законы» и попробуйте снова.'}</p>${ok ? btn('exam', 'Экзамен в городе', 'gold') : btn('quiz', 'Попробовать снова', 'gold')}${btn('quit', 'Закрыть')}</article>`; }
    const q = quiz.list[quiz.i];
    return `<article class="quiz"><small>Вопрос ${quiz.i + 1} из ${quiz.list.length}</small><b>${esc(q[0])}</b>` + quiz.opts.map((o, i) => `<button data-a="ans${i}" ${quiz.said !== null ? 'disabled' : ''} class="${quiz.said === null ? '' : o === q[1][0] ? 'right' : i === quiz.said ? 'wrong' : ''}">${esc(o)}</button>`).join('') + (quiz.said !== null ? `<p>${esc(q[2])}</p>${btn('next', 'Дальше', 'gold')}` : '') + '</article>';
  }
  function show(t = tab) {
    if (g.mode() === 'drive' && Math.abs(st.v) > 1.5) return toast('За рулём телефон нельзя. Сначала остановитесь', true);
    tab = t; open = true; $('phone').hidden = false; $('btnPhone').setAttribute('aria-expanded', true); document.body.classList.add('phone');
    for (const b of $('tabs').children) b.setAttribute('aria-selected', b.dataset.t === t);
    $('screen').innerHTML = VIEWS[t](); const i = $('heroName'); if (i) i.oninput = () => { S.name = i.value.trim(); save(); const p = getProfile(), [first, ...last] = S.name.split(' '); if (p && first) saveProfile({ ...p, first, last: last.join(' ') }); };
  }
  function hide() { open = false; quiz = null; $('phone').hidden = true; $('btnPhone').setAttribute('aria-expanded', false); document.body.classList.remove('phone'); }
  $('btnPhone').onclick = () => open ? hide() : show();
  $('btnHang').onclick = hide;
  $('tabs').onclick = e => { const t = e.target.closest('button')?.dataset.t; if (t) { quiz = null; show(t); $('screen').scrollTop = 0; } };
  $('screen').onclick = e => {
    const a = e.target.closest('button')?.dataset.a; if (!a) return;
    if (a.startsWith('ans')) { quiz.said = +a.slice(3); if (quiz.opts[quiz.said] === quiz.list[quiz.i][1][0]) quiz.good++; return show(); }
    if (a === 'next') { quiz.i++; ask(); if (quiz.i >= quiz.list.length && quiz.good >= 7) { S.lic.theory = true; save(); } return show(); }
    if (a === 'quit') { quiz = null; return show(); }
    if (a === 'quiz') return startQuiz();
    if (a === 'exam') { quiz = null; startExam(); return g.mode() !== 'drive' && hide(); }
    if (a === 'learn') { learn = true; hide(); return g.sit(); }
    if (a === 'docs') return show('docs');
    if (a === 'home') { hide(); return S.home && g.setDestination(homePlace()); }
    if (a === 'home1' || a === 'home2') { const k = +a[4]; if (g.mode() !== 'walk') toast('Выйдите на улицу и встаньте у нужного дома', true); else if (pay(HOMES[k].first)) { S.place = k; S.home = { x: Math.round(walker.x), z: Math.round(walker.z) }; S.addr = g.streetAt(S.home.x, S.home.z) || ''; S.mood = clamp(S.mood + 25, 0, 100); toast(k === 2 ? 'Поздравляем! Это ваша квартира' : 'Квартира снята. Теперь ваш дом здесь'); save(); show(); } return; }
    if (a.startsWith('buy_')) { const k = a.slice(4), c = CARS[k]; if (learner()) return toast('Сначала получите права', true); if (g.mode() === 'drive') return toast('Сначала выйдите из машины', true); if (pay(c.cost)) { S.own = k; S.useOwn = true; S.car = 100; S.fuel = 30; S.mood = clamp(S.mood + 30, 0, 100); dress(); hide(); g.bringCar(); toast('Поздравляем! Ваша машина ' + c.n + ' стоит рядом'); save(); } return; }
    if (a === 'swap') { if (g.mode() === 'drive') return toast('Сначала выйдите из машины', true); S.useOwn = !S.useOwn; dress(); hide(); g.bringCar(); return save(); }
    if (a === 'sound') { g.sound.toggle(); return show(); }
    if (a === 'shift') return shift();
    if (a.startsWith('go')) { const p = near(+a.slice(2)); hide(); return p && g.setDestination(p); }
    if (a === 'car') { if (pay(5)) { hide(); g.bringCar(); toast('Машину подали'); } return; }
    if (a === 'fix') { if (pay(fixCost())) { S.car = 100; toast('Мастер починил машину'); show(); } return; }
    if (a === 'courier') { hide(); return courier(); }
    if (a === 'taxi') { hide(); return g.newOrder(); }
    if (a === 'payall') { const u = unpaid(); if (pay(u.reduce((s, f) => s + f.sum, 0))) { u.forEach(f => { f.paid = true; }); toast('Штрафы оплачены'); } }
    else if (a.startsWith('pay')) { const f = S.fines[+a.slice(3)]; if (f && !f.paid && pay(f.sum)) f.paid = true; }
    save(); badge(); show();
  };
  setTimeout(dress);
  const light = on => { lamps = on ?? !lamps; g.setLamps(lamps); $('btnLight').setAttribute('aria-pressed', lamps); };
  $('btnLight').onclick = () => light();
  addEventListener('keydown', e => { if (e.target.tagName === 'INPUT' || e.repeat || g.mode() === 'orbit') return; if (e.code === 'KeyL' && g.mode() === 'drive') light(); else if (e.code === 'KeyP') open ? hide() : show(); else if (e.code === (g.mode() === 'drive' ? 'KeyG' : 'KeyE')) act?.[1](); else if (e.code === 'Escape' && open) hide(); });

  return {
    get S() { return S; }, step, tick, leftRoom, radar, violate, crash, bump, answer, get call() { return call; }, homePlace, shift, events, courier, taxiOk, earn, show, hide, hour, save, limitAt, lane, light, get exam() { return exam; }, get clock() { return clock; },
    maySit() { if (!learner() || learn) return true; show('docs'); toast('Прав пока нет: начните с учебной езды'); return false; },
    left() { if (zebras(st.x, st.z, 12).some(q => Math.abs((st.x - q.x) * q.dz - (st.z - q.z) * q.dx) < 3.4 && Math.abs((st.x - q.x) * q.dx + (st.z - q.z) * q.dz) < q.len / 2)) violate('park'); },
    cancelled() { exam = null; }, ride(fare) { const got = gotOwn() ? fare : Math.round(fare * 0.7); S.jobs.taxi++; earn(got); return got; },
    power: () => S.fuel <= 0 ? 0 : S.car < 25 ? 0.45 : gotOwn() ? CARS[S.own].power : 1, canRun: () => S.energy > 5,
    order() { if (learner()) courier(); else if (taxiOk()) return true; return false; }, reset() { S = fresh(); learn = false; exam = null; save(); },
  };
}
