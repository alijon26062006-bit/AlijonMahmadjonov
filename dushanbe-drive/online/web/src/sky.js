// Время и погода Душанбе: солнце по астрономии, погода с метеостанции аэропорта (её присылает сервер).
import { clamp, mix } from './world.js';
const LAT = 38.56 * Math.PI / 180, LON = 68.78, R = Math.PI / 180;
export function sunAt(ms) { // направление на солнце: x — восток, y — вверх, z — юг
  const d = ms / 864e5 - 10957.5, g = (357.529 + .98560028 * d) * R, q = 280.459 + .98564736 * d, L = (q + 1.915 * Math.sin(g) + .02 * Math.sin(2 * g)) * R, e = 23.439 * R, ra = Math.atan2(Math.cos(e) * Math.sin(L), Math.cos(L)), dec = Math.asin(Math.sin(e) * Math.sin(L)), H = ((280.46061837 + 360.98564736629 * d + LON) * R - ra);
  const y = Math.sin(LAT) * Math.sin(dec) + Math.cos(LAT) * Math.cos(dec) * Math.cos(H), x = -Math.cos(dec) * Math.sin(H), n = Math.cos(LAT) * Math.sin(dec) - Math.sin(LAT) * Math.cos(dec) * Math.cos(H); return { v: [x, y, -n], alt: Math.asin(y) / R }; }
export const clock = ms => { const d = new Date(ms + 5 * 36e5); return `${d.getUTCHours()}:${String(d.getUTCMinutes()).padStart(2, '0')}`; };
const K = [[-14, .16, '#9db8ff', '#060b1a', '#1f283f', 1, 2.1], [-7, .12, '#a7b4ff', '#1a2a58', '#6a6488', .85, 2.2], [-2, .7, '#ff8a48', '#35528c', '#f0a274', .42, 1.8], [3, 2.6, '#ffab60', '#3f69a6', '#f2c092', .1, 1.7], [12, 3.3, '#ffe0b4', '#3a78bd', '#cfdbe2', 0, 1.6], [35, 3.6, '#fff3e2', '#2f74c2', '#bdd8ec', 0, 1.6]];
const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)), mh = (a, b, t) => '#' + hex(a).map((v, i) => Math.round(mix(v, hex(b)[i], t)).toString(16).padStart(2, '0')).join('');
// всё, что нужно свету: из высоты солнца и погоды
export function envOf(ms, w = CLEAR) { const s = sunAt(ms), a = clamp(s.alt, -14, 35); let i = 1; while (i < K.length - 1 && K[i][0] < a) i++; const p = K[i - 1], q = K[i], t = (a - p[0]) / (q[0] - p[0]), m = k => mix(p[k], q[k], t), v = s.alt > -3 ? [s.v[0], Math.max(s.v[1], .055), s.v[2]] : [.4, .6, -.4]; return { alt: s.alt, sun: v, sunI: m(1), sunC: mh(p[2], q[2], t), top: mh(p[3], q[3], t), hor: mh(p[4], q[4], t), night: m(5), env: m(6), ...w }; }
// погода: cloud 0..1, rain, snow 0..1 (осадки), cover — снег на земле, wet, vis — видимость в метрах, wind — [на восток, на юг] м/с, temp
export const CLEAR = { name: 'Ясно', cloud: .25, rain: 0, snow: 0, cover: 0, wet: 0, vis: 20000, wind: [1.2, .6], temp: 24 };
export const PRESET = { live: null, clear: CLEAR, rain: { ...CLEAR, name: 'Дождь', cloud: 1, rain: .7, wet: 1, vis: 4000, wind: [3, 1], temp: 14 }, snow: { ...CLEAR, name: 'Снег', cloud: 1, snow: .7, cover: .85, vis: 2500, wind: [2, 1], temp: -3 }, fog: { ...CLEAR, name: 'Туман', cloud: 1, vis: 350, temp: 6 } };
