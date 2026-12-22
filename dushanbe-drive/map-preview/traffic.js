// Машины города: едут по настоящим дорогам в своей полосе, стоят на красный, пропускают пешеходов и игрока.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { turn } from './people.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const LANES = { 1: [1.75], 2: [1.75, 5.25], 3: [1.75, 5.25, 8.75], 4: [0], 5: [-1.75, 1.75], 6: [-3.5, 0, 3.5] }; // вправо от оси
const COLORS = ['#f2f3f3', '#f2f3f3', '#e4e6e8', '#c3c7ca', '#b5babd', '#8d9296', '#3a3d41', '#1d1f22', '#7a1f22', '#28466e', '#c9b896'];

function paint(geo, hex) {
  const g = geo.index ? geo.toNonIndexed() : geo, c = new THREE.Color(hex), n = g.attributes.position.count, a = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) a.set([c.r, c.g, c.b], i * 3);
  g.setAttribute('color', new THREE.BufferAttribute(a, 3)); g.deleteAttribute('uv'); return g;
}
const box = (w, h, d, x, y, z, c) => paint(new THREE.BoxGeometry(w, h, d).translate(x, y, z), c);
const PI = Math.PI;
// боковой силуэт (вперёд, вверх) вытягиваем на ширину машины; кверху кузов сужается
function profile(draw, width, hex, bevel = 0.06, k = 1, y0 = 0, y1 = 1) {
  const s = new THREE.Shape(); draw(s);
  const g = new THREE.ExtrudeGeometry(s, { depth: width - bevel * 2, bevelEnabled: bevel > 0, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 2, curveSegments: 6 }).translate(0, 0, bevel - width / 2).rotateY(PI / 2), p = g.attributes.position;
  if (k !== 1) { for (let i = 0; i < p.count; i++) p.setX(i, p.getX(i) * (1 - (1 - k) * clamp((p.getY(i) - y0) / (y1 - y0), 0, 1))); g.computeVertexNormals(); }
  return paint(g, hex);
}
// Машины собирательные, без марок и значков: седан, хэтчбек, внедорожник, маршрутка, грузовичок, автобус.
function model(kind) { // нос смотрит в -z; белое красится цветом машины
  const W = '#ffffff', G = '#10161b', T = '#17181a', CH = '#b9bec3', body = [], glow = [];
  let L, w, h, plateY = [0.5, 0.62], plateZ = 0.09;
  const wheels = (zs, r, x, wide = 0.24) => { for (const z of zs) for (const sx of [-x, x]) body.push(paint(new THREE.CylinderGeometry(r, r, wide, 16).rotateZ(PI / 2).translate(sx, r, z), T), paint(new THREE.CylinderGeometry(r * 0.6, r * 0.6, wide + 0.02, 10).rotateZ(PI / 2).translate(sx, r, z), CH), paint(new THREE.CylinderGeometry(r * 0.2, r * 0.2, wide + 0.035, 6).rotateZ(PI / 2).translate(sx, r, z), T)); };
  const pillar = (sx, u0, y0, u1, y1, wd, half, lean) => { const l = Math.hypot(u1 - u0, y1 - y0); body.push(paint(new THREE.BoxGeometry(0.05, l, wd).rotateZ(sx * lean).rotateX(-Math.atan2(u1 - u0, y1 - y0)).translate(sx * half, (y0 + y1) / 2, -(u0 + u1) / 2), W)); };
  const lamps = (y, fw, fh, rw, rh, x, zf = 0.01, zr = 0.01) => { for (const sx of [-1, 1]) glow.push(box(fw, fh, 0.1, sx * x, y, -L - zf, '#fff3cf'), box(rw, rh, 0.1, sx * x, y + 0.08, L + zr, '#c4170c')); };
  if (kind === 'bus') {
    L = 5.6; w = 2.5; h = 3.05; plateY = [0.62, 0.7];
    body.push(box(w, 1.15, L * 2, 0, 0.95, 0, W), box(w * 0.985, 1.12, L * 1.99, 0, 2.05, 0, G), box(w, 0.42, L * 2, 0, 2.82, 0, W), box(w * 0.7, 0.16, 2.6, 0, 3.08, 0.6, '#d9dcdd'), box(w * 1.004, 0.12, L * 2, 0, 1.1, 0, '#e9edf0'));
    for (const z of [-4.2, -2.75, -1.3, 0.15, 1.6, 3.05, 4.5]) body.push(box(w * 0.995, 1.12, 0.1, 0, 2.05, z, W));
    for (const z of [-3.5, 0.9]) body.push(box(0.03, 1.95, 1.1, w / 2 + 0.005, 1.5, z, '#2a3138'), box(0.035, 1.95, 0.04, w / 2 + 0.01, 1.5, z, CH)); // двери справа
    body.push(box(w * 0.94, 1.0, 0.06, 0, 2.08, -L - 0.01, G), box(w * 0.6, 0.24, 0.05, 0, 2.78, -L - 0.03, '#1c1f22'), box(w * 0.9, 0.3, 0.14, 0, 0.5, -L, T), box(w * 0.9, 0.3, 0.14, 0, 0.5, L, T), box(0.1, 0.4, 0.2, -w / 2 - 0.12, 2.2, -L + 0.3, T), box(0.1, 0.4, 0.2, w / 2 + 0.12, 2.2, -L + 0.3, T));
    wheels([-3.7, 3.3], 0.5, 1.13, 0.3); lamps(0.88, 0.42, 0.2, 0.3, 0.34, w * 0.37);
  } else if (kind === 'van') { // маршрутка
    L = 2.62; w = 1.96; h = 2.25; plateY = [0.55, 0.72];
    body.push(profile(s => { s.moveTo(2.5, 0.36); s.quadraticCurveTo(2.64, 0.42, 2.6, 0.92); s.quadraticCurveTo(2.4, 1.1, 1.8, 1.22); s.lineTo(-2.5, 1.22); s.quadraticCurveTo(-2.6, 0.8, -2.56, 0.4); s.lineTo(-2.05, 0.36); s.absarc(-1.68, 0.36, 0.38, PI, 0, true); s.lineTo(1.24, 0.36); s.absarc(1.62, 0.36, 0.38, PI, 0, true); s.lineTo(2.5, 0.36); }, w, W),
      profile(s => { s.moveTo(1.82, 1.2); s.quadraticCurveTo(1.5, 1.75, 1.12, 2.04); s.lineTo(-2.46, 2.04); s.lineTo(-2.5, 1.2); s.lineTo(1.82, 1.2); }, w * 0.97, G, 0.04, 0.9, 1.2, 2.1),
      profile(s => { s.moveTo(1.16, 2.0); s.quadraticCurveTo(0.9, 2.22, 0.4, 2.24); s.lineTo(-2.3, 2.24); s.quadraticCurveTo(-2.46, 2.2, -2.47, 2.0); s.lineTo(1.16, 2.0); }, w * 0.9, W, 0.04),
      box(1.5, 0.26, 4.6, 0, 0.4, 0, T), box(w * 0.7, 0.2, 0.06, 0, 0.78, -2.62, T), box(w * 0.94, 0.9, 0.06, 0, 1.62, 2.5, G), box(w * 1.0, 0.16, 0.1, 0, 0.42, -2.6, T), box(w * 1.0, 0.16, 0.1, 0, 0.42, 2.56, T));
    for (const sx of [-1, 1]) { pillar(sx, 1.82, 1.2, 1.14, 2.03, 0.09, w * 0.455, 0.11); for (const u of [0.45, -0.72, -1.72, -2.44]) pillar(sx, u, 1.2, u, 2.04, 0.11, w * 0.458, 0.105); body.push(box(0.09, 0.26, 0.16, sx * (w / 2 + 0.1), 1.42, -1.6, T)); }
    body.push(box(0.03, 1.36, 0.03, w / 2 + 0.01, 1.3, -0.1, T), box(0.03, 0.03, 1.2, w / 2 + 0.01, 1.99, 0.5, T));
    wheels([-1.62, 1.68], 0.33, w / 2 - 0.1); lamps(0.86, 0.36, 0.2, 0.2, 0.5, w * 0.37);
  } else if (kind === 'truck') { // грузовичок с тентом
    L = 3.0; w = 2.05; h = 2.7; plateY = [0.52, 0.6];
    body.push(profile(s => { s.moveTo(2.9, 0.4); s.quadraticCurveTo(3.02, 0.5, 3.0, 1.05); s.lineTo(1.18, 1.1); s.lineTo(1.18, 0.5); s.lineTo(2.9, 0.4); }, w * 0.92, W),
      profile(s => { s.moveTo(2.98, 1.02); s.quadraticCurveTo(2.9, 1.6, 2.5, 2.0); s.lineTo(1.3, 2.0); s.lineTo(1.2, 1.02); s.lineTo(2.98, 1.02); }, w * 0.9, G, 0.04, 0.92, 1.0, 2.0),
      profile(s => { s.moveTo(2.52, 1.97); s.quadraticCurveTo(2.2, 2.12, 1.4, 2.1); s.lineTo(1.28, 1.97); s.lineTo(2.52, 1.97); }, w * 0.84, W, 0.03),
      box(w * 0.5, 0.2, 5.6, 0, 0.5, 0.1, T), box(w, 0.1, 4.05, 0, 0.82, 0.92, '#3b3f43'), box(w, 1.82, 4.0, 0, 1.78, 0.92, '#5d7fa3'), box(w * 1.005, 0.06, 4.02, 0, 2.7, 0.92, '#4f6f91'),
      box(w * 0.86, 0.24, 0.06, 0, 0.72, -3.0, T), box(w * 0.94, 0.18, 0.12, 0, 0.42, -2.98, T), box(w * 0.9, 0.12, 0.1, 0, 0.5, 2.94, T));
    for (const z of [-0.4, 0.9, 2.2]) body.push(box(w * 1.01, 1.82, 0.04, 0, 1.78, z, '#52728f'));
    for (const sx of [-1, 1]) { pillar(sx, 2.96, 1.02, 2.5, 1.98, 0.09, w * 0.42, 0.08); pillar(sx, 1.25, 1.02, 1.3, 2.0, 0.14, w * 0.42, 0.08); body.push(box(0.1, 0.34, 0.16, sx * (w / 2 + 0.06), 1.5, -2.5, T)); }
    wheels([-2.05], 0.37, w / 2 - 0.14); wheels([1.9], 0.37, w / 2 - 0.2, 0.42); lamps(0.74, 0.34, 0.18, 0.26, 0.16, w * 0.33);
  } else {
    const suv = kind === 'suv', hatch = kind === 'hatch', u = suv ? 0.2 : 0, r = suv ? 0.39 : 0.33; L = suv ? 2.32 : hatch ? 2.05 : 2.25; w = suv ? 1.9 : 1.8; h = 1.46 + u * 1.2;
    const zf = L - 0.84, zr = -L + (hatch ? 0.72 : 0.84), by = 0.9 + u; plateY = [0.48 + u * 0.6, 0.62 + u];
    body.push(profile(s => { // кузов с вырезами под колёса
      s.moveTo(L - 0.12, 0.33 + u * 0.4); s.quadraticCurveTo(L + 0.03, 0.38 + u * 0.4, L, 0.6 + u); s.quadraticCurveTo(L - 0.05, 0.76 + u, L - 0.32, 0.8 + u); s.quadraticCurveTo(1.5, by - 0.03, 0.98, by + 0.02);
      s.lineTo(suv || hatch ? -L + 0.12 : -1.5, by + 0.05); s.quadraticCurveTo(-L + 0.04, by + 0.03, -L + 0.02, by - 0.08); s.quadraticCurveTo(-L - 0.04, 0.7 + u, -L + 0.02, 0.4 + u * 0.4);
      s.lineTo(zr - r - 0.08, 0.31 + u * 0.4); s.absarc(zr, r + 0.02, r + 0.08, PI, 0, true); s.lineTo(zf - r - 0.08, 0.3 + u * 0.4); s.absarc(zf, r + 0.02, r + 0.08, PI, 0, true); s.lineTo(L - 0.12, 0.33 + u * 0.4);
    }, w, W, 0.08));
    const top = 1.4 + u * 1.2, back = suv ? [-L + 0.3, -L + 0.1] : hatch ? [-L + 0.62, -L + 0.14] : [-0.86, -1.62]; // где кончается крыша и где стекло встречает кузов
    body.push(profile(s => { s.moveTo(1.0, by); s.quadraticCurveTo(0.62, top - 0.18, 0.2, top - 0.02); s.quadraticCurveTo(-0.3, top + 0.05, back[0], top - 0.02); s.quadraticCurveTo((back[0] + back[1]) / 2 - 0.05, top - 0.2, back[1], by + 0.03); s.lineTo(1.0, by); }, w * 0.9, G, 0.05, 0.8, by, top),
      profile(s => { s.moveTo(0.28, top - 0.04); s.quadraticCurveTo(-0.3, top + 0.08, back[0] - 0.04, top - 0.04); s.lineTo(back[0] - 0.04, top); s.quadraticCurveTo(-0.3, top + 0.12, 0.28, top); s.lineTo(0.28, top - 0.04); }, w * 0.92, W, 0.03, 0.8, by, top),
      box(w * 0.82, 0.26, L * 1.86, 0, 0.4 + u * 0.4, 0, T));
    for (const sx of [-1, 1]) {
      pillar(sx, 1.0, by, 0.24, top, 0.08, w * 0.415, 0.3); pillar(sx, -0.32, by, -0.32, top + 0.02, 0.1, w * 0.415, 0.3); pillar(sx, back[1] + 0.04, by + 0.03, back[0], top, suv || hatch ? 0.2 : 0.13, w * 0.415, 0.3);
      if (suv || hatch) pillar(sx, back[0] + 0.78, by, back[0] + 0.78, top + 0.01, 0.09, w * 0.415, 0.3);
      body.push(box(0.2, 0.12, 0.12, sx * (w / 2 + 0.08), by + 0.1, -0.74, W), box(0.02, 0.03, 0.17, sx * (w / 2 + 0.005), by - 0.1, -0.1, CH), box(0.02, 0.03, 0.17, sx * (w / 2 + 0.005), by - 0.1, 0.92, CH), box(0.014, 0.5, 0.014, sx * (w / 2 + 0.002), by - 0.3, 0.34, '#2a2d30'), box(0.014, 0.5, 0.014, sx * (w / 2 + 0.002), by - 0.3, -0.92, '#2a2d30'));
      if (suv) body.push(box(0.04, 0.04, 1.7, sx * w * 0.36, top + 0.1, 0.5, T));
    }
    body.push(box(w * 0.52, 0.13, 0.06, 0, 0.66 + u, -L - 0.01, T), box(w * 0.86, 0.16, 0.1, 0, 0.4 + u * 0.4, -L + 0.02, T), box(w * 0.86, 0.16, 0.1, 0, 0.42 + u * 0.4, L - 0.02, T), box(w * 0.5, 0.02, 0.03, 0, 0.7 + u, -L - 0.03, CH));
    wheels([-zf, -zr], r, w / 2 - 0.11); lamps(0.67 + u, 0.42, 0.13, 0.4, 0.13, w * 0.355, 0.035, 0.08); plateZ = 0.128;
  }
  return { body: mergeGeometries(body), glow: mergeGeometries(glow), L, w, h, plateY, plateZ };
}

// Номера: случайные, в таджикском формате «четыре цифры, две буквы, код региона» (01 — Душанбе). Это игровые номера, не настоящие.
function plateAtlas(n = 32) {
  const c = document.createElement('canvas'); c.width = 1024; c.height = 512; const g = c.getContext('2d'), AB = 'ABCDEHKMOPTX', RG = ['01', '01', '01', '01', '01', '01', '02', '03', '04', '07'];
  for (let i = 0; i < n; i++) {
    const x = (i % 4) * 256, y = Math.floor(i / 4) * 64, d = () => (Math.random() * 10) | 0, l = () => AB[(Math.random() * AB.length) | 0];
    g.fillStyle = '#16181a'; g.beginPath(); g.roundRect(x + 2, y + 4, 252, 56, 7); g.fill(); g.fillStyle = '#f6f6f2'; g.beginPath(); g.roundRect(x + 5, y + 7, 246, 50, 5); g.fill();
    g.fillStyle = '#16181a'; g.fillRect(x + 190, y + 7, 3, 50); g.textBaseline = 'middle'; g.textAlign = 'center';
    g.font = '700 40px "Arial Narrow", Arial, sans-serif'; g.fillText(`${d()}${d()}${d()}${d()}`, x + 62, y + 34, 104); g.fillText(l() + l(), x + 152, y + 34, 62);
    g.font = '700 25px Arial, sans-serif'; g.fillText(RG[(Math.random() * RG.length) | 0], x + 221, y + 24);
    g.fillStyle = '#c8102e'; g.fillRect(x + 199, y + 40, 20, 4); g.fillStyle = '#fff'; g.fillRect(x + 199, y + 44, 20, 5); g.fillStyle = '#0b7a3b'; g.fillRect(x + 199, y + 49, 20, 4); g.strokeStyle = '#888'; g.lineWidth = 0.6; g.strokeRect(x + 199, y + 40, 20, 13);
    g.fillStyle = '#16181a'; g.font = '700 13px Arial, sans-serif'; g.fillText('TJ', x + 234, y + 47);
  }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
export function plateMaterial(n = 32) { // картинка номера выбирается красным каналом цвета экземпляра
  const mat = new THREE.MeshStandardMaterial({ map: plateAtlas(n), roughness: 0.5, metalness: 0.1 });
  mat.onBeforeCompile = sh => { sh.vertexShader = sh.vertexShader.replace('#include <color_vertex>', `#include <color_vertex>
    float plateNo = floor(vColor.r * ${n}.0 + 0.01); vMapUv = (vMapUv + vec2(mod(plateNo, 4.0), 7.0 - floor(plateNo / 4.0))) / vec2(4.0, 8.0); vColor = vec3(1.0);`); };
  return mat;
}
export const PLATE = new THREE.PlaneGeometry(0.52, 0.13);

export function createTraffic({ scene, nearTiles, signal, crowd, max, radius, limitAt, horn }) {
  const KINDS = ['sedan', 'hatch', 'suv', 'van', 'truck', 'bus'], share = [0.42, 0.66, 0.82, 0.91, 0.96, 1];
  const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.32, metalness: 0.25 }), glowMat = new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false });
  mat.onBeforeCompile = sh => { // цветом машины красится только белое: стёкла, колёса и тент остаются своими
    sh.vertexShader = sh.vertexShader.replace('#include <color_vertex>', `vColor = color;
      #ifdef USE_INSTANCING_COLOR
        if (color.r + color.g + color.b > 2.97) vColor = instanceColor;
      #endif`); };
  const M = {}; for (const k of KINDS) {
    const m = model(k), n = Math.max(3, Math.ceil(max * (k === 'bus' || k === 'truck' ? 0.2 : k === 'van' ? 0.3 : 0.6)));
    m.pf = new THREE.Matrix4().makeRotationY(PI).setPosition(0, m.plateY[0], -m.L - m.plateZ); m.pr = new THREE.Matrix4().setPosition(0, m.plateY[1], m.L + m.plateZ);
    m.mesh = new THREE.InstancedMesh(m.body, mat, n); m.lamps = new THREE.InstancedMesh(m.glow, glowMat, n); m.n = n;
    for (const q of [m.mesh, m.lamps]) { q.frustumCulled = false; q.count = 0; scene.add(q); }
    m.mesh.castShadow = m.mesh.receiveShadow = true; m.mesh.setColorAt(0, new THREE.Color('#fff')); M[k] = m;
  }
  const plates = new THREE.InstancedMesh(PLATE, plateMaterial(), max * 2 + 8); plates.frustumCulled = false; plates.count = 0; plates.setColorAt(0, new THREE.Color('#000')); scene.add(plates);
  const cars = [], m2 = new THREE.Matrix4(), mtx = new THREE.Matrix4(), quat = new THREE.Quaternion(), eul = new THREE.Euler(0, 0, 0, 'YXZ'), one = new THREE.Vector3(1, 1, 1), pos = new THREE.Vector3(), v3 = new THREE.Vector3(), col = new THREE.Color();

  const measure = w => { if (!w.s) { w.s = [0]; for (let i = 1; i < w.p.length; i++) w.s.push(w.s[i - 1] + Math.hypot(w.p[i][0] - w.p[i - 1][0], w.p[i][1] - w.p[i - 1][1])); w.L = w.s[w.s.length - 1]; } return w; };
  function at(w, s) { // точка, направление и высота на дороге
    let i = 1; while (i < w.s.length - 1 && w.s[i] < s) i++;
    const a = w.p[i - 1], b = w.p[i], l = w.s[i] - w.s[i - 1] || 1, k = clamp((s - w.s[i - 1]) / l, 0, 1);
    return { x: a[0] + (b[0] - a[0]) * k, z: a[1] + (b[1] - a[1]) * k, y: w.ys[i - 1] + (w.ys[i] - w.ys[i - 1]) * k, tx: (b[0] - a[0]) / l, tz: (b[1] - a[1]) / l, sl: (w.ys[i] - w.ys[i - 1]) / l };
  }
  const slot = (w, lane) => { const l = LANES[w.mt]; return l ? l[Math.min(lane, l.length - 1)] : null; };
  function lateral(c) { // отступ вправо по ходу; на перекрёстке остаётся прежним
    const o = slot(c.way, c.lane); if (o !== null) return c.way.one ? o : o;
    return c.way.one ? 0 : clamp(c.off ?? 1.6, 1.3, Math.max(1.3, c.way.w / 2 - 1.1));
  }
  function next(c, q, hx, hz) { // куда ехать дальше: дороги, которые касаются конца этой
    const list = []; let total = 0;
    nearTiles(q.x, q.z, 6, t => { for (const w of t.ways) {
      if (w === c.way || w.code > 4) continue;
      const b = w.box; if (q.x < b[0] - 2 || q.x > b[1] + 2 || q.z < b[2] - 2 || q.z > b[3] + 2) continue;
      let best = 1.6, s0 = 0, y = 0; measure(w);
      for (let i = 1; i < w.p.length; i++) { const [ax, az] = w.p[i - 1], dx = w.p[i][0] - ax, dz = w.p[i][1] - az, l2 = dx * dx + dz * dz || 1, k = clamp(((q.x - ax) * dx + (q.z - az) * dz) / l2, 0, 1), d = Math.hypot(ax + dx * k - q.x, az + dz * k - q.z); if (d < best) { best = d; s0 = w.s[i - 1] + (w.s[i] - w.s[i - 1]) * k; y = w.ys[i - 1]; } }
      if (best >= 1.6 || Math.abs(y - q.y) > 2.5) continue;
      for (const dir of w.one ? [1] : [1, -1]) {
        if ((dir > 0 ? w.L - s0 : s0) < 1) continue;
        const p = at(w, clamp(s0 + dir, 0, w.L)), dot = (p.tx * hx + p.tz * hz) * dir; if (dot < -0.35) continue;
        const k = (0.12 + Math.max(0, dot + 0.1)) * (w.code <= 3 ? 1 : 0.1); total += k; list.push([k, w, dir, s0]);
      }
    } });
    let r = Math.random() * total; for (const o of list) if ((r -= o[0]) <= 0) return o;
    return list[0];
  }

  function spawn(me, cam) {
    const pick = []; nearTiles(me.x, me.z, radius, t => { for (const w of t.ways) if (w.code <= 3 && LANES[w.mt] && w.box[0] < me.x + radius && w.box[1] > me.x - radius && w.box[2] < me.z + radius && w.box[3] > me.z - radius) pick.push(w); });
    for (let k = 0; k < 12 && pick.length; k++) {
      const w = measure(pick[(Math.random() * pick.length) | 0]); if (w.L < 5) continue;
      const s = Math.random() * w.L, q = at(w, s), d = Math.hypot(q.x - me.x, q.z - me.z); if (d < 45 || d > radius) continue;
      v3.set(q.x, q.y + 1, q.z).project(cam); if (v3.z < 1 && Math.abs(v3.x) < 1.1 && Math.abs(v3.y) < 1.2 && d < radius * 0.75) continue; // не появляться на глазах
      const dir = w.one || Math.random() < 0.5 ? 1 : -1, r = Math.random(), kind = KINDS[share.findIndex(x => r < x)], lane = kind === 'bus' ? 2 : (Math.random() * 3) | 0;
      if (cars.filter(c => c.kind === kind).length >= M[kind].n) continue;
      const c = { way: w, s, dir, lane, kind, v: 8, pace: 0.78 + Math.random() * 0.2, color: kind === 'bus' ? (Math.random() < 0.5 ? '#3f7fbf' : '#3f9a5a') : kind === 'van' || kind === 'truck' ? '#eef0ee' : COLORS[(Math.random() * COLORS.length) | 0], plate: (Math.random() * 32) | 0, hold: 0, wait: 0, ghost: 0, beep: 0 };
      if (w.one && LANES[w.mt].length) c.lane %= LANES[w.mt].length;
      c.off = lateral(c); c.x = q.x - q.tz * dir * c.off; c.z = q.z + q.tx * dir * c.off; c.y = q.y; c.yaw = Math.atan2(-q.tx * dir, -q.tz * dir); c.sl = 0;
      if (cars.some(o => Math.hypot(o.x - c.x, o.z - c.z) < 14)) continue;
      cars.push(c); return;
    }
  }

  function step(c, dt, time, me, car) {
    const m = M[c.kind], fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw); let free = 99, by = '';
    const see = (x, z, r, len, who) => { const a = (x - c.x) * fx + (z - c.z) * fz, b = Math.abs(-(x - c.x) * fz + (z - c.z) * fx); if (a > 0 && a < 45 && b < r + m.w / 2 && a - len - m.L < free) { free = a - len - m.L; by = who; } };
    if (c.ghost > 0) c.ghost -= dt; for (const o of cars) if (o !== c && !(c.ghost > 0 && Math.cos(o.yaw - c.yaw) < 0.85)) see(o.x, o.z, 0.75, Math.abs(Math.cos(o.yaw - c.yaw)) > 0.7 ? M[o.kind].L : 1.2, 'car');
    if (car.on) see(car.x, car.z, 0.95, Math.abs(Math.cos(car.yaw - c.yaw)) > 0.7 ? 5 : 2.5, 'me');
    if (me.foot) see(me.x, me.z, 0.7, 1, 'me');
    for (const o of crowd.pool) if (o.on && o.s === 'cross') { const q = o.cz, a = (q.x - c.x) * fx + (q.z - c.z) * fz; if (a > 2 && a < 45 && Math.abs(-(q.x - c.x) * fz + (q.z - c.z) * fx) < q.len / 2 && a - m.L - 3.5 < free) { free = Math.max(0, a - m.L - 3.5); by = 'ped'; } } else if (o.on && (o.s === 'flee' || o.s === 'walk')) see(o.x, o.z, 0.1, 0.6, 'ped');
    nearTiles(c.x + fx * 20, c.z + fz * 20, 25, t => { for (const L of t.lights) {
      const a = (L.x - c.x) * fx + (L.z - c.z) * fz; if (a < 0.5 - m.L || a < 0.5 && c.v > 2.5 || a > 45 || Math.cos(L.hd) * fx + Math.sin(L.hd) * fz < 0.75 || Math.abs(-(L.x - c.x) * fz + (L.z - c.z) * fx) > L.len / 2 + 1) continue;
      const s = signal(L.phase, time); if (s === 2 || s === 1 && a < c.v * c.v / 9) continue;
      if (a - m.L - 0.8 < free) { free = a - m.L - 0.8; by = 'light'; }
    } });
    if (c.hold > 0) { c.hold -= dt; free = 0; by = 'hold'; }
    const w = c.way, ahead = at(w, clamp(c.s + c.dir * (6 + c.v), 0, w.L)), bend = Math.max(0, 1 - (ahead.tx * fx + ahead.tz * fz) * c.dir);
    const top = (w.code >= 4 ? 7 : limitAt(c.x, c.z) / 3.6 * c.pace) * clamp(1 - bend * 1.6, 0.3, 1) * (c.kind === 'bus' ? 0.85 : 1);
    const want = free < 1.2 ? 0 : Math.min(top, Math.sqrt(5 * (free - 1)));
    c.v += clamp(want - c.v, -8 * dt, 2.4 * dt); if (c.v < 0.05) c.v = 0;
    c.wait = c.v < 0.3 && (by === 'car' || by === 'me') ? c.wait + dt : 0; c.beep -= dt;
    if (by === 'car' && c.wait > 6) { c.ghost = 2.5; c.wait = 0; } // разъехаться на перекрёстке без светофора
    if (by === 'me' && c.wait > 3 && c.beep < 0) { c.beep = 5 + Math.random() * 4; horn(Math.hypot(c.x - me.x, c.z - me.z)); }
    c.s += c.dir * c.v * dt;
    if (c.s < 0 || c.s > w.L) {
      const q = at(w, clamp(c.s, 0, w.L)), o = next(c, q, q.tx * c.dir, q.tz * c.dir);
      if (o) { c.way = o[1]; c.dir = o[2]; c.s = o[3] + c.dir * 0.1; } else if (!w.one && w.code < 9 && w.L > 12 && Math.hypot(c.x - me.x, c.z - me.z) < 60) { c.dir *= -1; c.s = clamp(c.s, 0, w.L); } else return false; // тупик: вдали от игрока машина просто уезжает
    }
    const q = at(c.way, c.s), goal = lateral(c); c.off += clamp(goal - c.off, -1.4 * dt * Math.max(1, c.v / 4), 1.4 * dt * Math.max(1, c.v / 4));
    const gx = q.x - q.tz * c.dir * c.off, gz = q.z + q.tx * c.dir * c.off, k = Math.min(1, dt * (1.2 + c.v * 0.55));
    const ox = c.x, oz = c.z; c.x += (gx - c.x) * k; c.z += (gz - c.z) * k; c.y += (q.y - c.y) * Math.min(1, dt * 8);
    const mx = c.x - ox, mz = c.z - oz, moved = Math.hypot(mx, mz);
    if (moved > 0.004 && mx * fx + mz * fz > -0.3 * moved) c.yaw = turn(c.yaw, Math.atan2(-mx, -mz), Math.min(1, dt * 7)); else c.yaw = turn(c.yaw, Math.atan2(-q.tx * c.dir, -q.tz * c.dir), Math.min(1, dt * 0.5 * c.v));
    c.sl += (q.sl * c.dir - c.sl) * Math.min(1, dt * 5);
    return true;
  }

  return {
    cars,
    moving(x, z, r) { for (const c of cars) if (c.v > 1 && Math.hypot(c.x - x, c.z - z) < r) return true; return false; },
    update(dt, time, me, car, cam, busy, night) {
      const want = Math.round(max * busy); let far = null;
      for (let i = cars.length - 1; i >= 0; i--) { const c = cars[i], d = Math.hypot(c.x - me.x, c.z - me.z); if (d > radius + 45 || !step(c, dt, time, me, car)) cars.splice(i, 1); else if (d > radius * 0.8) far = c; }
      if (cars.length < want) spawn(me, cam); else if (cars.length > want + 1 && far) cars.splice(cars.indexOf(far), 1);
      glowMat.color.setScalar(0.55 + night * 0.9);
      for (const k of KINDS) M[k].i = 0; let pn = 0;
      for (const c of cars) {
        const m = M[c.kind]; if (m.i >= m.n || Math.hypot(c.x - cam.position.x, c.z - cam.position.z) < m.L + 1.2 && cam.position.y - c.y < m.h + 1) continue; // не закрывать камеру
        quat.setFromEuler(eul.set(Math.atan(c.sl), c.yaw, 0)); mtx.compose(pos.set(c.x, c.y + 0.05, c.z), quat, one);
        m.mesh.setMatrixAt(m.i, mtx); m.lamps.setMatrixAt(m.i, mtx); m.mesh.setColorAt(m.i++, col.set(c.color));
        for (const local of [m.pf, m.pr]) { plates.setMatrixAt(pn, m2.multiplyMatrices(mtx, local)); plates.setColorAt(pn++, col.setRGB((c.plate + 0.5) / 32, 0, 0)); }
      }
      for (const k of KINDS) { const m = M[k]; m.mesh.count = m.lamps.count = m.i; m.mesh.instanceMatrix.needsUpdate = m.lamps.instanceMatrix.needsUpdate = m.mesh.instanceColor.needsUpdate = true; }
      plates.count = pn; plates.instanceMatrix.needsUpdate = true; if (plates.instanceColor) plates.instanceColor.needsUpdate = true;
    },
    // машина в этой точке
    hit(x, z, r = 0) { for (const c of cars) { const m = M[c.kind], fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw), dx = x - c.x, dz = z - c.z; if (Math.abs(dx * fx + dz * fz) < m.L + r && Math.abs(-dx * fz + dz * fx) < m.w / 2 + r) return c; } return null; },
    clear() { cars.length = 0; plates.count = 0; for (const k of KINDS) M[k].mesh.count = M[k].lamps.count = 0; },
  };
}
