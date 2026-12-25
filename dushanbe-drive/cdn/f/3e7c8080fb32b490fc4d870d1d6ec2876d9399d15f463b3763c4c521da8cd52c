// Дома города вблизи: рельефные фасады с отражением в стёклах, балконы, кондиционеры, подъезды и всё, что стоит на крышах.
// Контуры и этажность — из карты; рисунок фасадов и расстановка мелочей придуманы по типовым домам, это не съёмка конкретных зданий.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const PI = Math.PI;
function rng(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

// ---------- фасады ----------
// Плитка — 2 × 2 ячейки (окно на этаж). Рисуем сразу цвет, высоту (для рельефа) и блеск: стекло гладкое, стена шершавая.
export function facade(kind, S = 512) {
  const mk = () => { const c = document.createElement('canvas'); c.width = c.height = S; return c.getContext('2d', { willReadFrequently: true }); };
  const g = mk(), hg = mk(), mg = mk(), lg = mk(), rnd = rng(kind.length * 7 + kind.charCodeAt(0)), k = S / 256, C = 128;
  for (const q of [g, hg, mg, lg]) q.scale(k, k);
  g.fillStyle = '#fff'; g.fillRect(0, 0, 256, 256); hg.fillStyle = '#808080'; hg.fillRect(0, 0, 256, 256); mg.fillStyle = 'rgb(0,225,0)'; mg.fillRect(0, 0, 256, 256); lg.fillStyle = '#000'; lg.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 5200; i++) { g.fillStyle = `rgba(${rnd() < 0.7 ? '40,34,26' : '255,255,255'},${rnd() * 0.05})`; g.fillRect(rnd() * 256, rnd() * 256, 1 + rnd() * 2.5, 1 + rnd() * 2.5); }
  // прямоугольник: цвет, высота 0–255 (128 — плоскость стены)
  const rect = (x, y, w, h, color, z = 128) => { g.fillStyle = color; g.fillRect(x, y, w, h); hg.fillStyle = `rgb(${z},${z},${z})`; hg.fillRect(x, y, w, h); mg.fillStyle = 'rgb(0,190,0)'; mg.fillRect(x, y, w, h); };
  const relief = (x, y, w, h, z, shade = 0) => { if (shade) { g.fillStyle = `rgba(0,0,0,${shade})`; g.fillRect(x, y, w, h); } hg.fillStyle = `rgb(${z},${z},${z})`; hg.fillRect(x, y, w, h); };
  const shadow = (x, y, w, h) => { const q = g.createLinearGradient(0, y, 0, y + h); q.addColorStop(0, 'rgba(0,0,0,.42)'); q.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = q; g.fillRect(x, y, w, h); };
  const glass = (x, y, w, h, dark = 0) => {
    const q = g.createLinearGradient(x, y, x + w * 0.4, y + h); q.addColorStop(0, dark ? '#31424f' : '#4b6070'); q.addColorStop(1, dark ? '#111a21' : '#1d2a34'); g.fillStyle = q; g.fillRect(x, y, w, h);
    if (rnd() < 0.6 && w > 14) { const cw = w * (0.18 + rnd() * 0.22), t = ['#cfc6b2', '#b9a98a', '#d9d6cd', '#a8b0a4'][(rnd() * 4) | 0]; g.globalAlpha = 0.5; g.fillStyle = t; g.fillRect(x + 1, y + 1, cw, h - 2); if (rnd() < 0.6) g.fillRect(x + w - cw - 1, y + 1, cw, h - 2); g.globalAlpha = 1; } // занавески
    hg.fillStyle = 'rgb(70,70,70)'; hg.fillRect(x, y, w, h); mg.fillStyle = 'rgb(0,26,150)'; mg.fillRect(x, y, w, h);
    const warm = 200 + rnd() * 55, on = rnd() < 0.62 ? 1 : 0.12; lg.fillStyle = `rgb(${warm * on | 0},${warm * 0.74 * on | 0},${warm * 0.42 * on | 0})`; lg.fillRect(x, y, w, h);
  };
  const frame = (x, y, w, h, col, bars = [], t = 3.2) => { rect(x, y, w, t, col, 112); rect(x, y + h - t, w, t, col, 112); rect(x, y, t, h, col, 112); rect(x + w - t, y, t, h, col, 112); for (const b of bars) b[0] === 'v' ? rect(x + w * b[1] - t / 2, y, t, h, col, 112) : rect(x, y + h * b[1] - t / 2, w, t, col, 112); };
  const window3 = (x, y, w, h, col = '#f3f1ea', bars = [['v', 0.5]], dark = 0) => { glass(x, y, w, h, dark); shadow(x, y, w, h * 0.3); frame(x, y, w, h, col, bars); rect(x - 3, y + h, w + 6, 4, '#dedbd2', 176); g.fillStyle = 'rgba(0,0,0,.2)'; g.fillRect(x - 3, y + h + 4, w + 6, 4); };
  for (let cy = 0; cy < 2; cy++) for (let cx = 0; cx < 2; cx++) {
    const x = cx * C, y = cy * C;
    if (kind === 'gen') { // оштукатуренный дом с наличниками
      rect(x + 26, y + 20, 76, 84, '#faf7ef', 156); window3(x + 33, y + 27, 62, 70, '#efece3', [['v', 0.5], ['h', 0.3]]); relief(x, y + 121, C, 5, 150, 0.06);
    } else if (kind === 'sov') { // панельный дом: швы, окна, лоджии
      relief(x, y, C, 2.5, 80, 0.3); relief(x, y, 2.5, C, 80, 0.3);
      if (cx === 0) { window3(x + 32, y + 28, 64, 62, '#f1f0ec', [['v', cy ? 0.36 : 0.62], ...(cy ? [] : [['h', 0.72]])]); }
      else { rect(x + 12, y + 18, 104, 90, '#6d6a64', 60); glass(x + 20, y + 24, 60, 82, 1); frame(x + 20, y + 24, 60, 82, '#e8e6e0', [['v', 0.6]]); glass(x + 84, y + 24, 26, 82, 1); frame(x + 84, y + 24, 26, 82, '#e8e6e0'); shadow(x + 12, y + 18, 104, 46); }
    } else if (kind === 'mod') { // новая высотка: светлые пилоны, стеклянные эркеры
      if (cx === 1) { glass(x + 8, y + 2, 112, 98, 1); frame(x + 8, y + 2, 112, 98, '#4a4f55', [['v', 0.33], ['v', 0.67], ['h', 0.3]], 3); rect(x + 4, y + 100, 120, 28, '#d8c7a8', 168); g.fillStyle = 'rgba(0,0,0,.14)'; g.fillRect(x + 4, y + 124, 120, 4); }
      else { window3(x + 34, y + 20, 60, 84, '#4a4f55', [['v', 0.5]], 1); relief(x, y, 8, C, 176, 0.04); relief(x + 120, y, 8, C, 176, 0.04); }
      relief(x, y + 126, C, 2, 90, 0.16);
    } else if (kind === 'modb') { // высотка с горизонтальными поясами и французскими балконами
      rect(x, y + 104, C, 24, '#fffdf6', 160); glass(x + 10, y + 14, 50, 90, 1); frame(x + 10, y + 14, 50, 90, '#efeee9', [['v', 0.5]]); rect(x + 64, y + 14, 18, 90, '#b98f6a', 120);
      glass(x + 86, y + 14, 34, 90, 1); frame(x + 86, y + 14, 34, 90, '#efeee9'); shadow(x, y, C, 14);
      for (let i = 0; i < 9; i++) rect(x + 11 + i * 6, y + 70, 1.4, 34, '#23272b', 170); rect(x + 10, y + 68, 52, 3, '#23272b', 180);
    } else if (kind === 'modc') { // тёмно-красная и бежевая облицовка плиткой
      for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) relief(x + i * 32, y + j * 32, 31, 31, 132, rnd() * 0.06); for (let i = 0; i < 4; i++) { relief(x + i * 32 + 31, y, 1, C, 90, 0.18); relief(x, y + i * 32 + 31, C, 1, 90, 0.18); }
      window3(x + 24, y + 18, 80, 86, '#33383d', [['v', 0.33], ['h', 0.24]], 1);
    } else if (kind === 'civic') { // общественное здание: пилястры, высокие окна, карниз
      rect(x + 4, y, 16, C, '#fffdf7', 196); g.fillStyle = 'rgba(0,0,0,.16)'; g.fillRect(x + 20, y, 3, C); relief(x + 9, y, 2, C, 170, 0.07); relief(x + 13, y, 2, C, 170, 0.07);
      rect(x + 38, y + 8, 64, 106, '#fbf8ef', 150); window3(x + 44, y + 14, 52, 94, '#efece4', [['v', 0.5], ['h', 0.28]]); relief(x, y + 122, C, 6, 180, 0.05);
    } else if (kind === 'ind') {
      for (let i = 0; i < 16; i++) relief(x + i * 8, y, 4, C, 170, 0.09); if (cx === 0 && cy === 0) { glass(x + 20, y + 14, 88, 30, 1); frame(x + 20, y + 14, 88, 30, '#8b9196', [['v', 0.25], ['v', 0.5], ['v', 0.75]]); } relief(x, y + 124, C, 4, 90, 0.18);
    } else if (kind === 'house') {
      if (cx === 0) { rect(x + 36, y + 30, 56, 62, '#fffdf6', 156); window3(x + 41, y + 35, 46, 52, '#8a6a48', [['v', 0.5]]); } relief(x, y + 112, C, 16, 150, 0.2);
    } else if (kind === 'shop') { // первый этаж с витринами
      rect(x, y, C, 34, '#ffffff', 196); shadow(x, y + 34, C, 20); glass(x + 5, y + 38, 118, 78, 1); frame(x + 5, y + 38, 118, 78, '#7f868c', [['v', 0.33], ['v', 0.67], ['h', 0.2]], 3); rect(x, y + 116, C, 12, '#4c4a47', 150);
      g.fillStyle = 'rgba(30,30,30,.75)'; const n = 4 + (rnd() * 4 | 0); for (let i = 0; i < n; i++) g.fillRect(x + 16 + i * 96 / n, y + 11, 70 / n, 13 * (0.7 + rnd() * 0.3));
      g.globalAlpha = 0.35; for (let i = 0; i < 9; i++) { g.fillStyle = ['#e7c26a', '#c95f4a', '#7fb0c9', '#e8e4da', '#6f9a63'][(rnd() * 5) | 0]; g.fillRect(x + 12 + rnd() * 96, y + 70 + rnd() * 30, 5 + rnd() * 12, 12 + rnd() * 14); } g.globalAlpha = 1;
    } else { // стеклянный фасад
      glass(x, y, C, C, 1); const t = rnd() * 0.16; g.fillStyle = `rgba(190,215,235,${t})`; g.fillRect(x, y, C, C); rect(x, y, C, 4, '#c4ced6', 176); rect(x, y, 4, C, '#c4ced6', 176); rect(x, y + 98, C, 2.5, '#9fabb5', 160); g.fillStyle = 'rgba(20,34,46,.45)'; g.fillRect(x + 4, y + 100, C - 4, 28);
    }
  }
  // рельеф из высоты
  const hd = hg.getImageData(0, 0, S, S).data, nc = mk(), im = nc.createImageData(S, S), at = (i, j) => hd[(((j + S) % S) * S + (i + S) % S) * 4];
  for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) { const dx = (at(i - 1, j) - at(i + 1, j)) / 60, dy = (at(i, j + 1) - at(i, j - 1)) / 60, l = Math.hypot(dx, dy, 1), q = (j * S + i) * 4; im.data[q] = (dx / l * 0.5 + 0.5) * 255; im.data[q + 1] = (dy / l * 0.5 + 0.5) * 255; im.data[q + 2] = (1 / l * 0.5 + 0.5) * 255; im.data[q + 3] = 255; }
  nc.putImageData(im, 0, 0);
  const T = (c, srgb) => { const t = new THREE.CanvasTexture(c.canvas); if (srgb) t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8; return t; };
  return { map: T(g, true), normalMap: T(nc), rm: T(mg), light: T(lg, true) };
}

// ---------- мелочи на домах ----------
function tint(geo, hex) { const g = geo.index ? geo.toNonIndexed() : geo, c = new THREE.Color(hex), n = g.attributes.position.count, a = new Float32Array(n * 3); for (let i = 0; i < n; i++) a.set([c.r, c.g, c.b], i * 3); g.setAttribute('color', new THREE.BufferAttribute(a, 3)); g.deleteAttribute('uv'); return g; }
// коробка: x вдоль стены, y вверх, z от стены
const B = (w, h, d, x, y, z, c) => { const g = new THREE.BoxGeometry(w, h, d).translate(x, y, z); if (z > 0.1) { const i = [...g.index.array]; i.splice(30, 6); g.setIndex(i); } return tint(g, c); }; // грань у стены не видна — убираем
const G = '#26343f', F = '#efeee9';
const PARTS = {
  // открытый балкон: плита, ограждение с прутьями
  open: [B(1, 0.12, 1.1, 0, 0.0, 0.55, '#ffffff'), B(1, 0.06, 0.06, 0, 1.02, 1.06, '#4b4f53'), B(1, 0.7, 0.05, 0, 0.5, 1.06, '#ffffff'), B(0.02, 0.96, 1.05, -0.49, 0.52, 0.53, '#ffffff'), B(0.02, 0.96, 1.05, 0.49, 0.52, 0.53, '#ffffff')],
  // застеклённый балкон
  shut: [B(1, 0.12, 1.1, 0, 0.0, 0.55, '#ffffff'), B(1, 1.0, 0.08, 0, 0.5, 1.05, '#ffffff'), B(0.03, 1.0, 1.05, -0.485, 0.5, 0.53, '#ffffff'), B(0.03, 1.0, 1.05, 0.485, 0.5, 0.53, '#ffffff'), B(0.97, 1.36, 1.02, 0, 1.7, 0.53, G), B(1, 0.1, 1.1, 0, 2.42, 0.55, '#d9d6cd'), ...[-0.485, -0.16, 0.16, 0.485].map(x => B(0.03, 1.4, 0.07, x, 1.7, 1.05, F)), B(1, 0.06, 0.07, 0, 1.03, 1.06, F)],
  // кондиционер
  ac: [B(0.8, 0.55, 0.3, 0, 0, 0.22, '#e6e7e5'), B(0.46, 0.46, 0.02, -0.1, 0, 0.38, '#8c9194'), B(0.8, 0.04, 0.34, 0, -0.3, 0.2, '#5a5f63')],
  // подъезд: козырёк, дверь, ступени
  door: [B(2.6, 0.16, 1.7, 0, 2.7, 0.85, '#8c9094'), B(0.12, 2.6, 0.12, -1.15, 1.35, 1.55, '#73787c'), B(0.12, 2.6, 0.12, 1.15, 1.35, 1.55, '#73787c'), B(1.5, 2.3, 0.1, 0, 1.3, 0.04, '#3f4b45'), B(0.05, 2.3, 0.04, 0, 1.3, 0.11, '#1c211f'), B(3.0, 0.3, 1.8, 0, 0.0, 0.9, '#a9a49a'), B(3.4, 0.15, 2.2, 0, -0.08, 1.1, '#9b968c')],
  // на крыше
  vent: [B(1.4, 1.1, 0.8, 0, 0.55, 0, '#a5a097'), B(1.6, 0.12, 1.0, 0, 1.16, 0, '#7e7a73')],
  dish: [tint(new THREE.SphereGeometry(0.6, 10, 4, 0, PI * 2, 0, 0.9).rotateX(PI * 0.3).translate(0, 0.62, 0), '#e3e4e2'), B(0.06, 0.9, 0.06, 0, 0.45, 0, '#777c80')],
  tank: [tint(new THREE.CylinderGeometry(0.75, 0.75, 1.7, 12).translate(0, 1.35, 0), '#3f6f9f'), B(1.3, 0.5, 1.3, 0, 0.25, 0, '#6b6f73')],
  mast: [tint(new THREE.CylinderGeometry(0.04, 0.09, 7, 5).translate(0, 3.5, 0), '#c5c9cc'), B(0.9, 0.05, 0.05, 0, 5.4, 0, '#c5c9cc'), B(0.6, 0.05, 0.05, 0, 6.2, 0, '#c5c9cc')],
  hvac: [B(3.2, 1.5, 1.8, 0, 0.9, 0, '#c9ccce'), tint(new THREE.CylinderGeometry(0.6, 0.6, 0.2, 12).translate(-0.75, 1.7, 0), '#6b7176'), tint(new THREE.CylinderGeometry(0.6, 0.6, 0.2, 12).translate(0.75, 1.7, 0), '#6b7176')],
};

export function createHouses({ MOBILE }) {
  const geo = Object.fromEntries(Object.entries(PARTS).map(([k, p]) => [k, mergeGeometries(p)])), KEYS = Object.keys(geo);
  const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.7 });
  mat.onBeforeCompile = sh => { // красится только белое; тёмное стекло блестит
    sh.vertexShader = 'varying float vGl;\n' + sh.vertexShader.replace('#include <color_vertex>', `vColor = color; vGl = step(color.r, 0.03) * step(0.03, color.b);
      #ifdef USE_INSTANCING_COLOR
        if (color.r + color.g + color.b > 2.97) vColor = instanceColor;
      #endif`);
    sh.fragmentShader = 'varying float vGl;\n' + sh.fragmentShader.replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 0.1, vGl);').replace('#include <metalnessmap_fragment>', '#include <metalnessmap_fragment>\nmetalnessFactor = mix(metalnessFactor, 0.6, vGl);');
  };
  const CH = 10, R = MOBILE ? 75 : 220, tiles = new Set(), mtx = new THREE.Matrix4(), quat = new THREE.Quaternion(), pos = new THREE.Vector3(), scl = new THREE.Vector3(), Y = new THREE.Vector3(0, 1, 0), col = new THREE.Color();
  // список деталей дома; строится один раз вместе с кварталом, рисуется только вблизи
  function begin(tile) { tile.bits = { chunks: new Map(), live: new Map(), group: null }; tiles.add(tile); }
  function add(tile, part, x, y, z, yaw, w = 1, h = 1, r = 1, g = 1, b = 1) {
    const S = 1000 / CH, c = Math.max(0, Math.min(CH - 1, Math.floor((x - tile.ox) / S))) + CH * Math.max(0, Math.min(CH - 1, Math.floor((z - tile.oz) / S)));
    let l = tile.bits.chunks.get(c); if (!l) tile.bits.chunks.set(c, l = {}); (l[part] ??= []).push(x, y, z, yaw, w, h, r, g, b);
  }
  // стена: балконы стоят там же, где лоджии на картинке фасада (нечётные столбцы)
  function wall(tile, o) {
    const { ax, az, bx, bz, nx, nz, len, y0, rows, rowH, cols, kind, tex, seed, r, g, b, ground } = o; if (cols < 1 || rows < 1) return;
    const rnd = rng(seed), yaw = Math.atan2(nx, nz), cw = len / cols, tx = (bx - ax) / len, tz = (bz - az) / len, P = s => [ax + tx * s, az + tz * s];
    const bal = tex === 'sov' ? 1 : tex === 'mod' ? 0 : tex === 'modb' ? 0 : -1, first = ground ? 1 : 0;
    if (bal >= 0 && len > cw * 1.8) for (let c = 1; c < cols; c += 2) for (let q = first; q < rows; q++) {
      if (tex !== 'sov' && (c + (seed % 4)) % 4 !== 1) continue; const [x, z] = P((c + 0.5) * cw), closed = tex === 'sov' ? rnd() < 0.45 : false, paint = tex === 'sov' ? rnd() : 1, k = paint < 0.15 ? [0.62, 0.74, 0.82] : paint < 0.28 ? [0.82, 0.78, 0.6] : paint < 0.36 ? [0.66, 0.78, 0.66] : [Math.min(1, r * 1.06), Math.min(1, g * 1.06), Math.min(1, b * 1.06)];
      add(tile, closed ? 'shut' : 'open', x + nx * 0.02, y0 + q * rowH + rowH * 0.13, z + nz * 0.02, yaw, cw * 0.84, Math.min(1.08, rowH / 2.95), ...k);
    }
    if (kind === 6 || kind === 0 || kind === 8 || kind === 7) for (let c = 0; c < cols; c += tex === 'sov' ? 2 : 1) for (let q = 0; q < rows; q++) if (rnd() < 0.13) { const [x, z] = P((c + 0.94) * cw); add(tile, 'ac', x, y0 + q * rowH + rowH * 0.3, z, yaw); }
    if (ground && kind === 6 && len > 18) for (let c = 2; c < cols - 1; c += 6) { const [x, z] = P(c * cw + cw * 0.02); add(tile, 'door', x, y0 + 0.1, z, yaw); }
  }
  function roof(tile, pts, y, h, kind, seed) { // pts — точки внутри крыши
    const rnd = rng(seed + 5); let n = Math.min(pts.length, kind === 5 || kind === 2 ? 3 : 6);
    for (let i = 0; i < n; i++) { const [x, z] = pts[i], q = rnd(), part = kind === 5 || kind === 2 ? 'hvac' : q < 0.5 ? 'vent' : q < 0.72 ? 'dish' : q < 0.88 ? 'tank' : 'mast'; add(tile, part, x, y, z, rnd() * 6.28); }
  }
  function show(tile, c) {
    const l = tile.bits.chunks.get(c), out = [];
    for (const k of KEYS) { const a = l[k]; if (!a) continue; const n = a.length / 9, m = new THREE.InstancedMesh(geo[k], mat, n);
      for (let i = 0; i < n; i++) { const j = i * 9; quat.setFromAxisAngle(Y, a[j + 3]); m.setMatrixAt(i, mtx.compose(pos.set(a[j], a[j + 1], a[j + 2]), quat, scl.set(a[j + 4], a[j + 5], 1))); m.setColorAt(i, col.setRGB(a[j + 6], a[j + 7], a[j + 8])); }
      m.castShadow = !MOBILE; m.receiveShadow = true; tile.group.add(m); out.push(m); }
    tile.bits.live.set(c, out);
  }
  const hide = (tile, c) => { for (const m of tile.bits.live.get(c)) { tile.group?.remove(m); m.dispose(); } tile.bits.live.delete(c); };
  return {
    begin, wall, roof, add,
    drop(tile) { if (tile.bits) for (const c of [...tile.bits.live.keys()]) hide(tile, c); tile.bits = null; tiles.delete(tile); },
    update(x, z, near) { let made = 0; const S = 1000 / CH;
      for (const tile of tiles) { if (!tile.group || !tile.bits) continue; for (const c of tile.bits.chunks.keys()) {
        const x0 = tile.ox + (c % CH) * S, z0 = tile.oz + Math.floor(c / CH) * S, d = Math.hypot(Math.max(x0 - x, 0, x - x0 - S), Math.max(z0 - z, 0, z - z0 - S)), on = tile.bits.live.has(c);
        if (near && !on && d < R && made < 2) { show(tile, c); made++; } else if (on && (!near || d > R + 40)) hide(tile, c);
      } } },
  };
}
