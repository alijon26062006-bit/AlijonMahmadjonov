// Планы работы светофоров: свои для каждого перекрёстка. node tools/signals.mjs → data/signals.json
// Настоящие городские программы светофоров не опубликованы, поэтому время рассчитано по ширине улиц:
// чем шире улица, тем дольше её зелёный и тем больше времени пешеходу на переход. Это расчёт для игры, не данные ГАИ.
import fs from 'node:fs';
const DM = 0.1, dir = new URL('../data/packs/', import.meta.url), idx = JSON.parse(fs.readFileSync(new URL('../data/index.json', import.meta.url)));
const all = [];
for (const f of fs.readdirSync(dir)) for (const [key, s] of Object.entries(JSON.parse(fs.readFileSync(new URL(f, dir))))) {
  const b = Buffer.from(s, 'base64'), hl = b.readUInt32LE(0), head = JSON.parse(b.subarray(4, 4 + hl).toString()), L = head.a.l; if (!L) continue;
  const [type, o, n] = L, l = { int16: Int16Array, uint16: Uint16Array }[type], a = new l(b.buffer.slice(b.byteOffset + 4 + hl + o, b.byteOffset + 4 + hl + o + n * 2)), [i, j] = key.split('_').map(Number);
  for (let k = 0; k < n; k += 7) all.push({ key, k: k / 7, x: i * 1000 + a[k + 4] * DM, z: j * 1000 + a[k + 5] * DM, hd: a[k + 2] / 10000, ph: a[k + 3], len: a[k + 6] * DM });
}
const par = all.map((_, i) => i), root = i => par[i] === i ? i : par[i] = root(par[i]);
for (let i = 0; i < all.length; i++) for (let j = 0; j < i; j++) if (Math.hypot(all[i].x - all[j].x, all[i].z - all[j].z) < 42) par[root(i)] = root(j);
const J = new Map(); all.forEach((L, i) => { const r = root(i); (J.get(r) ?? J.set(r, []).get(r)).push(L); });
const hash = (a, b) => { const s = Math.sin(a * 12.9898 + b * 78.233) * 43758.5453; return s - Math.floor(s); }, cl = (v, a, b) => Math.max(a, Math.min(b, v)), YEL = 3, RED = 2, tiles = {}, out = [];
for (const g of J.values()) {
  const x = g.reduce((s, L) => s + L.x, 0) / g.length, z = g.reduce((s, L) => s + L.z, 0) / g.length, w = [0, 1].map(p => Math.max(0, ...g.filter(L => L.ph === p).map(L => L.len))), h = hash(Math.round(x), Math.round(z));
  const walk = p => Math.ceil(w[p] * (w[p] < 12 ? 1.6 : 1.25) / 1.2) + 8; // столько должен гореть красный машинам, чтобы пешеход успел перейти эту улицу
  let G;
  if (w[0] && w[1]) G = [0, 1].map(p => Math.round(cl(Math.max(12 + w[p] * 1.15 + (h - 0.5) * 6, walk(1 - p) - YEL), 15, 48)));
  else { const p = w[0] ? 0 : 1, red = Math.max(walk(p), 14); G = p === 0 ? [Math.round(28 + w[0] + h * 8), red] : [red, Math.round(28 + w[1] + h * 8)]; } // светофор только для перехода
  const C = G[0] + G[1] + 2 * (YEL + RED), off = Math.floor(h * 997) % C, id = out.push([C, off, G[0], G[1]]) - 1; for (const L of g) (tiles[L.key] ??= [])[L.k] = id;
}
fs.writeFileSync(new URL('../data/signals.json', import.meta.url), JSON.stringify({ j: out, t: tiles }));
const Cs = out.map(o => o[0]).sort((a, b) => a - b); console.log('светофоров', all.length, 'перекрёстков', out.length, 'круг от', Cs[0], 'до', Cs.at(-1), 'с, разных', new Set(Cs).size, 'длины', Math.min(...all.map(L => L.len)), Math.max(...all.map(L => L.len)));
