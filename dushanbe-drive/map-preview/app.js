// 3D-просмотр центра Душанбе: рельеф, здания, дороги, вода, зелень, деревья, флаг.
// Данные готовит tools/build_city.py в city.json (координаты в дециметрах, x — восток, z — юг).
import * as THREE from 'three';
import { MapControls } from 'three/addons/controls/MapControls.js';
import { Sky } from 'three/addons/objects/Sky.js';

const $ = id => document.getElementById(id);
const MOBILE = matchMedia('(pointer: coarse)').matches || Math.min(innerWidth, innerHeight) < 600;
const DM = 0.1;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

// ---------- загрузка ----------

async function loadCity() {
  const res = await fetch('city.json');
  if (!res.ok) throw new Error('city.json: ' + res.status);
  const total = +res.headers.get('content-length') || 0;
  const reader = res.body.getReader();
  const parts = []; let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value); got += value.length;
    $('loadText').textContent = `Загружаю карту: ${(got / 1e6).toFixed(1)}${total ? ' из ' + (total / 1e6).toFixed(1) : ''} МБ`;
    $('bar').firstElementChild.style.width = total ? (100 * got / total) + '%' : Math.min(95, got / 3.2e4) + '%';
  }
  const buf = new Uint8Array(got); let o = 0;
  for (const p of parts) { buf.set(p, o); o += p.length; }
  return JSON.parse(new TextDecoder().decode(buf));
}

const pts = arr => { const out = []; for (let i = 0; i < arr.length; i += 2) out.push([arr[i] * DM, arr[i + 1] * DM]); return out; };

// ---------- шум для гор ----------

function hash(x, z) { const s = Math.sin(x * 127.1 + z * 311.7) * 43758.5453; return s - Math.floor(s); }
function vnoise(x, z) {
  const xi = Math.floor(x), zi = Math.floor(z), xf = x - xi, zf = z - zi;
  const u = xf * xf * (3 - 2 * xf), v = zf * zf * (3 - 2 * zf);
  const a = hash(xi, zi), b = hash(xi + 1, zi), c = hash(xi, zi + 1), d = hash(xi + 1, zi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
function ridged(x, z) {
  let f = 0, amp = 0.55, fr = 1;
  for (let o = 0; o < 4; o++) { const n = 1 - Math.abs(vnoise(x * fr, z * fr) * 2 - 1); f += n * n * amp; fr *= 2.03; amp *= 0.5; }
  return f;
}

// ---------- рельеф ----------

function makeTerrainFn(t) {
  const h = Float32Array.from(t.h, v => v * DM);
  const { x0, z0, step, nx, nz } = t;
  const x1 = x0 + (nx - 1) * step, z1 = z0 + (nz - 1) * step;
  const dem = (x, z) => {
    const fx = clamp((x - x0) / step, 0, nx - 1.001), fz = clamp((z - z0) / step, 0, nz - 1.001);
    const j = fx | 0, i = fz | 0, u = fx - j, v = fz - i, k = i * nx + j;
    return h[k] * (1 - u) * (1 - v) + h[k + 1] * u * (1 - v) + h[k + nx] * (1 - u) * v + h[k + nx + 1] * u * v;
  };
  // За краем модели высот — горы: Гиссарский хребет на севере, холмы на востоке и юге
  const mountains = (x, z) => {
    const out = Math.hypot(Math.max(x0 - x, 0, x - x1), Math.max(z0 - z, 0, z - z1));
    if (out <= 0) return 0;
    const th = Math.atan2(-z, x);
    const north = Math.pow(Math.max(0, Math.sin(th)), 1.3), east = Math.pow(Math.max(0, Math.cos(th)), 2), south = Math.pow(Math.max(0, -Math.sin(th)), 2);
    const amp = 2600 * north + 900 * east + 420 * south + 160;
    return amp * smooth(0, 9000, out) * (0.3 + 0.7 * ridged(x / 4200 + 3.1, z / 4200 + 7.7));
  };
  const height = (x, z) => dem(x, z) + mountains(x, z);
  return { height, dem, inside: [x0, z0, x1, z1] };
}

function buildTerrain(city, T, groundTex, roughTex) {
  const [bx0, bz0, bx1, bz1] = city.bounds;
  const t = city.terrain, nx = t.nx, nz = t.nz;
  const pos = [], uv = [], col = [], idx = [];
  const G = new THREE.Color(GROUND);
  const low = new THREE.Color('#9a9270'), mid = new THREE.Color('#8b7b5c'), rock = new THREE.Color('#77695b'), snow = new THREE.Color('#f1f3f7');
  const c = new THREE.Color();
  const vert = (x, z) => {
    const y = T.height(x, z);
    pos.push(x, y, z);
    uv.push((x - bx0) / (bx1 - bx0), 1 - (z - bz0) / (bz1 - bz0));
    if (x >= bx0 - 1 && x <= bx1 + 1 && z >= bz0 - 1 && z <= bz1 + 1) { col.push(1, 1, 1); return; }
    // Снаружи города цвет задают вершины; делим на цвет земли, потому что край текстуры — земля
    const n = vnoise(x / 700, z / 700);
    c.copy(low).lerp(mid, smooth(80, 700, y) * 0.9 + n * 0.1).lerp(rock, smooth(900, 1700, y) * 0.8).lerp(snow, smooth(1750 + n * 300, 2100 + n * 300, y));
    col.push(c.r / G.r, c.g / G.g, c.b / G.b);
  };
  const tri = (a, b, d) => { // треугольник всегда лицом вверх
    const cr = (pos[b * 3 + 2] - pos[a * 3 + 2]) * (pos[d * 3] - pos[a * 3]) - (pos[b * 3] - pos[a * 3]) * (pos[d * 3 + 2] - pos[a * 3 + 2]);
    cr >= 0 ? idx.push(a, b, d) : idx.push(a, d, b);
  };
  // 1) сетка модели высот
  for (let i = 0; i < nz; i++) for (let j = 0; j < nx; j++) vert(t.x0 + j * t.step, t.z0 + i * t.step);
  for (let i = 0; i < nz - 1; i++) for (let j = 0; j < nx - 1; j++) {
    const a = i * nx + j; tri(a, a + nx, a + 1); tri(a + 1, a + nx, a + nx + 1);
  }
  // 2) кольцо гор до горизонта: лучи из центра через каждую точку края сетки
  const ring = [];
  for (let j = 0; j < nx - 1; j++) ring.push(j);
  for (let i = 0; i < nz - 1; i++) ring.push(i * nx + nx - 1);
  for (let j = nx - 1; j > 0; j--) ring.push((nz - 1) * nx + j);
  for (let i = nz - 1; i > 0; i--) ring.push(i * nx);
  const cx = t.x0 + (nx - 1) * t.step / 2, cz = t.z0 + (nz - 1) * t.step / 2;
  const dist = [0]; for (let d = 0, s = t.step; d < 30000;) { s = Math.min(s * 1.1, 320); d += s; dist.push(d); }
  const P = ring.length, base = pos.length / 3;
  for (let s = 1; s < dist.length; s++) for (let a = 0; a < P; a++) {
    const k = ring[a], x = pos[k * 3], z = pos[k * 3 + 2], l = Math.hypot(x - cx, z - cz) || 1;
    vert(x + (x - cx) / l * dist[s], z + (z - cz) / l * dist[s]);
  }
  const id = (s, a) => s === 0 ? ring[a % P] : base + (s - 1) * P + (a % P);
  for (let s = 0; s < dist.length - 1; s++) for (let a = 0; a < P; a++) {
    tri(id(s, a), id(s + 1, a), id(s, a + 1)); tri(id(s, a + 1), id(s + 1, a), id(s + 1, a + 1));
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  g.setIndex(idx); g.computeVertexNormals();
  const m = new THREE.MeshStandardMaterial({ map: groundTex, roughnessMap: roughTex, roughness: 1, metalness: 0, vertexColors: true });
  const mesh = new THREE.Mesh(g, m);
  mesh.receiveShadow = true;
  return mesh;
}

// ---------- текстура земли: зелень, вода, тротуары, тень у стен ----------

const GROUND = '#aea48b';
const GREEN_COL = ['#5c7c3b', '#6d8d44', '#8c9550', '#4f8a3e', '#6f7a55', '#46622f', '#6b7445'];

function paintGround(city, size) {
  const [bx0, bz0, bx1, bz1] = city.bounds;
  const k = size / Math.max(bx1 - bx0, bz1 - bz0);
  const cw = Math.round((bx1 - bx0) * k), ch = Math.round((bz1 - bz0) * k);
  const cv = document.createElement('canvas'); cv.width = cw; cv.height = ch;
  const g = cv.getContext('2d');
  const rv = document.createElement('canvas'); rv.width = cw >> 1; rv.height = ch >> 1;
  const r = rv.getContext('2d');
  const path = (ctx, arr, s = 1, close = true) => {
    ctx.beginPath();
    for (let i = 0; i < arr.length; i += 2) {
      const x = ((arr[i] * DM) - bx0) * k * s, y = ((arr[i + 1] * DM) - bz0) * k * s;
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    if (close) ctx.closePath();
  };
  g.fillStyle = GROUND; g.fillRect(0, 0, cw, ch);
  const rnd = mulberry(11);
  for (let i = 0; i < 9000; i++) { // пятна пыли и травы, чтобы земля не была плоской заливкой
    g.fillStyle = rnd() < 0.5 ? 'rgba(120,110,85,0.07)' : 'rgba(205,195,170,0.08)';
    g.beginPath(); g.arc(rnd() * cw, rnd() * ch, (4 + rnd() * 40) * k, 0, 7); g.fill();
  }
  for (const a of city.green) {
    path(g, a.p); g.fillStyle = GREEN_COL[a.t] || GREEN_COL[1]; g.fill();
  }
  for (let i = 0; i < 6000; i++) { // текстура травы
    g.fillStyle = rnd() < 0.5 ? 'rgba(40,60,20,0.06)' : 'rgba(150,170,90,0.05)';
    g.beginPath(); g.arc(rnd() * cw, rnd() * ch, (2 + rnd() * 12) * k, 0, 7); g.fill();
  }
  // тротуары и пешеходные дорожки (машинные дороги — отдельной геометрией)
  g.lineCap = g.lineJoin = 'round';
  const R = city.roads;
  for (let i = 0; i < R.p.length; i++) {
    const code = R.c[i];
    if (code <= 3) { path(g, R.p[i], 1, false); g.strokeStyle = '#c3bba9'; g.lineWidth = (ROAD_W[code] + 7) * k; g.stroke(); }
  }
  for (let i = 0; i < R.p.length; i++) {
    const code = R.c[i];
    if (code === 6 || code === 7) { path(g, R.p[i], 1, false); g.strokeStyle = code === 6 ? '#cfc6b2' : '#c7bea9'; g.lineWidth = ROAD_W[code] * k; g.stroke(); }
  }
  // вода: цвет и гладкость
  r.fillStyle = '#fff'; r.fillRect(0, 0, rv.width, rv.height);
  for (const w of city.water) {
    path(g, w.length ? w : [], 1); g.fillStyle = '#4b7d8f'; g.fill();
    path(r, w, 0.5); r.fillStyle = '#1a1a1a'; r.fill();
  }
  for (const w of city.waterLines) {
    path(g, w.p, 1, false); g.strokeStyle = '#4b7d8f'; g.lineWidth = w.w * k; g.stroke();
    path(r, w.p, 0.5, false); r.strokeStyle = '#1a1a1a'; r.lineWidth = w.w * k * 0.5; r.stroke();
  }
  // мягкая тень у основания зданий
  g.save(); g.shadowColor = 'rgba(40,35,25,0.55)'; g.shadowBlur = Math.max(2, 5 * k); g.fillStyle = 'rgba(70,64,52,0.5)';
  for (const p of city.buildings.p) { path(g, p); g.fill(); }
  g.restore();
  // край текстуры — чистая земля, иначе край растянется за город
  g.strokeStyle = GROUND; g.lineWidth = 6; g.strokeRect(0, 0, cw, ch);
  r.strokeStyle = '#fff'; r.lineWidth = 6; r.strokeRect(0, 0, rv.width, rv.height);
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace;
  const rough = new THREE.CanvasTexture(rv);
  for (const x of [tex, rough]) { x.wrapS = x.wrapT = THREE.ClampToEdgeWrapping; x.anisotropy = 8; }
  return [tex, rough];
}

function mulberry(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

// ---------- дороги ----------

const ROAD_W = [22, 18, 15, 11, 7, 4.5, 6, 2.5, 3];

function canvasTex(w, h, draw, srgb = true) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8;
  return t;
}

function asphalt(g, w, h, base) {
  g.fillStyle = base; g.fillRect(0, 0, w, h);
  const rnd = mulberry(5);
  for (let i = 0; i < w * h / 6; i++) { const v = 40 + rnd() * 50 | 0; g.fillStyle = `rgba(${v},${v},${v},0.25)`; g.fillRect(rnd() * w, rnd() * h, 1, 1); }
}

function roadMaterials() {
  // u — вдоль дороги (одна плитка = 9 м), v — поперёк
  const wide = canvasTex(64, 256, (g, w, h) => {
    asphalt(g, w, h, '#4a4b4d');
    g.fillStyle = '#e8e6df';
    g.fillRect(0, h * 0.03, w, 3); g.fillRect(0, h * 0.97 - 3, w, 3);
    g.fillRect(0, h * 0.5 - 4, w, 3); g.fillRect(0, h * 0.5 + 1, w, 3);
    for (const f of [0.18, 0.34, 0.66, 0.82]) g.fillRect(0, h * f - 1, w * 0.36, 3);
  });
  const mid = canvasTex(64, 128, (g, w, h) => {
    asphalt(g, w, h, '#4f5052');
    g.fillStyle = '#e8e6df';
    g.fillRect(0, h * 0.04, w, 2); g.fillRect(0, h * 0.96 - 2, w, 2);
    g.fillRect(0, h * 0.5 - 1, w * 0.4, 3);
  });
  const plain = canvasTex(64, 64, (g, w, h) => asphalt(g, w, h, '#58595a'));
  const dirt = canvasTex(64, 64, (g, w, h) => asphalt(g, w, h, '#8a7a60'));
  const mk = (map, lvl) => new THREE.MeshStandardMaterial({ map, roughness: 0.92, metalness: 0, polygonOffset: true, polygonOffsetFactor: -1 - lvl, polygonOffsetUnits: -4 - lvl * 2 });
  return [mk(wide, 4), mk(wide, 4), mk(mid, 3), mk(mid, 3), mk(plain, 2), mk(plain, 1), mk(plain, 1), mk(plain, 1), mk(dirt, 1)];
}

function densify(p, maxLen) {
  const out = [p[0]];
  for (let i = 1; i < p.length; i++) {
    const [ax, az] = p[i - 1], [bx, bz] = p[i];
    const n = Math.ceil(Math.hypot(bx - ax, bz - az) / maxLen);
    for (let s = 1; s <= n; s++) out.push([ax + (bx - ax) * s / n, az + (bz - az) * s / n]);
  }
  return out;
}

function ribbon(p, width, ys, uScale, out) {
  const n = p.length; if (n < 2) return;
  const hw = width / 2, base = out.pos.length / 3; let len = 0;
  for (let i = 0; i < n; i++) {
    const a = p[Math.max(i - 1, 0)], c = p[i], b = p[Math.min(i + 1, n - 1)];
    let ax = c[0] - a[0], az = c[1] - a[1], al = Math.hypot(ax, az) || 1;
    let bx = b[0] - c[0], bz = b[1] - c[1], bl = Math.hypot(bx, bz) || 1;
    if (i === 0) { ax = bx; az = bz; al = bl; }
    if (i === n - 1) { bx = ax; bz = az; bl = al; }
    let tx = ax / al + bx / bl, tz = az / al + bz / bl; const tl = Math.hypot(tx, tz) || 1; tx /= tl; tz /= tl;
    const nx = -tz, nz = tx;
    const m = 1 / Math.max(nx * (-az / al) + nz * (ax / al), 0.5);
    if (i) len += Math.hypot(c[0] - p[i - 1][0], c[1] - p[i - 1][1]);
    out.pos.push(c[0] + nx * hw * m, ys[i], c[1] + nz * hw * m, c[0] - nx * hw * m, ys[i], c[1] - nz * hw * m);
    out.uv.push(len / uScale, 0, len / uScale, 1);
    if (i) { const k = base + (i - 1) * 2; out.idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3); }
  }
}

function toMesh(out, mat) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(out.pos, 3));
  if (out.uv) g.setAttribute('uv', new THREE.Float32BufferAttribute(out.uv, 2));
  if (out.col) g.setAttribute('color', new THREE.Float32BufferAttribute(out.col, 3));
  if (out.nrm) g.setAttribute('normal', new THREE.Float32BufferAttribute(out.nrm, 3));
  g.setIndex(out.idx);
  if (!out.nrm) g.computeVertexNormals();
  return new THREE.Mesh(g, mat);
}

function buildRoads(city, T, deck) {
  const mats = roadMaterials();
  const groups = mats.map(() => ({ pos: [], uv: [], idx: [] }));
  const R = city.roads;
  const lift = [0.3, 0.3, 0.26, 0.24, 0.2, 0.16, 0.14, 0.12, 0.12];
  const drive = [];
  for (let i = 0; i < R.p.length; i++) {
    const code = R.c[i];
    if (code === 6 || code === 7) continue; // пешеходные — нарисованы на земле
    const p = densify(pts(R.p[i]), 8);
    const cum = [0]; for (let j = 1; j < p.length; j++) cum.push(cum[j - 1] + Math.hypot(p[j][0] - p[j - 1][0], p[j][1] - p[j - 1][1]));
    const L = cum[cum.length - 1] || 1;
    const ys = p.map(q => T.height(q[0], q[1]) + lift[code]);
    for (const [a, b] of R.b[i]) { // мосты: ровный настил между берегами
      let ia = cum.findIndex(v => v / L >= a - 1e-6), ib = -1;
      for (let j = cum.length - 1; j >= 0; j--) if (cum[j] / L <= b + 1e-6) { ib = j; break; }
      if (ia < 0 || ib <= ia) continue;
      const ya = ys[ia], yb = ys[ib];
      for (let j = ia; j <= ib; j++) {
        ys[j] = ya + (yb - ya) * (cum[j] - cum[ia]) / (cum[ib] - cum[ia] || 1) + 0.4;
        deck.push(p[j][0], p[j][1], ys[j]);
      }
    }
    ribbon(p, ROAD_W[code], ys, code <= 1 ? 9 : code <= 3 ? 9 : 6, groups[code]);
    if (code <= 4) drive.push({ code, p });
  }
  const meshes = groups.map((gr, i) => gr.idx.length ? toMesh(gr, mats[i]) : null).filter(Boolean);
  for (const m of meshes) m.receiveShadow = true;
  // железная дорога
  const rail = { pos: [], uv: [], idx: [] };
  for (const r of city.rails) { const p = densify(pts(r), 8); ribbon(p, 3.4, p.map(q => T.height(q[0], q[1]) + 0.12), 4, rail); }
  const railTex = canvasTex(64, 64, (g, w, h) => { asphalt(g, w, h, '#5d534a'); g.fillStyle = '#3a3430'; for (let x = 0; x < w; x += 8) g.fillRect(x, 0, 4, h); g.fillStyle = '#9a9aa0'; g.fillRect(0, h * 0.3, w, 3); g.fillRect(0, h * 0.7 - 3, w, 3); });
  if (rail.idx.length) meshes.push(toMesh(rail, new THREE.MeshStandardMaterial({ map: railTex, roughness: 0.9, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -6 })));
  return { meshes, drive };
}

// ---------- здания ----------

const FACADE = ['#e9e4d8', '#e6d6b0', '#e8d08a', '#e2b48f', '#d9b0a6', '#b9c4c9', '#c9d2b0', '#d5c2a0',
  '#c2bfb6', '#d8dee2', '#c98a64', '#d9c39a', '#efe9dc', '#cdb89a', '#dccfb9', '#bfae94'];
const ROOF = ['#6f6c68', '#7d7a74', '#8a8580', '#5f5d5a', '#9b958c', '#6b665e'];
const METAL_ROOF = ['#4f7f5a', '#8e3b2f', '#3d5f8c', '#a7adb3', '#6d2e35', '#2f6b6b', '#b8bcc0'];
const GLASS = ['#7e98ad', '#6f8f9a', '#8aa3b5', '#5f7f94'];

function windowTex(glass) {
  return canvasTex(128, 128, (g, w, h) => {
    g.fillStyle = '#fff'; g.fillRect(0, 0, w, h);
    const rnd = mulberry(3);
    for (let i = 0; i < 900; i++) { g.fillStyle = `rgba(0,0,0,${rnd() * 0.05})`; g.fillRect(rnd() * w, rnd() * h, 2, 2); }
    if (glass) {
      const gr = g.createLinearGradient(0, 0, w, h); gr.addColorStop(0, '#8faac0'); gr.addColorStop(1, '#3d5466');
      g.fillStyle = gr; g.fillRect(4, 8, w - 8, h - 14);
      g.fillStyle = '#cfd6dc'; g.fillRect(0, 0, w, 8); g.fillRect(0, 0, 4, h);
      return;
    }
    g.fillStyle = '#ffffff'; g.fillRect(w * 0.24, h * 0.2, w * 0.52, h * 0.6);
    const gr = g.createLinearGradient(0, h * 0.24, 0, h * 0.78); gr.addColorStop(0, '#5b6e7d'); gr.addColorStop(1, '#2a3540');
    g.fillStyle = gr; g.fillRect(w * 0.28, h * 0.24, w * 0.44, h * 0.52);
    g.fillStyle = '#f4f4f0'; g.fillRect(w * 0.495, h * 0.24, w * 0.03, h * 0.52); g.fillRect(w * 0.28, h * 0.42, w * 0.44, h * 0.025);
    g.fillStyle = 'rgba(0,0,0,0.12)'; g.fillRect(w * 0.22, h * 0.8, w * 0.56, h * 0.04);
  });
}

function buildBuildings(city, T) {
  const B = city.buildings;
  const walls = { pos: [], uv: [], col: [], nrm: [], idx: [] };
  const glass = { pos: [], uv: [], col: [], nrm: [], idx: [] };
  const roofs = { pos: [], col: [], nrm: [], idx: [] };
  const gold = { pos: [], nrm: [], idx: [] };
  const fc = new THREE.Color(), rc = new THREE.Color();
  const foot = []; // для столкновений машины
  for (let b = 0; b < B.p.length; b++) {
    let ring = pts(B.p[b]);
    if (ring.length < 3) continue;
    let area = 0;
    for (let i = 0; i < ring.length; i++) { const [x1, z1] = ring[i], [x2, z2] = ring[(i + 1) % ring.length]; area += x1 * z2 - x2 * z1; }
    if (area < 0) ring = ring.reverse();
    let lo = Infinity, hi = -Infinity, minx = Infinity, minz = Infinity, maxx = -Infinity, maxz = -Infinity;
    for (const [x, z] of ring) { const y = T.height(x, z); lo = Math.min(lo, y); hi = Math.max(hi, y); minx = Math.min(minx, x); maxx = Math.max(maxx, x); minz = Math.min(minz, z); maxz = Math.max(maxz, z); }
    const h = B.h[b] * DM, kind = B.k[b], ci = B.c[b];
    const y0 = lo - 1, top = lo + h + (hi - lo) * 0.6;
    foot.push({ ring, minx, minz, maxx, maxz });
    if (kind === 1) { fc.set(['#ece6d8', '#e3d7bd', '#f0ece4', '#d9cbb0'][ci % 4]); rc.set(METAL_ROOF[ci % METAL_ROOF.length]); }
    else if (kind === 2) { fc.set(['#f1ece0', '#ece3cf', '#f4f1ea'][ci % 3]); rc.set('#8b8781'); }
    else if (kind === 3) { fc.set(['#a7a49c', '#9c988e', '#b3ada0'][ci % 3]); rc.set('#7c7a76'); }
    else if (kind === 4) { fc.set('#f6f3ea'); rc.set('#d8b04a'); }
    else if (kind === 5) { fc.set(GLASS[ci % GLASS.length]); rc.set('#6a6e72'); }
    else { fc.set(FACADE[ci]); rc.set(ROOF[ci % ROOF.length]); }
    const W = kind === 5 ? glass : walls;
    const floorH = kind === 5 ? 3.6 : 3.1, colW = kind === 5 ? 3.6 : 3.4;
    let per = 0;
    for (let i = 0; i < ring.length; i++) {
      const [ax, az] = ring[i], [bx, bz] = ring[(i + 1) % ring.length];
      const dx = bx - ax, dz = bz - az, len = Math.hypot(dx, dz); if (len < 0.05) continue;
      const nx = dz / len, nz = -dx / len;
      const k = W.pos.length / 3;
      W.pos.push(ax, y0, az, bx, y0, bz, bx, top, bz, ax, top, az);
      const u0 = per / colW, u1 = (per + len) / colW, v0 = (y0 - lo) / floorH, v1 = (top - lo) / floorH;
      W.uv.push(u0, v0, u1, v0, u1, v1, u0, v1);
      for (let q = 0; q < 4; q++) { W.col.push(fc.r, fc.g, fc.b); W.nrm.push(nx, 0, nz); }
      W.idx.push(k, k + 2, k + 1, k, k + 3, k + 2);
      per += len;
    }
    const contour = ring.map(([x, z]) => new THREE.Vector2(x, z));
    const tris = THREE.ShapeUtils.triangulateShape(contour, []);
    const R = kind === 4 ? gold : roofs;
    const k = R.pos.length / 3;
    for (const [x, z] of ring) { R.pos.push(x, top, z); R.nrm.push(0, 1, 0); if (R.col) R.col.push(rc.r, rc.g, rc.b); }
    for (const [a, b2, c] of tris) {
      const [ax, az] = ring[a], [bx, bz] = ring[b2], [cx, cz] = ring[c];
      const up = (bz - az) * (cx - ax) - (bx - ax) * (cz - az); // y-составляющая нормали
      if (up >= 0) R.idx.push(k + a, k + b2, k + c); else R.idx.push(k + a, k + c, k + b2);
    }
  }
  const wallMat = new THREE.MeshStandardMaterial({ map: windowTex(false), vertexColors: true, roughness: 0.82, metalness: 0 });
  const glassMat = new THREE.MeshStandardMaterial({ map: windowTex(true), vertexColors: true, roughness: 0.12, metalness: 0.55 });
  const roofMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.8, metalness: 0.1 });
  const goldMat = new THREE.MeshStandardMaterial({ color: '#d9b048', roughness: 0.28, metalness: 0.9 });
  const meshes = [toMesh(walls, wallMat), toMesh(roofs, roofMat)];
  if (glass.idx.length) meshes.push(toMesh(glass, glassMat));
  if (gold.idx.length) meshes.push(toMesh(gold, goldMat));
  for (const m of meshes) { m.castShadow = true; m.receiveShadow = true; }
  return { meshes, foot };
}

// ---------- деревья ----------

function buildTrees(city, T) {
  const t = city.trees, n = t.length / 3;
  const crownGeo = new THREE.IcosahedronGeometry(1, MOBILE ? 0 : 1);
  const trunkGeo = new THREE.CylinderGeometry(0.18, 0.3, 1, 5, 1, true); trunkGeo.translate(0, 0.5, 0);
  const crown = new THREE.InstancedMesh(crownGeo, new THREE.MeshStandardMaterial({ roughness: 0.9, flatShading: MOBILE }), n);
  const trunk = new THREE.InstancedMesh(trunkGeo, new THREE.MeshStandardMaterial({ color: '#5a4a3a', roughness: 1 }), n);
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3(), c = new THREE.Color();
  const greens = ['#4d7a34', '#5c8a3a', '#3f6a2e', '#6b8f3f', '#557d3c', '#47712f'];
  const rnd = mulberry(21);
  for (let i = 0; i < n; i++) {
    const x = t[i * 3] * DM, z = t[i * 3 + 1] * DM, k = t[i * 3 + 2] / 100;
    const y = T.height(x, z), r = 3.1 * k, th = 3.2 * k;
    q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), rnd() * 6.28);
    m.compose(p.set(x, y + th + r * 0.75, z), q, s.set(r * (0.9 + rnd() * 0.2), r * 1.05, r * (0.9 + rnd() * 0.2)));
    crown.setMatrixAt(i, m);
    c.set(greens[(rnd() * greens.length) | 0]).offsetHSL(0, 0, (rnd() - 0.5) * 0.06);
    crown.setColorAt(i, c);
    m.compose(p.set(x, y - 0.3, z), q, s.set(k, th + r * 0.5, k));
    trunk.setMatrixAt(i, m);
  }
  crown.castShadow = !MOBILE; crown.receiveShadow = true; trunk.castShadow = !MOBILE;
  return [crown, trunk];
}

// ---------- флагшток и флаг Таджикистана ----------

function flagTexture() {
  return canvasTex(512, 256, (g, w, h) => {
    g.fillStyle = '#cc0000'; g.fillRect(0, 0, w, h * 2 / 7);
    g.fillStyle = '#ffffff'; g.fillRect(0, h * 2 / 7, w, h * 3 / 7);
    g.fillStyle = '#006600'; g.fillRect(0, h * 5 / 7, w, h * 2 / 7);
    const cx = w / 2, cy = h / 2;
    g.fillStyle = '#f8c300';
    g.beginPath(); // корона
    g.moveTo(cx - 26, cy + 14); g.lineTo(cx - 30, cy - 4); g.lineTo(cx - 14, cy + 4); g.lineTo(cx, cy - 10);
    g.lineTo(cx + 14, cy + 4); g.lineTo(cx + 30, cy - 4); g.lineTo(cx + 26, cy + 14); g.closePath(); g.fill();
    for (let i = 0; i < 7; i++) { // семь звёзд дугой
      const a = Math.PI * (0.85 - i * 0.7 / 6) + Math.PI * 0.075, R = 46;
      star(g, cx + Math.cos(a) * R, cy + 6 - Math.sin(a) * R, 7);
    }
  });
  function star(g, x, y, r) {
    g.beginPath();
    for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * 0.42 : r; g.lineTo(x + Math.cos(a) * rr, y + Math.sin(a) * rr); }
    g.closePath(); g.fill();
  }
}

function buildFlag(city, T) {
  const f = city.flag; if (!f) return null;
  const y = T.height(f.x, f.z);
  const group = new THREE.Group();
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.9, 1.8, f.h, 16), new THREE.MeshStandardMaterial({ color: '#dcdfe3', roughness: 0.25, metalness: 0.85 }));
  pole.position.set(f.x, y + f.h / 2, f.z); pole.castShadow = true;
  const base = new THREE.Mesh(new THREE.CylinderGeometry(9, 11, 2.4, 24), new THREE.MeshStandardMaterial({ color: '#d8d2c4', roughness: 0.6 }));
  base.position.set(f.x, y + 0.6, f.z); base.receiveShadow = true;
  const geo = new THREE.PlaneGeometry(60, 30, 30, 12); geo.translate(30, 0, 0);
  const cloth = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ map: flagTexture(), side: THREE.DoubleSide, roughness: 0.75 }));
  cloth.position.set(f.x + 1, y + f.h - 17, f.z); cloth.castShadow = true;
  const rest = Float32Array.from(geo.attributes.position.array);
  group.add(pole, base, cloth);
  group.userData.wave = time => {
    const a = geo.attributes.position;
    for (let i = 0; i < a.count; i++) {
      const x = rest[i * 3], yy = rest[i * 3 + 1];
      a.array[i * 3 + 2] = Math.sin(x * 0.12 - time * 2.4 + yy * 0.05) * (x / 60) * 3.2;
      a.array[i * 3 + 1] = yy - (x / 60) ** 2 * 2.5;
    }
    a.needsUpdate = true; geo.computeVertexNormals();
  };
  return group;
}

// ---------- машина ----------

function buildCar() {
  const car = new THREE.Group();
  const paint = new THREE.MeshStandardMaterial({ color: '#f2f2ef', roughness: 0.3, metalness: 0.6 });
  const dark = new THREE.MeshStandardMaterial({ color: '#1d2329', roughness: 0.15, metalness: 0.4 });
  const tyre = new THREE.MeshStandardMaterial({ color: '#191919', roughness: 0.9 });
  const add = (geo, mat, x, y, z) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.castShadow = true; car.add(m); return m; };
  add(new THREE.BoxGeometry(1.86, 0.62, 4.7), paint, 0, 0.62, 0);
  add(new THREE.BoxGeometry(1.7, 0.52, 2.3), dark, 0, 1.18, 0.15);
  add(new THREE.BoxGeometry(1.6, 0.06, 2.0), paint, 0, 1.46, 0.2);
  const wheel = new THREE.CylinderGeometry(0.36, 0.36, 0.26, 14); wheel.rotateZ(Math.PI / 2);
  for (const [x, z] of [[-0.88, -1.45], [0.88, -1.45], [-0.88, 1.45], [0.88, 1.45]]) add(wheel, tyre, x, 0.36, z);
  const lamp = new THREE.MeshStandardMaterial({ color: '#fffbe8', emissive: '#fff4cc', emissiveIntensity: 1.5 });
  const tail = new THREE.MeshStandardMaterial({ color: '#a01010', emissive: '#ff2a1a', emissiveIntensity: 0.8 });
  for (const x of [-0.65, 0.65]) { add(new THREE.BoxGeometry(0.4, 0.14, 0.05), lamp, x, 0.75, -2.36); add(new THREE.BoxGeometry(0.42, 0.14, 0.05), tail, x, 0.78, 2.36); }
  return car;
}

// ---------- сцена ----------

async function start(saved) {
  const city = await loadCity();
  $('loadText').textContent = 'Строю здания и улицы…';
  await new Promise(r => setTimeout(r, 30));
  $('credits').textContent = city.credits + '. Высоты большинства зданий оценены по площади и типу.';

  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, MOBILE ? 1.5 : 2));
  renderer.setSize(innerWidth, innerHeight);
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 0.62;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  $('view').appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog('#c8d5df', 2500, 30000);
  const camera = new THREE.PerspectiveCamera(50, innerWidth / innerHeight, 1, 80000);

  // небо, солнце и свет от неба
  const sky = new Sky(); sky.scale.setScalar(200000);
  const su = sky.material.uniforms;
  su.turbidity.value = 5.5; su.rayleigh.value = 1.4; su.mieCoefficient.value = 0.004; su.mieDirectionalG.value = 0.8;
  const sunDir = new THREE.Vector3().setFromSphericalCoords(1, THREE.MathUtils.degToRad(90 - 34), THREE.MathUtils.degToRad(205));
  su.sunPosition.value.copy(sunDir);
  scene.add(sky);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene(); const sky2 = new Sky(); sky2.scale.setScalar(1000); sky2.material.uniforms.sunPosition.value.copy(sunDir);
  for (const k of ['turbidity', 'rayleigh', 'mieCoefficient', 'mieDirectionalG']) sky2.material.uniforms[k].value = su[k].value;
  envScene.add(sky2);
  scene.environment = pmrem.fromScene(envScene).texture; scene.environmentIntensity = 0.55;
  const sun = new THREE.DirectionalLight('#fff1dc', 3.2);
  sun.castShadow = true;
  const S = MOBILE ? 2048 : 4096; sun.shadow.mapSize.set(S, S);
  Object.assign(sun.shadow.camera, { left: -700, right: 700, top: 700, bottom: -700, near: 10, far: 6000 });
  sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.8;
  scene.add(sun, sun.target, new THREE.HemisphereLight('#cfe0f0', '#8f8468', 0.9));

  const T = makeTerrainFn(city.terrain);
  const [groundTex, roughTex] = paintGround(city, MOBILE ? 2048 : 4096);
  groundTex.anisotropy = roughTex.anisotropy = renderer.capabilities.getMaxAnisotropy();
  scene.add(buildTerrain(city, T, groundTex, roughTex));
  const deck = [];
  const roads = buildRoads(city, T, deck); scene.add(...roads.meshes);
  const bld = buildBuildings(city, T); scene.add(...bld.meshes);
  scene.add(...buildTrees(city, T));
  const flag = buildFlag(city, T); if (flag) scene.add(flag);

  // сетки для быстрых проверок: здания (столкновения) и мосты (высота настила)
  const CELL = 40, grid = new Map(), deckGrid = new Map();
  const key = (x, z) => ((x / CELL) | 0) + ',' + ((z / CELL) | 0);
  for (const f of bld.foot) for (let x = Math.floor(f.minx / CELL); x <= Math.floor(f.maxx / CELL); x++) for (let z = Math.floor(f.minz / CELL); z <= Math.floor(f.maxz / CELL); z++) {
    const k = x + ',' + z; (grid.get(k) || grid.set(k, []).get(k)).push(f);
  }
  for (let i = 0; i < deck.length; i += 3) { const k = Math.floor(deck[i] / 8) + ',' + Math.floor(deck[i + 1] / 8); (deckGrid.get(k) || deckGrid.set(k, []).get(k)).push(deck[i], deck[i + 1], deck[i + 2]); }
  const inside = (x, z) => {
    const list = grid.get(Math.floor(x / CELL) + ',' + Math.floor(z / CELL)); if (!list) return false;
    for (const f of list) {
      if (x < f.minx || x > f.maxx || z < f.minz || z > f.maxz) continue;
      let c = false; const r = f.ring;
      for (let i = 0, j = r.length - 1; i < r.length; j = i++) if ((r[i][1] > z) !== (r[j][1] > z) && x < (r[j][0] - r[i][0]) * (z - r[i][1]) / (r[j][1] - r[i][1]) + r[i][0]) c = !c;
      if (c) return true;
    }
    return false;
  };
  const groundAt = (x, z, near) => {
    let y = T.height(x, z);
    const gx = Math.floor(x / 8), gz = Math.floor(z / 8);
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) {
      const l = deckGrid.get((gx + a) + ',' + (gz + b)); if (!l) continue;
      for (let i = 0; i < l.length; i += 3) if (Math.hypot(l[i] - x, l[i + 1] - z) < 9 && Math.abs(l[i + 2] - near) < 5) y = Math.max(y, l[i + 2]);
    }
    return y;
  };

  // ориентиры: подписи и список
  const labels = city.landmarks.map(lm => {
    const el = document.createElement('div'); el.className = 'label'; el.textContent = lm.name;
    el.addEventListener('click', () => flyTo(lm));
    document.body.appendChild(el);
    lm.y = T.height(lm.x, lm.z);
    return { lm, el };
  });
  $('places').innerHTML = '';
  for (const lm of city.landmarks) {
    const b = document.createElement('button'); b.textContent = lm.name;
    b.addEventListener('click', () => { flyTo(lm); togglePlaces(false); });
    $('places').appendChild(b);
  }

  // управление обзором
  const controls = new MapControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.08;
  controls.maxPolarAngle = 1.48; controls.minDistance = 25; controls.maxDistance = 9000;
  controls.screenSpacePanning = false;
  const fp = city.flag || { x: 0, z: 0 };
  controls.target.set(fp.x - 150, T.height(fp.x - 150, fp.z + 150), fp.z + 150);
  camera.position.set(fp.x + 650, 520, fp.z + 1050);
  if (saved?.cam?.length === 6) { camera.position.fromArray(saved.cam, 0); controls.target.fromArray(saved.cam, 3); }
  controls.update();

  let fly = null;
  function flyTo(lm) {
    setMode('orbit');
    const tgt = new THREE.Vector3(lm.x, lm.y + Math.min(lm.h, 60) * 0.4, lm.z);
    const dir = camera.position.clone().sub(controls.target); dir.y = 0; dir.normalize();
    const dist = Math.max(260, lm.h * 5);
    const pos = tgt.clone().addScaledVector(dir, dist * 0.85); pos.y = tgt.y + dist * 0.5;
    fly = { t: 0, p0: camera.position.clone(), t0: controls.target.clone(), p1: pos, t1: tgt };
  }

  // машина
  const car = buildCar(); car.visible = false; scene.add(car);
  const st = { x: 0, z: 0, yaw: 0, v: 0, y: 0 };
  const keys = { up: false, down: false, left: false, right: false };
  function spawn() {
    let best = null, bd = Infinity;
    for (const r of roads.drive) if (r.code <= 1) for (let i = 0; i < r.p.length - 1; i++) {
      const d = Math.hypot(r.p[i][0] - fp.x, r.p[i][1] - fp.z);
      if (d < bd && d > 60) { bd = d; best = [r.p[i], r.p[i + 1]]; }
    }
    if (!best) best = [[0, 0], [0, -1]];
    const [a, b] = best;
    Object.assign(st, { x: a[0], z: a[1], v: 0, yaw: Math.atan2(-(b[0] - a[0]), -(b[1] - a[1])) });
    st.y = T.height(st.x, st.z);
  }
  const keyMap = { ArrowUp: 'up', KeyW: 'up', ArrowDown: 'down', KeyS: 'down', ArrowLeft: 'left', KeyA: 'left', ArrowRight: 'right', KeyD: 'right' };
  addEventListener('keydown', e => { if (keyMap[e.code] && mode === 'drive') { keys[keyMap[e.code]] = true; e.preventDefault(); } });
  addEventListener('keyup', e => { if (keyMap[e.code]) keys[keyMap[e.code]] = false; });
  for (const b of document.querySelectorAll('.pad button')) {
    const k = b.dataset.k;
    const on = e => { e.preventDefault(); keys[k] = true; b.classList.add('on'); b.setPointerCapture?.(e.pointerId); };
    const off = () => { keys[k] = false; b.classList.remove('on'); };
    b.addEventListener('pointerdown', on); b.addEventListener('pointerup', off); b.addEventListener('pointercancel', off); b.addEventListener('lostpointercapture', off);
  }
  if (MOBILE) document.body.classList.add('touch');

  let mode = 'orbit', snapCam = false;
  function setMode(m) {
    mode = m;
    document.body.classList.toggle('drive', m === 'drive');
    $('btnOrbit').setAttribute('aria-pressed', m === 'orbit');
    $('btnDrive').setAttribute('aria-pressed', m === 'drive');
    controls.enabled = m === 'orbit';
    car.visible = m === 'drive';
    if (m === 'drive') { if (!st.y) spawn(); fly = null; snapCam = true; }
    else { controls.target.set(st.x || controls.target.x, controls.target.y, st.z || controls.target.z); }
  }
  $('btnOrbit').onclick = () => setMode('orbit');
  $('btnDrive').onclick = () => setMode('drive');
  function togglePlaces(force) {
    const open = force ?? !$('places').classList.contains('open');
    $('places').classList.toggle('open', open); $('btnPlaces').setAttribute('aria-expanded', open);
  }
  $('btnPlaces').onclick = () => togglePlaces();
  if (saved?.mode === 'drive' && saved.car) { Object.assign(st, saved.car); setMode('drive'); }

  window.claude?.hot?.snapshot?.(() => ({ mode, cam: [...camera.position.toArray(), ...controls.target.toArray()], car: { ...st } }));

  addEventListener('resize', () => { camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });

  const clock = new THREE.Clock(), v3 = new THREE.Vector3(), camGoal = new THREE.Vector3(), look = new THREE.Vector3();
  function drive(dt) {
    const acc = keys.up ? (st.v < 0 ? 14 : 6.5) : 0, brk = keys.down ? (st.v > 0.5 ? 13 : 4) : 0;
    st.v += (acc - brk) * dt;
    st.v -= st.v * 0.18 * dt + Math.sign(st.v) * 0.6 * dt * (keys.up || keys.down ? 0 : 1);
    st.v = clamp(st.v, -9, 36);
    if (Math.abs(st.v) < 0.05 && !keys.up && !keys.down) st.v = 0;
    const steer = (keys.left ? 1 : 0) - (keys.right ? 1 : 0);
    st.yaw += steer * dt * clamp(st.v / 7, -1, 1) * (1.5 - Math.min(Math.abs(st.v) / 50, 0.7));
    const fx = -Math.sin(st.yaw), fz = -Math.cos(st.yaw);
    const nx = st.x + fx * st.v * dt, nz = st.z + fz * st.v * dt;
    const nose = st.v >= 0 ? 2.3 : -2.3;
    if (inside(nx + fx * nose, nz + fz * nose) || inside(nx + fx * nose - fz * 0.9, nz + fz * nose + fx * 0.9) || inside(nx + fx * nose + fz * 0.9, nz + fz * nose - fx * 0.9)) st.v *= -0.25;
    else { st.x = nx; st.z = nz; }
    const yf = groundAt(st.x + fx * 1.5, st.z + fz * 1.5, st.y), yb = groundAt(st.x - fx * 1.5, st.z - fz * 1.5, st.y);
    st.y = (yf + yb) / 2;
    car.position.set(st.x, st.y + 0.05, st.z);
    car.rotation.set(Math.atan2(yf - yb, 3), st.yaw, 0, 'YXZ');
    $('speed').textContent = Math.round(Math.abs(st.v) * 3.6);
    camGoal.set(st.x - fx * 11, st.y + 4.2, st.z - fz * 11);
    camGoal.y = Math.max(camGoal.y, T.height(camGoal.x, camGoal.z) + 1.5);
    if (snapCam) { camera.position.copy(camGoal); snapCam = false; } else camera.position.lerp(camGoal, 1 - Math.exp(-dt * 5));
    look.set(st.x + fx * 6, st.y + 1.4, st.z + fz * 6);
    camera.lookAt(look);
  }

  function frame() {
    const dt = Math.min(clock.getDelta(), 0.05), time = clock.elapsedTime;
    if (mode === 'drive') drive(dt);
    else {
      if (fly) {
        fly.t = Math.min(1, fly.t + dt / 1.6); const e = fly.t * fly.t * (3 - 2 * fly.t);
        camera.position.lerpVectors(fly.p0, fly.p1, e); controls.target.lerpVectors(fly.t0, fly.t1, e);
        if (fly.t >= 1) fly = null;
      }
      controls.update();
      const gy = T.height(camera.position.x, camera.position.z) + 8;
      if (camera.position.y < gy) camera.position.y = gy;
    }
    // тени следуют за тем, на что смотрим
    const focus = mode === 'drive' ? car.position : controls.target;
    const span = mode === 'drive' ? 260 : clamp(camera.position.distanceTo(controls.target) * 0.9, 300, 1400);
    Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span }); sun.shadow.camera.updateProjectionMatrix();
    sun.target.position.copy(focus); sun.position.copy(focus).addScaledVector(sunDir, 3000);
    if (flag) flag.userData.wave(time);
    for (const { lm, el } of labels) {
      v3.set(lm.x, lm.y + lm.h + 12, lm.z);
      const d = camera.position.distanceTo(v3);
      v3.project(camera);
      const show = v3.z < 1 && Math.abs(v3.x) < 1.1 && Math.abs(v3.y) < 1.1 && d < (mode === 'drive' ? 900 : 7000);
      el.style.display = show ? '' : 'none';
      if (show) el.style.transform = `translate(${(v3.x + 1) / 2 * innerWidth}px,${(1 - v3.y) / 2 * innerHeight}px) translate(-50%,-100%)`;
    }
    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }
  $('loader').remove();
  frame();
}

const boot = data => start(data || {}).catch(err => {
  console.error(err);
  $('loadText').textContent = 'Не удалось построить город: ' + err.message;
});
window.claude?.hot?.ready ? window.claude.hot.ready(boot) : boot(window.claude?.hot?.data);
