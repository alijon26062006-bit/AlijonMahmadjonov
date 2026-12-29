// Национальная карта. Протокол и пределы совпадают с server-rs/src/world/taj.rs.
// Городской пробег, задания и голос используют другие координаты и комнаты.
'use strict';
const COUNTRY_LIMIT = 160, NEAR_LIMIT = 32, TAU = 2 * Math.PI;
const SPEED = [120, 15, 200];
const ALLOWED = new Set(['exit', 'orders', 'seen', 'prof', 'posts']);
const r2 = v => Math.round(v * 100) / 100, r3 = v => Math.round(v * 1000) / 1000;

function position(s) {
  if (!Array.isArray(s) || s.length !== 8 || !s.every(Number.isFinite)) return;
  const [x, z, y, yaw, speed, mode, pitch, bank] = s;
  if (x < 0 || x > 800000 || z < 0 || z > 540000 || y < -100 || y > 11000 ||
      Math.abs(yaw) > 1e6 || Math.abs(pitch) > Math.PI || Math.abs(bank) > Math.PI ||
      !Number.isInteger(mode) || mode < 0 || mode > 2 || Math.abs(speed) > SPEED[mode]) return;
  const angle = (yaw + Math.PI) % TAU;
  return [r2(x), r2(z), r2(y), r3((angle < 0 ? angle + TAU : angle) - Math.PI),
    r2(speed), mode, r3(pitch), r3(bank)];
}

function update(c, state) {
  c.tj.peer.s = state;
  // Строка содержит только проверенные числа. Кодируем её один раз на всех наблюдателей.
  c.tj.row = JSON.stringify([c.id, ...state]);
}

module.exports = function createTaj({ max, active, expireTrial, send, all, sendFrame }) {
  const groups = new Map();
  let tick = 0;

  function count() {
    let total = 0;
    for (const group of groups.values()) total += group.size;
    return total;
  }

  function leave(c) {
    if (!c.tj) return;
    const { room } = c.tj, group = groups.get(room);
    c.tj = null;
    group.delete(c);
    if (group.size) all(group, { tj: 'drop', id: c.id, room });
    else groups.delete(room);
  }

  function expire(c) {
    if (!c.tj || c.tj.peer.c !== 'cls63') return;
    const { peer, room } = c.tj;
    peer.c = c.acc.car;
    peer.p = c.acc.paint[peer.c] || 0;
    all(groups.get(room), { tj: 'add', room, peer }, c);
  }

  function other(c, m) {
    const e = 'Сначала завершите поездку по карте';
    if (m.op !== undefined) {
      if (ALLOWED.has(m.op)) return true;
      send(c, { re: m.n | 0, e });
    } else if (m.j !== undefined) send(c, { e });
    return false;
  }

  function message(c, m, bank) {
    const req = Number.isSafeInteger(m.req) && m.req >= 0 ? m.req : 0;
    const error = msg => send(c, { tj: 'error', msg, req });
    if (!c.acc || !active(c)) return error('Войдите в игру');
    switch (m.tj) {
      case 'list': {
        const counts = {};
        for (const [room, group] of groups) counts[room] = group.size;
        return send(c, { tj: 'list', counts });
      }
      case 'leave': return leave(c);
      case 'move': {
        const state = c.tj && position(m.s);
        if (state) update(c, state);
        return;
      }
      case 'say': {
        const now = Date.now();
        if (!c.tj || typeof m.text !== 'string' || now - (c.mt || 0) < 700) return;
        const text = m.text.replace(/[\p{Cc}<>]/gu, '').trim().slice(0, 90).replace(/[\uD800-\uDBFF]$/, '');
        if (!text) return;
        c.mt = now;
        const { room, peer } = c.tj;
        return all(groups.get(room), { tj: 'say', room, id: c.id, n: peer.n, text });
      }
      case 'join': {
        if (c.city) return error('Сначала выйдите из города');
        expireTrial(c);
        const room = m.room;
        if (typeof room !== 'string' || !/^(tj|c([0-9]|[1-7][0-9]))$/.test(room)) return error('Неизвестная карта');
        const state = position(m.s);
        if (!state) return error('Неверная позиция на карте');
        const same = c.tj && c.tj.room === room, cap = room === 'tj' ? COUNTRY_LIMIT : max;
        let group = groups.get(room);
        if (!same && group && group.size >= cap) return error('На этой карте пока нет мест');
        const a = c.acc, car = typeof m.c === 'string' ? m.c : a.car;
        if (!Object.prototype.hasOwnProperty.call(bank.E.PRICE, car) || !a.cars.includes(car))
          return error('Этой машины нет в вашем гараже');
        const paint = Number.isInteger(m.p) && m.p >= 0 && m.p < 8 ? m.p : Math.max(0, Math.min(7, a.paint[car] || 0));
        // Подбираем доступную одежду без записи внешности или краски в профиль.
        const look = { face: a.face, wear: a.wear };
        bank.look(look, m.a);
        const peer = { id: c.id, n: a.name || 'Гость ' + (100 + c.id % 900), c: car, p: paint, a: look.face };
        // Только после всех проверок освобождаем место в предыдущей комнате.
        if (!same) leave(c);
        if (!group) groups.set(room, group = new Set());
        c.tj = { room, peer };
        update(c, state);
        c.tok -= 9;
        const peers = [];
        for (const other of group) if (other !== c) peers.push(other.tj.peer);
        group.add(c);
        send(c, { tj: 'joined', id: c.id, room, req, peers });
        return all(group, { tj: 'add', room, peer }, c);
      }
      default: return error('Неизвестная команда карты');
    }
  }

  // Вблизи 10 обновлений в секунду. Полный список раз в 2 секунды по очереди для каждого игрока.
  function step() {
    tick = (tick + 1) >>> 0;
    for (const [room, group] of groups) {
      if (group.size < 2) continue;
      const prefix = '{"tj":"frame","room":"' + room + '","rows":[';
      const rows = [];
      for (const c of group) {
        rows.length = 0;
        const far = ((tick + c.id) >>> 0) % 20 === 0, p = c.tj.peer.s;
        for (const other of group) {
          if (other === c) continue;
          const q = other.tj.peer.s;
          const d2 = (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2;
          const radius = p[5] === 2 || q[5] === 2 ? 12000 : 2000;
          if (far || d2 <= radius * radius) rows.push([d2, other.tj.row]);
        }
        if (!rows.length) continue;
        if (!far && rows.length > NEAR_LIMIT) {
          rows.sort((a, b) => a[0] - b[0]);
          rows.length = NEAR_LIMIT;
        }
        sendFrame(c, prefix + rows.map(pair => pair[1]).join(',') + ']}');
      }
    }
  }

  return { count, leave, expire, other, message, step };
};
