// Профиль игрока и настройки. Всё лежит только в памяти этого устройства и никуда не отправляется.
const mem = {}, P = 'dd-profile-1', S = 'dd-settings-1', LIFE = 'dd-life-1';
const read = k => { try { const v = localStorage.getItem(k); if (v) return JSON.parse(v); } catch { /* хранилище закрыто или запись испорчена */ } return mem[k] || null; };
const write = (k, v) => { mem[k] = v; try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } };

export const getProfile = () => { const p = read(P); return p?.v === 1 ? p : null; };
export const saveProfile = p => write(P, { v: 1, ...p });
export const getLife = () => { const s = read(LIFE); return s?.v === 1 ? s : null; };
export const getSettings = () => ({ gfx: 'auto', motion: !matchMedia('(prefers-reduced-motion: reduce)').matches, ...read(S) });
export const saveSettings = s => write(S, s);
// Где герой живёт сейчас: только что выбранный дом важнее, потом дом из сохранения игры
export const homePoint = () => { const p = getProfile(); return p?.move ? p.home : getLife()?.home || p?.home || null; };
export const fullName = p => [p?.first, p?.last].filter(Boolean).join(' ');
export const address = () => { const p = getProfile(), l = getLife(); if (!p?.move && l?.addr) return l.addr; return p?.home ? [p.home.label, p.home.no].filter(Boolean).join(', ') : ''; };
