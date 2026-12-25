// Профиль игрока и настройки. Одиночная игра лежит только в памяти устройства. Сетевая хранится на сервере, здесь — её копия под отдельными именами.
import { server } from './net/server.js';
const mem = {}, S = 'dd-settings-1', tail = () => server.on ? '-net' : '';
export const lifeKey = () => 'dd-life-1' + tail();
const read = k => { try { const v = localStorage.getItem(k); if (v) return JSON.parse(v); } catch { /* хранилище закрыто или запись испорчена */ } return mem[k] || null; };
const write = (k, v) => { mem[k] = v; try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } };

export const getProfile = () => { const p = read('dd-profile-1' + tail()); return p?.v === 1 ? p : null; };
export const saveProfile = p => write('dd-profile-1' + tail(), { v: 1, ...p });
export const getLife = () => { const s = read(lifeKey()); return s?.v === 1 ? s : null; };
export const getSettings = () => ({ gfx: 'auto', motion: !matchMedia('(prefers-reduced-motion: reduce)').matches, ...read(S) });
export const saveSettings = s => write(S, s);
// Где герой живёт сейчас: только что выбранный дом важнее, потом дом из сохранения игры
export const homePoint = () => { const p = getProfile(); return p?.move ? p.home : getLife()?.home || p?.home || null; };
export const fullName = p => [p?.first, p?.last].filter(Boolean).join(' ');
export const address = () => { const p = getProfile(), l = getLife(); if (!p?.move && l?.addr) return l.addr; return p?.home ? [p.home.label, p.home.no].filter(Boolean).join(', ') : ''; };
// После входа: то, что помнит сервер, важнее записи в телефоне
export function adopt() {
  const m = server.me; if (!m) return; const p = m.profile, l = m.save?.life;
  if (l) write(lifeKey(), l); else { delete mem[lifeKey()]; try { localStorage.removeItem(lifeKey()); } catch { /* хранилище закрыто */ } }
  if (p) saveProfile({ first: p.first, last: p.last, age: '', city: p.city || 'Душанбе', area: p.area || '', look: p.look?.m || 'hero', home: p.home, move: !l }); else { delete mem['dd-profile-1' + tail()]; try { localStorage.removeItem('dd-profile-1' + tail()); } catch { /* хранилище закрыто */ } }
}
