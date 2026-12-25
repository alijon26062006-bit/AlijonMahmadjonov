// Числа экономики. Один файл на игру и на сервер: меняете здесь — меняется везде.
// Все деньги в целых игровых сомони. Они ничего не стоят в жизни, их нельзя купить или вывести.
//
// Опорные цены города (нашёл в открытых источниках, декабрь 2026):
//   средняя зарплата в Душанбе — 3984,53 сомони в месяц, январь 2026 (Азия-Плюс по данным Агентства по статистике) → около 181 за рабочий день;
//   такси, 8 км — 47 сомони (Expatistan, расчёт, август 2026); бензин АИ-92 — около 13,5 за литр (пересказ замера Азия-Плюс, август 2026);
//   проезд в автобусе — 2,5 сомони наличными (Азия-Плюс, WE Project); показатель для расчётов — 78 сомони в 2026 году (anhor.uz).
// Остальное (еда, машины, жильё, ставки профессий) — расчёт для игры: цены машин и жилья сжаты, чтобы цель была достижима за часы, а не за годы.

export const DAY = 48 * 60;          // игровые сутки = 48 минут = один рабочий день
export const START = 50;             // начальный капитал
export const DEBT = -300;            // ниже этого долга плата за жильё не растёт
export const UNIT = 10;              // один показатель для расчётов в игре (в жизни 78): штрафы сжаты в 8 раз, как и доход за час игры

export const PRICE = {               // что можно купить одной кнопкой
  bus: 3, fuel: 13.5, tow: 60, snack: 12, bread: 4, cook: 10, plov: 28, shurbo: 22, sambusa: 8, tea: 6, medicine: 25, doctor: 45, hotel: 90, gift: 60, lesson: 0, exam: 60, callcar: 15, ward: 80,
};
// Вещи в сумке: цена, категория места на карте (6 — магазин, 2 — аптека, 8 — заправка) и что даёт. Действует только один раз.
export const ITEMS = {
  water: { n: 'Вода', price: 3, at: 6, food: 5, energy: 4 },
  bread: { n: 'Лепёшка', price: 4, at: 6, food: 18 },
  sambusa: { n: 'Самбуса с собой', price: 9, at: 6, food: 25 },
  tea: { n: 'Чай в термосе', price: 7, at: 6, food: 4, energy: 12 },
  sweets: { n: 'Сладости', price: 12, at: 6, food: 10, mood: 10 },
  gift: { n: 'Подарок', price: 60, at: 6, mood: 6 },
  medicine: { n: 'Лекарство', price: 25, at: 2, health: 25 },
  aidkit: { n: 'Аптечка', price: 55, at: 2, health: 60 },
  canister: { n: 'Канистра, 10 л', price: 150, at: 8, fuel: 10 },
  toolkit: { n: 'Набор деталей', price: 90, at: 8, part: 25 },
};
export const BAG = 20;               // сколько вещей помещается в сумку
export const SELL = 0.7;             // за сколько автосалон берёт машину обратно

export const HOMES = [               // rent — плата за игровые сутки
  { n: 'Комната в общежитии', rent: 22, first: 0, level: 1 },
  { n: 'Съёмная квартира', rent: 60, first: 180, level: 3 },
  { n: 'Своя квартира', rent: 12, first: 9500, level: 12 },
];

// Машины: уровень, цена, содержание в сутки (страховка и налог). Оформление — 3 % цены. Расход — литров на км.
export const CARS = {
  vaz2106: { n: 'ВАЗ-2106', level: 3, price: 1200, day: 4, use: 0.095, color: '#ece6d3', power: 1 },
  vaz2107: { n: 'ВАЗ-2107', level: 4, price: 1800, day: 5, use: 0.09, color: '#7d1f22', power: 1 },
  hatch: { n: '«Варзоб»', level: 6, price: 3000, day: 7, use: 0.075, color: '#e9ebec', power: 1 },
  w124: { n: 'Mercedes-Benz W124', level: 9, price: 4800, day: 11, use: 0.11, color: '#20262b', power: 1 },
  w210: { n: 'Mercedes-Benz W210', level: 13, price: 8800, day: 17, use: 0.12, color: '#aeb4b8', power: 1 },
  suv: { n: '«Памир-1»', level: 17, price: 14500, day: 24, use: 0.13, color: '#1f2a36', power: 1 },
  w212: { n: 'Mercedes-Benz W212', level: 22, price: 24000, day: 36, use: 0.1, color: '#f0f1f2', power: 1 },
};
export const REG = 0.03;             // оформление машины
export const PARTS = { engine: ['Двигатель', 0.022], brakes: ['Тормоза', 0.009], susp: ['Подвеска', 0.012], tyres: ['Колёса', 0.007], body: ['Кузов', 0.014] }; // доля цены машины за ремонт с нуля
export const partCost = (car, part, left) => Math.ceil((100 - left) / 100 * (car ? CARS[car].price : 2600) * PARTS[part][1]);

// Уровень игрока: на следующий нужно 200 + 100 × уровень опыта; за час честной работы выходит около 600
export const xpFor = lvl => { let s = 0; for (let i = 1; i < lvl; i++) s += 200 + 100 * i; return s; };
export const levelOf = xp => { let l = 1; while (l < 60 && xp >= xpFor(l + 1)) l++; return l; };
export const XP_HOUR = 600;

// Ступени карьеры: надбавка к ставке и что нужно (заданий на работе, средняя оценка, уровень сверх входного)
export const STEPS = [
  { pay: 1, done: 0, q: 0, lvl: 0 }, { pay: 1.12, done: 6, q: 0.6, lvl: 0 }, { pay: 1.28, done: 20, q: 0.68, lvl: 1 },
  { pay: 1.46, done: 50, q: 0.74, lvl: 3, exam: true }, { pay: 1.66, done: 110, q: 0.78, lvl: 5, exam: true }, { pay: 1.9, done: 220, q: 0.82, lvl: 8, exam: true },
];
export const SPEED = { foot: 2.7, car: 11, bus: 8, any: 5 };       // обычная скорость, м/с: из неё считается честное время пути
export const LIMIT = { foot: 7, car: 45, bus: 36, any: 45 };       // быстрее не бывает: сервер не примет
export const WIND = 1.35;            // дорога длиннее прямой линии
export const SHIFT = { n: 5, bonus: 0.1, max: 90 * 60 };           // полная смена — 5 заданий, премия 10 %
export const TIRED = [[4 * 3600, 0.6], [6 * 3600, 0.25]];          // за сутки реального времени: после 4 часов доход 60 %, после 6 — 25 %
export const PARK = 0.35;            // доля таксопарка: он же платит за бензин и ремонт своей машины
export const MISS = 3;               // брошенных заданий подряд до увольнения

// Свой бизнес. cost — открытие, rent — аренда в час, unit — закупка одной единицы, price — обычная цена, need — покупателей в час, cap — сколько обслужит один работник
export const BIZ = {
  shop: { n: 'Магазин', job: 'seller', level: 7, cost: 3500, rent: 26, unit: 7, price: 12, need: 55, cap: 34, wage: 95, what: 'товар', lever: 'Чем шире полка, тем больше покупателей', gear: 'Полки и касса' },
  cafe: { n: 'Кафе', job: 'cook', level: 8, cost: 5200, rent: 38, unit: 9, price: 24, need: 38, cap: 16, wage: 105, what: 'продукты', lever: 'Продукты портятся: не закупайте лишнего', gear: 'Кухня', rot: 0.06 },
  service: { n: 'Автосервис', job: 'mechanic', level: 9, cost: 6800, rent: 46, unit: 24, price: 64, need: 12, cap: 6.5, wage: 130, what: 'запчасти', lever: 'Опытный мастер важнее низкой цены', gear: 'Подъёмник и инструмент' },
  taxi: { n: 'Таксопарк', job: 'taxi', level: 10, cost: 9000, rent: 40, unit: 11, price: 31, need: 34, cap: 13, wage: 120, what: 'топливо и детали', lever: 'Машины стареют: следите за техникой', gear: 'Машины', wear: 2 },
  build: { n: 'Строительная компания', job: 'builder', level: 12, cost: 13000, rent: 55, unit: 60, price: 128, need: 9, cap: 4.6, wage: 135, what: 'материалы', lever: 'Заказов мало, но каждый дорогой', gear: 'Техника' },
  salon: { n: 'Автосалон', job: 'carseller', level: 15, cost: 20000, rent: 80, unit: 420, price: 640, need: 2.4, cap: 1.7, wage: 140, what: 'машины', lever: 'Один товар стоит дорого: деньги лежат на складе', gear: 'Зал и витрина' },
};
