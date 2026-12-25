// Сторож: каждые 30 секунд спрашивает игру, жива ли она, и раз в час смотрит, свежая ли копия базы.
import fs from 'node:fs';
const { URL: url, BOT, CHAT, BACKUPS, EVERY = 30000 } = process.env; let bad = 0, down = false, old = false;
const tell = async t => { console.log(new Date().toISOString(), t); if (BOT && CHAT) await fetch(`https://api.telegram.org/bot${BOT}/sendMessage`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ chat_id: CHAT, text: 'DUSHANBE DRIVE: ' + t }) }).catch(e => console.log('Telegram не ответил', e.message)); };
async function look() {
  let r = null; try { r = await (await fetch(url, { signal: AbortSignal.timeout(8000) })).json(); } catch { /* не отвечает */ }
  if (r?.ok && r.db < 2000) { if (down) await tell(`снова работает, в игре ${r.online}`); bad = 0; down = false; } else if (++bad === 3) { down = true; await tell(r ? `база отвечает медленно: ${r.db} мс` : 'сервер не отвечает полторы минуты'); }
}
async function copies() { let t = 0; try { t = Math.max(0, ...fs.readdirSync(BACKUPS).filter(f => f.endsWith('.dump')).map(f => fs.statSync(`${BACKUPS}/${f}`).mtimeMs)); } catch { /* папки нет */ } const v = Date.now() - t > 30 * 3600e3; if (v && !old) await tell('нет свежей копии базы больше суток'); old = v; }
if (!BOT || !CHAT) console.log('ALERT_BOT_TOKEN и ALERT_CHAT не заданы: сообщения только в журнале'); setInterval(look, +EVERY); look(); setTimeout(() => { copies(); setInterval(copies, 3600e3); }, 600e3);
