// Пакеты игры для приложения: node pack.mjs --v 2 [--name 1.0.1] [--server https://…] [--git <коммит>]
// Что делает: берёт map-preview, кладёт рядом библиотеки и шрифты (в приложении нет чужих CDN), считает SHA-256,
// раскладывает файлы по пакетам, пишет и подписывает manifest.json. Ключ подписи — DD_SIGN_KEY (PEM), в репозитории его нет.
import fs from 'node:fs'; import path from 'node:path'; import crypto from 'node:crypto'; import { fileURLToPath } from 'node:url';
const HERE = path.dirname(fileURLToPath(import.meta.url)), GAME = path.resolve(HERE, '../../map-preview'), NM = path.join(HERE, 'node_modules');
const arg = (k, d = '') => { const i = process.argv.indexOf('--' + k); return i < 0 ? d : process.argv[i + 1]; };
const OUT = path.resolve(arg('out', path.join(HERE, '../../cdn'))), ASSETS = path.resolve(arg('assets', path.join(HERE, '../app/src/main/assets/core'))), V = +arg('v', 0), GIT = arg('git'), KEY = process.env.DD_SIGN_KEY;
if (!(V > 0)) throw Error('Нужен номер выпуска: --v 1, 2, 3… Каждый следующий больше прежнего'); if (!KEY) throw Error('Нужен ключ подписи: DD_SIGN_KEY=/путь/ключ.pem');

const files = new Map(), sha = b => crypto.createHash('sha256').update(b).digest('hex'), add = (p, body, raw = false) => files.set(p, { body: Buffer.from(body), raw });
const walk = (d, r = '') => fs.readdirSync(path.join(d, r), { withFileTypes: true }).flatMap(e => e.name.startsWith('.') ? [] : e.isDirectory() ? walk(d, path.join(r, e.name)) : [path.join(r, e.name)]);
for (const p of walk(GAME)) if (!/^tools\/|\.md$|\.py$/.test(p)) add(p, fs.readFileSync(path.join(GAME, p)), true);

// --- библиотеки: только те модули three, которые игра действительно зовёт ---
const need = new Set(), three = path.join(NM, 'three'), take = (name, from) => {
  const f = name === 'three' ? 'build/three.module.js' : name.startsWith('three/addons/') ? 'examples/jsm/' + name.slice(13) : name.startsWith('.') ? path.join(path.dirname(from), name) : null; if (!f || need.has(f)) return; need.add(f);
  const src = fs.readFileSync(path.join(three, f), 'utf8'); add('lib/three/' + f, f === 'build/three.module.js' ? fs.readFileSync(path.join(three, 'build/three.module.min.js')) : src);
  if (f !== 'build/three.module.js') for (const m of src.matchAll(/(?:from|import)\s*\(?\s*['"]([^'"]+)['"]/g)) take(m[1], f);
};
for (const [p, f] of [...files]) if (/\.js$/.test(p) && !p.startsWith('lib/')) for (const m of f.body.toString().matchAll(/(?:from|import)\s*\(?\s*['"](three(?:\/[^'"]+)?)['"]/g)) take(m[1], '');
add('lib/cannon-es.js', fs.readFileSync(path.join(NM, 'cannon-es/dist/cannon-es.js'))); for (const [n, l] of [['three', 'three/LICENSE'], ['cannon-es', 'cannon-es/LICENSE'], ['manrope', '@fontsource-variable/manrope/LICENSE'], ['unbounded', '@fontsource-variable/unbounded/LICENSE']]) add(`lib/LICENSE-${n}.txt`, fs.readFileSync(path.join(NM, l)));
let css = ''; for (const [fam, dir, w] of [['Manrope', 'manrope', '200 800'], ['Unbounded', 'unbounded', '200 900']]) for (const [set, range] of [['cyrillic-ext', 'U+0460-052F,U+1C80-1C8A,U+20B4,U+2DE0-2DFF,U+A640-A69F,U+FE2E-FE2F'], ['cyrillic', 'U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116'], ['latin-ext', 'U+0100-02BA,U+1E00-1E9F,U+20A0-20AB,U+20AD-20C0'], ['latin', 'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD']]) {
  const f = path.join(NM, `@fontsource-variable/${dir}/files/${dir}-${set}-wght-normal.woff2`); if (!fs.existsSync(f)) continue; add(`lib/fonts/${dir}-${set}.woff2`, fs.readFileSync(f)); css += `@font-face{font-family:${fam};font-style:normal;font-display:swap;font-weight:${w};src:url(${dir}-${set}.woff2) format('woff2');unicode-range:${range}}\n`;
}
add('lib/fonts/fonts.css', css);
let html = files.get('index.html').body.toString(); html = html.replace(/<link rel="preconnect"[^>]*>\n?/g, '').replace(/<link href="https:\/\/fonts\.googleapis[^>]*>/, '<link href="lib/fonts/fonts.css" rel="stylesheet">').replace(/<script type="importmap">[\s\S]*?<\/script>/, '<script type="importmap">\n{"imports":{"three":"./lib/three/build/three.module.js","three/addons/":"./lib/three/examples/jsm/","cannon-es":"./lib/cannon-es.js"}}\n</script>'); if (/https:\/\/(cdn|fonts)\./.test(html)) throw Error('В index.html осталась ссылка на чужой CDN'); add('index.html', html);

// --- по пакетам ---
const POLY = /^data\/poly\/(car\.glb|clips\.json|hero|usto|pano|concrete)/, PACKS = [
  { id: 'core', name: 'Основа игры', need: true, has: p => !/^(data|img)\//.test(p) || /^data\/title\/poster_/.test(p) },
  { id: 'vehicles', name: 'Машины', need: true, has: p => /^data\/cars\/|^data\/title\/car\.glb/.test(p) },
  { id: 'characters', name: 'Люди', need: true, has: p => /^data\/people\/|^data\/title\/(hero|faces)/.test(p) },
  { id: 'more', name: 'Испытательная площадка', need: false, has: p => POLY.test(p) },
  { id: 'city', name: 'Город Душанбе', need: true, has: () => true },
].map(p => ({ ...p, files: [] }));
for (const [p, f] of [...files].sort(([a], [b]) => a < b ? -1 : 1)) PACKS.find(k => k.has(p)).files.push([p, f.body.length, sha(f.body), GIT && f.raw && p !== 'index.html' && /^(data|img)\//.test(p) ? 'g' : 'f']);
const m = { game: 'dushanbe-drive', v: V, name: arg('name', '1.0.' + (V - 1)), at: new Date().toISOString().slice(0, 16) + 'Z', minApp: +arg('minapp', 1), server: arg('server'), next: arg('next'), store: arg('store'), bases: { f: 'f/', ...(GIT ? { g: `https://raw.githubusercontent.com/${arg('repo')}/${GIT}/dushanbe-drive/map-preview/` } : {}) }, packs: ['core', 'city', 'vehicles', 'characters', 'more'].map(id => PACKS.find(p => p.id === id)).map(({ has, ...p }) => p) };
if (GIT && !arg('repo')) throw Error('Для --git нужен --repo владелец/имя');

const text = Buffer.from(JSON.stringify(m)), sig = crypto.sign('sha256', text, fs.readFileSync(KEY)).toString('base64'); // ECDSA P-256, DER
fs.mkdirSync(path.join(OUT, 'f'), { recursive: true }); const live = new Set();
for (const k of m.packs) for (const [p, , h, b] of k.files) if (b === 'f') { live.add(h); const to = path.join(OUT, 'f', h); if (!fs.existsSync(to)) fs.writeFileSync(to, files.get(p).body); }
// прежние файлы оставляем на диске: старые приложения ещё качают прошлый выпуск. Убрать лишнее — --clean
if (process.argv.includes('--clean')) for (const h of fs.readdirSync(path.join(OUT, 'f'))) if (!live.has(h)) fs.rmSync(path.join(OUT, 'f', h));
fs.writeFileSync(path.join(OUT, 'manifest.json.new'), text); fs.writeFileSync(path.join(OUT, 'manifest.sig.new'), sig); fs.renameSync(path.join(OUT, 'manifest.sig.new'), path.join(OUT, 'manifest.sig')); fs.renameSync(path.join(OUT, 'manifest.json.new'), path.join(OUT, 'manifest.json'));
if (!process.argv.includes('--noassets')) { fs.rmSync(ASSETS, { recursive: true, force: true }); fs.mkdirSync(ASSETS, { recursive: true }); fs.writeFileSync(path.join(ASSETS, 'manifest.json'), text); fs.writeFileSync(path.join(ASSETS, 'manifest.sig'), sig); for (const [p] of m.packs[0].files) { fs.mkdirSync(path.join(ASSETS, 'w', path.dirname(p)), { recursive: true }); fs.writeFileSync(path.join(ASSETS, 'w', p), files.get(p).body); } }
const mb = n => (n / 1048576).toFixed(2) + ' МБ'; for (const k of m.packs) console.log(k.id.padEnd(11), String(k.files.length).padStart(4), 'файлов', mb(k.files.reduce((a, f) => a + f[1], 0)).padStart(10), k.need ? '' : '(по желанию)'); console.log('выпуск', V, m.name, 'манифест', mb(text.length));
