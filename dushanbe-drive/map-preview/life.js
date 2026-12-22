// Жизнь и законы в игре: время суток, силы, деньги, работа, права, штрафы.
// Нормы и размеры взысканий — из Кодекса РТ об административных правонарушениях (текст Национального центра
// законодательства, ncz.tj, поправки до 2025 года; закон № 2237 от 16.02.2026 ещё не учтён). Деньги, баллы и документы — игровые, юридической силы не имеют.
const UNIT = 5; // один «показатель для расчётов» из закона = 5 игровых танга
const KEY = 'dd-life-1';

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

const fresh = () => ({ v: 1, name: '', no: 100000 + Math.floor(Math.random() * 900000), money: 60, t: 8 * 60, food: 85, energy: 100, health: 100, rep: 50, fuel: 20, car: 100, home: null, warned: 0, yields: 0,
  lic: { theory: false, ok: false, stop: false, no: 0, day: 0, pts: 0 }, fines: [], jobs: { taxi: 0, courier: 0, earned: 0 } });

export function createLife(g) { // g — то, что даёт игра: $, st, walker, pois, crowd, toast…
  const { $, st, walker, toast } = g, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  let S = fresh();
  try { const old = JSON.parse(localStorage.getItem(KEY)); if (old?.v === 1) S = { ...S, ...old, lic: { ...S.lic, ...old.lic }, jobs: { ...S.jobs, ...old.jobs } }; } catch { /* нет сохранения */ }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch { /* хранилище закрыто */ } };
  addEventListener('pagehide', save);

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  const day = () => Math.floor(S.t / 1440) + 1, hour = () => S.t / 60 % 24, dark = () => hour() >= 19 || hour() < 6;
  const hhmm = (t = S.t) => String(Math.floor(t / 60 % 24)).padStart(2, '0') + ':' + String(Math.floor(t % 60)).padStart(2, '0');
  const sum = n => `${n} танга`, unpaid = () => S.fines.filter(f => !f.paid);
  const learner = () => !S.lic.ok || S.lic.stop;
  let learn = false, exam = null, lamps = false, scene = null, limit = 60, last = {}, clock = 0, saveIn = 5, tab = 'life', open = false, quiz = null, act = null;

  // --- настоящие ограничения скорости с карты: 60 в городе, кроме отмеченных участков ---
  const lim = new Map(); let base = 60;
  g.limits.then(d => { base = limit = d.def; for (let i = 0; i < d.p.length; i += 3) { const k = Math.floor(d.p[i] / 20) + ',' + Math.floor(d.p[i + 1] / 20); lim.get(k)?.push(i) ?? lim.set(k, [i]); } lim.p = d.p; }).catch(e => console.warn('скорости', e));
  function limitAt(x, z) {
    let best = 12, v = base; const p = lim.p; if (!p) return v;
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) for (const i of lim.get((Math.floor(x / 20) + a) + ',' + (Math.floor(z / 20) + b)) || []) { const d = Math.hypot(p[i] - x, p[i + 1] - z); if (d < best) { best = d; v = p[i + 2]; } }
    return v;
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
  let ticketTimer = 0;
  function ticket(L, text, detail) {
    $('ticket').innerHTML = `<b>${esc(L.n)}</b>${detail ? `<span>${esc(detail)}</span>` : ''}<span>${esc(text)}</span><small>Кодекс об адм. правонарушениях, ${esc(L.art)}</small>`;
    $('ticket').hidden = false; clearTimeout(ticketTimer); ticketTimer = setTimeout(() => { $('ticket').hidden = true; }, 6500); badge();
  }
  $('ticket').onclick = () => { $('ticket').hidden = true; show('fines'); };

  let over = 0, wrong = 0, dim = 0, prev = null;
  function road(dt) { // правила для водителя, каждый шаг игры
    const v = Math.abs(st.v), kmh = v * 3.6, fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw), s = Math.sign(st.v) || 1;
    over = kmh > limit + 10 ? over + dt : 0;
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
    if (scene && Math.hypot(scene.x - st.x, scene.z - st.z) > 70) { scene = null; violate('leave', 'Помощь пострадавшему не вызвана'); }
  }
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
      g.crowd.cross(q, () => light ? g.signal(light.phase, g.time()) === 0 && g.signal(light.phase, g.time() + 9) === 0 : true);
      return;
    }
  }
  const events = {
    scare(o) { if (g.mode() === 'drive') violate('ped', 'Человеку пришлось отбежать'); },
    hit(o) { if (g.mode() !== 'drive' || clock - (last.hit ?? -99) < 10) return; scene = { x: st.x, z: st.z }; st.v *= 0.4; violate('hit', 'Остановитесь и вызовите скорую'); },
    crossed(o) { if (o.kind && g.mode() === 'drive') { S.rep = clamp(S.rep + 1, 0, 100); if (S.yields++ < 3) toast('Вы пропустили пешехода: репутация +1'); } },
  };
  function crash(v) {
    if (v < 4 || clock - (last.crash ?? -99) < 4) return;
    S.car = clamp(S.car - v * 1.4, 0, 100); violate('crash', `Состояние машины ${Math.round(S.car)}%`);
  }

  // --- жизнь ---
  let feet = 0;
  function onFoot() { // пеший переход дороги: пересёк ось широкой улицы вне перехода
    const l = lane(walker.x, walker.z, walker.y, 0, 1);
    if (l && l.w > 7 && prev && prev !== l.side && clock - feet < 1.5 && !zebras(walker.x, walker.z, 9).length) violate('walk', 'Перейдите по «зебре» или через подземный переход');
    prev = l ? l.side : null; if (l) feet = clock;
  }
  function step(dt) {
    clock += dt; S.t += dt;
    const drive = g.mode() === 'drive', v = drive ? Math.abs(st.v) : walker.v;
    S.food = clamp(S.food - dt * (v > 2.6 && !drive ? 0.17 : 0.1), 0, 100);
    S.energy = clamp(S.energy - dt * (v > 2.6 && !drive ? 0.16 : 0.085), 0, 100);
    S.health = clamp(S.health + dt * (!S.food ? -0.12 : S.food > 50 && S.energy > 30 ? 0.03 : 0), 0, 100);
    if (drive) { S.fuel = Math.max(0, S.fuel - v * dt * 0.0006); road(dt); } else { onFoot(); if (scene && Math.hypot(scene.x - walker.x, scene.z - walker.z) > 70) { scene = null; violate('leave', 'Помощь пострадавшему не вызвана'); } }
    if (Math.floor(S.t / 1440) > Math.floor((S.t - dt) / 1440)) midnight();
    if ((saveIn -= dt) < 0) { saveIn = 5; save(); }
    if (S.health <= 0) faint();
  }
  function midnight() { S.money -= 10; if (S.lastBad !== day() - 1 && S.lic.pts) S.lic.pts--; toast('Новый день. Комната в общежитии: −10 танга'); }
  function faint() {
    const p = near(1); S.health = 60; S.food = Math.max(S.food, 60); S.energy = Math.max(S.energy, 60); S.money -= 30; S.t += 180;
    if (p) g.teleport(p); toast('Вам стало плохо от голода. Больница вас подлечила: −30 танга', true); save();
  }
  const near = c => { const m = g.me(); let b = 1e9, r = null; for (const p of g.pois) if (p.c === c) { const d = Math.hypot(p.rx - m.x, p.rz - m.z); if (d < b) { b = d; r = p; } } return r; };
  const pay = n => { if (S.money < n) { toast(`Не хватает денег: нужно ${n} танга`, true); return false; } S.money -= n; return true; };
  const until7 = () => { const h = hour(); return Math.round(((h < 7 ? 7 : 31) - h) * 60); };
  const sleep = () => { S.t += until7(); S.energy = 100; S.food = clamp(S.food - 20, 5, 100); S.health = clamp(S.health + 15, 0, 100); toast(`Вы выспались. ${hhmm()}, день ${day()}`); save(); };

  function findAct() { // что можно сделать прямо здесь — одна кнопка
    const m = g.me(), drive = g.mode() === 'drive', at = (p, r) => Math.min(Math.hypot(p.rx - m.x, p.rz - m.z), Math.hypot(p.x - m.x, p.z - m.z)) < r;
    if (scene && Math.abs(st.v) < 1) return ['Вызвать скорую', () => { scene = null; S.rep = clamp(S.rep + 1, 0, 100); toast('Скорая едет. Вы поступили правильно'); }];
    if (drive && Math.abs(st.v) > 1) return null;
    if (drive && S.fuel <= 0) return ['Привезти бензин · 15', () => { if (S.money < 15) toast('Денег мало: 15 танга записаны в долг'); S.money -= 15; S.fuel = 8; }];
    if (S.home && at({ ...S.home, rx: S.home.x, rz: S.home.z }, 16) && !drive && (S.energy < 70 || dark())) return ['Спать до утра', sleep];
    const need = [[8, drive && S.fuel < 36, () => { const n = Math.min(Math.ceil(40 - S.fuel), Math.max(0, S.money)); return [`Заправить · ${n || 1}`, () => { if (pay(n || 1)) { S.fuel = Math.min(40, S.fuel + n); toast(`Залито ${n} л. В баке ${Math.round(S.fuel)} л`); } }]; }],
      [5, !drive && S.food < 85, () => ['Поесть · 6', () => { if (pay(6)) { S.food = clamp(S.food + 60, 0, 100); S.energy = clamp(S.energy + 5, 0, 100); toast('Вкусно. Вы сыты'); } }]],
      [6, !drive && S.food < 70, () => ['Купить еду · 4', () => { if (pay(4)) { S.food = clamp(S.food + 30, 0, 100); toast('Перекусили'); } }]],
      [1, !drive && S.health < 95, () => ['Лечиться · 12', () => { if (pay(12)) { S.health = 100; toast('Врач помог. Вы здоровы'); } }]],
      [2, !drive && S.health < 95, () => ['Купить лекарство · 5', () => { if (pay(5)) { S.health = clamp(S.health + 25, 0, 100); toast('Стало лучше'); } }]],
      [3, !drive && (S.energy < 60 || dark()), () => ['Номер до утра · 20', () => { if (pay(20)) sleep(); }]]];
    for (const [c, ok, make] of need) if (ok && g.pois.some(p => p.c === c && at(p, 24))) return make();
    return null;
  }
  $('btnAct').onclick = () => { act?.[1](); tick(); };

  let hints = {};
  const hint = (k, on, text) => { if (!on) hints[k] = 0; else if (!hints[k]) { hints[k] = 1; toast(text, true); } };
  function tick() { // раз в 0,4 с
    const drive = g.mode() === 'drive', m = g.me();
    if (!S.home && g.mode() === 'walk') S.home = { n: 'Дом: комната в общежитии', x: Math.round(walker.x), z: Math.round(walker.z) };
    limit = drive ? limitAt(st.x, st.z) : limit;
    $('limit').hidden = !drive; $('limit').textContent = limit; $('limit').classList.toggle('over', drive && Math.abs(st.v) * 3.6 > limit + 1);
    $('clock').textContent = hhmm();
    if (S.food > 0 && S.health <= 0) S.health = 1;
    act = open ? null : findAct(); $('btnAct').hidden = !act; if (act) $('btnAct').textContent = act[0];
    $('btnLight').hidden = !(drive && (dark() || lamps)); $('btnLight').setAttribute('aria-pressed', lamps);
    hint('food', S.food < 20, 'Вы голодны. Найдите кафе: телефон → «Где поесть»'); hint('energy', S.energy < 15, 'Вы устали. Идите домой спать'); hint('fuel', drive && S.fuel < 5, 'Бензин кончается. Нужна заправка'); hint('dark', drive && dark() && !lamps, 'Стемнело. Включите фары');
    for (const o of g.crowd.pool) if (o.on && o.cz && o.s === 'cross' && Math.abs(st.v) < 2 && Math.hypot(o.cz.x - st.x, o.cz.z - st.z) < 30) o.kind = true;
    callWalkers(); badge();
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
  const meters = () => `<p class="big">${sum(S.money)} <small>день ${day()}, ${hhmm()}</small></p>` + bar('Сытость', S.food) + bar('Силы', S.energy) + bar('Здоровье', S.health) + bar('Репутация', S.rep) + bar('Бензин', S.fuel / 0.4, Math.round(S.fuel) + ' л') + bar('Машина', S.car);
  const btn = (a, t, cls = '') => `<button data-a="${a}" class="${cls}">${t}</button>`;
  const VIEWS = {
    life: () => `<div id="meters">${meters()}</div><div class="row">${btn('home', 'Домой')}${btn('go5', 'Где поесть')}${btn('go8', 'Заправка')}${btn('go1', 'Больница')}${btn('car', 'Подать машину · 5')}${S.car < 95 ? btn('fix', `Починить машину · ${fixCost()}`) : ''}</div>`,
    work: () => `<p>Заработано: <b>${sum(S.jobs.earned)}</b>. Поездок такси: ${S.jobs.taxi}, доставок: ${S.jobs.courier}.</p>
      <article><b>Курьер</b><p>Пешком: забрать посылку и отнести. Права не нужны.</p>${btn('courier', 'Начать доставку', 'gold')}</article>
      <article><b>Такси</b><p>${learner() ? 'Нужны права. Сдайте экзамен во вкладке «Документы».' : 'Возите пассажиров по городу. Машину даёт таксопарк.'}</p>${learner() ? btn('docs', 'Получить права') : btn('taxi', 'Взять заказ', 'gold')}</article>`,
    docs: () => quiz ? quizView() : `${S.lic.ok && !S.lic.stop ? `<article class="doc"><small>Игровые водительские права</small><p><b>${esc(S.name || 'Житель города')}</b><br>№ ${S.lic.no} · категория B · выданы в день ${S.lic.day}<br>Баллы за нарушения: ${S.lic.pts} из 10</p></article>`
    : `<article><b>Автошкола «Старт»</b><p>${S.lic.stop ? 'Права приостановлены. Нужно сдать экзамен заново.' : 'Прав пока нет. За езду без них закон назначает 250 показателей (ст. 336), поэтому за руль — с инструктором.'}</p>
        <ol><li class="${learn ? 'ok' : ''}">Учёба: ездите с инструктором, он подскажет ошибки ${btn('learn', 'Учебная езда')}</li><li class="${S.lic.theory ? 'ok' : ''}">Тест: 8 вопросов, нужно 7 верных ${S.lic.theory ? 'Сдан' : btn('quiz', 'Сдать тест', 'gold')}</li><li>Экзамен в городе: 3 точки, одна ошибка допустима ${S.lic.theory ? btn('exam', 'Экзамен в городе', 'gold') : ''}</li></ol></article>`}
      <article class="doc"><small>Игровое удостоверение жителя</small><label>Имя<input id="heroName" maxlength="24" value="${esc(S.name)}" placeholder="Как вас зовут?" autocomplete="off"></label><p>№ ${S.no} · репутация ${Math.round(S.rep)}</p></article>
      <article class="doc"><small>Игровая карточка машины</small><p><b>Такси</b> · владелец: таксопарк «Дусти»<br>Состояние ${Math.round(S.car)}%, бензин ${Math.round(S.fuel)} л</p></article><p class="note">Это документы внутри игры. Настоящими документами они не являются.</p>`,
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
    $('screen').innerHTML = VIEWS[t](); const i = $('heroName'); if (i) i.oninput = () => { S.name = i.value.trim(); save(); };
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
    if (a === 'home') { hide(); return S.home && g.setDestination({ n: S.home.n, x: S.home.x, z: S.home.z, rx: S.home.x, rz: S.home.z }); }
    if (a.startsWith('go')) { const p = near(+a.slice(2)); hide(); return p && g.setDestination(p); }
    if (a === 'car') { if (pay(5)) { hide(); g.bringCar(); toast('Машину подали'); } return; }
    if (a === 'fix') { if (pay(fixCost())) { S.car = 100; toast('Мастер починил машину'); show(); } return; }
    if (a === 'courier') { hide(); return courier(); }
    if (a === 'taxi') { hide(); return g.newOrder(); }
    if (a === 'payall') { const u = unpaid(); if (pay(u.reduce((s, f) => s + f.sum, 0))) { u.forEach(f => { f.paid = true; }); toast('Штрафы оплачены'); } }
    else if (a.startsWith('pay')) { const f = S.fines[+a.slice(3)]; if (f && !f.paid && pay(f.sum)) f.paid = true; }
    save(); badge(); show();
  };
  const light = on => { lamps = on ?? !lamps; g.setLamps(lamps); $('btnLight').setAttribute('aria-pressed', lamps); };
  $('btnLight').onclick = () => light();
  addEventListener('keydown', e => { if (e.target.tagName === 'INPUT' || e.repeat || g.mode() === 'orbit') return; if (e.code === 'KeyL' && g.mode() === 'drive') light(); else if (e.code === 'KeyP') open ? hide() : show(); else if (e.code === 'KeyE') act?.[1](); else if (e.code === 'Escape' && open) hide(); });

  return {
    get S() { return S; }, step, tick, violate, crash, events, courier, taxiOk, earn, show, hide, hour, save, limitAt, lane, light, get exam() { return exam; }, get clock() { return clock; },
    maySit() { if (!learner() || learn) return true; show('docs'); toast('Прав пока нет: начните с учебной езды'); return false; },
    left() { if (zebras(st.x, st.z, 12).some(q => Math.abs((st.x - q.x) * q.dz - (st.z - q.z) * q.dx) < 3.4 && Math.abs((st.x - q.x) * q.dx + (st.z - q.z) * q.dz) < q.len / 2)) violate('park'); },
    cancelled() { exam = null; }, ride(fare) { S.jobs.taxi++; earn(fare); },
    power: () => S.fuel <= 0 ? 0 : S.car < 25 ? 0.45 : 1, canRun: () => S.energy > 5,
    order() { if (learner()) courier(); else if (taxiOk()) return true; return false; }, reset() { S = fresh(); learn = false; exam = null; save(); },
  };
}
