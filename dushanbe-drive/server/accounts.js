// Вход по логину и паролю, анкета героя, личное состояние, удаление учётной записи, чёрный список.
import crypto from 'node:crypto'; import { promisify } from 'node:util';
const scrypt = promisify(crypto.scrypt), hashOf = (pass, salt) => scrypt(pass, salt, 32, { N: 16384, r: 8, p: 1 });
const num = (v, lo, hi, d = lo) => { v = +v; return Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : d; };

export function accounts({ tx, one, pool, bad, str, int, createPlayer, session }) {
  const word = v => { const s = String(v ?? '').trim().toLowerCase(); if (!/^[a-z0-9_.-]{3,20}$/.test(s)) bad('Логин: от 3 до 20 латинских букв и цифр'); return s; };
  const secret = v => { const s = String(v ?? ''); if (s.length < 8) bad('Пароль: не меньше 8 знаков'); if (s.length > 128) bad('Слишком длинный пароль'); return s; };
  const clean = v => { const o = JSON.parse(JSON.stringify(v ?? null)); return o && typeof o === 'object' ? o : null; };

  async function register(b) {
    const login = word(b.login), pass = secret(b.pass);
    // ответ мог потеряться по дороге: тот же логин с тем же паролем в первые 10 минут — это повтор, а не чужой логин
    const a = await one(pool, "select player_id,salt,hash from accounts where login=$1 and created_at>now()-interval '10 minutes'", [login]); if (a && crypto.timingSafeEqual(await hashOf(pass, a.salt), a.hash)) return session(a.player_id);
    const salt = crypto.randomBytes(16), hash = await hashOf(pass, salt);
    const id = await tx(async c => { const p = await createPlayer(c, str(b.name, 24) || 'Житель', null); const r = await c.query('insert into accounts(player_id,login,salt,hash) values($1,$2,$3,$4) on conflict (login) do nothing', [p.id, login, salt, hash]); if (!r.rowCount) bad('Такой логин уже занят', 409); return p.id; });
    return session(id);
  }
  // пять ошибок подряд — пауза 15 минут; ответ одинаковый, есть такой логин или нет
  async function enter(b) {
    const login = word(b.login), pass = String(b.pass ?? '').slice(0, 128), a = await one(pool, 'select *,locked_until>now() as shut from accounts where login=$1', [login]); if (a?.shut) bad('Слишком много попыток. Подождите 15 минут', 429);
    const hash = await hashOf(pass, a?.salt || Buffer.alloc(16)); if (!a || !crypto.timingSafeEqual(hash, a.hash)) { if (a) await pool.query("update accounts set fails=case when fails>=4 then 0 else fails+1 end,locked_until=case when fails>=4 then now()+interval '15 minutes' else null end where player_id=$1", [a.player_id]); bad('Неверный логин или пароль', 401); }
    await pool.query('update accounts set fails=0,locked_until=null where player_id=$1', [a.player_id]); return session(a.player_id);
  }
  const API = {
    async password(id, b, token) { const a = await one(pool, 'select * from accounts where player_id=$1', [id]) || bad('Вы входите без пароля'); if (!crypto.timingSafeEqual(await hashOf(String(b.old ?? '').slice(0, 128), a.salt), a.hash)) bad('Старый пароль неверен', 401); const salt = crypto.randomBytes(16), hash = await hashOf(secret(b.pass), salt); await pool.query('update accounts set salt=$2,hash=$3 where player_id=$1', [id, salt, hash]); await pool.query('delete from sessions where player_id=$1 and token_hash<>$2', [id, token]); return { ok: true }; },
    async logout(id, b, token) { await pool.query('delete from sessions where token_hash=$1', [token]); return { ok: true }; },
    async profile(id, b) { // анкета; возраст приходит числом, а хранится только «18 и старше»
      const nm = v => { const s = str(v, 24).replace(/\s+/g, ' '); if (!/^\p{L}[\p{L}\p{M}'’ʼ\- ]*$/u.test(s)) bad('Имя: только буквы'); return s; }, first = nm(b.first), last = nm(b.last), old = await one(pool, 'select adult from profiles where player_id=$1', [id]);
      const age = b.age === undefined || b.age === '' ? null : int(b.age, 6, 100, 'Возраст от 6 до 100'), adult = age === null ? !!old?.adult : age >= 18; const h = b.home && Number.isFinite(+b.home.x) && Number.isFinite(+b.home.z) ? { x: num(b.home.x, -9000, 10000), z: num(b.home.z, -10000, 11000), label: str(b.home.label, 80), no: str(b.home.no, 16) } : null, look = { m: /^(hero|[mf][1-5])$/.test(b.look?.m) ? b.look.m : 'hero' };
      await tx(async c => { await c.query('insert into profiles(player_id,first,last,adult,city,area,home,look) values($1,$2,$3,$4,$5,$6,$7,$8) on conflict (player_id) do update set first=$2,last=$3,adult=$4,city=$5,area=$6,home=coalesce($7,profiles.home),look=$8,updated_at=now()', [id, first, last, adult, str(b.city, 40), str(b.area, 40), h, look]); await c.query('update players set name=$2 where id=$1', [id, `${first} ${last}`.slice(0, 40)]); });
      return { ok: true, adult, look, name: `${first} ${last}`.slice(0, 40) }; },
    async save(id, b) { // личное состояние: только известные поля и только в допустимых пределах
      const s = clean(b.life) || bad('Нет данных'), L = s.lic || {}, life = { v: 1, mood: num(s.mood, 0, 100), food: num(s.food, 0, 100), energy: num(s.energy, 0, 100), health: num(s.health, 0, 100), t: num(s.t, 0, 1e8), d0: num(s.d0, 0, 1e6), fuel: num(s.fuel, 0, 80), park: num(s.park, 0, 80), warned: num(s.warned, 0, 1e4), yields: num(s.yields, 0, 1e6), no: num(s.no, 0, 1e6), nextCall: num(s.nextCall, 0, 1e8), lastCall: num(s.lastCall, -1, 50), washed: num(s.washed, 0, 1e6), lastBad: num(s.lastBad, 0, 1e6), addr: str(s.addr, 100),
        home: s.home && Number.isFinite(+s.home.x) ? { n: str(s.home.n, 80), x: num(s.home.x, -9000, 10000), z: num(s.home.z, -10000, 11000) } : null, lic: { theory: !!L.theory, ok: !!L.ok, stop: !!L.stop, no: num(L.no, 0, 1e7), day: num(L.day, 0, 1e6), pts: num(L.pts, 0, 10) }, fines: (Array.isArray(s.fines) ? s.fines : []).slice(0, 40).map(f => ({ id: str(f?.id, 12), no: num(f?.no, 0, 1e9), sum: num(f?.sum, 0, 1e5), t: num(f?.t, 0, 1e8), at: str(f?.at, 80), detail: str(f?.detail, 120), paid: !!f?.paid })) };
      await pool.query('insert into saves(player_id,life) values($1,$2) on conflict (player_id) do update set life=$2,at=now()', [id, life]); return { ok: true }; },
    async block(id, b) { const o = int(b.id, 1, 2e15); if (o === id) bad('Себя заблокировать нельзя'); if (b.on === false) await pool.query('delete from blocks where player_id=$1 and other_id=$2', [id, o]); else { if (!await one(pool, 'select 1 from players where id=$1', [o])) bad('Такого игрока нет', 404); await pool.query('insert into blocks values($1,$2) on conflict do nothing', [id, o]); } return { ok: true, id: o, on: b.on !== false }; },
    async erase(id, b) { // удалить учётную запись: личные данные стираем, обезличенный журнал денег остаётся — по нему сходятся счета других
      if (b.sure !== 'УДАЛИТЬ') bad('Подтвердите удаление'); const a = await one(pool, 'select * from accounts where player_id=$1', [id]); if (a && !crypto.timingSafeEqual(await hashOf(String(b.pass ?? '').slice(0, 128), a.salt), a.hash)) bad('Неверный пароль', 401);
      await tx(async c => { for (const t of ['accounts', 'profiles', 'saves', 'sessions', 'blocks', 'staff', 'notices', 'chat_log', 'requests']) await c.query(`delete from ${t} where player_id=$1`, [id]); await c.query('delete from blocks where other_id=$1', [id]); await c.query("update offers set status='cancel' where status='wait' and (from_id=$1 or to_id=$1)", [id]); await c.query('update vacancies set open=false where owner_id=$1', [id]); await c.query("update orders set status='cancel' where client_id=$1 and status in ('wait','taken')", [id]); await c.query("update players set name='Удалённый игрок',tg_id=null,frozen=true,job=null where id=$1", [id]); }); return { ok: true, erased: true }; },
  };
  const extra = async id => { const q = (s, a = [id]) => pool.query(s, a).then(r => r.rows), [[p], [s], bl, [a], off] = await Promise.all([q('select first,last,adult,city,area,home,look from profiles where player_id=$1'), q('select x,z,yaw,car,life from saves where player_id=$1'), q('select b.other_id id,p.name from blocks b join players p on p.id=b.other_id where b.player_id=$1'), q('select login from accounts where player_id=$1'), q("select o.id,o.from_id,o.to_id,o.kind,o.what,o.n,o.price,a.name from_name,b.name to_name from offers o join players a on a.id=o.from_id join players b on b.id=o.to_id where o.status='wait' and (o.from_id=$1 or o.to_id=$1) and o.at>now()-interval '1 day' order by o.id desc limit 20")]); return { profile: p || null, save: s || null, blocks: bl, login: a?.login || null, offers: off }; };
  return { register, enter, API, extra };
}
