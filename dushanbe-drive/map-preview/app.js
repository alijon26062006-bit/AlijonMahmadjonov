// 3D-просмотр всего Душанбе. Город разбит на кварталы 1×1 км (data/tiles), которые подгружаются
// вокруг камеры или машины; вдали показывается плоская обзорная карта.
// Данные готовит tools/build_tiles.py. Оси: x — восток, z — юг, y — вверх.
import * as THREE from 'three';
import { MapControls } from 'three/addons/controls/MapControls.js';
import { Sky } from 'three/addons/objects/Sky.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { createPerson, createCrowd, turn } from './people.js';
import { createLife } from './life.js';
import { createTraffic, plateMaterial, PLATE } from './traffic.js';
import { createSound } from './sound.js';
import { createRooms } from './rooms.js';
import { roadDetail, groundDetail, loadSurfaces, createIron, createCityGrass } from './surface.js';
import { createStreet, cycle, pedGreen, planOf } from './street.js';
import { createTrees } from './trees.js';
import { createParking } from './parking.js';
import { createHouses, facade } from './houses.js';
import { createLandmarks } from './landmarks.js';
import { loadCars, createPlayerCar, carBatch, eachWheel, night as carNight } from './cars.js';
import { createDriving } from './drive/index.js';
import { createInspect } from './inspect.js';
import { homePoint, getSettings, getProfile } from './profile.js';
import { server } from './net/server.js';
import { createNet } from './net/world.js';
import { createVoice } from './net/voice.js';
import { createPanel } from './net/panel.js';

const $ = id => document.getElementById(id);
const MOBILE = matchMedia('(pointer: coarse)').matches || Math.min(innerWidth, innerHeight) < 600;
const DM = 0.1;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
function mulberry(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function vnoise(x, z) {
  const h = (a, b) => { const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return s - Math.floor(s); };
  const xi = Math.floor(x), zi = Math.floor(z), xf = x - xi, zf = z - zi;
  const u = xf * xf * (3 - 2 * xf), v = zf * zf * (3 - 2 * zf);
  const a = h(xi, zi), b = h(xi + 1, zi), c = h(xi, zi + 1), d = h(xi + 1, zi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}

const CATS = ['Достопримечательности', 'Больницы', 'Аптеки', 'Гостиницы', 'Учёба', 'Еда', 'Магазины', 'Банки', 'Заправки', 'Мечети и храмы', 'Транспорт', 'Госучреждения', 'Отдых'];

// ---------- загрузка ----------

let shown = 0; // полоса только растёт
function progress(text, f) { shown = Math.max(shown, Math.round(f * 100)); $('loadText').textContent = text; $('pct').textContent = shown + '%'; $('bar').firstElementChild.style.width = shown + '%'; }
async function getJSON(u) { const r = await fetch(u); if (!r.ok) throw new Error(u + ': ' + r.status); return r.json(); }
// двоичные данные лежат в JSON как base64: пакеты кварталов PACK×PACK — {квартал: base64}
function unb64(s) {
  if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s).buffer;
  const bin = atob(s), u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return u.buffer;
}
const packs = new Map();
function getPack(u) {
  if (!packs.has(u)) packs.set(u, getJSON(u).catch(e => { packs.delete(u); throw e; }));
  return packs.get(u);
}
function getImage(u) { return new Promise((ok, bad) => { const im = new Image(); im.onload = () => ok(im); im.onerror = () => bad(new Error('не загрузилась ' + u)); im.src = u; }); }

function decodeTile(buf) {
  const hl = new DataView(buf).getUint32(0, true);
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, hl)));
  const types = { uint8: Uint8Array, int16: Int16Array, uint16: Uint16Array, uint32: Uint32Array };
  const a = {};
  for (const [k, [t, o, n]] of Object.entries(head.a)) a[k] = new types[t](buf, 4 + hl + o, n);
  return { a, names: head.names || [] };
}

// ---------- текстуры ----------

function canvasTex(w, h, draw, srgb = true) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8;
  return t;
}
function speckle(g, w, h, base, seed = 5, amount = 0.22) {
  g.fillStyle = base; g.fillRect(0, 0, w, h);
  const rnd = mulberry(seed);
  for (let i = 0; i < w * h / 5; i++) { const v = rnd() < 0.5 ? 0 : 255; g.fillStyle = `rgba(${v},${v},${v},${rnd() * amount})`; g.fillRect(rnd() * w, rnd() * h, 1 + rnd() * 2, 1 + rnd() * 2); }
}

// Разметка: u — вдоль дороги (плитка 12 м: штрих 3 м, разрыв 9 м), v — поперёк.
// Виды: 1/2/3 — двустороннее 2/4/6 полос, 4/5/6 — одностороннее 1/2/3 полосы.
function markingTex(mt) {
  const lanes = [0, 2, 4, 6, 1, 2, 3][mt], oneway = mt >= 4, width = lanes === 1 ? 4.6 : lanes * 3.5 + 0.6;
  return canvasTex(512, 512, (g, w, h) => {
    speckle(g, w, h, '#58595b', 5, 0.2);
    for (let i = 0; i < lanes; i++) for (const t of [0.95, 2.55]) { const y = (0.3 + i * 3.5 + t) * h / width, r = g.createLinearGradient(0, y - 22, 0, y + 22); r.addColorStop(0, 'rgba(20,20,22,0)'); r.addColorStop(0.5, 'rgba(20,20,22,0.13)'); r.addColorStop(1, 'rgba(20,20,22,0)'); g.fillStyle = r; g.fillRect(0, y - 22, w, 44); } // накатанные колеи
    const m = h / width, line = Math.max(2, 0.16 * m);
    g.fillStyle = '#ebe9e2';
    const solid = y => g.fillRect(0, y - line / 2, w, line);
    solid(0.3 * m); solid(h - 0.3 * m);
    for (let i = 1; i < lanes; i++) {
      const y = (0.3 + i * 3.5) * m;
      if (!oneway && i === lanes / 2) { if (lanes >= 4) { solid(y - line); solid(y + line); } else g.fillRect(0, y - line / 2, w * 0.5, line); }
      else g.fillRect(0, y - line / 2, w * 0.25, line);
    }
  });
}

function flagTexture() {
  const star = (g, x, y, r) => { g.beginPath(); for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * 0.42 : r; g.lineTo(x + Math.cos(a) * rr, y + Math.sin(a) * rr); } g.closePath(); g.fill(); };
  return canvasTex(512, 256, (g, w, h) => {
    g.fillStyle = '#cc0000'; g.fillRect(0, 0, w, h * 2 / 7);
    g.fillStyle = '#ffffff'; g.fillRect(0, h * 2 / 7, w, h * 3 / 7);
    g.fillStyle = '#006600'; g.fillRect(0, h * 5 / 7, w, h * 2 / 7);
    const cx = w / 2, cy = h / 2;
    g.fillStyle = '#f8c300';
    g.beginPath(); g.moveTo(cx - 26, cy + 14); g.lineTo(cx - 30, cy - 4); g.lineTo(cx - 14, cy + 4); g.lineTo(cx, cy - 10);
    g.lineTo(cx + 14, cy + 4); g.lineTo(cx + 30, cy - 4); g.lineTo(cx + 26, cy + 14); g.closePath(); g.fill();
    for (let i = 0; i < 7; i++) { const a = Math.PI * (0.85 - i * 0.7 / 6) + Math.PI * 0.075; star(g, cx + Math.cos(a) * 46, cy + 6 - Math.sin(a) * 46, 7); }
  });
}

// ---------- геометрия ----------

function toMesh(o, mat) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(o.pos, 3));
  if (o.uv) g.setAttribute('uv', new THREE.Float32BufferAttribute(o.uv, 2));
  if (o.col) g.setAttribute('color', new THREE.Float32BufferAttribute(o.col, 3));
  if (o.nrm) g.setAttribute('normal', new THREE.Float32BufferAttribute(o.nrm, 3));
  g.setIndex(o.idx);
  if (!o.nrm) g.computeVertexNormals();
  return new THREE.Mesh(g, mat);
}
const bucket = (uv, col, nrm) => ({ pos: [], idx: [], ...(uv ? { uv: [] } : {}), ...(col ? { col: [] } : {}), ...(nrm ? { nrm: [] } : {}) });

// Лента дороги по осевой линии; p — [x, z], ys — высоты. Возвращает номер первой вершины.
function ribbon(p, ys, width, uScale, out, lift) { // lift(x, z, y) — край дороги не ниже земли: на косогоре земля не должна закрывать асфальт
  const n = p.length, hw = width / 2, base = out.pos.length / 3; let len = 0;
  for (let i = 0; i < n; i++) {
    const a = p[Math.max(i - 1, 0)], c = p[i], b = p[Math.min(i + 1, n - 1)];
    let ax = c[0] - a[0], az = c[1] - a[1], al = Math.hypot(ax, az) || 1;
    let bx = b[0] - c[0], bz = b[1] - c[1], bl = Math.hypot(bx, bz) || 1;
    if (i === 0) { ax = bx; az = bz; al = bl; }
    if (i === n - 1) { bx = ax; bz = az; bl = al; }
    let tx = ax / al + bx / bl, tz = az / al + bz / bl; const tl = Math.hypot(tx, tz) || 1; tx /= tl; tz /= tl;
    const nx = -tz, nz = tx, m = 1 / Math.max(nx * (-az / al) + nz * (ax / al), 0.5);
    if (i) len += Math.hypot(c[0] - p[i - 1][0], c[1] - p[i - 1][1]);
    if (lift) { const L = [c[0] + nx * hw * m, c[1] + nz * hw * m], R = [c[0] - nx * hw * m, c[1] - nz * hw * m], u = len / uScale, k = base + (i - 1) * 3; out.pos.push(L[0], lift(L[0], L[1], ys[i]), L[1], c[0], lift(c[0], c[1], ys[i]), c[1], R[0], lift(R[0], R[1], ys[i]), R[1]); out.uv.push(u, 0, u, 0.5, u, 1); if (i) out.idx.push(k, k + 3, k + 1, k + 1, k + 3, k + 4, k + 1, k + 4, k + 2, k + 2, k + 4, k + 5); continue; }
    out.pos.push(c[0] + nx * hw * m, ys[i], c[1] + nz * hw * m, c[0] - nx * hw * m, ys[i], c[1] - nz * hw * m);
    out.uv.push(len / uScale, 0, len / uScale, 1);
    if (i) { const k = base + (i - 1) * 2; out.idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3); }
  }
  return base;
}

function colored(geo, hex) {
  const g = geo.index ? geo.toNonIndexed() : geo, c = new THREE.Color(hex), n = g.attributes.position.count, a = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) a.set([c.r, c.g, c.b], i * 3);
  g.setAttribute('color', new THREE.BufferAttribute(a, 3)); g.deleteAttribute('uv');
  return g;
}
const boxAt = (w, h, d, x, y, z, hex) => colored(new THREE.BoxGeometry(w, h, d).translate(x, y, z), hex);
const cylAt = (r1, r2, h, x, y, z, hex, seg = 8) => colored(new THREE.CylinderGeometry(r1, r2, h, seg).translate(x, y, z), hex);

// Уличная мебель; ось +x смотрит на дорогу (у входа в переход — вглубь перехода).
function propGeometries() {
  const lamp = mergeGeometries([cylAt(0.09, 0.14, 8, 0, 4, 0, '#7d8286', 6), boxAt(2.2, 0.1, 0.12, 1.0, 8, 0, '#7d8286'), boxAt(0.7, 0.14, 0.3, 2.0, 7.95, 0, '#e9ecef')]);
  const stop = mergeGeometries([
    boxAt(1.5, 0.1, 4.2, -0.6, 2.5, 0, '#3a6ea5'), boxAt(0.06, 2.0, 4.0, -1.25, 1.4, 0, '#9fc1d8'),
    cylAt(0.05, 0.05, 2.5, 0.05, 1.25, 1.95, '#56616b', 5), cylAt(0.05, 0.05, 2.5, 0.05, 1.25, -1.95, '#56616b', 5),
    boxAt(0.4, 0.08, 2.6, -0.9, 0.5, 0, '#8a6b4a'), cylAt(0.04, 0.04, 2.8, 0.2, 1.4, 2.8, '#56616b', 5),
  ]);
  const underpass = mergeGeometries([ // спуск в подземный переход: парапет, тёмный проём со ступенями, навес, синий знак
    boxAt(7.0, 1.0, 0.3, 3.5, 0.5, 1.7, '#bdb7ab'), boxAt(7.0, 1.0, 0.3, 3.5, 0.5, -1.7, '#bdb7ab'), boxAt(0.3, 1.0, 3.7, 7.0, 0.5, 0, '#bdb7ab'),
    boxAt(7.0, 0.06, 3.1, 3.5, 0.03, 0, '#1b1d20'),
    ...[0, 1, 2, 3, 4, 5].map(i => boxAt(0.5, 0.05, 3.0, 0.5 + i * 1.0, 0.08, 0, i % 2 ? '#3b3e42' : '#55585c')),
    boxAt(6.4, 0.12, 3.9, 3.8, 2.7, 0, '#8d949b'), cylAt(0.07, 0.07, 2.7, 6.9, 1.35, 1.8, '#6d7378', 5), cylAt(0.07, 0.07, 2.7, 6.9, 1.35, -1.8, '#6d7378', 5),
    cylAt(0.07, 0.07, 2.7, 0.8, 1.35, 1.8, '#6d7378', 5), cylAt(0.07, 0.07, 2.7, 0.8, 1.35, -1.8, '#6d7378', 5),
    cylAt(0.05, 0.05, 3.4, -0.6, 1.7, 2.2, '#6d7378', 5), boxAt(0.08, 0.8, 0.8, -0.6, 3.2, 2.2, '#1f5fbf'), boxAt(0.1, 0.36, 0.36, -0.6, 3.2, 2.2, '#ffffff'),
  ]);
  const fountain = mergeGeometries([cylAt(4.2, 4.5, 0.6, 0, 0.3, 0, '#cfc9bc', 20), cylAt(3.8, 3.8, 0.1, 0, 0.62, 0, '#5d9bb5', 20), cylAt(0.05, 0.5, 2.6, 0, 1.9, 0, '#eaf4f8', 8)]);
  return [lamp, stop, underpass, fountain];
}

function buildCar(models) { // машина игрока; нос смотрит в -z
  const sign = canvasTex(256, 59, (g, w, h) => { g.clearRect(0, 0, w, h); g.fillStyle = '#15171a'; g.font = '700 52px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('ТАКСИ', w / 2, h / 2 + 3); });
  // номер игрока: один на всю игру, случайный, в таджикском формате
  const plateNo = +(localStorage.getItem('dd-plate') ?? (Math.random() * 32) | 0); try { localStorage.setItem('dd-plate', plateNo); } catch {}
  return createPlayerCar(models, { sign, plate: PLATE, plateMat: plateMaterial(), plateNo });
}

// ---------- сцена ----------

async function start(saved) {
  progress('Загружаю карту города…', 0.05);
  let got = 0; const step = p => p.then(v => { progress('Загружаю карту города…', 0.05 + ++got * 0.066); return v; });
  const [IDX, relief, pois, overviewImg, LIMITS, carModels, SIGNALS] = await Promise.all([
    getJSON('data/index.json'), getJSON('data/terrain.json'), getJSON('data/pois.json'), getImage('data/overview.jpg'), getJSON('data/limits.json'), loadCars(), getJSON('data/signals.json'),
  ].map(step));
  progress('Строю рельеф и горы…', 0.45);
  await new Promise(r => setTimeout(r, 20));
  $('credits').innerHTML = '<b>© OpenStreetMap и др.</b><span></span>'; $('credits').lastChild.textContent = IDX.credits + '; люди: Microsoft Rocketbox (MIT). Высоты большинства зданий оценены по площади и типу.';
  const { x0: X0, z0: Z0, x1: X1, z1: Z1, tile: TILE } = IDX.rect;
  const NTX = (X1 - X0) / TILE, NTZ = (Z1 - Z0) / TILE;
  const PAL = IDX.palette;
  const fine = new Int16Array(unb64(relief.fine)), coarse = new Int16Array(unb64(relief.outer));
  const { step: STEP, nx: FNX, nz: FNZ } = IDX.terrain, OUT = IDX.outer;

  // --- высота земли: в городе ровно по треугольникам рельефа, за городом по сетке гор ---
  const outerH = (x, z) => {
    const fx = clamp((x - OUT.x0) / OUT.step, 0, OUT.nx - 1.001), fz = clamp((z - OUT.z0) / OUT.step, 0, OUT.nz - 1.001);
    const j = fx | 0, i = fz | 0, u = fx - j, v = fz - i, k = i * OUT.nx + j;
    return (coarse[k] * (1 - u) * (1 - v) + coarse[k + 1] * u * (1 - v) + coarse[k + OUT.nx] * (1 - u) * v + coarse[k + OUT.nx + 1] * u * v) * OUT.unit;
  };
  const H = (x, z) => {
    let fx = (x - X0) / STEP, fz = (z - Z0) / STEP;
    if (fx < 0 || fz < 0 || fx > FNX - 1 || fz > FNZ - 1) return outerH(x, z);
    fx = Math.min(fx, FNX - 1.0001); fz = Math.min(fz, FNZ - 1.0001);
    const j = fx | 0, i = fz | 0, u = fx - j, v = fz - i, k = i * FNX + j;
    const h00 = fine[k], h10 = fine[k + 1], h01 = fine[k + FNX], h11 = fine[k + FNX + 1];
    return (u + v <= 1 ? h00 + u * (h10 - h00) + v * (h01 - h00) : h11 + (1 - u) * (h01 - h11) + (1 - v) * (h10 - h11)) * DM;
  };

  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, getSettings().gfx === 'high' ? 2 : MOBILE ? 1.5 : 2));
  renderer.setSize(innerWidth, innerHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 0.62;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  $('view').appendChild(renderer.domElement);
  const ANISO = renderer.capabilities.getMaxAnisotropy();

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog('#c9d6df', 1500, 32000);
  const camera = new THREE.PerspectiveCamera(50, innerWidth / innerHeight, 1, 90000);

  const sky = new Sky(); sky.scale.setScalar(200000);
  const su = sky.material.uniforms;
  su.turbidity.value = 5.5; su.rayleigh.value = 1.4; su.mieCoefficient.value = 0.004; su.mieDirectionalG.value = 0.8;
  const sunDir = new THREE.Vector3().setFromSphericalCoords(1, THREE.MathUtils.degToRad(90 - 36), THREE.MathUtils.degToRad(205));
  su.sunPosition.value.copy(sunDir);
  scene.add(sky);
  {
    const pmrem = new THREE.PMREMGenerator(renderer), env = new THREE.Scene(), s2 = new Sky(); s2.scale.setScalar(1000);
    for (const k of ['turbidity', 'rayleigh', 'mieCoefficient', 'mieDirectionalG']) s2.material.uniforms[k].value = su[k].value;
    s2.material.uniforms.sunPosition.value.copy(sunDir); env.add(s2);
    scene.environment = pmrem.fromScene(env).texture; scene.environmentIntensity = 0.55;
  }
  const sun = new THREE.DirectionalLight('#fff1dc', 3.2);
  sun.castShadow = true;
  sun.shadow.mapSize.set(MOBILE ? 2048 : 4096, MOBILE ? 2048 : 4096);
  Object.assign(sun.shadow.camera, { near: 10, far: 6000 });
  sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.8;
  const hemi = new THREE.HemisphereLight('#cfe0f0', '#8f8468', 0.9); scene.add(sun, sun.target, hemi);
  // --- время суток: солнце идёт с востока на запад, ночью — луна, окна и фонари ---
  const DAY = { sun: new THREE.Color('#fff1dc'), low: new THREE.Color('#ffb070'), moon: new THREE.Color('#9fb6e0'), fog: new THREE.Color('#c9d6df'), dusk: new THREE.Color('#d9a583'), night: new THREE.Color('#0e1624'), hemi: new THREE.Color('#cfe0f0'), hemiNight: new THREE.Color('#5a739c') };
  const lampGlow = new THREE.PointsMaterial({ map: canvasTex(32, 32, (g, w) => { const r = g.createRadialGradient(16, 16, 1, 16, 16, 16); r.addColorStop(0, '#fff6d8'); r.addColorStop(0.25, '#c99b4a'); r.addColorStop(1, '#000'); g.fillStyle = r; g.fillRect(0, 0, w, w); }), size: 3.4, blending: THREE.AdditiveBlending, transparent: true, opacity: 0, depthWrite: false, fog: false });
  let dayHour = -1;
  function setDaylight(h) {
    if (Math.abs(h - dayHour) < 0.02) return; dayHour = h;
    const a = (h - 6.2) / 12.4 * Math.PI, el = Math.sin(a) * 58, up = smooth(-3, 9, el), warm = 1 - smooth(4, 24, el), az = 90 - (h - 6.2) / 12.4 * 180;
    const real = new THREE.Vector3().setFromSphericalCoords(1, THREE.MathUtils.degToRad(90 - el), THREE.MathUtils.degToRad(az));
    su.sunPosition.value.copy(real);
    if (up > 0.02) sunDir.setFromSphericalCoords(1, THREE.MathUtils.degToRad(90 - Math.max(el, 5)), THREE.MathUtils.degToRad(az)); else sunDir.setFromSphericalCoords(1, 0.7, 0.6);
    sun.color.copy(DAY.sun).lerp(DAY.low, warm); if (up <= 0.02) sun.color.copy(DAY.moon);
    sun.intensity = up > 0.02 ? Math.max(0.5, 3.2 * up * (1 - warm * 0.35)) : 1.1;
    sky.visible = up > 0.02; scene.background = DAY.night;
    hemi.intensity = 0.95 - 0.05 * up; hemi.color.copy(DAY.hemiNight).lerp(DAY.hemi, up);
    scene.environmentIntensity = 0.1 + 0.45 * up;
    scene.fog.color.copy(DAY.fog).lerp(DAY.dusk, warm * up * 0.7).lerp(DAY.night, 1 - up);
    const n = 1 - smooth(0, 14, el); lampGlow.opacity = n; for (const m of Object.values(wallMats)) m.emissiveIntensity = n * 0.75;
  }

  // --- земля: вода блестит (цвет воды узнаём прямо в шейдере, чтобы не держать вторую текстуру) ---
  const wl = new THREE.Color(PAL.water);
  const groundMat = (map, fine) => { const m = new THREE.MeshStandardMaterial({ map, roughness: 1, metalness: 0 }); m.userData.fine = fine; return groundDetail(m, wl, new THREE.Color('#cac3b5')); };

  // обзорная карта на дальние кварталы
  let ovSource = overviewImg;
  if (MOBILE) { const c = document.createElement('canvas'); c.height = 2048; c.width = Math.round(overviewImg.width * 2048 / overviewImg.height); c.getContext('2d').drawImage(overviewImg, 0, 0, c.width, c.height); ovSource = c; }
  const overviewTex = new THREE.Texture(ovSource); overviewTex.colorSpace = THREE.SRGBColorSpace; overviewTex.anisotropy = ANISO; overviewTex.needsUpdate = true;

  // --- рельеф окрестностей с настоящими горами (в городе — отверстие под кварталы) ---
  {
    const pos = [], col = [], idx = [];
    const low = new THREE.Color('#b0aa80'), hill = new THREE.Color('#a39a72'), slope = new THREE.Color('#8d8262'), rock = new THREE.Color('#7b7067'), snow = new THREE.Color('#f2f4f8'), c = new THREE.Color();
    for (let i = 0; i < OUT.nz; i++) for (let j = 0; j < OUT.nx; j++) {
      const x = OUT.x0 + j * OUT.step, z = OUT.z0 + i * OUT.step, y = coarse[i * OUT.nx + j] * OUT.unit;
      pos.push(x, y, z);
      const n = vnoise(x / 900, z / 900);
      c.copy(low).lerp(hill, clamp(smooth(100, 500, y) + (n - 0.5) * 0.3, 0, 1)).lerp(slope, smooth(500, 1300, y)).lerp(rock, smooth(1500, 2300, y)).lerp(snow, smooth(2500 + n * 250, 2900 + n * 250, y));
      col.push(c.r, c.g, c.b);
    }
    const inside = (x, z) => x >= X0 && x <= X1 && z >= Z0 && z <= Z1;
    for (let i = 0; i < OUT.nz - 1; i++) for (let j = 0; j < OUT.nx - 1; j++) {
      const xa = OUT.x0 + j * OUT.step, za = OUT.z0 + i * OUT.step;
      if (inside(xa, za) && inside(xa + OUT.step, za + OUT.step)) continue;
      const a = i * OUT.nx + j; idx.push(a, a + OUT.nx, a + 1, a + 1, a + OUT.nx, a + OUT.nx + 1);
    }
    scene.add(toMesh({ pos, col, idx }, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, metalness: 0 })));
  }

  // --- кварталы: у каждого своя плитка земли; пока квартал не загружен, на ней обзорная карта ---
  const N = TILE / STEP, patchIndex = [];
  for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) { const a = i * (N + 1) + j; patchIndex.push(a, a + N + 1, a + 1, a + 1, a + N + 1, a + N + 2); }
  const tiles = new Map();
  const W = X1 - X0, D = Z1 - Z0;
  for (let ti = 0; ti < NTX; ti++) for (let tj = 0; tj < NTZ; tj++) {
    const ox = X0 + ti * TILE, oz = Z0 + tj * TILE, pos = [], uv = [];
    for (let i = 0; i <= N; i++) for (let j = 0; j <= N; j++) {
      const k = (tj * N + i) * FNX + ti * N + j;
      pos.push(ox + j * STEP, fine[k] * DM, oz + i * STEP); uv.push(j / N, 1 - i / N);
    }
    const tex = overviewTex.clone(); tex.offset.set((ox - X0) / W, 1 - (oz - Z0 + TILE) / D); tex.repeat.set(TILE / W, TILE / D); tex.needsUpdate = true;
    const far = groundMat(tex);
    const patch = toMesh({ pos, uv, idx: patchIndex }, far);
    patch.receiveShadow = true; scene.add(patch);
    tiles.set(ti + '_' + tj, { key: ti + '_' + tj, i: ti, j: tj, ox, oz, patch, far, state: 0 });
  }

  // --- общие материалы ---
  const FAC = {}, wallMats = {}, houses = createHouses({ MOBILE });
  for (const k of ['gen', 'sov', 'mod', 'modb', 'modc', 'civic', 'ind', 'house', 'shop', 'glass']) {
    const f = FAC[k] = facade(k); for (const t of Object.values(f)) t.anisotropy = ANISO;
    wallMats[k] = new THREE.MeshStandardMaterial({ map: f.map, normalMap: f.normalMap, roughnessMap: f.rm, metalnessMap: f.rm, roughness: 1, metalness: 1, emissive: '#ffffff', emissiveMap: f.light, emissiveIntensity: 0, vertexColors: true });
  }
  const roofMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.78, metalness: 0.12 });
  roofMat.onBeforeCompile = sh => { // пятна и полосы рулонной кровли, чтобы крыша не была одноцветной
    sh.vertexShader = 'varying vec3 vRw;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvRw = position;');
    sh.fragmentShader = 'varying vec3 vRw;\nfloat rh(vec2 p){ p = fract(p * vec2(0.1031, 0.1130)); p += dot(p, p.yx + 33.33); return fract((p.x + p.y) * p.x); }\nfloat rn(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(rh(i), rh(i + vec2(1, 0)), f.x), mix(rh(i + vec2(0, 1)), rh(i + vec2(1, 1)), f.x), f.y); }\n' + sh.fragmentShader.replace('#include <color_fragment>', `#include <color_fragment>
      { float n = rn(vRw.xz * 0.35) * 0.6 + rn(vRw.xz * 1.7) * 0.4, seam = smoothstep(0.93, 0.98, fract(vRw.x * 0.9)); diffuseColor.rgb *= 0.82 + 0.36 * n - 0.10 * seam; }`);
  };
  const goldMat = new THREE.MeshStandardMaterial({ color: '#d9b048', roughness: 0.28, metalness: 0.9 });
  const concreteMat = new THREE.MeshStandardMaterial({ color: '#a8a49b', roughness: 0.9, side: THREE.DoubleSide });
  const KIND_TEX = ['gen', 'house', 'civic', 'ind', 'civic', 'glass', 'sov', 'mod', 'shop'];
  const CELL = { modb: [3.8, 3.1], modc: [3.6, 3.1], gen: [3.4, 3.1], house: [4.2, 3.0], civic: [3.8, 3.8], ind: [4.5, 4.2], glass: [3.6, 3.6], sov: [3.3, 2.9], mod: [3.6, 3.1], shop: [4.0, 3.6] };
  const FACADE = ['#e9e4d8', '#e6d6b0', '#e8d08a', '#e2b48f', '#d9b0a6', '#b9c4c9', '#c9d2b0', '#d5c2a0', '#c2bfb6', '#d8dee2', '#c98a64', '#d9c39a', '#efe9dc', '#cdb89a', '#dccfb9', '#bfae94'];
  const SOVIET = ['#d8d2c4', '#cfc6b4', '#d9c9a8', '#c9b08f', '#b98a6c', '#c7ccce', '#ddd8cc', '#cdbf9f', '#bfb5a4', '#e2dccf', '#c4a184', '#d5cdb8', '#c9c4b8', '#b9a48a', '#d6cfc0', '#cbb99c'];
  const MODERN = ['#fbf6ea', '#f0dcb4', '#e9eef0', '#f6e6c6', '#e2b98c', '#f4f1ea', '#d9a27a', '#efe2cf'], CLAD = ['#a8553f', '#d8b98a', '#8c5a44', '#cfd3d4', '#b98a5e'];
  const ROOF = ['#6f6c68', '#7d7a74', '#8a8580', '#5f5d5a', '#9b958c', '#6b665e'];
  const METAL_ROOF = ['#4f7f5a', '#8e3b2f', '#3d5f8c', '#a7adb3', '#6d2e35', '#2f6b6b', '#b8bcc0'];
  const GLASS = ['#8fa9bd', '#7f9fab', '#9ab3c5', '#6f8fa4'];
  const SHOP_SIGN = ['#c8402f', '#2f6fb8', '#2f9a5c', '#e0a020', '#7a3fa0', '#d86a1f', '#ffffff', '#1f8f9a'];

  const roadMat = (map, lvl) => new THREE.MeshStandardMaterial({ map, roughness: 0.92, metalness: 0, polygonOffset: true, polygonOffsetFactor: -1 - lvl, polygonOffsetUnits: -4 - lvl * 2 });
  const plainTex = canvasTex(256, 256, (g, w, h) => speckle(g, w, h, '#58595b', 5, 0.2));
  const ROAD_MATS = [roadDetail(roadMat(plainTex, 1))];
  for (let mt = 1; mt <= 6; mt++) { const t = markingTex(mt); t.anisotropy = ANISO; const n = [0, 2, 4, 6, 1, 2, 3][mt]; ROAD_MATS[mt] = roadDetail(roadMat(t, 3), n === 1 ? 4.6 : n * 3.5 + 0.6); }
  ROAD_MATS[7] = roadMat(canvasTex(64, 64, (g, w, h) => speckle(g, w, h, '#8f7f63', 9, 0.2)), 1);
  ROAD_MATS[8] = roadMat(canvasTex(64, 64, (g, w, h) => { speckle(g, w, h, '#c6beb0', 3, 0.1); g.strokeStyle = 'rgba(0,0,0,.14)'; for (let i = 0; i <= 4; i++) { g.strokeRect(i * 16, 0, 16, 64); g.strokeRect(0, i * 16, 64, 16); } }), 2);
  ROAD_MATS[9] = roadMat(canvasTex(64, 64, (g, w, h) => { speckle(g, w, h, '#62584f', 5, 0.2); g.fillStyle = '#3d3632'; for (let x = 0; x < w; x += 8) g.fillRect(x, 0, 4, h); g.fillStyle = '#a2a2a8'; g.fillRect(0, h * 0.3, w, 3); g.fillRect(0, h * 0.7 - 3, w, 3); }), 2);
  const zebraTex = canvasTex(32, 8, (g, w, h) => { g.clearRect(0, 0, w, h); g.fillStyle = '#f2f0ea'; g.fillRect(0, 0, w / 2, h); });
  const markMat = new THREE.MeshStandardMaterial({ map: zebraTex, alphaTest: 0.5, roughness: 0.8, polygonOffset: true, polygonOffsetFactor: -8, polygonOffsetUnits: -40 });

  const PROP_GEO = propGeometries();
  const propMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.7, metalness: 0.1 });
  const poleGeo = new THREE.CylinderGeometry(0.1, 0.14, 5.1, 6).translate(0, 2.55, 0);
  const headGeo = new THREE.BoxGeometry(0.52, 1.56, 0.44).translate(0, 4.3, 0);
  const bulbGeo = new THREE.SphereGeometry(0.2, 10, 8);
  const poleMat = new THREE.MeshStandardMaterial({ color: '#4d5257', roughness: 0.6, metalness: 0.4 });
  const headMat = new THREE.MeshStandardMaterial({ color: '#1b1d1f', roughness: 0.6 });
  const bulbMat = new THREE.MeshBasicMaterial({ toneMapped: false });
  const noisePattern = (() => {
    const c = document.createElement('canvas'); c.width = c.height = 256; const g = c.getContext('2d'), rnd = mulberry(11);
    for (let i = 0; i < 260; i++) { g.fillStyle = rnd() < 0.5 ? 'rgba(110,100,80,0.07)' : 'rgba(215,205,185,0.08)'; g.beginPath(); g.arc(rnd() * 256, rnd() * 256, 3 + rnd() * 22, 0, 7); g.fill(); }
    return c;
  })();

  // --- краска на земле: зелень, вода, тротуары, дорожки, тень у стен ---
  function paintTile(a) {
    const S = MOBILE ? 512 : 1024, k = S / (TILE * 10);
    const cv = document.createElement('canvas'); cv.width = cv.height = S;
    const g = cv.getContext('2d');
    g.fillStyle = PAL.ground; g.fillRect(0, 0, S, S);
    const polys = (pre, color) => {
      const pr = a[pre + '_pr'], ro = a[pre + '_ro'], xy = a[pre + '_xy'], t = a[pre + '_t']; if (!pr) return;
      for (let p = 0; p < t.length; p++) {
        g.beginPath();
        for (let r = pr[p]; r < pr[p + 1]; r++) { for (let v = ro[r]; v < ro[r + 1]; v++) { const x = xy[v * 2] * k, y = xy[v * 2 + 1] * k; v === ro[r] ? g.moveTo(x, y) : g.lineTo(x, y); } g.closePath(); }
        g.fillStyle = color(t[p]); g.fill('evenodd');
      }
    };
    const line = (xy, from, to, stride) => { g.beginPath(); for (let v = from; v < to; v++) { const x = xy[v * stride] * k, y = xy[v * stride + 1] * k; v === from ? g.moveTo(x, y) : g.lineTo(x, y); } };
    polys('g', t => PAL.types[t]);
    g.fillStyle = g.createPattern(noisePattern, 'repeat'); g.fillRect(0, 0, S, S);
    polys('w', () => PAL.water);
    g.lineCap = g.lineJoin = 'round';
    if (a.wl_off) for (let i = 0; i < a.wl_w.length; i++) { line(a.wl_xy, a.wl_off[i], a.wl_off[i + 1], 2); g.strokeStyle = PAL.water; g.lineWidth = a.wl_w[i] * k; g.stroke(); }
    if (a.r_off) {
      const pass = (test, extra, color) => { for (let i = 0; i < a.r_code.length; i++) if (test(a.r_code[i], a.r_fl[i])) { line(a.r_xyz, a.r_off[i], a.r_off[i + 1], 3); g.strokeStyle = color; g.lineWidth = (a.r_w[i] + extra * 10) * k; g.stroke(); } };
      pass((c, f) => c === 4 && !(f & 2), 2.6, '#bdb5a4');           // обочина жилых улиц
      pass((c, f) => c <= 3 && !(f & 2), 7.8, '#9f998e');            // бордюр
      pass((c, f) => c <= 3 && !(f & 2), 7.2, '#cac3b5');            // тротуар
      pass((c, f) => c <= 5 && !(f & 2), 0.5, '#55565a');            // асфальт под лентой дороги
    }
    if (a.f_off) for (let i = 0; i < a.f_w.length; i++) { line(a.f_xy, a.f_off[i], a.f_off[i + 1], 2); g.strokeStyle = '#cfc8ba'; g.lineWidth = a.f_w[i] * k; g.stroke(); }
    if (a.b_off) { // мягкая тень у основания зданий — одним контуром
      g.beginPath();
      for (let b = 0; b < a.b_h.length; b++) { for (let v = a.b_off[b]; v < a.b_off[b + 1]; v++) { const x = a.b_xy[v * 2] * k, y = a.b_xy[v * 2 + 1] * k; v === a.b_off[b] ? g.moveTo(x, y) : g.lineTo(x, y); } g.closePath(); }
      g.strokeStyle = 'rgba(50,44,34,0.22)'; g.lineWidth = 50 * k; g.stroke();
      g.fillStyle = 'rgba(70,64,52,0.6)'; g.fill();
    }
    const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = ANISO;
    return tex;
  }

  // --- здания квартала ---
  const fc = new THREE.Color(), rc = new THREE.Color(), sc = new THREE.Color();
  const inRing = (ring, x, z, m = 0) => { // точка внутри контура не ближе m метров к стене
    let on = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const [ax, az] = ring[i], [bx, bz] = ring[j]; if ((az > z) !== (bz > z) && x < (bx - ax) * (z - az) / (bz - az) + ax) on = !on;
      if (m) { const dx = bx - ax, dz = bz - az, t = clamp(((x - ax) * dx + (z - az) * dz) / (dx * dx + dz * dz || 1), 0, 1); if (Math.hypot(x - ax - dx * t, z - az - dz * t) < m) return false; } } return on; };
  const landmarks = await createLandmarks({ base: 'data/landmarks/', renderer });
  function buildBuildings(tile, a, group) {
    houses.begin(tile);
    const { ox, oz } = tile, n = a.b_h.length;
    const walls = {}; for (const k of Object.keys(FAC)) walls[k] = bucket(true, true, true);
    const roofs = bucket(false, true, true), gold = bucket(false, false, true);
    const foot = [];
    for (let b = 0; b < n; b++) {
      const from = a.b_off[b], cnt = a.b_off[b + 1] - from; if (cnt < 3) continue;
      const ring = []; for (let v = 0; v < cnt; v++) ring.push([ox + a.b_xy[(from + v) * 2] * DM, oz + a.b_xy[(from + v) * 2 + 1] * DM]);
      let area = 0; for (let i = 0; i < cnt; i++) { const p = ring[i], q = ring[(i + 1) % cnt]; area += p[0] * q[1] - q[0] * p[1]; }
      if (area < 0) ring.reverse();
      area = Math.abs(area) / 2;
      let lo = Infinity, hi = -Infinity, minx = Infinity, minz = Infinity, maxx = -Infinity, maxz = -Infinity;
      for (const [x, z] of ring) { const y = H(x, z); lo = Math.min(lo, y); hi = Math.max(hi, y); minx = Math.min(minx, x); maxx = Math.max(maxx, x); minz = Math.min(minz, z); maxz = Math.max(maxz, z); }
      const h = a.b_h[b] * DM, kind = a.b_k[b], ci = a.b_c[b], minH = a.b_m[b] * DM;
      const own = landmarks.owns(ring); if (own !== 'drop') foot.push({ ring, minx, minz, maxx, maxz, top: lo + h, base: minH });
      if (own) continue; // знаменитое здание стоит отдельной моделью
      let tex = KIND_TEX[kind] || 'gen';
      if (kind === 1) { fc.set(['#ece6d8', '#e3d7bd', '#f0ece4', '#d9cbb0', '#e6dccb', '#d2c7b3'][ci % 6]); rc.set(METAL_ROOF[ci % METAL_ROOF.length]); }
      else if (kind === 2) { fc.set(['#f1ece0', '#ece3cf', '#f4f1ea', '#e7dfd0'][ci % 4]); rc.set('#8b8781'); }
      else if (kind === 3) { fc.set(['#a7a49c', '#9c988e', '#b3ada0', '#8f9aa3', '#aaa08c'][ci % 5]); rc.set(['#7c7a76', '#8a8e92', '#6f7377'][ci % 3]); }
      else if (kind === 4) { fc.set('#f6f3ea'); rc.set('#d8b04a'); }
      else if (kind === 5) { fc.set(GLASS[ci % GLASS.length]); rc.set('#6a6e72'); }
      else if (kind === 6) { fc.set(SOVIET[ci]); rc.set(ROOF[ci % ROOF.length]); }
      else if (kind === 7) { tex = ['mod', 'modb', 'modc'][(ci + cnt) % 3]; fc.set(tex === 'modc' ? CLAD[ci % CLAD.length] : MODERN[ci % MODERN.length]); rc.set('#77797b'); }
      else if (kind === 8) { fc.set(FACADE[ci]); rc.set(ROOF[ci % ROOF.length]); tex = h > 7 ? 'gen' : 'shop'; }
      else { fc.set(FACADE[ci]); rc.set(ROOF[ci % ROOF.length]); }
      // двускатная крыша у частных домов, если пятно почти прямоугольное
      let gable = null, top = lo + h + (hi - lo) * 0.6;
      if (kind === 1 && cnt <= 8) {
        let best = 0, ux = 1, uz = 0;
        for (let i = 0; i < cnt; i++) { const p = ring[i], q = ring[(i + 1) % cnt], l = Math.hypot(q[0] - p[0], q[1] - p[1]); if (l > best) { best = l; ux = (q[0] - p[0]) / l; uz = (q[1] - p[1]) / l; } }
        let a0 = Infinity, a1 = -Infinity, b0 = Infinity, b1 = -Infinity;
        for (const [x, z] of ring) { const pa = x * ux + z * uz, pb = -x * uz + z * ux; a0 = Math.min(a0, pa); a1 = Math.max(a1, pa); b0 = Math.min(b0, pb); b1 = Math.max(b1, pb); }
        const la = a1 - a0, lb = b1 - b0, short = Math.min(la, lb);
        if (area / (la * lb) > 0.8 && short > 3.5 && short < 15) {
          const rh = clamp(short * 0.26, 0.8, 2.4); top = Math.max(top - rh, lo + 2.5);
          gable = { ux, uz, a0, a1, b0, b1, rh, alongA: la >= lb };
        }
      }
      const y0 = minH > 0 ? lo + minH : lo - 1.5;
      // первый этаж с витринами у части многоэтажных домов
      const shop = (kind === 6 || kind === 7 || kind === 0 || kind === 8) && tex !== 'shop' && h >= 9 && minH === 0 && (ci % 3 === 0 || kind === 8);
      const yShop = hi + 3.8;
      const [cw, ch] = CELL[tex];
      for (let i = 0; i < cnt; i++) {
        const [ax, az] = ring[i], [bx, bz] = ring[(i + 1) % cnt];
        const dx = bx - ax, dz = bz - az, len = Math.hypot(dx, dz); if (len < 0.05) continue;
        const nx = dz / len, nz = -dx / len;
        const quad = (Wb, ya, yb, cellW, cellH, r, gg, bb) => {
          const k = Wb.pos.length / 3, floor = Math.max(ya, lo), cols = len < 2.2 ? 0 : Math.max(1, Math.round(len / cellW)), rows = Math.max(1, Math.round((yb - floor) / cellH));
          Wb.pos.push(ax, ya, az, bx, ya, bz, bx, yb, bz, ax, yb, az);
          const u0 = cols ? 0 : 0.004, u1 = cols ? cols / 2 : 0.004, v1 = rows / 2, v0 = v1 * (ya - floor) / (yb - floor);
          Wb.uv.push(u0, v0, u1, v0, u1, v1, u0, v1);
          for (let q = 0; q < 4; q++) { Wb.col.push(r, gg, bb); Wb.nrm.push(nx, 0, nz); }
          Wb.idx.push(k, k + 2, k + 1, k, k + 3, k + 2);
          if (cols && Wb !== walls.shop) houses.wall(tile, { ax, az, bx, bz, nx, nz, len, y0: floor, rows, rowH: (yb - floor) / rows, cols, kind, tex, seed: (from * 31 + i * 7 + ci) | 0, r: fc.r, g: fc.g, b: fc.b, ground: ya < lo + 0.1 });
        };
        if (shop && yShop < top - 3) {
          sc.set(SHOP_SIGN[(ci + (i >> 1)) % SHOP_SIGN.length]);
          quad(walls.shop, y0, yShop, 4.0, 3.8, sc.r * 0.5 + 0.5, sc.g * 0.5 + 0.5, sc.b * 0.5 + 0.5); quad(walls[tex], yShop, top, cw, ch, fc.r, fc.g, fc.b);
        } else quad(walls[tex], y0, top, cw, ch, fc.r, fc.g, fc.b);
      }
      const R = kind === 4 ? gold : roofs;
      const pushTri = (p, q, s, r, gg, bb, out) => { // out: 1 — нормаль вверх, иначе направление «наружу» [x, z]
        const e1 = [q[0] - p[0], q[1] - p[1], q[2] - p[2]], e2 = [s[0] - p[0], s[1] - p[1], s[2] - p[2]];
        const nx = e1[1] * e2[2] - e1[2] * e2[1], ny = e1[2] * e2[0] - e1[0] * e2[2], nz = e1[0] * e2[1] - e1[1] * e2[0];
        const flip = out === 1 ? ny < 0 : (nx * out[0] + nz * out[1]) < 0, l = Math.hypot(nx, ny, nz) || 1, sg = flip ? -1 : 1, k = R.pos.length / 3;
        for (const v of flip ? [p, s, q] : [p, q, s]) { R.pos.push(v[0], v[1], v[2]); R.nrm.push(nx / l * sg, ny / l * sg, nz / l * sg); if (R.col) R.col.push(r, gg, bb); }
        R.idx.push(k, k + 1, k + 2);
      };
      if (gable) {
        const { ux, uz, rh } = gable, o = 0.35;
        const P = (pa, pb, y) => [pa * ux - pb * uz, y, pa * uz + pb * ux];
        const a0 = gable.a0 - o, a1 = gable.a1 + o, b0 = gable.b0 - o, b1 = gable.b1 + o, am = (a0 + a1) / 2, bm = (b0 + b1) / 2, e = top, r = top + rh;
        const c = [P(a0, b0, e), P(a1, b0, e), P(a1, b1, e), P(a0, b1, e)];
        if (gable.alongA) {
          const r0 = P(a0, bm, r), r1 = P(a1, bm, r);
          pushTri(c[0], c[1], r1, rc.r, rc.g, rc.b, 1); pushTri(c[0], r1, r0, rc.r, rc.g, rc.b, 1);
          pushTri(c[3], c[2], r1, rc.r, rc.g, rc.b, 1); pushTri(c[3], r1, r0, rc.r, rc.g, rc.b, 1);
          pushTri(c[0], c[3], r0, fc.r, fc.g, fc.b, [-ux, -uz]); pushTri(c[1], c[2], r1, fc.r, fc.g, fc.b, [ux, uz]);
        } else {
          const r0 = P(am, b0, r), r1 = P(am, b1, r);
          pushTri(c[0], c[3], r1, rc.r, rc.g, rc.b, 1); pushTri(c[0], r1, r0, rc.r, rc.g, rc.b, 1);
          pushTri(c[1], c[2], r1, rc.r, rc.g, rc.b, 1); pushTri(c[1], r1, r0, rc.r, rc.g, rc.b, 1);
          pushTri(c[0], c[1], r0, fc.r, fc.g, fc.b, [uz, -ux]); pushTri(c[3], c[2], r1, fc.r, fc.g, fc.b, [-uz, ux]);
        }
      } else {
        const tris = THREE.ShapeUtils.triangulateShape(ring.map(([x, z]) => new THREE.Vector2(x, z)), []);
        const k = R.pos.length / 3;
        for (const [x, z] of ring) { R.pos.push(x, top, z); R.nrm.push(0, 1, 0); if (R.col) R.col.push(rc.r, rc.g, rc.b); }
        for (const [p, q, s] of tris) {
          const up = (ring[q][1] - ring[p][1]) * (ring[s][0] - ring[p][0]) - (ring[q][0] - ring[p][0]) * (ring[s][1] - ring[p][1]);
          up >= 0 ? R.idx.push(k + p, k + q, k + s) : R.idx.push(k + p, k + s, k + q);
        }
        // парапет: наружная и внутренняя стенки с крышкой
        if (h >= 6 && kind !== 3 && kind !== 4 && area > 60) {
          const ph = kind === 7 || kind === 5 ? 1.3 : 0.8, W = 0.3, inn = ring.map((p, i) => {
            const a = ring[(i + cnt - 1) % cnt], b2 = ring[(i + 1) % cnt], l1 = Math.hypot(p[0] - a[0], p[1] - a[1]) || 1, l2 = Math.hypot(b2[0] - p[0], b2[1] - p[1]) || 1;
            const n1 = [(p[1] - a[1]) / l1, -(p[0] - a[0]) / l1], n2 = [(b2[1] - p[1]) / l2, -(b2[0] - p[0]) / l2], m = Math.max(0.35, (1 + n1[0] * n2[0] + n1[1] * n2[1])); return [p[0] - (n1[0] + n2[0]) / m * W, p[1] - (n1[1] + n2[1]) / m * W]; });
          for (let i = 0; i < cnt; i++) {
            const p = ring[i], q = ring[(i + 1) % cnt], pi = inn[i], qi = inn[(i + 1) % cnt], o = [q[1] - p[1], p[0] - q[0]], t2 = top + ph, c1 = [fc.r * 0.9, fc.g * 0.9, fc.b * 0.9];
            pushTri([p[0], top, p[1]], [q[0], top, q[1]], [q[0], t2, q[1]], ...c1, o); pushTri([p[0], top, p[1]], [q[0], t2, q[1]], [p[0], t2, p[1]], ...c1, o);
            pushTri([pi[0], top, pi[1]], [qi[0], top, qi[1]], [qi[0], t2, qi[1]], ...c1, [-o[0], -o[1]]); pushTri([pi[0], top, pi[1]], [qi[0], t2, qi[1]], [pi[0], t2, pi[1]], ...c1, [-o[0], -o[1]]);
            pushTri([p[0], t2, p[1]], [q[0], t2, q[1]], [qi[0], t2, qi[1]], 0.6, 0.6, 0.58, 1); pushTri([p[0], t2, p[1]], [qi[0], t2, qi[1]], [pi[0], t2, pi[1]], 0.6, 0.6, 0.58, 1);
          }
        }
        if (h >= 8 && area > 140 && kind !== 4) { // вентшахты, антенны, баки
          const pts = [], pr = mulberry(from * 13 + ci); for (let t = 0; t < 30 && pts.length < Math.min(6, 1 + area / 160); t++) { const x = minx + pr() * (maxx - minx), z = minz + pr() * (maxz - minz); if (inRing(ring, x, z, 1.6)) pts.push([x, z]); }
          houses.roof(tile, pts, top, h, kind, from + ci);
        }
        if (h >= 20 && kind !== 4 && area > 150) { // надстройка лифта на крыше
          let cx = 0, cz = 0; for (const [x, z] of ring) { cx += x; cz += z; } cx /= cnt; cz /= cnt;
          const s = 2.2, t2 = top + 2.6, c = [[cx - s, cz - s], [cx + s, cz - s], [cx + s, cz + s], [cx - s, cz + s]];
          for (let i = 0; i < 4; i++) {
            const p = c[i], q = c[(i + 1) % 4], o = [p[0] + q[0] - 2 * cx, p[1] + q[1] - 2 * cz];
            pushTri([p[0], top, p[1]], [q[0], top, q[1]], [q[0], t2, q[1]], 0.62, 0.61, 0.59, o); pushTri([p[0], top, p[1]], [q[0], t2, q[1]], [p[0], t2, p[1]], 0.62, 0.61, 0.59, o);
          }
          pushTri([c[0][0], t2, c[0][1]], [c[1][0], t2, c[1][1]], [c[2][0], t2, c[2][1]], 0.5, 0.5, 0.5, 1); pushTri([c[0][0], t2, c[0][1]], [c[2][0], t2, c[2][1]], [c[3][0], t2, c[3][1]], 0.5, 0.5, 0.5, 1);
        }
      }
    }
    for (const k of Object.keys(walls)) if (walls[k].idx.length) { const m = toMesh(walls[k], wallMats[k]); m.castShadow = m.receiveShadow = true; group.add(m); }
    if (roofs.idx.length) { const m = toMesh(roofs, roofMat); m.castShadow = m.receiveShadow = true; group.add(m); }
    if (gold.idx.length) { const m = toMesh(gold, goldMat); m.castShadow = true; group.add(m); }
    for (const ring of landmarks.solid(tile, TILE)) { const X = ring.map(p => p[0]), Z = ring.map(p => p[1]); foot.push({ ring, minx: Math.min(...X), maxx: Math.max(...X), minz: Math.min(...Z), maxz: Math.max(...Z) }); }
    tile.foot = foot;
    for (const f of foot) for (let x = Math.floor(f.minx / 40); x <= Math.floor(f.maxx / 40); x++) for (let z = Math.floor(f.minz / 40); z <= Math.floor(f.maxz / 40); z++) { const k = x + ',' + z; (tile.grid.get(k) || tile.grid.set(k, []).get(k)).push(f); }
  }

  // --- дороги квартала ---
  function buildRoads(tile, a, group) {
    const { ox, oz } = tile, groups = ROAD_MATS.map(() => bucket(true)), concrete = { pos: [], idx: [] }, high = []; tile.railSegs = [];
    for (let i = 0; i < a.r_code.length; i++) {
      const from = a.r_off[i], to = a.r_off[i + 1], p = [], ys = [];
      if (to - from < 2) continue;
      for (let v = from; v < to; v++) { p.push([ox + a.r_xyz[v * 3] * DM, oz + a.r_xyz[v * 3 + 1] * DM]); ys.push(a.r_xyz[v * 3 + 2] * DM); }
      const w = a.r_w[i] * DM, mt = a.r_mt[i], fl = a.r_fl[i], code = a.r_code[i];
      if (code <= 4) { const xs = p.map(q => q[0]), zs = p.map(q => q[1]); tile.ways.push({ id: i, bridge: !!(fl & 2), p, ys, w, mt, code, one: !!(fl & 1), box: [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)] }); }
      const out = groups[mt] || groups[0];
      for (let v = 1; v < p.length; v++) { // асфальт чуть выше земли: по этой сетке люди и машина стоят на нём, а не в нём
        const [ax, az] = p[v - 1], [bx, bz] = p[v], s = [ax, az, ys[v - 1], bx, bz, ys[v], w / 2, mt, code, i, code <= 3 && !(fl & 2)], m = w / 2 + (s[10] ? 4 : 0); // s[10] — вдоль дороги есть тротуар
        for (let gx = Math.floor((Math.min(ax, bx) - m) / 16); gx <= Math.floor((Math.max(ax, bx) + m) / 16); gx++) for (let gz = Math.floor((Math.min(az, bz) - m) / 16); gz <= Math.floor((Math.max(az, bz) + m) / 16); gz++) {
          const c = gx + ',' + gz, l = tile.roadGrid.get(c); l ? l.push(s) : tile.roadGrid.set(c, [s]);
        }
      }
      const fill = fl & 8, base = ribbon(p, ys, w, mt >= 1 && mt <= 6 ? 12 : 6, out, fl & 2 && !fill ? null : (x, z, y) => Math.max(y, H(x, z) + 0.035));
      if (fl & 2) { // мост или насыпь: борта, стенки, низ и опоры — ниже, когда известны все дороги квартала
        for (let v = 0; v < p.length; v++) tile.deck.push(p[v][0], p[v][1], ys[v], w / 2);
        const n = p.length, st = fill ? 3 : 2; high.push({ i, n, fl, w, code, p, ys, side: [0, st - 1].map(s => p.map((_, v) => out.pos.slice((base + v * st + s) * 3, (base + v * st + s) * 3 + 3))) });
      }
      if (code <= 5) { const nm = a.r_nm[i]; for (let v = 0; v < p.length; v++) tile.streets.push(p[v][0], p[v][1], nm, code); }
      if (code <= 4 && !(fl & 2)) tile.walks.push({ p, off: w / 2 + (code === 4 ? 0.8 : 1.9) });
    }
    const put = (...v) => { const k = concrete.pos.length / 3; for (const q of v) concrete.pos.push(...q); concrete.idx.push(k, k + 1, k + 2, k, k + 2, k + 3); };
    const joins = (x, z, y, id) => (tile.roadGrid.get(Math.floor(x / 16) + ',' + Math.floor(z / 16)) || []).some(s => { if (s[9] === id) return false; const dx = s[3] - s[0], dz = s[4] - s[1], k = clamp(((x - s[0]) * dx + (z - s[1]) * dz) / (dx * dx + dz * dz || 1), 0, 1); return Math.abs(s[2] + (s[5] - s[2]) * k - y) < 1.6 && Math.hypot(s[0] + dx * k - x, s[1] + dz * k - z) < s[6] - 0.3; });
    for (const { i, n, fl, w, code, p, ys, side } of high) {
      const fill = fl & 8, par = code <= 4 && (code <= 3 || w > 6) ? (fl & 4 ? 0.9 : 0.6) : 0, down = fl & 4 ? 1.1 : 0.6;
      const low = q => fill ? Math.min(H(q[0], q[2]) - 0.3, q[1] - 0.1) : q[1] - down;
      for (let v = 0; v < n - 1; v++) {
        for (const e of side) { // борт прерывается там, где примыкает другая улица
          const a0 = e[v], b0 = e[v + 1], l0 = Math.hypot(b0[0] - a0[0], b0[2] - a0[2]), parts = par ? Math.max(1, Math.ceil(l0 / 2)) : 1, mid = k => a0.map((q, i) => q + (b0[i] - q) * k), o = side[0] === e ? side[1] : side[0];
          put(a0, [a0[0], low(a0), a0[2]], [b0[0], low(b0), b0[2]], b0); if (!par || l0 < 0.05) continue;
          const sx = Math.sign((o[v][0] - a0[0]) * -(b0[2] - a0[2]) + (o[v][2] - a0[2]) * (b0[0] - a0[0])) || 1, tx = -(b0[2] - a0[2]) / l0 * 0.2 * sx, tz = (b0[0] - a0[0]) / l0 * 0.2 * sx; let from = -1; // 0,2 м — толщина борта
          for (let k = 0; k <= parts; k++) {
            const free = k < parts && [k, k + 0.5, k + 1].every(q => { const [x, y, z] = mid(q / parts); return !joins(x, z, y, i); }) && (() => { const [x, y, z] = mid((k + 0.5) / parts); return y - H(x, z) > 0.5; })();
            if (free && from < 0) from = k; if (free || from < 0) continue; const a = mid(from / parts), b = mid(k / parts); from = -1;
            tile.railSegs.push([a[0], a[2], b[0], b[2], tx * 5, tz * 5, Math.hypot(b[0] - a[0], b[2] - a[2]) || 1, a[1], b[1]]); // те же борта держат машину (drive/index.js)
            const A = [a[0], a[1] + par, a[2]], B = [b[0], b[1] + par, b[2]], C = [b[0] + tx, b[1] + par, b[2] + tz], D = [a[0] + tx, a[1] + par, a[2] + tz];
            put(A, a, b, B); put(A, B, C, D); put(D, C, [C[0], b[1], C[2]], [D[0], a[1], D[2]]); put(A, D, [D[0], a[1], D[2]], a); put(B, C, [C[0], b[1], C[2]], b);
          }
        }
        if (!fill) { const [A, B] = side, d = q => [q[0], q[1] - down, q[2]]; put(d(A[v]), d(B[v]), d(B[v + 1]), d(A[v + 1])); }
      }
      if (fl & 4) for (let v = 2; v < n - 2; v += 3) {
        const x = p[v][0], z = p[v][1], gy = H(x, z), s = Math.min(0.8, w / 5), t = ys[v] - 1; if (ys[v] - gy < 2.2) continue;
        if ((tile.roadGrid.get(Math.floor(x / 16) + ',' + Math.floor(z / 16)) || []).some(r => { if (r[9] === i) return false; const dx = r[3] - r[0], dz = r[4] - r[1], k = clamp(((x - r[0]) * dx + (z - r[1]) * dz) / (dx * dx + dz * dz || 1), 0, 1); return r[2] + (r[5] - r[2]) * k < ys[v] - 2 && Math.hypot(r[0] + dx * k - x, r[1] + dz * k - z) < r[6] + s + 0.6; })) continue; // опора не стоит на нижней дороге
        const c = [[-s, -s], [s, -s], [s, s], [-s, s]]; for (let q = 0; q < 4; q++) { const [ax, az] = c[q], [bx, bz] = c[(q + 1) % 4]; put([x + ax, gy, z + az], [x + bx, gy, z + bz], [x + bx, t, z + bz], [x + ax, t, z + az]); }
      }
    }
    groups.forEach((gr, i) => { if (gr.idx.length) { const m = toMesh(gr, ROAD_MATS[i]); m.receiveShadow = true; group.add(m); } });
    if (concrete.idx.length) { const m = toMesh(concrete, concreteMat); m.castShadow = m.receiveShadow = true; group.add(m); }
    for (let i = 0; i < tile.deck.length; i += 4) { const k = Math.floor(tile.deck[i] / 16) + ',' + Math.floor(tile.deck[i + 1] / 16); (tile.deckGrid.get(k) || tile.deckGrid.set(k, []).get(k)).push(i); }
  }

  // --- «зебры» и стоп-линии ---
  function buildMarks(tile, a, group) {
    const m = a.m, o = bucket(true), { ox, oz } = tile, stops = [];
    const quad = (x, z, y, ang, len, wid, zebra) => {
      if (zebra) tile.zebras.push({ x, z, dx: Math.cos(ang), dz: Math.sin(ang), len });
      const dx = Math.cos(ang), dz = Math.sin(ang), px = -dz, pz = dx, k = o.pos.length / 3;
      const dy = H(x + px * wid / 2, z + pz * wid / 2) - H(x, z); // уклон вдоль дороги
      const P = (s, t) => [x + dx * len / 2 * s + px * wid / 2 * t, y + dy * t, z + dz * len / 2 * s + pz * wid / 2 * t];
      const c = [P(-1, -1), P(1, -1), P(1, 1), P(-1, 1)];
      for (const v of c) o.pos.push(v[0], Math.max(v[1], Math.min(H(v[0], v[2]) + 0.05, v[1] + 0.8)), v[2]);
      const u0 = zebra ? 0 : 0.25, u1 = zebra ? len : 0.25; o.uv.push(u0, 0, u1, 0, u1, 1, u0, 1);
      const up = (c[1][2] - c[0][2]) * (c[2][0] - c[0][0]) - (c[1][0] - c[0][0]) * (c[2][2] - c[0][2]);
      up >= 0 ? o.idx.push(k, k + 1, k + 2, k, k + 2, k + 3) : o.idx.push(k, k + 2, k + 1, k, k + 3, k + 2);
    };
    for (let i = 0; i < m.length; i += 7) {
      const x = ox + m[i] * DM, z = oz + m[i + 1] * DM, y = m[i + 2] * DM, ang = m[i + 3] / 10000, len = m[i + 4] * DM, wid = m[i + 5] * DM;
      if (m[i + 6] === 0) quad(x, z, y, ang, len, wid, true); else stops.push([x, z, y, ang, len, wid]);
    }
    for (const [x, z, y, ang, len, wid] of stops) { // стоп-линия светофора и «зебра» за ней
      const tx = Math.sin(ang), tz = -Math.cos(ang), c = street.crossing(tile, x, z, Math.atan2(tz, tx)), sh = c ? c.shift : 0;
      quad(x + tx * sh, z + tz * sh, y, ang, len, wid, false);
      if (c && !tile.zebras.some(q => Math.hypot(q.x - c.x, q.z - c.z) < 9)) quad(c.x, c.z, y, ang, c.len, c.wide, true);
    }
    if (o.idx.length) { const mesh = toMesh(o, markMat); mesh.receiveShadow = true; group.add(mesh); }
  }

  // --- светофоры: сами столбы, секунды и знаки рисует street.js ---
  const mtx = new THREE.Matrix4(), quat = new THREE.Quaternion(), scl = new THREE.Vector3(1, 1, 1), vec = new THREE.Vector3(), yAxis = new THREE.Vector3(0, 1, 0), tmpColor = new THREE.Color();
  const signal = (L, t) => { const s = cycle(L, t), g = L.plan.g; return s < g ? 2 : s < g + 3 ? 1 : 0; }; // 2 зелёный, 1 жёлтый, 0 красный
  // Столб с проезжей части — на обочину: в данных карты часть фонарей и светофоров попадает прямо на дорогу.
  function offRoad(tile, x, z) {
    for (let n = 0; n < 4; n++) {
      let deep = 0, nx = 0, nz = 0; const y = H(x, z);
      for (const g of tile.roadGrid.get(Math.floor(x / 16) + ',' + Math.floor(z / 16)) || []) { if (g[8] > 4 || g[2] - y > 2.5) continue; const dx = g[3] - g[0], dz = g[4] - g[1], l = Math.hypot(dx, dz) || 1, k = clamp(((x - g[0]) * dx + (z - g[1]) * dz) / (l * l), 0, 1), qx = x - g[0] - dx * k, qz = z - g[1] - dz * k, d = Math.hypot(qx, qz), need = g[6] + 0.55 - d; if (need > deep + 0.02) { deep = need; if (d > 0.05) { nx = qx / d; nz = qz / d; } else { nx = -dz / l; nz = dx / l; } } }
      if (!deep) return [x, z]; x += nx * (deep + 0.03); z += nz * (deep + 0.03);
    }
    for (let r = 1; r < 14; r += 0.5) for (let a = 0; a < 6.28; a += 0.39) { const qx = x + Math.cos(a) * r, qz = z + Math.sin(a) * r; if (!(tile.roadGrid.get(Math.floor(qx / 16) + ',' + Math.floor(qz / 16)) || []).some(g => { const dx = g[3] - g[0], dz = g[4] - g[1], k = clamp(((qx - g[0]) * dx + (qz - g[1]) * dz) / (dx * dx + dz * dz || 1), 0, 1); return g[8] <= 4 && Math.hypot(g[0] + dx * k - qx, g[1] + dz * k - qz) < g[6] + 0.5; })) return [qx, qz]; }
    return null;
  }
  const street = createStreet({ scene, H, MOBILE, limits: LIMITS, pois });
  function buildLights(tile, a, group) {
    const l = a.l, { ox, oz } = tile;
    for (let i = 0; i < l.length; i += 7) {
      const L = { px: ox + l[i] * DM, pz: oz + l[i + 1] * DM, x: ox + l[i + 4] * DM, z: oz + l[i + 5] * DM, hd: l[i + 2] / 10000, phase: l[i + 3], plan: planOf(SIGNALS, tile.key, i / 7, l[i + 3]), len: l[i + 6] * DM, t: -99 };
      const c = street.crossing(tile, L.x, L.z, L.hd), sh = c ? c.shift : 0, dx = Math.cos(L.hd) * sh, dz = Math.sin(L.hd) * sh; // стоп-линия отодвинута перед «зеброй»
      L.x += dx; L.z += dz; L.px += dx; L.pz += dz; const o = offRoad(tile, L.px, L.pz); if (o) [L.px, L.pz] = o; tile.lights.push(L);
    }
    street.buildLights(tile, group);
  }

  // --- фонари, остановки, входы в подземные переходы, фонтаны ---
  function buildProps(tile, a, group) {
    const p = a.p, { ox, oz } = tile, by = [[], [], [], []];
    for (let i = 0; i < p.length; i += 4) if (by[p[i + 3]] && !(MOBILE && p[i + 3] === 0 && (i / 4) % 2)) by[p[i + 3]].push(i);
    const at = new Map(); by[0] = by[0].filter(i => { const q = offRoad(tile, ox + p[i] * DM, oz + p[i + 1] * DM); if (q) at.set(i, q); return q; });
    by.forEach((list, kind) => {
      if (!list.length) return;
      if (kind === 1) for (const i of list) tile.stops.push([ox + p[i] * DM, oz + p[i + 1] * DM, p[i + 2] / 10000]);
      const im = new THREE.InstancedMesh(PROP_GEO[kind], propMat, list.length);
      list.forEach((i, n) => { const [x, z] = at.get(i) || [ox + p[i] * DM, oz + p[i + 1] * DM]; quat.setFromAxisAngle(yAxis, -p[i + 2] / 10000); mtx.compose(vec.set(x, kind < 2 ? street.surface(tile, x, z) : H(x, z), z), quat, scl); im.setMatrixAt(n, mtx); });
      im.castShadow = !MOBILE; im.receiveShadow = true; group.add(im);
      if (kind === 0) for (const i of list) tile.lamps.push(at.get(i));
      if (kind === 0) { // огни фонарей
        const g = new THREE.BufferGeometry(), q = []; for (const i of list) { const [x, z] = at.get(i), r = p[i + 2] / 10000; q.push(x + Math.cos(r) * 2, street.surface(tile, x, z) + 7.8, z + Math.sin(r) * 2); }
        g.setAttribute('position', new THREE.Float32BufferAttribute(q, 3)); group.add(new THREE.Points(g, lampGlow));
      }
    });
  }

  let parking = null; // создаётся ниже, вместе с машинами, до загрузки первого квартала
  const trees = createTrees({ MOBILE, H, scene }), iron = createIron({ MOBILE });

  function buildTile(tile, data) {
    const { a, names } = data, group = new THREE.Group();
    tile.near = groundMat(paintTile(a), true); tile.green = null; tile.patch.material = tile.near;
    tile.foot = []; tile.grid = new Map(); tile.deck = []; tile.deckGrid = new Map(); tile.streets = []; tile.walks = []; tile.roadGrid = new Map(); tile.lights = []; tile.zebras = []; tile.ways = []; tile.stops = []; tile.lamps = []; tile.posts = tile.rails = null; tile.names = names;
    if (a.f_off) for (let i = 0; i < a.f_w.length; i++) { const p = []; for (let v = a.f_off[i]; v < a.f_off[i + 1]; v++) p.push([tile.ox + a.f_xy[v * 2] * DM, tile.oz + a.f_xy[v * 2 + 1] * DM]); if (p.length > 1) tile.walks.push({ p, off: 0 }); }
    if (a.b_off) buildBuildings(tile, a, group);
    if (a.r_off) buildRoads(tile, a, group);
    if (a.m) buildMarks(tile, a, group);
    if (a.l) buildLights(tile, a, group);
    if (a.p) buildProps(tile, a, group);
    parking.build(tile, a, group, landmarks.clear); street.buildSigns(tile, group, tile.stops); street.buildCurbs(tile, group); iron(tile, group);
    if (a.t_s || a.h_s) trees.build(tile, a, group, (x, z) => street.surface(tile, x, z), landmarks.clear);
    tile.group = group; scene.add(group); tile.state = 2; landmarks.build(tile, TILE, H);
  }
  function unloadTile(tile) {
    tile.patch.material = tile.far;
    if (tile.near) { tile.near.map.dispose(); tile.near.dispose(); tile.near = null; }
    if (tile.group) { scene.remove(tile.group); for (const o of [...tile.group.children]) if (o.userData.landmark) tile.group.remove(o); tile.group.traverse(o => { if (o.isInstancedMesh) o.dispose(); else if (o.geometry) o.geometry.dispose(); }); tile.group = null; }
    street.drop(tile); trees.drop(tile); houses.drop(tile); tile.foot = tile.grid = tile.deck = tile.deckGrid = tile.streets = tile.walks = tile.roadGrid = tile.railSegs = tile.lights = tile.parked = tile.lots = tile.psigns = null; tile.state = 0;
  }

  // --- подгрузка кварталов вокруг точки внимания ---
  let fetching = 0; const ready = [];
  const PACK = IDX.rect.pack || 3;
  async function getTile(key) {
    const [i, j] = key.split('_').map(Number);
    const p = await getPack('data/packs/' + Math.floor(i / PACK) + '_' + Math.floor(j / PACK) + '.json');
    return unb64(p[key]);
  }
  const tileDist = (t, x, z) => Math.hypot(Math.max(t.ox - x, 0, x - t.ox - TILE), Math.max(t.oz - z, 0, z - t.oz - TILE));
  function streamTiles(x, z, radius) {
    const want = [];
    for (const t of tiles.values()) {
      const d = tileDist(t, x, z);
      if (d <= radius && t.state === 0 && IDX.tiles[t.key]) want.push([d, t]);
      else if (d > radius + 700 && t.state === 2) unloadTile(t);
    }
    want.sort((p, q) => p[0] - q[0]);
    for (const [, t] of want) {
      if (fetching >= 4) break;
      fetching++; t.state = 1;
      getTile(t.key).then(buf => ready.push([t, decodeTile(buf)])).catch(e => { console.warn(e); t.state = 0; }).finally(() => fetching--);
    }
    if (ready.length) {
      ready.sort((p, q) => tileDist(p[0], x, z) - tileDist(q[0], x, z));
      const [t, data] = ready.shift();
      if (tileDist(t, x, z) <= radius + 700) buildTile(t, data); else t.state = 0;
    }
    $('busy').hidden = !(fetching || ready.length);
  }
  const tileAt = (x, z) => tiles.get(Math.floor((x - X0) / TILE) + '_' + Math.floor((z - Z0) / TILE));
  // --- трава вокруг игрока; настоящие картинки земли и деревья догружаются в фоне, игра их не ждёт ---
  const press = Array.from({ length: 5 }, () => new THREE.Vector3(1e6, 1e6, 0.5)); let cityGrass = null;
  const grassTiles = { at: (x, z) => tileAt(x, z) };
  async function nature() {
    try { await loadSurfaces(); } catch (e) { console.warn('поверхности', e); }
    try { await trees.load(renderer); } catch (e) { console.warn('деревья', e); }
    cityGrass = createCityGrass({ scene, H, tiles: grassTiles, MOBILE, press });
  }
  function greenery() {
    if (!cityGrass) return; const c = camera.position, on = quality.grass && mode !== 'orbit' && c.y - H(c.x, c.z) < 14;
    if (on) { press[4].set(walker.x, walker.z, 0.42); driving.V.wheels.forEach((w, i) => press[i].set(w.mx ?? 1e6, w.mz ?? 1e6, 0.4)); } cityGrass.update(c, on);
  }
  const nearTiles = (x, z, r, fn) => { const seen = new Set(); for (const dx of [-r, r]) for (const dz of [-r, r]) { const t = tileAt(x + dx, z + dz); if (t && t.state === 2 && !seen.has(t)) { seen.add(t); fn(t); } } };

  // --- столкновения, высота под машиной, название улицы ---
  const insideBuilding = (x, z) => {
    let hit = false;
    nearTiles(x, z, 60, t => {
      if (hit) return;
      const list = t.grid.get(Math.floor(x / 40) + ',' + Math.floor(z / 40)); if (!list) return;
      for (const f of list) {
        if (x < f.minx || x > f.maxx || z < f.minz || z > f.maxz) continue;
        let c = false; const r = f.ring;
        for (let i = 0, j = r.length - 1; i < r.length; j = i++) if ((r[i][1] > z) !== (r[j][1] > z) && x < (r[j][0] - r[i][0]) * (z - r[i][1]) / (r[j][1] - r[i][1]) + r[i][0]) c = !c;
        if (c) { hit = true; return; }
      }
    });
    return hit;
  };
  const groundAt = (x, z, near, up = 3) => { // up — насколько выше может быть дорога: колесо не запрыгивает на эстакаду над собой
    const h = H(x, z); let y = h, walk = h, onRoad = false, end = 1e9, endY = 0, wend = 1e9, wendY = 0;
    nearTiles(x, z, 30, t => {
      const gx = Math.floor(x / 16), gz = Math.floor(z / 16);
      for (const s of t.roadGrid.get(gx + ',' + gz) || []) {
        const dx = s[3] - s[0], dz = s[4] - s[1], kk = ((x - s[0]) * dx + (z - s[1]) * dz) / (dx * dx + dz * dz || 1), k = clamp(kk, 0, 1), beside = kk > -0.002 && kk < 1.002 && dx * dx + dz * dz > 0.01; // за концом отрезка высоту даёт следующий отрезок, иначе на подъёме выходят ступеньки
        const ry = s[2] + (s[5] - s[2]) * k; if (ry - near > up || near - ry > 3) continue; const dd = Math.hypot(s[0] + dx * k - x, s[1] + dz * k - z);
        if (dd >= s[6] + (s[10] ? 3.9 : 0)) continue;
        const cx = s[0] + dx * k, cz = s[1] + dz * k, q = dd > 0.05 ? s[6] / dd : 0, er = Math.max(ry, H(cx + (x - cx) * q, cz + (z - cz) * q) + 0.035); // край дороги: так же, как нарисовано в ribbon и buildCurbs
        if (dd < s[6]) { onRoad ||= true; const c = Math.max(ry, H(cx, cz) + 0.035), v = c + (er - c) * dd / s[6]; if (!beside) { if (dd < end) { end = dd; endY = v; } } else { onRoad = 2; if (v > y) y = v; } }
        else { const v = dd < s[6] + 0.3 ? er + 0.13 : dd < s[6] + 2.6 ? Math.max(er + 0.13, h + 0.03) : er + 0.13 + (h - er - 0.13) * (dd - s[6] - 2.6) / 1.3; if (!beside) { if (dd < wend) { wend = dd; wendY = v; } } else walk = Math.max(walk, v); } // тротуар
      }
    });
    if (onRoad === true) y = Math.max(y, endY); if (walk === h && wend < 1e9) walk = Math.max(walk, wendY);
    return onRoad ? y : Math.max(y, walk);
  };
  const streetAt = (x, z) => {
    let best = 18, name = '';
    nearTiles(x, z, 20, t => { const s = t.streets; for (let i = 0; i < s.length; i += 4) { const d = Math.hypot(s[i] - x, s[i + 1] - z); if (d < best && s[i + 2]) { best = d; name = t.names[s[i + 2] - 1]; } } });
    return name;
  };

  // --- флагшток ---
  let flag = null;
  if (IDX.flag) {
    const f = IDX.flag, y = H(f.x, f.z); flag = new THREE.Group();
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.9, 1.8, f.h, 16), new THREE.MeshStandardMaterial({ color: '#dcdfe3', roughness: 0.25, metalness: 0.85 }));
    pole.position.set(f.x, y + f.h / 2, f.z); pole.castShadow = true;
    const base = new THREE.Mesh(new THREE.CylinderGeometry(9, 11, 2.4, 24), new THREE.MeshStandardMaterial({ color: '#d8d2c4', roughness: 0.6 })); base.position.set(f.x, y + 0.6, f.z);
    const geo = new THREE.PlaneGeometry(60, 30, 30, 12).translate(30, 0, 0);
    const cloth = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ map: flagTexture(), side: THREE.DoubleSide, roughness: 0.75 }));
    cloth.position.set(f.x + 1, y + f.h - 17, f.z); cloth.castShadow = true;
    const rest = Float32Array.from(geo.attributes.position.array);
    flag.add(pole, base, cloth); scene.add(flag);
    flag.userData.wave = time => { const p = geo.attributes.position; for (let i = 0; i < p.count; i++) { const x = rest[i * 3], yy = rest[i * 3 + 1]; p.array[i * 3 + 2] = Math.sin(x * 0.12 - time * 2.4 + yy * 0.05) * (x / 60) * 3.2; p.array[i * 3 + 1] = yy - (x / 60) ** 2 * 2.5; } p.needsUpdate = true; geo.computeVertexNormals(); };
  }

  // --- обзор ---
  const controls = new MapControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.08;
  controls.maxPolarAngle = 1.48; controls.minDistance = 25; controls.maxDistance = 26000; controls.screenSpacePanning = false;
  const fp = IDX.flag || { x: 0, z: 0 };
  controls.target.set(fp.x - 150, H(fp.x - 150, fp.z + 150), fp.z + 150);
  camera.position.set(fp.x + 650, H(fp.x, fp.z) + 520, fp.z + 1050);
  let place = server.me?.save?.x != null ? server.me.save : null, net = null, voice = null, panel = null; // place — где игрок был на сервере в прошлый раз
  const home = place || homePoint(); // город открывается там, где герой живёт
  if (home) { controls.target.set(home.x, H(home.x, home.z), home.z); camera.position.set(home.x + 160, H(home.x, home.z) + 190, home.z + 260); }
  if (saved?.cam?.length === 6) { camera.position.fromArray(saved.cam, 0); controls.target.fromArray(saved.cam, 3); }
  controls.update();

  let fly = null, mode = 'orbit', snapCam = false;
  function flyTo(p, dist) {
    setMode('orbit');
    const tgt = new THREE.Vector3(p.x, H(p.x, p.z) + 10, p.z), dir = camera.position.clone().sub(controls.target); dir.y = 0; dir.normalize();
    const d = dist || 320, pos = tgt.clone().addScaledVector(dir, d * 0.85); pos.y = tgt.y + d * 0.5;
    fly = { t: 0, p0: camera.position.clone(), t0: controls.target.clone(), p1: pos, t1: tgt };
  }

  // --- машина ---
  const car = buildCar(carModels); car.visible = false; scene.add(car);
  const st = { x: 0, z: 0, yaw: 0, v: 0, y: 0, ok: false };
  const keys = { up: false, down: false, left: false, right: false };
  function spawn(at, any) { // на ближайшую улицу к точке, на которую смотрим
    let bd = Infinity, bx = at.x, bz = at.z, yaw = 0; const all = [], solid = net ? net.solids() : []; // в сетевой игре рядом появляются разные люди: каждому своё место у дороги
    for (const t of tiles.values()) if (t.state === 2) { const s = t.streets; for (let i = 0; i + 4 < s.length; i += 4) {
      if (s[i + 3] > (any ? 5 : 4)) continue;
      const d = Math.hypot(s[i] - at.x, s[i + 1] - at.z) + (s[i + 3] > 3 && !any ? 40 : 0); // при прочих равных — на улицу покрупнее
      const dx = s[i + 4] - s[i], dz = s[i + 5] - s[i + 1], l = Math.hypot(dx, dz);
      if (net && d < 160 && l > 0.5 && l < 12) all.push([d, s[i], s[i + 1], Math.atan2(-dx, -dz)]); if (d < bd && l > 0.5 && l < 12) { bd = d; bx = s[i]; bz = s[i + 1]; yaw = Math.atan2(-dx, -dz); }
    } }
    if (net) { const free = []; for (const c of all.sort((a, b) => a[0] - b[0])) if (free.length < 8 && !free.some(f => Math.hypot(f[1] - c[1], f[2] - c[2]) < 9) && !solid.some(o => Math.hypot(o.x - c[1], o.z - c[2]) < 10)) free.push(c); const c = free[any === true && st.ok ? 0 : net.id % Math.max(1, free.length)]; if (c) [, bx, bz, yaw] = c; }
    { // машина ждёт у правого края дороги, а не посреди неё
      let half = 0, y = H(bx, bz); nearTiles(bx, bz, 4, t => { for (const s of t.roadGrid?.get(Math.floor(bx / 16) + ',' + Math.floor(bz / 16)) || []) { const dx = s[3] - s[0], dz = s[4] - s[1], l = Math.hypot(dx, dz) || 1, k = clamp(((bx - s[0]) * dx + (bz - s[1]) * dz) / (l * l), 0, 1); if (Math.hypot(s[0] + dx * k - bx, s[1] + dz * k - bz) < 0.6 && Math.abs(-dx / l * Math.sin(yaw) - dz / l * Math.cos(yaw)) > 0.9 && s[6] > half) half = s[6]; } });
      const side = Math.max(0, half - 1.3), nx = bx + Math.cos(yaw) * side, nz = bz - Math.sin(yaw) * side; if (side && !insideBuilding(nx, nz)) { bx = nx; bz = nz; } Object.assign(st, { x: bx, z: bz, v: 0, yaw, ok: true, y }); }
  }
  // --- герой пешком и прохожие ---
  const walker = { x: 0, z: 0, y: 0, yaw: 0, v: 0, ok: false }, view = { yaw: 0, pitch: 0.16, dist: 4.4, idle: 0 }, stick = { x: 0, y: 0 };
  let hero = null, heroDone = false;
  createPerson(getProfile()?.look || 'hero').catch(() => createPerson('hero')).then(h => { hero = h; h.mesh.visible = mode === 'walk'; scene.add(h.mesh); h.play('idle'); }).catch(e => console.warn('герой', e)).finally(() => { heroDone = true; });
  const walksNear = (x, z, r) => { const out = []; nearTiles(x, z, r, t => { for (const w of t.walks) { w.box ??= w.p.reduce((b, q) => [Math.min(b[0], q[0]), Math.max(b[1], q[0]), Math.min(b[2], q[1]), Math.max(b[3], q[1])], [1e9, -1e9, 1e9, -1e9]); if (w.box[0] < x + r && w.box[1] > x - r && w.box[2] < z + r && w.box[3] > z - r) out.push(w); } }); return out; };
  const crowd = createCrowd({ scene, H: (x, z) => groundAt(x, z, H(x, z)), blocked: insideBuilding, walksNear, max: MOBILE ? 14 : 26, radius: MOBILE ? 75 : 95, events: { scare: o => life?.events.scare(o), hit: o => life?.events.hit(o), crossed: o => life?.events.crossed(o) } });
  let life = null, now = 0;
  parking = createParking({ H, models: carModels, nearTiles, MOBILE });
  const sound = createSound(), traffic = createTraffic({ scene, parking, models: carModels, nearTiles, signal, crowd, others: () => net ? net.solids() : [], max: MOBILE ? 12 : 26, radius: MOBILE ? 170 : 240, limitAt: (x, z) => life.limitAt(x, z), horn: d => sound.horn(d) });
  const busyAt = h => h < 5 ? 0.15 : h < 7 ? 0.45 : h < 10 ? 1 : h < 16 ? 0.75 : h < 20 ? 1 : h < 23 ? 0.5 : 0.25; // как заняты улицы по часам
  const rooms = createRooms({ camera, view, keys, stick, mobile: MOBILE, env: scene.environment }), ROOM = { home: 'Дома', cafe: 'Кафе', hospital: 'Больница' };
  function enterRoom(kind, opts) { if (!hero) return; walker.v = 0; walker.ok = true; if (mode !== 'room') setMode('room'); rooms.enter(kind, hero, opts); rooms.light(life.hour()); }
  const carDist = () => Math.hypot(st.x - walker.x, st.z - walker.z);
  function stepOut() { // выйти: слева от водителя, а если там стена — справа
    const fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw);
    let side = 1;
    for (const s of [1.6, -1.6, 0]) { side = Math.sign(s); walker.x = st.x + fz * s - (s ? 0 : fx * 3.2); walker.z = st.z - fx * s - (s ? 0 : fz * 3.2); if (!insideBuilding(walker.x, walker.z)) break; }
    Object.assign(walker, { y: st.y, yaw: st.yaw, v: 0, ok: true }); st.v = 0; life?.left();
    view.yaw = st.yaw - side * 0.6; view.pitch = 0.16; view.idle = 0; // чтобы машина не закрывала героя
  }
  function useCar() {
    if (net?.ride) return net.leaveSeat();
    if (mode === 'drive') { if (Math.abs(st.v) > 2) return toast('Сначала остановитесь', true); stepOut(); setMode('walk'); }
    else if (mode === 'walk') { if (carDist() < 4.5) { if (life.maySit()) setMode('drive'); } else if (net?.nearCar(walker.x, walker.z, 4)) { net.tx({ t: 'ask', id: net.nearCar(walker.x, walker.z, 4).id }); toast('Спросили водителя. Ждём ответа'); } else toast('Машина далеко: ' + fmtDist(carDist()), true); }
  }
  const keyMap = { ArrowUp: 'up', KeyW: 'up', ArrowDown: 'down', KeyS: 'down', ArrowLeft: 'left', KeyA: 'left', ArrowRight: 'right', KeyD: 'right' };
  addEventListener('keydown', e => { if (mode === 'orbit' || e.target.tagName === 'INPUT') return;
    if (keyMap[e.code]) { keys[keyMap[e.code]] = true; e.preventDefault(); }
    else if (e.code === 'KeyF' && !e.repeat) useCar(); else if (e.code === 'Space' && mode === 'walk') { e.preventDefault(); jump(); }
    keys.run = e.shiftKey;
  });
  addEventListener('keyup', e => { if (keyMap[e.code]) keys[keyMap[e.code]] = false; keys.run = e.shiftKey; });
  addEventListener('blur', () => { for (const k in keys) keys[k] = false; });
  for (const b of document.querySelectorAll('.pad button')) {
    const k = b.dataset.k, off = () => { keys[k] = false; b.classList.remove('on'); };
    b.addEventListener('pointerdown', e => { e.preventDefault(); keys[k] = true; b.classList.add('on'); b.setPointerCapture?.(e.pointerId); });
    b.addEventListener('pointerup', off); b.addEventListener('pointercancel', off); b.addEventListener('lostpointercapture', off);
  }
  if (MOBILE) document.body.classList.add('touch');

  function jump() { if (mode === 'walk' && !net?.ride && !walker.jy && life.canRun()) { walker.vy = 3.3; walker.jy = 0.001; life.S.energy = Math.max(0, life.S.energy - 0.3); } }
  $('btnJump').addEventListener('pointerdown', e => { e.preventDefault(); jump(); });
  $('btnCar').onclick = useCar;
  $('btnHorn').onclick = () => sound.horn(0);
  { // джойстик: слегка — шаг, до края — бег
    const el = $('stick'), knob = el.firstElementChild; let id = null;
    const move = e => { const r = el.getBoundingClientRect(), R = r.width / 2; let x = (e.clientX - r.left - R) / R, y = (e.clientY - r.top - R) / R; const l = Math.hypot(x, y); if (l > 1) { x /= l; y /= l; } stick.x = x; stick.y = y; knob.style.transform = `translate(${x * R * 0.6}px,${y * R * 0.6}px)`; };
    const end = e => { if (e.pointerId !== id) return; id = null; stick.x = stick.y = 0; knob.style.transform = ''; };
    el.addEventListener('pointerdown', e => { e.preventDefault(); id = e.pointerId; el.setPointerCapture?.(id); move(e); });
    el.addEventListener('pointermove', e => { if (e.pointerId === id) move(e); });
    el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end); el.addEventListener('lostpointercapture', end);
  }
  { // осмотреться: вести пальцем или мышью по экрану
    const el = renderer.domElement; let id = null, px = 0, py = 0;
    el.addEventListener('pointerdown', e => { if ((mode === 'walk' || mode === 'room') && id === null) { id = e.pointerId; px = e.clientX; py = e.clientY; } });
    addEventListener('pointermove', e => { if (e.pointerId !== id) return; view.yaw -= (e.clientX - px) * 0.0055; view.pitch = clamp(view.pitch + (e.clientY - py) * 0.004, -0.25, 1.1); view.idle = 0; px = e.clientX; py = e.clientY; });
    const end = e => { if (e.pointerId === id) id = null; }; addEventListener('pointerup', end); addEventListener('pointercancel', end);
    el.addEventListener('wheel', e => { if (mode === 'walk' || mode === 'room') view.dist = clamp(view.dist + e.deltaY * 0.004, 2, 9); }, { passive: true });
  }

  let lastPlay = 'walk';
  const playing = () => mode !== 'orbit', me = () => mode === 'walk' || mode === 'room' ? walker : st;
  function setMode(m) { // orbit — карта, drive — за рулём, walk — пешком, room — в помещении, play — вернуться в игру
    if (m === 'play') {
      const at = lastPlay === 'walk' && walker.ok ? walker : st;
      // в сетевой игре карта не переносит героя
      if (!st.ok || !net && Math.hypot(at.x - controls.target.x, at.z - controls.target.z) > 500) { spawn(controls.target, home && Math.hypot(home.x - controls.target.x, home.z - controls.target.z) < 30); stepOut(); if (place) { const p = place; place = null; if (p.car && !insideBuilding(p.car.x, p.car.z)) Object.assign(st, { x: p.car.x, y: p.car.y, z: p.car.z, yaw: p.car.yaw, v: 0 }); if (!insideBuilding(p.x, p.z)) Object.assign(walker, { x: p.x, z: p.z, y: groundAt(p.x, p.z, H(p.x, p.z)), yaw: p.yaw }); view.yaw = walker.yaw; } m = 'walk'; crowd.clear(); } else m = lastPlay;
      if (!hero) m = 'drive';
    }
    const from = mode; mode = m; if (m !== 'orbit') lastPlay = m === 'room' ? 'walk' : m;
    if (from === 'room' && m !== 'room') { rooms.leave(); scene.add(hero.mesh); snapCam = true; view.dist = 4.4; view.pitch = 0.16; life.leftRoom(); }
    renderer.clippingPlanes = m === 'room' ? rooms.planes : [];
    for (const k in keys) keys[k] = false;
    if (from === 'drive' && m !== 'drive') driving.leave();
    for (const c of ['drive', 'walk', 'room']) document.body.classList.toggle(c, m === c);
    document.body.classList.toggle('play', m !== 'orbit');
    $('btnOrbit').setAttribute('aria-pressed', m === 'orbit'); $('btnDrive').setAttribute('aria-pressed', m !== 'orbit');
    controls.enabled = m === 'orbit'; car.visible = st.ok && m !== 'orbit'; if (hero) hero.mesh.visible = m === 'walk';
    scene.fog.near = m !== 'orbit' ? 600 : 1500; scene.fog.far = m !== 'orbit' ? 16000 : 32000;
    camera.near = m === 'walk' || m === 'room' ? 0.2 : 1; camera.updateProjectionMatrix(); 
    [sun.shadow.bias, sun.shadow.normalBias] = m === 'walk' ? [-0.00003, 0.08] : m === 'drive' ? [-0.00004, 0.1] : [-0.0004, 0.8]; // вблизи — чёткие тени людей
    if (m !== 'orbit') { fly = null; snapCam = from === 'orbit'; placeCar(1); togglePlaces(false); if (m === 'drive' && from !== 'drive') driving.enter(); }
    else { crowd.clear(); traffic.clear(); const p = lastPlay === 'walk' ? walker : st, fx = -Math.sin(p.yaw), fz = -Math.cos(p.yaw); controls.target.set(p.x, p.y, p.z); camera.position.set(p.x - fx * 260, p.y + 200, p.z - fz * 260); }
  }
  $('btnMenu').onclick = () => { const open = $('tools').classList.toggle('open'); $('btnMenu').setAttribute('aria-expanded', open); };
  $('tools').addEventListener('click', e => { if (!e.target.closest('#btnMenu')) { $('tools').classList.remove('open'); $('btnMenu').setAttribute('aria-expanded', false); } });
  $('credits').onclick = () => $('credits').classList.toggle('open');
  $('btnOrbit').onclick = () => { if (mode !== 'orbit') setMode('orbit'); };
  $('btnDrive').onclick = () => { if (mode === 'orbit') setMode('play'); checkTurn(); };

  // --- места: поиск, категории, подписи ---
  for (let i = pois.length - 1; i >= 0; i--) if (pois[i].n === 'Republic of Tajikistan') pois.splice(i, 1); // ошибка в данных, не место
  for (const p of pois) { p.rx ??= p.x; p.rz ??= p.z; }
  let cat = -1;
  const focus = () => playing() ? me() : controls.target;
  const fmtDist = d => d < 1000 ? Math.round(d / 10) * 10 + ' м' : (d / 1000).toFixed(1) + ' км';
  function listPlaces() {
    const q = $('search').value.trim().toLowerCase(), f = focus();
    const found = pois.filter(p => (cat < 0 || p.c === cat) && (!q || p.n.toLowerCase().includes(q)))
      .map(p => [Math.hypot(p.x - f.x, p.z - f.z), p]).sort((a, b) => a[0] - b[0]).slice(0, 60);
    $('placeList').innerHTML = '';
    if (!found.length) { const d = document.createElement('p'); d.className = 'empty'; d.textContent = 'Ничего не нашлось. Попробуйте другое слово или категорию.'; $('placeList').appendChild(d); }
    for (const [d, p] of found) {
      const b = document.createElement('button'), name = document.createElement('span'), meta = document.createElement('small');
      name.textContent = p.n; meta.textContent = CATS[p.c] + ' · ' + fmtDist(d);
      b.append(name, meta);
      b.onclick = () => { if (playing()) setDestination(p); else flyTo(p, p.h ? Math.max(260, p.h * 5) : 300); togglePlaces(false); };
      $('placeList').appendChild(b);
    }
  }
  {
    const pick = (c, el) => { cat = c; for (const b of $('chips').children) b.setAttribute('aria-pressed', b === el); listPlaces(); };
    const chip = (label, c, on) => { const b = document.createElement('button'); b.textContent = label; b.setAttribute('aria-pressed', on); b.onclick = () => pick(c, b); $('chips').appendChild(b); };
    chip('Все', -1, true);
    [1, 2, 3, 6, 4, 5, 10, 12, 0, 11, 9, 7, 8].forEach(c => chip(CATS[c], c, false));
  }
  $('search').addEventListener('input', listPlaces);
  function togglePlaces(force) { const open = force ?? !$('places').classList.contains('open'); $('places').classList.toggle('open', open); $('btnPlaces').setAttribute('aria-expanded', open); if (open) listPlaces(); }
  $('btnPlaces').onclick = () => togglePlaces();

  const LABELS = MOBILE ? 12 : 22, labelEls = [];
  for (let i = 0; i < LABELS; i++) {
    const el = document.createElement('div'); el.className = 'label'; el.style.display = 'none'; document.body.appendChild(el);
    const L = { el, p: null, y: 0 }; labelEls.push(L);
    el.addEventListener('click', () => { if (L.p && mode === 'orbit') flyTo(L.p, L.p.h ? Math.max(260, L.p.h * 5) : 260); });
  }
  function pickLabels() {
    const f = focus(), far = mode === 'walk' ? 220 : mode === 'drive' ? 450 : clamp(camera.position.distanceTo(controls.target) * 0.9, 350, 9000);
    const set = pois.map(p => [Math.hypot(p.x - f.x, p.z - f.z) * (p.c === 0 ? 0.25 : p.c === 1 ? 0.6 : 1), p])
      .filter(e => e[0] < far && (far < 2500 || e[1].c <= 1 || e[1].c === 10)).sort((a, b) => a[0] - b[0]).slice(0, MOBILE && playing() ? 4 : LABELS).map(e => e[1]);
    labelEls.forEach((L, i) => {
      L.p = set[i] || null;
      if (L.p) { L.el.textContent = L.p.n; L.el.dataset.c = L.p.c; L.y = H(L.p.x, L.p.z) + (L.p.h || 22) + 8; } else L.el.style.display = 'none';
    });
  }

  // --- такси: заказ, точка назначения, маяк ---
  const beacon = new THREE.Mesh(new THREE.CylinderGeometry(5, 5, 90, 20, 1, true), new THREE.MeshBasicMaterial({ color: '#ffd21f', transparent: true, opacity: 0.38, depthWrite: false, side: THREE.DoubleSide }));
  beacon.visible = false; scene.add(beacon);
  const job = { stage: 0, target: null, from: null, rides: 0, label: '', done: null };
  let toastTimer = 0;
  function toast(text, bad) { const t = $('toast'); t.textContent = text; t.classList.toggle('bad', !!bad); t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, 3800); }
  function setTarget(p) { job.target = p; beacon.visible = !!p; if (p) beacon.position.set(p.rx, H(p.rx, p.rz) + 45, p.rz); $('dot').hidden = !p; }
  function setDestination(p) { if (life.W.step) return toast('Сначала закончите задание или отмените его', true); dropRider(); job.done = null; life.cancelled(); job.stage = 3; setTarget(p); toast('Точка назначения: ' + p.n); }
  function randomPoi(x, z, dmin, dmax, cats) {
    const c = pois.filter(p => { const d = Math.hypot(p.rx - x, p.rz - z); return d > dmin && d < dmax && (!cats || cats.includes(p.c)); });
    return c.length ? c[(Math.random() * c.length) | 0] : null;
  }
  // пассажир: ждёт на тротуаре, садится, а в конце поездки выходит и уходит
  const rider = { m: null, s: '', x: 0, z: 0, yaw: 0, t: 0 };
  function callRider(id) { rider.s = 'soon'; rider.m?.dispose(); rider.m = null; createPerson(id).then(m => { m.mesh.visible = false; scene.add(m.mesh); rider.m = m; }).catch(e => console.warn('пассажир', e)); }
  function dropRider() { if (rider.s !== 'ride' && rider.m) rider.m.mesh.visible = false; rider.s = ''; }
  function moveRider(dt) {
    const m = rider.m, r = rider; if (!m || !r.s || r.s === 'ride') return;
    if (r.s === 'soon') {
      if (!job.from || Math.hypot(job.from.rx - st.x, job.from.rz - st.z) > 220) return;
      const at = crowd.walkSpot(job.from.rx, job.from.rz, 25) || [job.from.rx + 3, job.from.rz + 3];
      r.x = at[0]; r.z = at[1]; r.s = 'wait'; m.mesh.visible = true; m.play('idle', 0, 0);
    }
    const dx = st.x - r.x, dz = st.z - r.z, d = Math.hypot(dx, dz), to = Math.atan2(-dx, -dz);
    let v = 0;
    if (r.s === 'wait') { if (d < 40) r.yaw = turn(r.yaw, to, Math.min(1, dt * 4)); }
    else if (r.s === 'board') {
      r.yaw = turn(r.yaw, to, Math.min(1, dt * 8));
      if (d > 30) { r.s = 'wait'; m.play('idle'); }
      else if (d > 2.1) { v = d > 6 ? 3.2 : 1.6; m.play(v > 2 ? 'run' : 'walk', v); }
      else { r.s = 'ride'; m.mesh.visible = false; boarded(); return; }
    } else if (r.s === 'leave') { v = 1.4; r.t -= dt; if (r.t <= 0) { r.s = ''; m.mesh.visible = false; return; } }
    const nx = r.x - Math.sin(r.yaw) * v * dt, nz = r.z - Math.cos(r.yaw) * v * dt;
    if (v && r.s === 'leave' && insideBuilding(nx, nz)) r.yaw += 2.2 * dt; else { r.x = nx; r.z = nz; }
    m.mesh.position.set(r.x, groundAt(r.x, r.z, H(r.x, r.z)) + 0.02, r.z); m.mesh.rotation.y = r.yaw; m.update(dt);
  }
  const finishStop = () => { const f = job.done; job.stage = 0; job.done = null; setTarget(null); f?.(); };
  const boarded = finishStop;
  function pickup(p, id, label, done) { dropRider(); Object.assign(job, { stage: 1, label, done, from: p }); setTarget(p); callRider(id); }
  function dropoff(p, label, done) { Object.assign(job, { stage: 2, label, done }); setTarget(p); }
  function alight() { // пассажир выходит справа и идёт по своим делам
    if (rider.s !== 'ride' || !rider.m) return; const fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw);
    Object.assign(rider, { s: 'leave', t: 9, x: st.x - fz * 1.7, z: st.z + fx * 1.7, yaw: st.yaw - Math.PI / 2 - 0.4 }); rider.m.mesh.visible = true; rider.m.play('walk', 1.4, 0);
  }
  // человек и машина у места работы: клиент, свидетель, покупатель
  const npc = { m: null, id: '', at: null }, prop = { g: null, on: false };
  function person(id, p, keep) { if (npc.id === id && npc.at && (keep || npc.at.p === p)) return; npc.id = id; npc.at = null; npc.m?.dispose(); npc.m = null; createPerson(id).then(m => { if (npc.id !== id) return m.dispose(); const me0 = me(), s = keep ? [me0.x - Math.sin(me0.yaw) * 2.4, me0.z - Math.cos(me0.yaw) * 2.4] : crowd.walkSpot(p.rx, p.rz, 18) || [p.rx + 2.5, p.rz + 2.5]; if (insideBuilding(s[0], s[1])) { s[0] = p.rx + 1.5; s[1] = p.rz + 1.5; } npc.at = { x: s[0], z: s[1], p, t: 0 }; m.mesh.position.set(s[0], groundAt(s[0], s[1], H(s[0], s[1])) + 0.02, s[1]); m.play('idle', 0, 0); scene.add(m.mesh); npc.m = m; }).catch(e => console.warn('человек', e)); }
  function moveNpc(dt) { const m = npc.m; if (!m) return; const p = me(), dx = p.x - m.mesh.position.x, dz = p.z - m.mesh.position.z, d = Math.hypot(dx, dz); m.mesh.visible = mode !== 'orbit' && mode !== 'room' && d < 160; if (d > 160) { if (!life.W.step?.npc) { m.dispose(); npc.m = null; npc.id = ''; } return; } if (d < 25) m.mesh.rotation.y = turn(m.mesh.rotation.y, Math.atan2(-dx, -dz), Math.min(1, dt * 4)); m.update(dt); }
  function showProp(on, p) { // машина клиента: стоит рядом, пока идёт работа
    if (!on) { if (prop.g) prop.g.visible = false; prop.on = false; return; } if (prop.on) return; prop.on = true; const kinds = ['classic', 'hatch', 'sedan'], k = kinds[(Math.random() * kinds.length) | 0], K = carModels.kinds[k], w = K.info.wheel, u = new THREE.Group(), body = carBatch(K.body, carModels.mat, 1), wh = carBatch(carModels.wheels[w] || K[w], carModels.mat, K.info.wheels.length * 2); prop.g?.removeFromParent();
    body.setMatrixAt(0, new THREE.Matrix4()); body.setColorAt(0, new THREE.Color(['#8f1f1c', '#e6e3da', '#2c4a63', '#38533b'][(Math.random() * 4) | 0])); let j = 0; eachWheel(K.info, 0, 0, m => wh.setMatrixAt(j++, m)); for (let i = 0; i < j; i++) wh.setColorAt(i, new THREE.Color('#fff')); u.add(body, wh);
    const at = me(); let x = p.rx, z = p.rz; for (let i = 0; i < 12; i++) { const a = i * 0.52 + at.yaw, X = at.x - Math.sin(a) * 5.5, Z = at.z - Math.cos(a) * 5.5; if (!insideBuilding(X, Z) && Math.hypot(X - st.x, Z - st.z) > 5) { x = X; z = Z; break; } } u.position.set(x, groundAt(x, z, H(x, z)), z); u.rotation.y = Math.random() * 6.28; scene.add(u); prop.g = u;
  }
  // задание «доехать или дойти»: курьер, экзамен
  function mission(label, p, done, by = '') { dropRider(); Object.assign(job, { stage: 4, label, done, by }); setTarget(p); }
  function cancelJob() { const was = job.stage === 4; job.stage = 0; job.done = null; setTarget(null); dropRider(); life.cancelled(); return was; }
  $('btnOrder').onclick = async () => { if (!life.W.step && (job.stage === 0 || job.stage === 3)) return life.W.start(); if (life.W.step && !life.W.open && job.stage === 0) return life.W.next(); if (await life.W.cancel()) return; toast(cancelJob() ? 'Задание отменено' : 'Маршрут убран'); };
  function updateJob() {
    document.body.classList.toggle('work', job.stage !== 0);
    const t = job.target, busy = job.stage === 1 || job.stage === 2 || job.stage === 4;
    $('btnOrder').textContent = busy ? (MOBILE ? '✕' : 'Отменить') : life.W.step ? 'К заданию' : 'Работа'; $('btnOrder').ariaLabel = busy ? 'Отменить задание' : 'Работа'; $('btnOrder').classList.toggle('x', busy);
    { const e = life.E.S; $('stats').textContent = `${e.money.toLocaleString('ru-RU')} сомони · ур. ${e.level}`; }
    $('taxi').classList.toggle('busy', !!t);
    if (!t) { $('job').textContent = 'Свободен'; $('jobName').textContent = 'Нажмите «Работа» или выберите место'; if (life.W.step) { $('job').textContent = life.E.S.task.title; $('jobName').textContent = life.E.S.task.who; } $('arrow').hidden = true; return; }
    const at = me(), dx = t.rx - at.x, dz = t.rz - at.z, d = Math.hypot(dx, dz);
    $('arrow').hidden = false; $('arrow').style.transform = `rotate(${Math.atan2(dx, -dz) + (mode !== 'drive' ? view.yaw : st.yaw)}rad)`;
    $('job').textContent = (job.stage && job.stage !== 3 ? (typeof job.label === 'function' ? job.label() : job.label) : mode !== 'drive' ? 'Идём' : 'Едем') + ' · ' + fmtDist(d); $('jobName').textContent = t.n;
    if (job.stage === 4 && job.done && (mode !== 'drive' ? d < 16 && job.by !== 'drive' : d < 18 && Math.abs(st.v) < 1.5)) return finishStop();
    if (d < 16 && mode !== 'drive' && job.stage === 3) { job.stage = 0; setTarget(null); toast('Вы на месте: ' + t.n); }
    if (d < 18 && mode === 'drive' && Math.abs(st.v) < 1.5) {
      if (job.stage === 1) { if (rider.s === 'wait') { rider.s = 'board'; toast('Пассажир идёт к машине'); } }
      else if (job.stage === 2) {
        finishStop();
      } else if (job.stage === 3) { job.stage = 0; setTarget(null); toast('Вы на месте: ' + t.n); }
    }
  }
  function checkRedLight(t, fx, fz) {
    if (st.v < 2.5) return;
    nearTiles(st.x, st.z, 20, tile => {
      for (const L of tile.lights) {
        if (t - L.t < 8 || Math.hypot(L.x - st.x, L.z - st.z) > L.len / 2 + 2) continue;
        if (fx * Math.cos(L.hd) + fz * Math.sin(L.hd) < 0.7) continue;
        L.t = t; if (signal(L, t) === 0) { street.flash(L.cam); life.violate('red', 'Зафиксировано камерой на светофоре'); }
      }
    });
  }

  function checkRadar(t, fx, fz) { // камера скорости: снимает тех, кто едет быстрее разрешённого
    if (st.v < 5) return;
    nearTiles(st.x, st.z, 30, tile => { for (const C of tile.cams || []) {
      const dx = st.x - C.x, dz = st.z - C.z, cx = Math.cos(C.hd), cz = Math.sin(C.hd);
      if (t - C.t < 6 || Math.abs(dx * cx + dz * cz) > 2.5 + st.v * 0.04 || Math.abs(-dx * cz + dz * cx) > C.half + 1 || fx * cx + fz * cz < 0.7) continue;
      C.t = t; if (life.radar()) street.flash(C.cam);
    } });
  }
  // --- езда: физика, камера, приборы (drive/) ---
  const driving = createDriving({ st, car, models: carModels, keys, sound, toast, MOBILE, el: renderer.domElement, camera, groundAt, nearTiles, traffic, bounds: [X0, X1, Z0, Z1], active: () => mode === 'drive',
    power: () => life.power(), fuel: () => life.fuel, condition: () => life.part('body'), part: k => life.part(k), garage: () => life.W.garage(), pickCar: id => life.W.choose(id), hour: () => life.hour(), limit: () => +$('limit').textContent || 60, out: () => useCar(), light: () => { const u = car.userData; if (u.cur.hero && u.on && !u.high) { u.high = true; return; } u.high = false; life.light(); }, inspect: openInspect, onCar: v => life.bump(v), onWall: v => life.crash(v) });
  // --- осмотр машины: своя студия, город в это время стоит ---
  const inspect = createInspect({ renderer, models: carModels, sound, mobile: MOBILE, toast, ...car.userData.plateSet });
  function openInspect(m) { const u = car.userData, mine = u.kind === 'vaz2106'; inspect.start('vaz2106', mine ? u.cur.paint : undefined, m); $('tools').classList.remove('open'); } inspect.onClose = () => clock.getDelta();
  $('btnInspect').onclick = () => openInspect();
  let carReady = false, carGiven = '';
  // --- жизнь: время, силы, деньги, права, штрафы (life.js) ---
  life = createLife({ $, st, walker, pois, crowd, toast, setDestination, mission, pickup, dropoff, alight, person, prop: showProp, clear: () => { job.stage = 0; job.done = null; setTarget(null); dropRider(); }, carFar: () => st.ok ? carDist() : 1e9, cancel: cancelJob, randomPoi, nearTiles, signal, pedGreen, streetAt, me, mode: () => mode, time: () => now, riding: () => !!net?.ride, serverNow: () => net?.state === 'on' ? net.now() : Date.now() + server.skew,
    limits: Promise.resolve(LIMITS), carsNear: (x, z, r) => traffic.moving(x, z, r), sit: () => { if (mode === 'walk') useCar(); }, setLamps: on => { const u = car.userData; u.on = on; },
    bringCar: () => { if (mode === 'drive') return; spawn(walker, true); placeCar(1); }, teleport: p => { if (mode === 'drive') stepOut(); setMode('walk'); Object.assign(walker, { x: p.rx + 2, z: p.rz + 2, y: H(p.rx, p.rz), v: 0 }); crowd.clear(); traffic.clear(); snapCam = true; },
    rooms, enterRoom, leaveRoom: () => { if (mode === 'room') setMode('walk'); },
    sound, setCar: c => { if (!carReady) { carReady = true; driving.init(c); } else if (JSON.stringify(c) !== carGiven) driving.own(c); carGiven = JSON.stringify(c); }, busy: () => job.stage !== 0 || mode === 'orbit', target: () => job.target, stage: () => job.stage,
    stopNear: (x, z, r) => { let hit = false; nearTiles(x, z, r, t => { for (const s of t.stops) if (Math.hypot(s[0] - x, s[1] - z) < r) hit = true; }); return hit; } });

  // --- другие игроки: связь, голос, кнопки (net/) ---
  const honk = sound.horn; sound.horn = d => { honk(d); if (!d) net?.horn(); };
  if (server.on) {
    const u = car.userData, look = new THREE.Vector3(), hush = () => mode === 'orbit' || inspect.open || !!$('intro');
    net = createNet({ scene, camera, models: carModels, plate: PLATE, plateMat: u.plateSet.plateMat, walker, st, toast, mode: () => mode, hidden: hush, ready: () => started && mode !== 'orbit', ground: (x, z, y) => groundAt(x, z, y || H(x, z)), hour: () => life.hour(), dark: () => lampGlow.opacity, horn: honk,
      land(p) { if (p.x !== undefined) Object.assign(walker, { x: p.x, z: p.z, y: groundAt(p.x, p.z, H(p.x, p.z)), v: 0 }); if (hero) hero.mesh.visible = mode === 'walk'; snapCam = true; },
      carRow() { if (!st.ok) return null; const T = driving.V.st, t = driving.hud.out.turn, r2 = v => Math.round(v * 100) / 100, at = mode === 'drive', c = u.cur, bits = (...n) => n.reduce((a, k, i) => a | (c.hero && c.get(k) > 0.3 ? 1 << i : 0), 0);
        return [driving.kind, u.taxi ? '' : life.W.vehicle()?.color || (c.hero ? c.paint : '#8a8f94'), u.plateSet.plateNo, r2(st.x), r2(st.y), r2(st.z), Math.round(Math.atan2(Math.sin(st.yaw), Math.cos(st.yaw)) * 1000) / 1000, at ? r2(st.v) : 0, at ? r2(T.steer) : 0, (u.on ? 1 : 0) | (u.on && u.high ? 2 : 0) | (at && driving.V.input.brake > 0.05 ? 4 : 0) | (at && t < 0 ? 8 : 0) | (at && t > 0 ? 16 : 0) | (at && T.on && T.gear < 0 ? 64 : 0), (net.windows ? 3 : 0) | bits('winFL', 'winFR', 'winRL', 'winRR'), bits('doorFL', 'doorFR', 'doorRL', 'doorRR')]; },
      on(k, d) { voice?.on[k]?.(d); panel?.on[k]?.(d); if (k === 'ride') { document.body.classList.toggle('ride', !!d); if (d && mode === 'room') setMode('walk'); if (hero) hero.mesh.visible = !d && mode === 'walk'; view.dist = d ? 6.5 : 4.4; snapCam = true; } } });
    voice = createVoice({ N: net, toast, me: () => { const r = net.ride && net.carOf(net.ride.car); return { ...(r || (mode === 'drive' ? st : walker)), car: mode === 'drive' || !!r, win: r ? !!r.info?.w : net.windows }; }, look: () => camera.getWorldDirection(look), changed: () => panel?.draw() });
    panel = createPanel({ N: net, V: voice, E: life.E, toast, mode: () => mode, sound, hidden: hush, windows: v => { const c = u.cur; if (c.hero) { c.set('winFL', v ? 1 : 0); c.set('winFR', v ? 1 : 0); } } });
    net.open();
  }
  function ridePass(dt) { // пассажир: камера следует за чужой машиной
    const c = net.carOf(net.ride.car); if (hero) hero.mesh.visible = false; if (!c) return; Object.assign(walker, { x: c.x, z: c.z, y: c.y, yaw: c.yaw, v: 0, jy: 0 }); view.idle += dt; if (Math.abs(c.v) > 1 && view.idle > 1.6) view.yaw = turn(view.yaw, c.yaw, Math.min(1, dt * 2));
    const cp = Math.cos(view.pitch), d = view.dist, bx = Math.sin(view.yaw), bz = Math.cos(view.yaw); camGoal.set(c.x + bx * cp * d, c.y + 1.5 + Math.sin(view.pitch) * d, c.z + bz * cp * d); camGoal.y = Math.max(camGoal.y, H(camGoal.x, camGoal.z) + 0.35); look.set(c.x, c.y + 1.1, c.z); if (snapCam) { camera.position.copy(camGoal); snapCam = false; } else camera.position.lerp(camGoal, 1 - Math.exp(-dt * 12)); camera.lookAt(look);
    $('btnCar').hidden = Math.abs(c.v) > 1.5; $('btnCar').textContent = MOBILE ? 'Выйти' : 'Выйти из машины · F';
  }

  // --- мини-карта ---
  const MAP = MOBILE ? 84 : 168, MSCALE = MAP / 2600; // в окне 2,6 км
  $('mapImg').src = overviewImg.src; $('mapImg').style.width = W * MSCALE + 'px'; $('mapImg').style.height = D * MSCALE + 'px';
  $('minimap').style.width = $('minimap').style.height = MAP + 'px';
  function updateMinimap() {
    const f = focus();
    $('mapImg').style.transform = `translate(${MAP / 2 - (f.x - X0) * MSCALE}px, ${MAP / 2 - (f.z - Z0) * MSCALE}px)`;
    const yaw = mode === 'drive' ? st.yaw : mode === 'walk' || mode === 'room' ? walker.yaw : Math.atan2(-(controls.target.x - camera.position.x), -(controls.target.z - camera.position.z));
    $('me').style.transform = `translate(-50%,-50%) rotate(${-yaw}rad)`;
    if (job.target) { const dx = clamp((job.target.rx - f.x) * MSCALE, -MAP / 2 + 5, MAP / 2 - 5), dz = clamp((job.target.rz - f.z) * MSCALE, -MAP / 2 + 5, MAP / 2 - 5); $('dot').style.transform = `translate(${MAP / 2 + dx - 5}px, ${MAP / 2 + dz - 5}px)`; }
  }

  if (location.search.includes('dbg')) window.__dd = { driving, get net() { return net; }, get voice() { return voice; }, server, jump, V: driving.V, camera, controls, st, walker, view, keys, stick, crowd, rider, npc, prop, job, updateJob, setTarget, useCar, tiles, setMode, flyTo, insideBuilding, traffic, car, snap: () => { snapCam = true; } };
  if (saved?.car?.ok && ['drive', 'walk'].includes(saved.mode)) { Object.assign(st, saved.car); if (saved.walker) Object.assign(walker, saved.walker); setMode(saved.mode); }
  window.claude?.hot?.snapshot?.(() => ({ mode: mode === 'room' ? 'walk' : mode, cam: [...camera.position.toArray(), ...controls.target.toArray()], car: { ...st }, walker: { ...walker } }));
  addEventListener('resize', () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });

  const clock = new THREE.Clock(), v3 = new THREE.Vector3(), camGoal = new THREE.Vector3(), look = new THREE.Vector3();
  let netAt = 0; // вошли вдвоём в одном месте — машины не должны стоять одна в другой: первые секунды лишняя переезжает на свободное место у дороги
  function untangle(time) {
    if (net?.state !== 'on') { netAt = 0; return; } netAt ||= time; if (time - netAt > 6 || !st.ok || mode === 'drive' || time - netAt < 0.8) return; const s = Math.sin(st.yaw), c = Math.cos(st.yaw);
    if (net.solids().some(o => { const dx = o.x - st.x, dz = o.z - st.z; return Math.abs(dx * s + dz * c) < 5 && Math.abs(dx * c - dz * s) < 2.3; })) { spawn(st, 2); placeCar(); netAt = time - 7; }
  }
  function placeCar() { if (st.ok && mode !== 'drive') driving.idle(0); }
  function walk(dt) {
    if (net?.ride) return ridePass(dt);
    const w = walker, sx = clamp((keys.right ? 1 : 0) - (keys.left ? 1 : 0) + stick.x, -1, 1), sy = clamp((keys.up ? 1 : 0) - (keys.down ? 1 : 0) - stick.y, -1, 1), len = Math.hypot(sx, sy);
    const want = len < 0.15 ? 0 : life.canRun() && (keys.run || Math.hypot(stick.x, stick.y) > 0.92) ? 4.4 : 1.7;
    w.v += (want - w.v) * Math.min(1, dt * 9); if (!want && w.v < 0.1) w.v = 0;
    if (want) w.yaw = turn(w.yaw, view.yaw - Math.atan2(sx, sy), Math.min(1, dt * 10));
    let nx = clamp(w.x - Math.sin(w.yaw) * w.v * dt, X0 + 20, X1 - 20), nz = clamp(w.z - Math.cos(w.yaw) * w.v * dt, Z0 + 20, Z1 - 20);
    { // машина — твёрдая
      const fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw), dx = nx - st.x, dz = nz - st.z, a = dx * fx + dz * fz, b = -dx * fz + dz * fx, ea = 2.6 - Math.abs(a), eb = 1.25 - Math.abs(b);
      if (ea > 0 && eb > 0 && Math.abs(w.y - st.y) < 3) { const na = ea < eb ? Math.sign(a) * 2.6 : a, nb = ea < eb ? b : (b < 0 ? -1.25 : 1.25); nx = st.x + fx * na - fz * nb; nz = st.z + fz * na + fx * nb; }
    }
    const hit = (x, z) => (traffic.hit(x, z, 0.25) && !traffic.hit(w.x, w.z, 0.25)) || insideBuilding(x + 0.35, z) || insideBuilding(x - 0.35, z) || insideBuilding(x, z + 0.35) || insideBuilding(x, z - 0.35);
    if (!hit(nx, nz)) { w.x = nx; w.z = nz; } else if (!hit(nx, w.z)) w.x = nx; else if (!hit(w.x, nz)) w.z = nz; else if (hit(w.x, w.z)) { w.x = nx; w.z = nz; } // последнее — чтобы не застрять внутри
    w.y += (groundAt(w.x, w.z, w.y) - w.y) * Math.min(1, dt * 14);
    if (w.jy) { w.vy -= 9.8 * dt; w.jy = Math.max(0, w.jy + w.vy * dt); if (!w.jy) w.vy = 0; } // прыжок: полметра вверх, ноги в воздухе почти не шагают
    const say = net && w.v < 0.25 && !w.jy ? net.call?.s === 'on' ? 4 : voice.talking ? 3 : 0 : 0; if (net) net.anim = say;
    hero.play(w.jy ? 'run' : w.v < 0.25 ? say === 4 ? 'phone' : say ? 'talk' : 'idle' : w.v > 2.6 ? 'run' : 'walk', w.jy ? 3 : w.v); hero.update(w.jy ? dt * 0.25 : dt);
    hero.mesh.position.set(w.x, w.y + 0.02 + (w.jy || 0), w.z); hero.mesh.rotation.y = w.yaw;
    // камера за спиной; сама доворачивается, если её давно не трогали
    view.idle += dt; if (w.v > 0.5 && view.idle > 1.6 && sy > -0.3) view.yaw = turn(view.yaw, w.yaw, Math.min(1, dt * 1.1));
    const cp = Math.cos(view.pitch), bx = Math.sin(view.yaw), bz = Math.cos(view.yaw), rx = bz * 0.45, rz = -bx * 0.45; // чуть из-за правого плеча
    let d = view.dist; for (let k = 0.6; k <= view.dist; k += 0.4) if (insideBuilding(w.x + rx + bx * cp * k, w.z + rz + bz * cp * k)) { d = Math.max(0.8, k - 0.5); break; }
    camGoal.set(w.x + rx + bx * cp * d, w.y + 1.55 + Math.sin(view.pitch) * d, w.z + rz + bz * cp * d);
    camGoal.y = Math.max(camGoal.y, H(camGoal.x, camGoal.z) + 0.35);
    look.set(w.x + rx, w.y + 1.5, w.z + rz);
    if (snapCam) { camera.position.copy(camGoal); snapCam = false; } else camera.position.lerp(camGoal, 1 - Math.exp(-dt * 14));
    camera.lookAt(look);
    const lift = carDist() > 4.5 && net?.nearCar(w.x, w.z, 4); $('btnCar').hidden = carDist() > 4.5 && !lift; $('btnCar').textContent = lift ? 'Подвезёте?' : MOBILE ? 'Сесть' : 'Сесть в машину · F';
  }
  function drive(dt, time) {
    driving.update(dt); const fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw), kmh = Math.abs(st.v) * 3.6; $('speed').textContent = Math.round(kmh);
    checkRedLight(time, fx, fz); checkRadar(time, fx, fz);
    $('btnCar').hidden = !hero || Math.abs(st.v) > 2; $('btnCar').textContent = MOBILE ? 'Выйти' : 'Выйти из машины · F';
  }

  // --- главный экран: «Играть» и поворот телефона ---
  function closeIntro() { const el = $('intro'); el.classList.add('out'); setTimeout(() => el.remove(), 500); }
  const portrait = matchMedia('(orientation: portrait)'); let upright = false;
  const checkTurn = () => { $('rotate').hidden = !(MOBILE && mode !== 'orbit' && portrait.matches && !upright); };
  portrait.addEventListener('change', checkTurn);
  $('btnUpright').onclick = () => { upright = true; checkTurn(); };
  $('btnPlay').onclick = async () => {
    sound.start();
    setMode('play'); closeIntro();
    toast(MOBILE ? 'Круг слева — ходьба, до края — бег. Ведите пальцем по экрану, чтобы осмотреться' : 'WASD — ходьба, Shift — бег, мышь — осмотреться, пробел — прыжок, F — сесть в машину');
    if (MOBILE && !window.__ddEnter) try { await document.documentElement.requestFullscreen(); await screen.orientation.lock('landscape'); } catch { /* где нельзя — просим повернуть вручную */ }
    checkTurn();
  };
  $('btnMap').onclick = closeIntro;
  addEventListener('pointerdown', () => sound.start(), { once: true }); // на айфоне звук включается только касанием

  function simulate(dt, time) { // один шаг игры, без отрисовки
    now = time;
    if (mode === 'room') { rooms.step(dt); life.step(dt); return; }
    if (mode === 'drive') drive(dt, time); else { driving.idle(dt); if (hero) walk(dt); }
    const p = me();
    crowd.update(dt, { x: p.x, z: p.z, foot: mode === 'walk' }, { on: true, x: st.x, z: st.z, yaw: st.yaw, v: st.v }, camera, 0.3 + 0.7 * busyAt(life.hour()));
    traffic.update(dt, time, { x: p.x, z: p.z, foot: mode === 'walk' }, { on: st.ok, x: st.x, z: st.z, yaw: st.yaw }, camera, busyAt(life.hour()), lampGlow.opacity);
    moveRider(dt); moveNpc(dt); life.step(dt);
  }
  let warp = 0;
  if (window.__dd) Object.assign(window.__dd, { inspect, openInspect, pois, setDestination, street, trees, rooms, enterRoom, renderer, traffic, sound, busyAt, life, signal, now: () => warp, setDaylight, groundAt, streetAt, render: () => renderer.render(mode === 'room' ? rooms.scene : scene, camera) }).simulate = (sec, each) => { for (let t = 0, i = 0; t < sec; t += 1 / 30, i++) { simulate(1 / 30, warp += 1 / 30); if (i % 12 === 0) { updateJob(); life.tick(); } if (each?.() === false) break; } };

  // --- плавность: игра сама снижает нагрузку, если телефон не успевает; «Низкая» начинает с облегчённой картинки, «Высокая» не трогает ничего ---
  let started = false; const quality = (() => {
    const base = renderer.getPixelRatio(), gfx = getSettings().gfx, win = [], bad = new Set(), LV = [[1, 1, 1000], [0.8, 0.72, 850], [0.67, 0.5, 700], [0.55, 0, 600]], cores = navigator.hardwareConcurrency || 8, ram = navigator.deviceMemory || 8, start = { high: 0, mid: 1, low: 2 }[gfx] ?? (!MOBILE || /[?&]dbg/.test(location.search) ? 0 : ram <= 3 || cores <= 4 ? 2 : ram <= 4 || cores <= 6 ? 1 : 0); let last = 0, hold = 0, sum = 0;
    const q = { level: -1, on: gfx !== 'high' && !/[?&]dbg/.test(location.search), radius: 1000, span: 1, grass: true, ms: 0, set(l) {
      if (l === q.level) return; const [r, span, radius] = LV[q.level = l], size = (MOBILE ? 2048 : 4096) >> (l ? 1 : 0); renderer.setPixelRatio(Math.max(0.7, base * r)); q.span = span || 1; q.radius = radius; q.grass = l < 2;
      sun.castShadow = span > 0; if (sun.shadow.mapSize.x !== size) { sun.shadow.mapSize.set(size, size); sun.shadow.map?.dispose(); sun.shadow.map = null; } },
      tick(now, live) { const d = now - last; last = now; if (!q.on || !live || d > 600) { win.length = sum = 0; return; } win.push(d); sum += d; if (win.length < 90 && (sum < 4000 || win.length < 8)) return; q.ms = win.sort((a, b) => a - b)[win.length >> 1]; sum = 0; win.length = 0; if (hold-- > 0) return; // середина окна: подгрузка кварталов не считается
        if (q.ms > 30 && q.level < 3) { bad.add(q.level); q.set(q.level + 1); hold = 1; } else if (q.ms < 17.6 && q.level > (gfx === 'auto' ? 0 : start) && !bad.has(q.level - 1)) { q.set(q.level - 1); hold = 1; } } };
    q.set(start); return q;
  })(); if (window.__dd) window.__dd.quality = quality;
  let shift = 0; const sync = t => { if (net) { const w = (net.state === 'on' ? net.now() : Date.now() + server.skew) / 1000 % 86400 - t, d = w - shift; shift = Math.abs(d) > 1 ? w : shift + d * 0.05; } return shift; }; // светофоры у всех игроков горят одинаково
  let slow = -1, total = 0; const camYaw = () => Math.atan2(-(car.position.x - camera.position.x), -(car.position.z - camera.position.z)); // тени нужны там, куда смотрит камера
  function frame() {
    const dt = Math.min(clock.getDelta(), 0.05), time = clock.elapsedTime, T = time + sync(time); if (net) { net.mine(dt); net.draw(dt); voice.update(performance.now()); } if (inspect.open) { inspect.step(dt); renderer.clippingPlanes = []; renderer.render(inspect.scene, inspect.camera); return void requestAnimationFrame(frame); } quality.tick(performance.now(), started && playing() && !document.hidden);
    if (playing()) simulate(dt, T);
    else {
      if (fly) { fly.t = Math.min(1, fly.t + dt / 1.6); const e = fly.t * fly.t * (3 - 2 * fly.t); camera.position.lerpVectors(fly.p0, fly.p1, e); controls.target.lerpVectors(fly.t0, fly.t1, e); if (fly.t >= 1) fly = null; }
      controls.update();
      controls.target.x = clamp(controls.target.x, X0, X1); controls.target.z = clamp(controls.target.z, Z0, Z1);
      const gy = H(camera.position.x, camera.position.z) + 8; if (camera.position.y < gy) camera.position.y = gy;
    }
    if (mode === 'room') { // улица не нужна: рисуем только комнату
      sound.update(dt, false, 0, false, rooms.me.v, 0.12);
      if (time - slow > 0.4) { slow = time; $('street').textContent = ROOM[rooms.kind.replace(/\d/, '')]; updateJob(); life.tick(); if (mode === 'room') rooms.light(life.hour()); for (const L of labelEls) L.el.style.display = 'none'; }
      renderer.render(mode === 'room' ? rooms.scene : scene, camera); return void requestAnimationFrame(frame);
    }
    const f = focus(), camDist = camera.position.distanceTo(controls.target);
    const radius = playing() ? quality.radius * (MOBILE ? 1 : 1.7) : clamp(camDist * 1.3, MOBILE ? 900 : 1300, MOBILE ? 1500 : 2600);
    streamTiles(f.x, f.z, radius);
    const sf = mode === 'drive' ? v3.set(st.x - Math.sin(camYaw()) * 45, st.y, st.z - Math.cos(camYaw()) * 45) : mode === 'walk' ? walker : controls.target;
    const span = mode === 'walk' ? 80 * quality.span : mode === 'drive' ? 90 * quality.span : clamp(camDist * 0.9, 300, 1500);
    Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span }); sun.shadow.camera.updateProjectionMatrix();
    sun.target.position.copy(sf); sun.position.copy(sf).addScaledVector(sunDir, 3000);
    if (flag) flag.userData.wave(time);
    street.updateLights(T); street.night(lampGlow.opacity); landmarks.night(lampGlow.opacity); carNight.value = lampGlow.opacity; street.update(dt); camera.getWorldDirection(v3); trees.update(camera.position.x, camera.position.z, mode !== 'orbit', time, dt, v3.x, v3.z); greenery(dt); houses.update(camera.position.x, camera.position.z, mode !== 'orbit'); car.userData.beam.visible = !!car.userData.on && lampGlow.opacity > 0.25;
    sound.update(dt, mode === 'drive', Math.abs(st.v), driving.V.input.gas > 0.1, mode === 'walk' ? walker.v : 0, playing() ? busyAt(life.hour()) : 0);
    if (time - slow > 0.4) { slow = time; pickLabels(); if (playing()) { untangle(time); $('street').textContent = streetAt(f.x, f.z) || '—'; updateJob(); life.tick(); } setDaylight(playing() ? life.hour() : 12); }
    for (const L of labelEls) {
      if (!L.p) continue;
      v3.set(L.p.x, L.y, L.p.z).project(camera);
      const show = v3.z < 1 && Math.abs(v3.x) < 1.05 && Math.abs(v3.y) < 1.05;
      L.el.style.display = show ? '' : 'none';
      if (show) L.el.style.transform = `translate(${(v3.x + 1) / 2 * innerWidth}px,${(1 - v3.y) / 2 * innerHeight}px) translate(-50%,-100%)`;
    }
    updateMinimap();
    renderer.render(scene, camera);
    if (!started) { // убираем заставку, когда построены ближайшие кварталы
      let pending = 0; for (const t of tiles.values()) if (IDX.tiles[t.key] && t.state !== 2 && tileDist(t, f.x, f.z) < 500) pending++;
      total = Math.max(total, pending);
      progress('Строю улицы и дома…', 0.5 + 0.5 * (1 - pending / Math.max(total, 1)));
      if ((!pending && heroDone) || time > 30) { started = true; const nat = nature(); if (window.__dd) window.__dd.nature = nat; if (saved?.cam) closeIntro(); else if (window.__ddEnter) { $('btnPlay').onclick(); window.__ddEnter = false; } else { $('intro').classList.add('ready'); $('btnPlay').focus({ preventScroll: true }); } }
    }
    requestAnimationFrame(frame);
  }
  frame();
}

const boot = data => start(data || {}).catch(err => {
  console.error(err);
  $('loadText').textContent = 'Не удалось построить город: ' + err.message;
});
window.claude?.hot?.ready ? window.claude.hot.ready(boot) : boot(window.claude?.hot?.data);
