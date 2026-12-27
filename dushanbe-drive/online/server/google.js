// Проверка входа через Google. Игра отправляет игрока на страницу Google и получает оттуда подписанный токен; сервер сам проверяет подпись,
// издателя, получателя, срок и одноразовый код. Пароль Google сюда не попадает. Аккаунт узнаём по sub, а не по почте: почту человек может сменить.
'use strict'; const https = require('https'), fs = require('fs'), crypto = require('crypto');
const URL = 'https://www.googleapis.com/oauth2/v3/certs', FILE = process.env.GOOGLE_CERTS || ''; let keys = [], at = 0, going = null; // GOOGLE_CERTS — свои ключи из файла, только для проверок
const load = () => going || (going = new Promise((ok, bad) => { if (FILE) { try { return ok(JSON.parse(fs.readFileSync(FILE, 'utf8'))); } catch (e) { return bad(e); } }
  const q = https.get(URL, { timeout: 10000 }, r => { let s = ''; r.setEncoding('utf8'); r.on('data', d => { s += d; if (s.length > 2e5) q.destroy(new Error('слишком длинный ответ')); }); r.on('end', () => { try { if (r.statusCode !== 200) throw new Error('ответ ' + r.statusCode); ok(JSON.parse(s)); } catch (e) { bad(e); } }); }); q.on('timeout', () => q.destroy(new Error('нет ответа'))); q.on('error', bad); }).then(o => { keys = Array.isArray(o.keys) ? o.keys : []; at = Date.now(); going = null; }, e => { going = null; throw e; }));
async function key(kid) { const old = Date.now() - at; if (old > 6 * 36e5 || !keys.some(k => k.kid === kid) && old > 6e4) await load(); return keys.find(k => k.kid === kid && k.kty === 'RSA' && (!k.alg || k.alg === 'RS256') && (!k.use || k.use === 'sig')); } // незнакомый ключ — повод спросить заново, но не чаще раза в минуту
const part = s => { const o = JSON.parse(Buffer.from(s.replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8')); if (!o || typeof o !== 'object') throw 0; return o; };
const mask = m => { const [a, b] = String(m || '').split('@'); return b ? (a.length > 2 ? a[0] + '•••' + a[a.length - 1] : a[0] + '•••') + '@' + b.slice(0, 40) : ''; };
// вернёт { s: номер аккаунта Google, m: почта с точками } или null, если токену верить нельзя. Ошибка сети — исключение
async function verify(tok, aud, nonce) {
  let h, p; const q = String(tok || '').split('.'); if (q.length !== 3 || tok.length > 3500 || q.some(s => !/^[\w-]+$/.test(s))) return null; try { h = part(q[0]); p = part(q[1]); } catch (e) { return null; }
  if (h.alg !== 'RS256' || typeof h.kid !== 'string') return null; const k = await key(h.kid); if (!k) return null;
  let ok; try { ok = crypto.verify('RSA-SHA256', Buffer.from(q[0] + '.' + q[1]), crypto.createPublicKey({ key: { kty: 'RSA', n: k.n, e: k.e }, format: 'jwk' }), Buffer.from(q[2].replace(/-/g, '+').replace(/_/g, '/'), 'base64')); } catch (e) { return null; } if (!ok) return null;
  const n = Date.now() / 1000; if (p.iss !== 'https://accounts.google.com' && p.iss !== 'accounts.google.com' || p.aud !== aud || p.azp !== undefined && p.azp !== aud) return null;
  if (typeof p.exp !== 'number' || p.exp <= n || typeof p.iat !== 'number' || p.iat > n + 300 || p.nonce !== nonce || typeof p.sub !== 'string' || !/^[\x21-\x7e]{1,255}$/.test(p.sub)) return null;
  return { s: p.sub, m: mask(p.email) }; }
module.exports = { verify };
