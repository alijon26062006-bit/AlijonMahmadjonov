// Список автобусных остановок для рейсов: node tools/stops.mjs → data/stops.json. Места — из карты (OpenStreetMap через Overture), имена — ближайшее известное место.
import fs from 'node:fs';
const dir = new URL('../data/packs/', import.meta.url), pois = JSON.parse(fs.readFileSync(new URL('../data/pois.json', import.meta.url))), out = [], idx = JSON.parse(fs.readFileSync(new URL('../data/index.json', import.meta.url))), { x0: X0, z0: Z0 } = idx.rect;
for (const f of fs.readdirSync(dir)) for (const [key, s] of Object.entries(JSON.parse(fs.readFileSync(new URL(f, dir))))) {
  const b = Buffer.from(s, 'base64'), hl = b.readUInt32LE(0), head = JSON.parse(b.subarray(4, 4 + hl).toString()), P = head.a.p; if (!P) continue;
  const [type, o, n] = P, T = { int16: Int16Array, uint16: Uint16Array }[type], a = new T(b.buffer.slice(b.byteOffset + 4 + hl + o, b.byteOffset + 4 + hl + o + n * 2)), [i, j] = key.split('_').map(Number);
  for (let k = 0; k < n; k += 4) if (a[k + 3] === 1) { const x = Math.round(X0 + i * 1000 + a[k] * 0.1), z = Math.round(Z0 + j * 1000 + a[k + 1] * 0.1); let d = 260, name = ''; for (const p of pois) { const e = Math.hypot(p.x - x, p.z - z); if (e < d) { d = e; name = p.n; } } out.push({ n: name ? 'Остановка у «' + name.replace(/[«»"]/g, '').slice(0, 34) + '»' : 'Остановка', x, z }); }
}
out.sort((a, b) => a.x - b.x || a.z - b.z); fs.writeFileSync(new URL('../data/stops.json', import.meta.url), JSON.stringify(out)); console.log('остановок', out.length, out[0], out.at(-1));
