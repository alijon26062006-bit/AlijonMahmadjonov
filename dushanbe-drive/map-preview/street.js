// Улица как настоящая: светофоры с секундами и пешеходными секциями, дорожные знаки, камеры, бордюры.
// Знаки нарисованы по общим для СНГ образцам (Венская конвенция). Места знаков и камер вычислены по карте,
// а не сняты на улицах: настоящие могут стоять иначе.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const PI = Math.PI, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const hash = (a, b) => { const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return s - Math.floor(s); };
function tex(w, h, draw) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
function colored(geo, hex) {
  const g = geo.index ? geo.toNonIndexed() : geo, c = new THREE.Color(hex), n = g.attributes.position.count, a = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) a.set([c.r, c.g, c.b], i * 3);
  g.setAttribute('color', new THREE.BufferAttribute(a, 3)); g.deleteAttribute('uv'); return g;
}
const box = (w, h, d, x, y, z, hex) => colored(new THREE.BoxGeometry(w, h, d).translate(x, y, z), hex);
const cyl = (r1, r2, h, x, y, z, hex, seg = 8) => colored(new THREE.CylinderGeometry(r1, r2, h, seg).translate(x, y, z), hex);

// Сигналы: у каждого перекрёстка свой круг, своя длина зелёного на каждой улице и свой сдвиг (data/signals.json, tools/signals.mjs).
// Машинам: зелёный (последние 3 с мигает), 3 с жёлтый, красный (последние 2 с — с жёлтым). Пешеходам через ту же дорогу —
// отдельная фаза: зелёный загорается через 2 с после красного машинам и гаснет за время, нужное, чтобы дойти.
const YEL = 3, ALLRED = 2;
export function planOf(S, key, i, group) { const id = S?.t?.[key]?.[i], [C, off, g0, g1] = S?.j?.[id] || [46, 0, 20, 16], k = group ? 1 : 0; return { C, g: k ? g1 : g0, at: k ? g0 + YEL + ALLRED : 0, off, id: id ?? -1 }; }
export const cycle = (L, t) => { const p = L.plan; return ((t + p.off - p.at) % p.C + p.C) % p.C; };
export const pedWindow = L => { const p = L.plan, a = p.g + YEL + 2; return [a, Math.max(a + 6, p.C - 2 - Math.min(9, Math.ceil(L.len / 1.4)))]; };
export const pedGreen = (L, t) => { const s = cycle(L, t), [a, b] = pedWindow(L); return s >= a && s < b; };

// ---------- картинки ----------
export const SIGN = { ped: 0, main: 1, yield: 2, noentry: 3, oneway: 4, bus: 5, camera: 6, stop: 7, kids: 8, 5: 15, 10: 16, 20: 17, 30: 18, 40: 19, 50: 20, 60: 21, 70: 22, 90: 23, zone: 24, zoneEnd: 25, park: 26 }; // zone — 5.38 «Жилая зона», 5.39 — её конец
function signAtlas() {
  return tex(1024, 512, g => {
    const C = 128, BLUE = '#1553b7', RED = '#d3212b', at = (i, fn) => { g.save(); g.translate((i % 8) * C, Math.floor(i / 8) * C); fn(); g.restore(); };
    const rr = (x, y, w, h, r, fill) => { g.beginPath(); g.roundRect(x, y, w, h, r); g.fillStyle = fill; g.fill(); };
    const poly = (pts, fill, stroke, lw) => { g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.lineJoin = 'round'; if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw; g.stroke(); } g.fillStyle = fill; g.fill(); };
    const man = (x, y, s, run) => { // человечек
      g.strokeStyle = g.fillStyle = '#111'; g.lineCap = 'round'; g.lineWidth = 5.5 * s; g.beginPath(); g.arc(x + 2 * s, y - 27 * s, 5 * s, 0, 7); g.fill();
      const l = (a, b, c, d) => { g.beginPath(); g.moveTo(x + a * s, y + b * s); g.lineTo(x + c * s, y + d * s); g.stroke(); };
      l(1, -18, -2, 0); l(-2, 0, -11, 20); l(-2, 0, 9, 19); l(1, -15, -10, -5); l(1, -15, 11, -7); if (run) { l(9, 19, 15, 16); l(-11, 20, -16, 14); }
    };
    at(SIGN.ped, () => { rr(8, 8, 112, 112, 10, '#fff'); rr(11, 11, 106, 106, 8, BLUE); poly([[64, 22], [108, 104], [20, 104]], '#fff'); g.fillStyle = '#111'; for (let i = 0; i < 4; i++) g.fillRect(40 + i * 13, 93, 8, 8); man(64, 72, 0.82); });
    for (const end of [0, 1]) at(end ? SIGN.zoneEnd : SIGN.zone, () => { rr(4, 20, 120, 88, 9, '#fff'); rr(7, 23, 114, 82, 7, BLUE); g.fillStyle = '#fff'; g.fillRect(74, 52, 36, 34); poly([[70, 54], [92, 34], [114, 54]], '#fff'); g.fillStyle = BLUE; g.fillRect(86, 66, 11, 20); rr(18, 74, 34, 13, 4, '#fff'); rr(25, 65, 20, 12, 4, '#fff'); g.fillStyle = '#fff'; for (const x of [26, 44]) { g.beginPath(); g.arc(x, 88, 4.5, 0, 7); g.fill(); } g.beginPath(); g.arc(61, 58, 4, 0, 7); g.fill(); g.fillRect(58, 63, 6, 14); g.fillRect(58, 76, 2.4, 11); g.fillRect(61.8, 76, 2.4, 11); if (end) { g.beginPath(); g.moveTo(12, 100); g.lineTo(116, 28); g.strokeStyle = RED; g.lineWidth = 9; g.stroke(); } });
    at(SIGN.park, () => { rr(8, 8, 112, 112, 10, '#fff'); rr(11, 11, 106, 106, 8, BLUE); g.fillStyle = '#fff'; g.font = '700 96px Arial, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('P', 66, 70); }); // 5.15 «Место стоянки»
    at(SIGN.main, () => { poly([[64, 6], [122, 64], [64, 122], [6, 64]], '#fff', '#111', 2); poly([[64, 26], [102, 64], [64, 102], [26, 64]], '#f6c20a'); });
    at(SIGN.yield, () => { poly([[10, 16], [118, 16], [64, 114]], '#fff', RED, 12); poly([[34, 28], [94, 28], [64, 84]], '#fff'); });
    at(SIGN.noentry, () => { g.beginPath(); g.arc(64, 64, 57, 0, 7); g.fillStyle = '#fff'; g.fill(); g.beginPath(); g.arc(64, 64, 53, 0, 7); g.fillStyle = RED; g.fill(); g.fillStyle = '#fff'; g.fillRect(24, 52, 80, 24); });
    at(SIGN.oneway, () => { rr(8, 8, 112, 112, 10, '#fff'); rr(11, 11, 106, 106, 8, BLUE); poly([[64, 20], [92, 56], [74, 56], [74, 106], [54, 106], [54, 56], [36, 56]], '#fff'); });
    at(SIGN.bus, () => { rr(18, 6, 92, 116, 8, '#fff'); rr(21, 9, 86, 110, 6, BLUE); rr(30, 20, 68, 68, 4, '#fff'); rr(38, 36, 52, 30, 5, '#111'); g.fillStyle = '#fff'; for (let i = 0; i < 3; i++) g.fillRect(42 + i * 16, 41, 12, 10); g.fillStyle = '#111'; for (const x of [50, 78]) { g.beginPath(); g.arc(x, 68, 6, 0, 7); g.fill(); } g.fillStyle = '#fff'; g.font = '700 20px Arial, sans-serif'; g.textAlign = 'center'; g.fillText('A', 64, 112); });
    at(SIGN.camera, () => { rr(8, 8, 112, 112, 10, '#fff'); rr(11, 11, 106, 106, 8, BLUE); rr(24, 24, 80, 80, 4, '#fff'); rr(34, 56, 44, 26, 4, '#111'); poly([[78, 62], [96, 54], [96, 84], [78, 76]], '#111'); g.strokeStyle = '#111'; g.lineWidth = 4; g.lineCap = 'round'; for (const a of [-2.3, -1.9, -1.5]) { g.beginPath(); g.moveTo(50 + Math.cos(a) * 20, 56 + Math.sin(a) * 20); g.lineTo(50 + Math.cos(a) * 30, 56 + Math.sin(a) * 30); g.stroke(); } });
    at(SIGN.stop, () => { rr(4, 4, 120, 120, 8, '#111'); rr(8, 10, 112, 108, 6, '#fff'); g.fillStyle = '#111'; g.font = '700 40px Arial, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.save(); g.translate(64, 66); g.scale(1, 2); g.fillText('СТОП', 0, 0); g.restore(); });
    at(SIGN.kids, () => { poly([[64, 14], [116, 108], [12, 108]], '#fff', RED, 12); poly([[64, 36], [98, 98], [30, 98]], '#fff'); man(52, 80, 0.62, true); man(76, 84, 0.5, true); });
    for (const v of [5, 10, 20, 30, 40, 50, 60, 70, 90]) at(SIGN[v], () => { g.beginPath(); g.arc(64, 64, 57, 0, 7); g.fillStyle = RED; g.fill(); g.beginPath(); g.arc(64, 64, 43, 0, 7); g.fillStyle = '#fff'; g.fill(); g.fillStyle = '#111'; g.font = `700 ${v < 10 ? 62 : 52}px Arial, sans-serif`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(v, 64, 68); });
  });
}
function glyphAtlas() { // цифры табло и человечки пешеходного светофора: 4 × 4 ячейки
  const t = tex(256, 256, g => {
    g.fillStyle = '#fff'; g.strokeStyle = '#fff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.font = '700 66px Arial, sans-serif'; g.lineCap = g.lineJoin = 'round';
    for (let d = 0; d < 10; d++) g.fillText(d, (d % 4) * 64 + 32, Math.floor(d / 4) * 64 + 36);
    const man = (c, walk) => { const x = (c % 4) * 64 + 32, y = Math.floor(c / 4) * 64 + 32, l = (a, b, d, e) => { g.beginPath(); g.moveTo(x + a, y + b); g.lineTo(x + d, y + e); g.stroke(); }; g.beginPath(); g.arc(x + (walk ? 2 : 0), y - 22, 6, 0, 7); g.fill(); g.lineWidth = 7;
      if (walk) { l(1, -12, -2, 4); l(-2, 4, -12, 24); l(-2, 4, 10, 23); l(1, -10, -11, 0); l(1, -10, 12, -3); } else { g.lineWidth = 9; l(0, -11, 0, 6); g.lineWidth = 6; l(-3, 6, -4, 26); l(3, 6, 4, 26); l(-8, -10, -9, 6); l(8, -10, 9, 6); } };
    man(10, false); man(11, true);
    g.globalCompositeOperation = 'destination-out'; g.fillStyle = '#000'; for (let i = 0; i < 256; i += 5) { g.fillRect(i, 0, 1, 256); g.fillRect(0, i, 256, 1); } // точки, как у светодиодного табло
  });
  return t;
}
// Ячейка картинки приходит в красном канале цвета экземпляра: так у каждой таблички своя картинка без лишних буферов.
function cellPatch(mat, cols, rows, extraV = '', extraF = '') {
  mat.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, mat.userData.uniforms || {});
    sh.vertexShader = sh.vertexShader.replace('#include <color_vertex>', `#include <color_vertex>
      float cellNo = floor(vColor.r * ${(cols * rows).toFixed(1)}); float cellKind = floor(vColor.g * 4.0 + 0.5);
      vMapUv = (vMapUv + vec2(mod(cellNo, ${cols.toFixed(1)}), ${(rows - 1).toFixed(1)} - floor(cellNo / ${cols.toFixed(1)}))) / vec2(${cols.toFixed(1)}, ${rows.toFixed(1)});
      vColor = vec3(1.0); ${extraV}`);
    if (extraF) sh.fragmentShader = 'uniform float signGlow;\n' + sh.fragmentShader.replace('#include <map_fragment>', '#include <map_fragment>\n' + extraF);
  };
  mat.customProgramCacheKey = () => 'cell' + cols + rows + extraV.length + extraF.length;
  return mat;
}
const cellColor = new THREE.Color();
const setCell = (mesh, i, cell, total, kind = 0) => mesh.setColorAt(i, cellColor.setRGB((cell + 0.5) / total, kind / 4, 0));

export function createStreet({ scene, H, MOBILE, limits, pois }) {
  const glow = { value: 0 };
  const metal = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.55, metalness: 0.35 });
  const lensMat = new THREE.MeshBasicMaterial({ toneMapped: false });
  const glyphMat = cellPatch(new THREE.MeshBasicMaterial({ map: glyphAtlas(), alphaTest: 0.3, toneMapped: false }), 4, 4,
    'vColor = cellKind < 0.5 ? vec3(1.0, 0.13, 0.08) : cellKind < 1.5 ? vec3(0.12, 1.0, 0.38) : vec3(1.0, 0.72, 0.1);');
  const signMat = cellPatch(new THREE.MeshStandardMaterial({ map: signAtlas(), alphaTest: 0.5, side: THREE.DoubleSide, roughness: 0.6 }), 8, 4, '',
    'if (!gl_FrontFacing) diffuseColor.rgb = vec3(0.36, 0.38, 0.4); else totalEmissiveRadiance += diffuseColor.rgb * signGlow;');
  signMat.userData.uniforms = { signGlow: glow };
  const curbMat = new THREE.MeshStandardMaterial({ color: '#b3aea2', roughness: 0.95, side: THREE.DoubleSide });
  const stripe = tex(2, 2, g => { g.fillStyle = '#dedcd5'; g.fillRect(0, 0, 2, 2); g.fillStyle = '#303133'; g.fillRect(0, 0, 1, 2); }); stripe.wrapS = THREE.RepeatWrapping; stripe.magFilter = THREE.NearestFilter;
  const paving = tex(256, 256, g => { // тротуарная плитка, кусок 2 × 2 м
    g.fillStyle = '#8b867c'; g.fillRect(0, 0, 256, 256); let r = 7; const rnd = () => (r = (r * 16807) % 2147483647) / 2147483647;
    for (let j = 0; j < 20; j++) for (let i = -1; i < 10; i++) { const l = 62 + rnd() * 9, red = rnd() < 0.12; g.fillStyle = red ? `hsl(14,22%,${l - 6}%)` : `hsl(40,7%,${l}%)`; g.fillRect(i * 25.6 + (j % 2) * 12.8 + 0.8, j * 12.8 + 0.8, 24, 11.2); }
    for (let i = 0; i < 2600; i++) { g.fillStyle = `rgba(${rnd() < 0.5 ? '0,0,0' : '255,255,255'},${rnd() * 0.07})`; g.fillRect(rnd() * 256, rnd() * 256, 2, 2); }
  }); paving.wrapS = paving.wrapT = THREE.RepeatWrapping;
  const paveMat = new THREE.MeshStandardMaterial({ map: paving, roughness: 0.95, side: THREE.DoubleSide });
  const KERB = 0.13, WALK = 2.6, SKIRT = 1.3;
  const curbStripe = new THREE.MeshStandardMaterial({ map: stripe, roughness: 0.9, side: THREE.DoubleSide });

  // --- детали светофора; +x — по ходу машин, +z — от дороги, столб в начале координат ---
  const head = (x, y, z, plate) => { // трёхсекционный, стёкла смотрят в −x
    const o = [box(0.26, 1.04, 0.36, x, y, z, '#151617')];
    for (let b = -1; b <= 1; b++) o.push(box(0.2, 0.03, 0.34, x - 0.2, y + b * 0.33 + 0.165, z, '#0e0f10'), box(0.2, 0.2, 0.025, x - 0.2, y + b * 0.33 + 0.06, z - 0.165, '#0e0f10'), box(0.2, 0.2, 0.025, x - 0.2, y + b * 0.33 + 0.06, z + 0.165, '#0e0f10'));
    if (plate) o.push(box(0.03, 1.36, 0.72, x + 0.12, y, z, '#101112'), box(0.034, 0.05, 0.72, x + 0.12, y + 0.68, z, '#e6e6e2'), box(0.034, 0.05, 0.72, x + 0.12, y - 0.68, z, '#e6e6e2'), box(0.034, 1.36, 0.05, x + 0.12, y, z - 0.36, '#e6e6e2'), box(0.034, 1.36, 0.05, x + 0.12, y, z + 0.36, '#e6e6e2'));
    return o;
  };
  const camera = (x, y, z) => [box(0.46, 0.17, 0.17, x, y, z, '#eceff1'), box(0.54, 0.025, 0.22, x - 0.03, y + 0.1, z, '#f6f7f8'), box(0.03, 0.11, 0.11, x - 0.24, y, z, '#0c0d0e'), box(0.06, 0.2, 0.06, x + 0.1, y + 0.2, z, '#5a5f64')];
  const GREY = '#5a5f64';
  const postGeo = mergeGeometries([cyl(0.08, 0.11, 6.4, 0, 3.2, 0, GREY), cyl(0.2, 0.22, 0.22, 0, 0.11, 0, '#44484c'),
    ...head(-0.26, 3.1, 0), box(0.2, 0.46, 0.5, -0.24, 3.98, 0, '#151617'),                 // секции и табло на столбе
    box(0.34, 1.06, 0.2, 0, 2.48, -0.22, '#151617'), box(0.34, 0.03, 0.2, 0, 3.02, -0.3, '#0e0f10'), // пешеходная секция
    box(0.95, 0.06, 0.06, -0.42, 6.3, 0, GREY), ...camera(-0.85, 6.1, 0)]);
  const armGeo = mergeGeometries([box(0.1, 0.1, 1, 0, 6.0, -0.5, GREY), box(0.04, 0.04, 1, 0, 6.12, -0.5, GREY)]);
  const overGeo = mergeGeometries([box(0.06, 0.34, 0.06, 0, 5.84, 0, GREY), ...head(-0.14, 5.14, 0, true), box(0.2, 0.5, 0.5, -0.1, 5.14, -0.66, '#151617'), box(0.05, 0.05, 0.3, 0, 5.3, -0.36, GREY)]);
  const radarGeo = mergeGeometries([cyl(0.09, 0.13, 6.2, 0, 3.1, 0, '#6a7075'), cyl(0.22, 0.24, 0.22, 0, 0.11, 0, '#44484c'), box(0.1, 0.1, 3.6, 0, 6.0, -1.75, '#6a7075'),
    ...camera(-0.2, 5.78, -1.3), ...camera(-0.2, 5.78, -2.9), box(0.1, 0.3, 0.5, -0.1, 5.76, -2.1, '#1a1b1c'), box(0.3, 0.5, 0.36, 0.05, 1.3, 0.22, '#9aa1a6')]);
  const lensGeo = new THREE.CircleGeometry(0.125, 14).rotateY(-PI / 2);
  const quadGeo = new THREE.PlaneGeometry(1, 1);
  const signPole = new THREE.CylinderGeometry(0.035, 0.035, 1, 6).translate(0, 0.5, 0);
  const poleMat = new THREE.MeshStandardMaterial({ color: '#8b9196', roughness: 0.5, metalness: 0.5 });
  const LENS = ['#ff2a1a', '#ffb400', '#1dff62', '#2b0c0a', '#2a2006', '#07260f'].map(c => new THREE.Color(c));
  const mtx = new THREE.Matrix4(), quat = new THREE.Quaternion(), pos = new THREE.Vector3(), scl = new THREE.Vector3(), Y = new THREE.Vector3(0, 1, 0), zero = new THREE.Matrix4().makeScale(0, 0, 0);
  const put = (mesh, i, x, y, z, yaw, sx = 1, sy = 1, sz = 1) => { quat.setFromAxisAngle(Y, yaw); mtx.compose(pos.set(x, y, z), quat, scl.set(sx, sy, sz)); mesh.setMatrixAt(i, mtx); };
  const lightTiles = new Set();

  function buildLights(tile, group) {
    const Ls = tile.lights, n = Ls.length; if (!n) return;
    const posts = new THREE.InstancedMesh(postGeo, metal, n), arms = new THREE.InstancedMesh(armGeo, metal, n), overs = new THREE.InstancedMesh(overGeo, metal, n);
    const lens = new THREE.InstancedMesh(lensGeo, lensMat, n * 6), glyphs = new THREE.InstancedMesh(quadGeo, glyphMat, n * 8);
    Ls.forEach((L, i) => {
      const c = Math.cos(L.hd), s = Math.sin(L.hd), y = surface(tile, L.px, L.pz), arm = clamp(Math.hypot(L.px - L.x, L.pz - L.z), 2.6, 8), W = (lx, lz) => [L.px + lx * c - lz * s, L.pz + lx * s + lz * c];
      put(posts, i, L.px, y, L.pz, -L.hd); put(arms, i, L.px, y, L.pz, -L.hd, 1, 1, arm);
      const [ox, oz] = W(0, -arm); put(overs, i, ox, y, oz, -L.hd);
      const lensAt = (k, lx, ly, lz) => { const [x, z] = W(lx, lz); put(lens, i * 6 + k, x, y + ly, z, -L.hd); lens.setColorAt(i * 6 + k, LENS[3 + k % 3]); };
      for (let b = 0; b < 3; b++) { lensAt(b, -0.395, 3.43 - b * 0.33, 0); lensAt(3 + b, -0.275, 5.47 - b * 0.33, -arm); }
      const glyph = (k, lx, ly, lz, yaw, w, h) => { const [x, z] = W(lx, lz); put(glyphs, i * 8 + k, x, y + ly, z, yaw, w, h, 1); setCell(glyphs, i * 8 + k, 15, 16); };
      const fd = -L.hd - PI / 2, fp = -L.hd + PI; // к водителям и к пешеходам на той стороне
      glyph(0, -0.345, 3.98, -0.11, fd, 0.21, 0.34); glyph(1, -0.345, 3.98, 0.11, fd, 0.21, 0.34);
      glyph(2, -0.205, 5.14, -arm - 0.77, fd, 0.21, 0.36); glyph(3, -0.205, 5.14, -arm - 0.55, fd, 0.21, 0.36);
      glyph(4, 0, 2.62, -0.325, fp, 0.26, 0.26); glyph(5, 0, 2.3, -0.325, fp, 0.26, 0.26); glyph(6, 0.07, 2.88, -0.325, fp, 0.13, 0.2); glyph(7, -0.07, 2.88, -0.325, fp, 0.13, 0.2);
      const [fx, fz] = W(-1.05, 0); L.cam = [fx, y + 6.1, fz];
    });
    posts.castShadow = !MOBILE; arms.castShadow = overs.castShadow = false;
    tile.sig = { lens, glyphs, state: -1 }; group.add(posts, arms, overs, lens, glyphs); lightTiles.add(tile);
  }
  function updateLights(t) {
    const tick = Math.floor(t * 4), on = tick % 2 === 0;
    for (const tile of lightTiles) {
      const S = tile.sig; if (!S || S.state === tick) continue; S.state = tick;
      tile.lights.forEach((L, i) => {
        const s = cycle(L, t), { C, g: G } = L.plan, green = s < G && (s < G - 3 || on), yellow = s >= G && s < G + YEL || s >= C - 2, red = s >= G + YEL, [pa, pb] = pedWindow(L);
        for (let k = 0; k < 6; k++) { const b = k % 3, lit = b === 0 ? red : b === 1 ? yellow : green; S.lens.setColorAt(i * 6 + k, LENS[lit ? b : 3 + b]); }
        const n = s < G ? Math.ceil(G - s) : red ? Math.ceil(C - s) : -1, kind = s < G ? 1 : 0, show = n >= 0 && (s < G - 3 || s >= G || on);
        for (const k of [0, 2]) { setCell(S.glyphs, i * 8 + k, show && n > 9 ? Math.floor(n / 10) : 15, 16, kind); setCell(S.glyphs, i * 8 + k + 1, show ? n % 10 : 15, 16, kind); }
        const pg = s >= pa && s < pb, pn = pg ? Math.ceil(pb - s) : s < pa ? Math.ceil(pa - s) : Math.ceil(C + pa - s);
        setCell(S.glyphs, i * 8 + 4, pg ? 15 : 10, 16, 0); setCell(S.glyphs, i * 8 + 5, pg && (s < pb - 3 || on) ? 11 : 15, 16, 1);
        setCell(S.glyphs, i * 8 + 6, pn > 9 ? Math.floor(pn / 10) : 15, 16, pg ? 1 : 0); setCell(S.glyphs, i * 8 + 7, pn % 10, 16, pg ? 1 : 0);
      });
      S.lens.instanceColor.needsUpdate = S.glyphs.instanceColor.needsUpdate = true;
    }
  }

  // --- знаки и камеры ---
  const along = (w, s) => { // точка и направление на дороге на расстоянии s от начала
    if (!w.s) { w.s = [0]; for (let i = 1; i < w.p.length; i++) w.s.push(w.s[i - 1] + Math.hypot(w.p[i][0] - w.p[i - 1][0], w.p[i][1] - w.p[i - 1][1])); w.L = w.s[w.s.length - 1]; }
    let i = 1; while (i < w.s.length - 1 && w.s[i] < s) i++;
    const a = w.p[i - 1], b = w.p[i], l = w.s[i] - w.s[i - 1] || 1, k = clamp((s - w.s[i - 1]) / l, 0, 1);
    return { x: a[0] + (b[0] - a[0]) * k, z: a[1] + (b[1] - a[1]) * k, y: w.ys[i - 1] + (w.ys[i] - w.ys[i - 1]) * k, tx: (b[0] - a[0]) / l, tz: (b[1] - a[1]) / l };
  };
  function nearest(tile, x, z, max, maxCode = 4) { // ближайшая дорога квартала
    let best = max, hit = null;
    for (const w of tile.ways) {
      if (w.code > maxCode || w.bridge || x < w.box[0] - max || x > w.box[1] + max || z < w.box[2] - max || z > w.box[3] + max) continue;
      along(w, 0);
      for (let i = 1; i < w.p.length; i++) { const [ax, az] = w.p[i - 1], dx = w.p[i][0] - ax, dz = w.p[i][1] - az, l2 = dx * dx + dz * dz || 1, k = clamp(((x - ax) * dx + (z - az) * dz) / l2, 0, 1), d = Math.hypot(ax + dx * k - x, az + dz * k - z); if (d < best) { best = d; hit = { w, s: w.s[i - 1] + (w.s[i] - w.s[i - 1]) * k }; } }
    }
    return hit;
  }
  // Переход у светофора: «зебра» лежит между стоп-линией и перекрёстком. Если стоп-линия на карте стоит у самого
  // перекрёстка, отодвигаем её назад, чтобы «зебра» поместилась. Возвращает сдвиг стоп-линии и место «зебры».
  function crossing(tile, x, z, hd) {
    const hit = nearest(tile, x, z, 9, 3); if (!hit) return null;
    const w = hit.w, q = along(w, hit.s), c = Math.cos(hd), s = Math.sin(hd);
    const free = d => { const px = q.x + c * d, pz = q.z + s * d, cell = tile.roadGrid.get(Math.floor(px / 16) + ',' + Math.floor(pz / 16)); if (cell) for (const g of cell) { if (g[9] === w.id || g[8] > 4 || Math.abs(g[2] - q.y) > 3) continue; const dx = g[3] - g[0], dz = g[4] - g[1], l = Math.hypot(dx, dz) || 1; if (Math.abs(dx * c + dz * s) / l < 0.8 && distSeg(px, pz, g) < g[6] + 0.3) return false; } return true; };
    const shift = free(1.2) && free(3.2) && free(5.4) ? 0 : -4.4;
    return { shift, x: q.x + c * (shift + 3.1), z: q.z + s * (shift + 3.1), len: w.w - 0.5, wide: 4 };
  }
  function buildSigns(tile, group, stops) {
    const list = [], radars = [], seen = new Set(); tile.cams = [];
    const once = (key, x, z, step) => { const k = key + ':' + Math.round(x / step) + ':' + Math.round(z / step); if (seen.has(k)) return false; seen.add(k); return true; };
    const sign = (x, z, nx, nz, cell, w = 0.8, h = 0.8, y = 2.75, pole = true) => list.push({ x, z, nx, nz, cell, w, h, y, pole });
    // у дороги: справа по ходу dir на расстоянии s, лицом к тем, кто едет по ходу
    const road = (w, s, dir, cell, size = 0.8, key, step = 60) => {
      const q = along(w, clamp(s, 0, w.L)), tx = q.tx * dir, tz = q.tz * dir, x = q.x - tz * (w.w / 2 + 1.0), z = q.z + tx * (w.w / 2 + 1.0);
      if (key && !once(key + dir, x, z, step)) return null; sign(x, z, -tx, -tz, cell, size, size); return { x, z, tx, tz, q };
    };
    for (const q of tile.zebras) { // «Пешеходный переход» с обеих сторон
      if (tile.lights.some(L => Math.hypot(L.x - q.x, L.z - q.z) < 26)) continue;
      for (const d of [1, -1]) { const tx = -q.dz * d, tz = q.dx * d, r = q.len / 2 + 1.3; sign(q.x - tz * r - tx * 2.6, q.z + tx * r - tz * 2.6, -tx, -tz, SIGN.ped); }
    }
    for (const w of tile.ways) {
      if (w.bridge || w.mt < 1 || w.mt > 6) continue; along(w, 0);
      if (w.one && w.L > 45) { road(w, 7, 1, SIGN.oneway, 0.75, 'ow', 45); const q = along(w, w.L - 4); if (once('ne', q.x, q.z, 45)) sign(q.x + q.tz * (w.w / 2 + 1), q.z - q.tx * (w.w / 2 + 1), q.tx, q.tz, SIGN.noentry); }
      if (!w.one && w.code <= 3 && w.L > 110) { road(w, 22, 1, SIGN.main, 0.78, 'mn', 170); road(w, w.L - 22, -1, SIGN.main, 0.78, 'mn', 170); }
      if (w.code === 4 && w.L > 25) for (const [s, dir] of [[w.L, 1], [0, -1]]) { // выезд со двора на главную — «Уступите дорогу»
        if (w.one && dir < 0) continue;
        const e = along(w, s), cell = tile.roadGrid.get(Math.floor(e.x / 16) + ',' + Math.floor(e.z / 16)); if (!cell) continue;
        const main = cell.find(g => g[8] <= 3 && g[9] !== w.id && distSeg(e.x, e.z, g) < g[6] + 3); if (main) road(w, s - dir * (main[6] + 3.5), dir, SIGN.yield, 0.9, 'yl', 12);
      }
      // камера скорости на большой улице
      if (w.code <= 3 && w.L > 140 && hash(Math.round(w.p[0][0] / 40), Math.round(w.p[0][1] / 40)) < Math.min(0.45, w.L / 900)) for (const dir of w.one ? [1] : [1, -1]) {
        const s = w.L * (dir > 0 ? 0.55 : 0.45), q = along(w, s); if (tile.lights.some(L => Math.hypot(L.x - q.x, L.z - q.z) < 70) || !once('rd' + dir, q.x, q.z, 260)) continue;
        const tx = q.tx * dir, tz = q.tz * dir, px = q.x - tz * (w.w / 2 + 1.2), pz = q.z + tx * (w.w / 2 + 1.2), hd = Math.atan2(tz, tx), off = w.one ? 0 : w.w / 4, y = surface(tile, px, pz);
        radars.push({ x: px, z: pz, y, hd }); sign(px - tx * 0.12, pz - tz * 0.12, -tx, -tz, SIGN.camera, 0.7, 0.7, 2.7, false);
        tile.cams.push({ x: q.x - tz * off, z: q.z + tx * off, hd, half: w.one ? w.w / 2 : w.w / 4, t: -99, cam: [px - tx * 0.5 + tz * 2.1, y + 5.8, pz - tz * 0.5 - tx * 2.1] });
      }
    }
    if (limits) for (let i = 0; i < limits.p.length; i += 3) { // ограничения скорости — там, где они есть на карте
      const x = limits.p[i], z = limits.p[i + 1], v = limits.p[i + 2]; if (x < tile.ox || x >= tile.ox + 1000 || z < tile.oz || z >= tile.oz + 1000 || SIGN[v] === undefined) continue;
      const hit = nearest(tile, x, z, 12); if (!hit) continue;
      for (const dir of hit.w.one ? [1] : [1, -1]) road(hit.w, hit.s, dir, SIGN[v], 0.8, 'v' + v, 170);
    }
    for (const w of tile.ways) if (w.code === 4 && w.w < 5.5 && !w.bridge) { along(w, 0); if (w.L < 40) continue; for (const d of [1, -1]) { const e = d > 0 ? 0 : w.L, n = w.p[d > 0 ? 0 : w.p.length - 1]; // въезд в жилую зону и выезд — там, где улица примыкает к обычной
      if (!tile.ways.some(o => o !== w && o.code <= 4 && o.w > 5.5 && o.p.some(q => Math.hypot(q[0] - n[0], q[1] - n[1]) < 12))) continue; road(w, e + d * 9, d, SIGN.zone, 0.95, 'zn', 40); road(w, e + d * 9, -d, SIGN.zoneEnd, 0.95, 'ze', 40); } }
    for (const [x, z, r] of tile.psigns || []) sign(x, z, Math.cos(r), Math.sin(r), SIGN.park, 0.75, 0.75);
    for (const p of pois) { // «Дети» у школ
      if (p.c !== 4 || p.x < tile.ox || p.x >= tile.ox + 1000 || p.z < tile.oz || p.z >= tile.oz + 1000) continue;
      const hit = nearest(tile, p.x, p.z, 70); if (!hit || hit.w.L < 60) continue;
      road(hit.w, hit.s - 40, 1, SIGN.kids, 0.95, 'kd', 160); if (!hit.w.one) road(hit.w, hit.s + 40, -1, SIGN.kids, 0.95, 'kd', 160);
    }
    for (const L of tile.lights) { const c = Math.cos(L.hd), s = Math.sin(L.hd); sign(L.px - c * 0.13, L.pz - s * 0.13, -c, -s, SIGN.stop, 0.78, 0.4, 4.62, false); }
    for (const [x, z, rot] of stops) { const c = Math.cos(rot), s = Math.sin(rot), sx = x + 0.2 * c - 2.8 * s, sz = z + 0.2 * s + 2.8 * c; sign(sx, sz, -s, c, SIGN.bus, 0.62, 0.78, 2.72, false); sign(sx, sz, s, -c, SIGN.bus, 0.62, 0.78, 2.72, false); }
    if (list.length) {
      const poles = list.filter(o => o.pole), pm = new THREE.InstancedMesh(signPole, poleMat, Math.max(1, poles.length)), plates = new THREE.InstancedMesh(quadGeo, signMat, list.length);
      poles.forEach((o, i) => put(pm, i, o.x, surface(tile, o.x, o.z), o.z, 0, 1, o.y + o.h / 2 + 0.05, 1)); pm.count = poles.length;
      list.forEach((o, i) => { put(plates, i, o.x + o.nx * 0.05, surface(tile, o.x, o.z) + o.y, o.z + o.nz * 0.05, Math.atan2(o.nx, o.nz), o.w, o.h, 1); setCell(plates, i, o.cell, 32); });
      plates.castShadow = !MOBILE; group.add(pm, plates);
    }
    if (radars.length) { const rm = new THREE.InstancedMesh(radarGeo, metal, radars.length); radars.forEach((r, i) => put(rm, i, r.x, r.y, r.z, -r.hd)); rm.castShadow = !MOBILE; group.add(rm); }
    tile.signCount = list.length;
  }
  const distSeg = (x, z, g) => { const dx = g[3] - g[0], dz = g[4] - g[1], l2 = dx * dx + dz * dz || 1, k = clamp(((x - g[0]) * dx + (z - g[1]) * dz) / l2, 0, 1); return Math.hypot(g[0] + dx * k - x, g[1] + dz * k - z); };

  // --- бордюр и тротуар больших улиц; там, где примыкает другая дорога, их нет ---
  // Высота под ногами: на дороге — асфальт, рядом с большой улицей — тротуар (на 13 см выше асфальта), дальше — земля.
  function surface(tile, x, z) {
    const h = H(x, z), cell = tile.roadGrid.get(Math.floor(x / 16) + ',' + Math.floor(z / 16)); let road = -1e9, walk = -1e9;
    if (cell) for (const g of cell) {
      const dx = g[3] - g[0], dz = g[4] - g[1], k = clamp(((x - g[0]) * dx + (z - g[1]) * dz) / (dx * dx + dz * dz || 1), 0, 1), d = Math.hypot(g[0] + dx * k - x, g[1] + dz * k - z), ry = g[2] + (g[5] - g[2]) * k;
      if (d < g[6]) road = Math.max(road, ry); else if (g[10] && d < g[6] + WALK + SKIRT) { const cx = g[0] + dx * k, cz = g[1] + dz * k, ry = Math.max(g[2] + (g[5] - g[2]) * k, H(cx + (x - cx) / d * g[6], cz + (z - cz) / d * g[6]) + 0.035); walk = Math.max(walk, d < g[6] + WALK ? (d < g[6] + 0.3 ? ry + KERB : Math.max(ry + KERB, h + 0.03)) : ry + KERB + (h - ry - KERB) * (d - g[6] - WALK) / SKIRT); }
    }
    return road > -1e8 ? Math.max(h, road) : Math.max(h, walk);
  }
  function buildCurbs(tile, group) {
    const plain = { pos: [], uv: [], idx: [] }, striped = { pos: [], uv: [], idx: [] }, paved = { pos: [], uv: [], idx: [] }, STEP = MOBILE ? 4 : 3;
    const inRoad = (x, z, y, id) => { const cell = tile.roadGrid.get(Math.floor(x / 16) + ',' + Math.floor(z / 16)); if (cell) for (const g of cell) if (g[9] !== id && g[8] <= 5 && Math.abs(g[2] - y) < 3 && distSeg(x, z, g) < g[6] - 0.25) return true; return false; };
    const quad = (o, a, b, c, d, u0, u1, v0 = 0, v1 = 1) => { const k = o.pos.length / 3; o.pos.push(...a, ...b, ...c, ...d); o.uv.push(u0, v0, u1, v0, u1, v1, u0, v1); o.idx.push(k, k + 1, k + 2, k, k + 2, k + 3); };
    for (const w of tile.ways) {
      if (w.code > 3 || w.bridge) continue; const o = w.code <= 2 ? striped : plain, hw = w.w / 2, lift = KERB + (w.id % 5) * 0.004; let run = 0;
      for (let i = 1; i < w.p.length; i++) {
        const [ax, az] = w.p[i - 1], [bx, bz] = w.p[i], len = Math.hypot(bx - ax, bz - az); if (len < 0.3) continue;
        const tx = (bx - ax) / len, tz = (bz - az) / len, n = Math.max(1, Math.ceil(len / STEP)), ya = w.ys[i - 1], yb = w.ys[i];
        for (const side of [1, -1]) {
          const nx = -tz * side, nz = tx * side, P = (f, off, dy) => { const ex = ax + tx * len * f + nx * hw, ez = az + tz * len * f + nz * hw; return [ex + nx * off, Math.max(ya + (yb - ya) * f, H(ex, ez) + 0.035) + dy, ez + nz * off]; };
          const level = f => { let l = 0; for (const off of [0.15, 2, WALK + SKIRT - 0.2]) { const q = P(f, off, 0); if (inRoad(q[0], q[2], q[1], w.id)) break; l++; } return l; }; // 3 — полный тротуар, 2 — узкий, 1 — только бордюр
          const known = new Map(), lv = f => { let v = known.get(f); if (v === undefined) known.set(f, v = level(f)); return v; };
          for (const L of [3, 2, 1]) {
          const free = f => lv(f) === L, wide = L === 3 ? WALK : L === 2 ? 1.75 : 0.34, high = (q, up) => { q[1] = Math.max(q[1], H(q[0], q[2]) + up); return q; };
          const edge = (f0, f1) => { for (let k = 0; k < 4; k++) { const m = (f0 + f1) / 2; if (free(m)) f0 = m; else f1 = m; } return f0; }; // f0 свободно, f1 занято
          let from = -1, last = 0;
          for (let k = 0; k <= n + 1; k++) {
            const f = Math.min(1, k / n), ok = k <= n && free(f);
            if (ok && from < 0) from = k > 0 ? edge(f, (k - 1) / n) : 0;
            else if (!ok && from >= 0) {
              const f0 = from, f1 = k <= n ? edge(last, f) : 1; from = -1; if (f1 - f0 < 0.2 / len) continue;
              const u0 = (run + len * f0) / 2, u1 = (run + len * f1) / 2, ground = f => { const q = P(f, wide + (L === 3 ? SKIRT : 0.05), 0); q[1] = Math.min(H(q[0], q[2]), L < 3 ? q[1] : 1e9) - 0.04; return q; };
              const A = P(f0, 0.02, -0.03), B = P(f1, 0.02, -0.03), C = P(f1, 0.02, lift), D = P(f0, 0.02, lift), E = P(f1, 0.3, lift), F = P(f0, 0.3, lift), G = L > 1 ? high(P(f1, wide, lift), 0.03) : P(f1, wide, lift), I = L > 1 ? high(P(f0, wide, lift), 0.03) : P(f0, wide, lift), J = ground(f1), K = ground(f0);
              quad(o, A, B, C, D, u0, u1); quad(o, D, C, E, F, u0, u1);
              if (L > 1) quad(paved, F, E, G, I, u0, u1, 0.15, wide / 2); quad(L > 1 ? paved : plain, I, G, J, K, u0, u1, wide / 2, (wide + (L === 3 ? SKIRT : 0.2)) / 2);
              for (const f of [f0, f1]) { const t = P(f, 0.02, lift), e = L > 1 ? high(P(f, wide, lift), 0.03) : P(f, wide, lift), g2 = ground(f), l = P(f, 0.02, -0.5); quad(paved, t, e, [g2[0], g2[1] - 0.4, g2[2]], l, 0, 1, 0, 0.2); } // торец
            }
            if (ok) last = f;
          }
          }
        }
        run += len;
      }
    }
    for (const [o, mat] of [[plain, curbMat], [striped, curbStripe], [paved, paveMat]]) if (o.idx.length) {
      const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(o.pos, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(o.uv, 2)); g.setIndex(o.idx); g.computeVertexNormals();
      const m = new THREE.Mesh(g, mat); m.receiveShadow = true; group.add(m);
    }
  }

  // --- вспышка камеры ---
  const flashMat = new THREE.SpriteMaterial({ map: tex(64, 64, g => { const r = g.createRadialGradient(32, 32, 1, 32, 32, 32); r.addColorStop(0, '#fff'); r.addColorStop(0.3, '#dfe8ff'); r.addColorStop(1, '#000'); g.fillStyle = r; g.fillRect(0, 0, 64, 64); }), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, fog: false });
  const flashSprite = new THREE.Sprite(flashMat); flashSprite.visible = false; scene.add(flashSprite); let flashT = 0;
  return {
    buildLights, updateLights, buildSigns, buildCurbs, pedGreen, surface, crossing,
    drop(tile) { lightTiles.delete(tile); tile.sig = null; tile.cams = null; },
    night(n) { glow.value = 0.08 + n * 0.5; },
    flash(p) { if (!p) return; flashSprite.position.set(p[0], p[1], p[2]); flashSprite.visible = true; flashT = 0.28; },
    update(dt) { if (flashT > 0) { flashT -= dt; const k = Math.max(0, flashT / 0.28); flashSprite.scale.setScalar(2 + 9 * Math.sin(k * PI)); flashSprite.visible = flashT > 0; } },
  };
}
