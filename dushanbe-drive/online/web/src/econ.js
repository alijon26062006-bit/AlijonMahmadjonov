// Цены и заработок: один файл для игры и сервера. Считает и решает всегда сервер (server/bank.js), игра по этим числам только показывает.
export const START = 300, CAP = 9000; // деньги нового игрока; больше CAP в сутки заработать нельзя
export const PRICE = { vaz2106: 0, vaz2107: 900, nexia: 1600, volga: 2400, corolla: 3000, w124: 4200, tucson: 5600, e34: 7400, amarok: 8600, tesla: 12000, w212: 15000 };
// магазин за настоящие деньги (сайт или Telegram): цена в сомони, от 1 до 25,99. Машину на ID игрока выдаёт сервер по ключу магазина
export const SHOP = { vaz2107: ['Семёрка', 1], nexia: ['Нексия', 2.99], volga: ['Волга', 4.99], corolla: ['Королла', 5.99], w124: ['Мерседес W124', 8.99], tucson: ['Туссан', 10.99], e34: ['БМВ E34', 13.99], amarok: ['Амарок', 15.99], tesla: ['Тесла', 19.99], w212: ['Мерседес W212', 25.99] };
// улучшения за заработанные деньги: мотор, тормоза, шины — по три ступени на каждую машину
export const PARTS = ['eng', 'brk', 'tyr'], TOP = 3, tune = (id, k, l) => Math.round((500 + PRICE[id] * .5) * [[.25, .45, .8], [.15, .3, .5], [.15, .3, .5]][k][l] / 5) * 5;
export const tuned = (c, u) => u ? { ...c, power: c.power * (1 + .08 * u[0]), top: c.top * (1 + .03 * u[0]), brk: 1 + .05 * u[1], grip: c.grip * (1 + .035 * u[2]) } : c;
export const FINE = { speed: ['Превышение скорости', 60], red: ['Проезд на красный', 120], ped: ['Опасно для пешехода', 200], hit: ['Авария', 80], flee: ['Не остановились по требованию', 250] }; // цены игровые, это не суммы из закона
export const TANK = 90, CAN = 30, REPAIR = 220; // полный бак, канистра, полный ремонт
export const ride = m => Math.round(30 + m / 1000 * 28), call = m => Math.round(8 + m / 1000 * 6), TIP = .15, RIDE_XP = 12; // поездка с жителем; поездка с игроком (платит он сам)
export const PLACE = [1, .7, .5, .35, .25, .2], prize = (m, pos, alone) => alone ? 40 : Math.round((60 + m / 1000 * 45) * PLACE[Math.min(pos, 6) - 1] / 5) * 5, raceXp = pos => Math.max(6, 26 - pos * 4), RACES = 10; // после десятой гонки за день приз втрое меньше
export const EXAM = [150, 20], YARD = [200, 30], YARD2 = [40, 8], LESSON = [20, 8], YARDS = 5; // [деньги, опыт]; площадку повторно — пять раз в день
export const LEVEL = xp => { let l = 1, need = 50; while (xp >= need) { xp -= need; l++; need = Math.round(need * 1.35); } return [l, Math.floor(xp), need]; };
// старт гонки ставится на самую длинную прямую
const wrap = a => Math.atan2(Math.sin(a), Math.cos(a));
export const straight = p => { const n = p.length / 3, H = i => { i = (i % n + n) % n; const j = (i + 1) % n; return Math.atan2(p[j * 3] - p[i * 3], p[j * 3 + 1] - p[i * 3 + 1]); }, D = i => { i = (i % n + n) % n; const j = (i + 1) % n; return Math.hypot(p[j * 3] - p[i * 3], p[j * 3 + 1] - p[i * 3 + 1]); }; let b = [-1, 0]; for (let i = 0; i < n; i += 2) { const h = H(i); let a = 0, z = 0; for (let k = i; a < 260 && Math.abs(wrap(H(k) - h)) < .12; k++) a += D(k); for (let k = i - 1; z < 85 && Math.abs(wrap(H(k) - h)) < .12; k--) z += D(k); const s = Math.min(a, 260) / 3 + Math.min(z, 85) + p[(i % n) * 3 + 2]; if (s > b[0] + .5) b = [s, i]; } const k = b[1] * 3; return [...p.slice(k), ...p.slice(0, k)]; }; // старт на прямой: сзади место для машин, впереди разгон
