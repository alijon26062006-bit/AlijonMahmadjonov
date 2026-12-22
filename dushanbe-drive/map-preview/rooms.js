// Комнаты внутри: дом (три уровня), кафе и больница. Отдельная сцена; улица в это время не рисуется.
// Стены видны только изнутри, поэтому камера может отойти за стену и не упереться в неё.
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { createPerson, turn } from './people.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), PI = Math.PI;
const canvas = (w, h, draw, rx = 1, ry = 1) => { const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(rx, ry); t.anisotropy = 8; return t; };
const noise = (g, w, h, n, a) => { for (let i = 0; i < n; i++) { g.fillStyle = `rgba(${Math.random() < 0.5 ? '0,0,0' : '255,255,255'},${Math.random() * a})`; g.fillRect(Math.random() * w, Math.random() * h, 1 + Math.random() * 3, 1 + Math.random() * 3); } };

const FLOOR = {
  wood: [1.6, (g, w, h) => { for (let r = 0; r < 8; r++) for (let k = -1; k < 3; k++) { const x = k * 128 + (r % 2) * 64, l = 40 + Math.random() * 9; g.fillStyle = `hsl(${27 + Math.random() * 5},${36 + Math.random() * 8}%,${l}%)`; g.fillRect(x, r * 32, 127, 31); g.fillStyle = 'rgba(60,30,10,.12)'; for (let i = 0; i < 5; i++) g.fillRect(x, r * 32 + Math.random() * 30, 127, 1); } }],
  tile: [1.8, (g, w, h) => { for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { g.fillStyle = (i + j) % 2 ? '#d9d2c3' : '#c9bfab'; g.fillRect(i * 64, j * 64, 63, 63); } noise(g, w, h, 500, 0.05); }],
  clinic: [2.4, (g, w, h) => { g.fillStyle = '#c4d2cf'; g.fillRect(0, 0, w, h); noise(g, w, h, 900, 0.07); g.fillStyle = 'rgba(60,90,90,.25)'; g.fillRect(0, 0, w, 2); g.fillRect(0, 0, 2, h); }],
  lino: [2, (g, w, h) => { g.fillStyle = '#a8906c'; g.fillRect(0, 0, w, h); for (let i = 0; i < 8; i++) for (let j = 0; j < 8; j++) { g.fillStyle = (i + j) % 2 ? 'rgba(90,60,30,.22)' : 'rgba(255,240,210,.12)'; g.fillRect(i * 32 + 2, j * 32 + 2, 28, 28); } noise(g, w, h, 500, 0.06); }],
};
function rug(g, w, h) { // ковёр: кайма и медальоны
  g.fillStyle = '#7c1f24'; g.fillRect(0, 0, w, h); g.strokeStyle = '#e8d7ae'; g.lineWidth = 5; g.strokeRect(10, 10, w - 20, h - 20); g.fillStyle = '#1f2d4d'; g.fillRect(18, 18, w - 36, 26); g.fillRect(18, h - 44, w - 36, 26); g.fillRect(18, 18, 26, h - 36); g.fillRect(w - 44, 18, 26, h - 36);
  g.fillStyle = '#e8d7ae'; for (let x = 31; x < w - 20; x += 22) for (const y of [31, h - 31]) { g.beginPath(); g.moveTo(x, y - 8); g.lineTo(x + 8, y); g.lineTo(x, y + 8); g.lineTo(x - 8, y); g.fill(); } for (let y = 53; y < h - 40; y += 22) for (const x of [31, w - 31]) { g.beginPath(); g.arc(x, y, 6, 0, 7); g.fill(); }
  for (let k = 0; k < 3; k++) { const y = h * (0.25 + k * 0.25); [['#e8d7ae', 34], ['#1f2d4d', 27], ['#c08a35', 18], ['#7c1f24', 9]].forEach(([c, r]) => { g.fillStyle = c; g.beginPath(); for (let i = 0; i < 16; i++) { const a = i * PI / 8, q = i % 2 ? r * 0.78 : r; g.lineTo(w / 2 + Math.cos(a) * q * 1.5, y + Math.sin(a) * q); } g.fill(); }); }
  noise(g, w, h, 1500, 0.06);
}
function suzani(g, w, h) { // вышивка на стену
  g.fillStyle = '#f1e7cf'; g.fillRect(0, 0, w, h); g.strokeStyle = '#8f1d2c'; g.lineWidth = 6; g.strokeRect(6, 6, w - 12, h - 12);
  const rose = (x, y, r) => { ['#8f1d2c', '#d98a2b', '#8f1d2c', '#2c5a3a', '#f1e7cf'].forEach((c, i) => { g.fillStyle = c; g.beginPath(); g.arc(x, y, r * (1 - i * 0.2), 0, 7); g.fill(); }); g.fillStyle = '#2c5a3a'; for (let i = 0; i < 12; i++) { const a = i * PI / 6; g.beginPath(); g.ellipse(x + Math.cos(a) * r * 1.22, y + Math.sin(a) * r * 1.22, r * 0.2, r * 0.09, a, 0, 7); g.fill(); } };
  rose(w / 2, h / 2, h * 0.24); for (const x of [0.17, 0.83]) for (const y of [0.24, 0.76]) rose(w * x, h * y, h * 0.13);
}
const outside = (g, w, h) => { // вид из окна
  const s = g.createLinearGradient(0, 0, 0, h); s.addColorStop(0, '#8fbfe4'); s.addColorStop(0.6, '#dcebf2'); g.fillStyle = s; g.fillRect(0, 0, w, h);
  g.fillStyle = '#9fb0bd'; g.beginPath(); g.moveTo(0, h * 0.62); for (let x = 0; x <= w; x += 16) g.lineTo(x, h * (0.5 + 0.07 * Math.sin(x * 0.05) + 0.04 * Math.sin(x * 0.17))); g.lineTo(w, h); g.lineTo(0, h); g.fill();
  for (let i = 0; i < 6; i++) { const x = i * w / 6 + 3, t = h * (0.55 + 0.13 * ((i * 7) % 3) / 2); g.fillStyle = ['#d9cdb8', '#c8b79a', '#e2dccf'][i % 3]; g.fillRect(x, t, w / 6 - 8, h); g.fillStyle = '#5c6f7e'; for (let y = t + 8; y < h; y += 14) for (let k = 0; k < 3; k++) g.fillRect(x + 5 + k * 11, y, 6, 8); }
  g.fillStyle = '#5a8a44'; for (let x = 0; x < w; x += 22) { g.beginPath(); g.arc(x + 8, h - 4, 18, 0, 7); g.fill(); }
};
const lettering = (lines, bg, fg, w = 512, h = 256) => (g => canvas(w, h, (c) => { c.fillStyle = bg; c.fillRect(0, 0, w, h); c.fillStyle = fg; c.textAlign = 'center'; c.textBaseline = 'middle'; lines.forEach(([t, y, s]) => { c.font = `700 ${s}px Manrope, sans-serif`; c.fillText(t, w / 2, y); }); }))();

export function createRooms({ camera, view, keys, stick, mobile, env }) {
  const scene = new THREE.Scene(); scene.background = new THREE.Color('#12181c'); scene.environment = env; scene.environmentIntensity = 0.3;
  const hemi = new THREE.HemisphereLight('#fff6e6', '#a08c70', 1.5), day = new THREE.DirectionalLight('#fff3df', 2), bulb = new THREE.PointLight('#ffd9a0', 10, 14, 1.6);
  day.position.set(-3.5, 7, -4.5); day.castShadow = true; day.shadow.mapSize.set(mobile ? 1024 : 2048, mobile ? 1024 : 2048); Object.assign(day.shadow.camera, { left: -7.5, right: 7.5, top: 7.5, bottom: -7.5, near: 0.5, far: 20 }); day.shadow.bias = -0.0004; day.shadow.normalBias = 0.03;
  bulb.position.set(0, 2.5, 0); scene.add(hemi, day, day.target, bulb);
  const solidMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.72 }), shinyMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.25, metalness: 0.35 });
  const glowMat = new THREE.MeshBasicMaterial({ color: '#ffe9bd' }), viewMat = new THREE.MeshBasicMaterial({ map: canvas(256, 192, outside) });
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.42, 0.55, 32).rotateX(-PI / 2), new THREE.MeshBasicMaterial({ color: '#f2c230', transparent: true, opacity: 0.9, depthWrite: false })); ring.position.y = 0.03; ring.visible = false; scene.add(ring);
  const planes = [[1, 0], [-1, 0], [0, 1], [0, -1]].map(([x, z]) => new THREE.Plane(new THREE.Vector3(x, 0, z), 99)); // камера за стеной — дверь и картины на этой стене не заслоняют комнату
  let R = null, hero = null, token = 0, tray = null;
  const me = { x: 0, z: 0, yaw: 0, v: 0, pose: null, seat: null };

  // ---------- мебель ----------
  function builder(w, d, h) {
    const group = new THREE.Group(), flat = [], shiny = [], own = [], solids = [], spots = [], seats = [], tables = [];
    let M = new THREE.Matrix4(), ang = 0; const tex = t => { own.push(t); return t; };
    const add = (geo, color, gloss) => { const g = (geo.index ? geo.toNonIndexed() : geo).applyMatrix4(M), c = new THREE.Color(color), n = g.attributes.position.count, a = new Float32Array(n * 3); for (let i = 0; i < n; i++) a.set([c.r, c.g, c.b], i * 3); g.setAttribute('color', new THREE.BufferAttribute(a, 3)); g.deleteAttribute('uv'); (gloss ? shiny : flat).push(g); };
    const B = {
      group, w, d, h, solids, spots, seats, tables, people: [],
      at(x, z, ry, fn) { const old = M, oa = ang; M = old.clone().multiply(new THREE.Matrix4().makeRotationY(ry).setPosition(x, 0, z)); ang += ry; fn(); M = old; ang = oa; },
      box(w, h, d, x, y, z, c, gloss) { add(new THREE.BoxGeometry(w, h, d).translate(x, y, z), c, gloss); },
      soft(w, h, d, x, y, z, c, r = 0.05) { add(new RoundedBoxGeometry(w, h, d, 2, Math.min(r, w / 2.1, h / 2.1, d / 2.1)).translate(x, y, z), c); },
      cyl(r1, r2, h, x, y, z, c, gloss, s = 18) { add(new THREE.CylinderGeometry(r1, r2, h, s).translate(x, y, z), c, gloss); },
      ball(r, x, y, z, c, sy = 1) { add(new THREE.SphereGeometry(r, 12, 9).scale(1, sy, 1).translate(x, y, z), c); },
      pic(w, h, x, y, z, ry, map, lit) { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h).rotateY(ry).translate(x, y, z).applyMatrix4(M), lit || new THREE.MeshStandardMaterial({ map, roughness: 0.85 })); if (!lit) tex(map); m.receiveShadow = true; group.add(m); return m; },
      rug(w, d, x, z, draw = rug) { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d).rotateX(-PI / 2).translate(x, 0.012, z).applyMatrix4(M), new THREE.MeshStandardMaterial({ map: tex(canvas(256, 384, draw)), roughness: 1 })); m.receiveShadow = true; group.add(m); },
      solid(w, d, x = 0, z = 0, tall) { const p = new THREE.Vector3(x, 0, z).applyMatrix4(M), s = Math.abs(Math.sin(ang)) > 0.7; solids.push({ x: p.x, z: p.z, w: (s ? d : w) / 2, d: (s ? w : d) / 2, tall }); },
      spot(id, x, z, r = 0.95, data = {}) { const p = new THREE.Vector3(x, 0, z).applyMatrix4(M); spots.push({ id, x: p.x, z: p.z, r, ...data }); },
      seat(x, z, yaw, table, y = 0) { const p = new THREE.Vector3(x, 0, z).applyMatrix4(M), s = { x: p.x, z: p.z, yaw: yaw + ang, table, y, taken: false }; seats.push(s); return s; },
      window(x, y, w, h, wall) { // wall: 'n' дальняя, 'w' левая, 'e' правая
        const put = (fn) => wall === 'n' ? this.at(x, -d / 2, 0, fn) : wall === 'w' ? this.at(-this.w / 2, x, PI / 2, fn) : this.at(this.w / 2, x, -PI / 2, fn), d = this.d;
        put(() => { this.pic(w, h, 0, y, 0.02, 0, null, viewMat); for (const s of [-1, 1]) this.box(0.07, h + 0.14, 0.06, s * (w / 2 + 0.03), y, 0.03, '#f7f5ef'); this.box(0.05, h, 0.05, 0, y, 0.035, '#f7f5ef'); this.box(w + 0.13, 0.07, 0.06, 0, y + h / 2 + 0.03, 0.03, '#f7f5ef'); this.box(w + 0.3, 0.05, 0.2, 0, y - h / 2 - 0.04, 0.1, '#f2efe6'); });
      },
      curtains(x, y, w, h, color, wall = 'n') { const fn = () => { for (const s of [-1, 1]) for (let i = 0; i < 5; i++) this.cyl(0.055, 0.065, h, s * (w / 2 + 0.06 + i * 0.075), y, 0.13 + (i % 2) * 0.03, color, false, 8); this.box(w + 1, 0.035, 0.035, 0, y + h / 2 + 0.01, 0.13, '#8a6a44'); }; wall === 'n' ? this.at(x, -this.d / 2, 0, fn) : wall === 'w' ? this.at(-this.w / 2, x, PI / 2, fn) : this.at(this.w / 2, x, -PI / 2, fn); },
      lamp(x, z, r = 0.22, drop = 0.5) { this.cyl(0.01, 0.01, drop, x, h - drop / 2, z, '#333', false, 5); this.cyl(r * 0.4, r, r * 0.8, x, h - drop - r * 0.3, z, '#c98a3a'); const m = new THREE.Mesh(new THREE.SphereGeometry(r * 0.45, 12, 8).translate(x, h - drop - r * 0.6, z), glowMat); group.add(m); },
      door(x, label) { this.at(x, d / 2, PI, () => { this.box(1.0, 2.1, 0.05, 0, 1.05, 0.03, '#7a5233'); this.box(1.16, 0.08, 0.09, 0, 2.14, 0.04, '#5d3d25'); for (const s of [-1, 1]) this.box(0.08, 2.18, 0.09, s * 0.54, 1.09, 0.04, '#5d3d25'); this.ball(0.035, 0.38, 1.0, 0.09, '#d9b048'); this.rug(1.1, 0.6, 0, 0.5, (g, w, h) => { g.fillStyle = '#4a4038'; g.fillRect(0, 0, w, h); noise(g, w, h, 900, 0.2); }); }); spots.push({ id: 'door', x, z: d / 2 - 0.5, r: 1.05 }); },
      shell(floor, wall, low) {
        const [size, draw] = FLOOR[floor], ft = tex(canvas(256, 256, draw, w / size, d / size)); const f = new THREE.Mesh(new THREE.PlaneGeometry(w, d).rotateX(-PI / 2), new THREE.MeshStandardMaterial({ map: ft, roughness: floor === 'clinic' ? 0.35 : 0.6 })); f.receiveShadow = true; group.add(f);
        const wt = tex(canvas(256, 256, (g, W, H) => { g.fillStyle = wall; g.fillRect(0, 0, W, H); noise(g, W, H, 700, 0.03); if (low) { g.fillStyle = low; g.fillRect(0, H * 0.62, W, H * 0.38); g.fillStyle = 'rgba(0,0,0,.2)'; g.fillRect(0, H * 0.62, W, 3); } })), wm = new THREE.MeshStandardMaterial({ map: wt, roughness: 0.95 });
        for (const [len, x, z, ry] of [[w, 0, -d / 2, 0], [w, 0, d / 2, PI], [d, -w / 2, 0, PI / 2], [d, w / 2, 0, -PI / 2]]) { const m = new THREE.Mesh(new THREE.PlaneGeometry(len, h).rotateY(ry).translate(x, h / 2, z), wm); m.receiveShadow = true; group.add(m); }
        const c = new THREE.Mesh(new THREE.PlaneGeometry(w, d).rotateX(PI / 2).translate(0, h, 0), new THREE.MeshStandardMaterial({ color: '#f4f1ea', roughness: 1 })); group.add(c);
        this.box(w, 0.09, 0.03, 0, 0.045, -d / 2 + 0.015, '#efe9dc'); this.box(0.03, 0.09, d, -w / 2 + 0.015, 0.045, 0, '#efe9dc'); this.box(0.03, 0.09, d, w / 2 - 0.015, 0.045, 0, '#efe9dc');
      },
      chair(x, z, ry, table, c = '#8a5a34') { return (this.at(x, z, ry, () => { this.soft(0.42, 0.06, 0.42, 0, 0.45, 0, c, 0.02); for (const a of [-1, 1]) for (const b of [-1, 1]) this.box(0.04, 0.44, 0.04, a * 0.17, 0.22, b * 0.17, '#5b3a22'); for (const a of [-1, 1]) this.box(0.04, 0.5, 0.04, a * 0.18, 0.7, 0.19, '#5b3a22'); this.soft(0.4, 0.2, 0.035, 0, 0.84, 0.19, c, 0.015); this.solid(0.4, 0.4); this.last = this.seat(0, 0.02, 0, table); }), this.last); },
      table(x, z, w, d, c = '#9b6a3f', cloth) { const T = { x, z, y: 0.77 }; tables.push(T); this.at(x, z, 0, () => { this.soft(w, 0.05, d, 0, 0.74, 0, cloth || c, 0.02); if (cloth) { this.box(w + 0.02, 0.18, 0.012, 0, 0.66, d / 2 + 0.005, cloth); this.box(w + 0.02, 0.18, 0.012, 0, 0.66, -d / 2 - 0.005, cloth); } for (const a of [-1, 1]) for (const b of [-1, 1]) this.box(0.06, 0.72, 0.06, a * (w / 2 - 0.07), 0.36, b * (d / 2 - 0.07), '#5b3a22'); this.solid(w, d); }); return T; },
      bed(x, z, ry, w, cover, pillow = '#f7f4ec') { this.at(x, z, ry, () => { this.box(w, 0.26, 2.05, 0, 0.2, 0, '#7a5233'); this.soft(w - 0.04, 0.2, 2.0, 0, 0.42, 0, '#f1ede2', 0.07); this.soft(w, 0.12, 1.4, 0, 0.5, -0.28, cover, 0.05); this.box(w + 0.05, 0.85, 0.06, 0, 0.5, 1.04, '#6a4529'); for (const s of w > 1.2 ? [-1, 1] : [0]) this.soft(0.55, 0.14, 0.36, s * w * 0.24, 0.57, 0.75, pillow, 0.06); this.solid(w, 2.1); this.spot('bed', 0, -0.2, w / 2 + 0.85, { lie: null }); const p = new THREE.Vector3(w > 1.2 ? -w * 0.24 : 0, 0, -0.92).applyMatrix4(M); spots[spots.length - 1].lie = { x: p.x, z: p.z, yaw: ang, y: 0.66 }; }); },
      sofa(x, z, ry, w, c) { this.at(x, z, ry, () => { this.soft(w, 0.32, 0.85, 0, 0.24, 0, c, 0.08); this.soft(w, 0.55, 0.22, 0, 0.62, 0.34, c, 0.09); for (const s of [-1, 1]) this.soft(0.2, 0.5, 0.85, s * (w / 2 - 0.08), 0.42, 0, c, 0.08); for (const s of [-1, 1]) this.soft((w - 0.4) / 2 - 0.02, 0.14, 0.6, s * (w - 0.4) / 4, 0.45, -0.08, '#efe4cc', 0.05); this.solid(w, 0.85); this.seat(-w * 0.2, 0.0, 0, 'sofa', 0.05); this.seat(w * 0.2, 0.0, 0, 'sofa', 0.05); }); },
      wardrobe(x, z, ry) { this.at(x, z, ry, () => { this.box(1.3, 2.1, 0.55, 0, 1.05, 0, '#80573a'); for (const s of [-1, 1]) { this.box(0.61, 1.96, 0.02, s * 0.32, 1.07, -0.285, '#93683f'); this.box(0.02, 0.22, 0.03, s * 0.06, 1.05, -0.31, '#d9b048', true); } this.solid(1.3, 0.55, 0, 0, true); }); },
      kitchen(x, z, ry, len) { this.at(x, z, ry, () => { this.box(len, 0.86, 0.58, 0, 0.43, 0, '#dfe4df'); this.box(len + 0.02, 0.05, 0.62, 0, 0.885, 0, '#4b4640', true); for (let i = 0; i < len / 0.6; i++) { this.box(0.56, 0.72, 0.02, -len / 2 + 0.3 + i * 0.6, 0.46, -0.3, '#eef1ec'); this.box(0.2, 0.02, 0.03, -len / 2 + 0.3 + i * 0.6, 0.76, -0.32, '#9aa0a5', true); } this.box(len, 0.6, 0.32, 0, 1.75, 0.13, '#dfe4df'); for (let i = 0; i < len / 0.6; i++) this.box(0.56, 0.54, 0.02, -len / 2 + 0.3 + i * 0.6, 1.75, -0.04, '#eef1ec'); this.box(0.5, 0.03, 0.42, -len / 2 + 0.4, 0.92, 0, '#22262a', true); for (const a of [-1, 1]) for (const b of [-1, 1]) this.cyl(0.07, 0.07, 0.02, -len / 2 + 0.4 + a * 0.12, 0.945, b * 0.1, '#55595d', true); this.cyl(0.1, 0.09, 0.14, -len / 2 + 0.52, 1.02, 0.1, '#b5443a', true); this.box(0.46, 0.04, 0.36, 0.3, 0.915, 0, '#b9bfc3', true); this.cyl(0.012, 0.012, 0.25, 0.3, 1.03, 0.2, '#c9ced3', true, 6); this.solid(len, 0.6, 0, 0, true); this.spot('kitchen', 0, -0.75, 1.1); }); },
      fridge(x, z, ry, s = 1) { this.at(x, z, ry, () => { this.soft(0.62, 1.75 * s, 0.6, 0, 0.88 * s, 0, '#e9ecec', 0.04); this.box(0.6, 0.012, 0.01, 0, 1.2 * s, -0.305, '#8d9296'); this.box(0.03, 0.35, 0.03, 0.24, 1.42 * s, -0.32, '#9aa0a5', true); this.solid(0.62, 0.6, 0, 0, s > 0.8); this.spot('kitchen', 0, -0.75, 0.9); }); },
      tv(x, z, ry, s = 1.1) { this.at(x, z, ry, () => { this.box(1.5 * s, 0.42, 0.4, 0, 0.21, 0, '#6a4529'); this.box(s, s * 0.58, 0.05, 0, 0.5 + s * 0.3, 0, '#111417', true); this.pic(s * 0.95, s * 0.53, 0, 0.5 + s * 0.3, -0.03, PI, canvas(256, 144, outside)); this.solid(1.5 * s, 0.4); }); },
      plant(x, z, s = 1) { this.cyl(0.16 * s, 0.12 * s, 0.28 * s, x, 0.14 * s, z, '#a5583a'); for (let i = 0; i < 9; i++) { const a = i * 2.4, r = 0.1 + (i % 3) * 0.06; this.at(x + Math.cos(a) * r * s, z + Math.sin(a) * r * s, a, () => this.ball(0.13 * s, 0, (0.45 + (i % 4) * 0.14) * s, 0, ['#3f7a3a', '#4f8f45', '#336b34'][i % 3], 1.5)); } this.at(x, z, 0, () => this.solid(0.3 * s, 0.3 * s)); },
      kurpacha(x, z, T) { // топчан: ковёр, курпачи и низкий столик
        this.at(x, z, 0, () => { this.box(2.6, 0.32, 2.2, 0, 0.16, 0, '#7a5233'); this.at(0, 0, 0, () => { const m = new THREE.Mesh(new THREE.PlaneGeometry(2.5, 2.1).rotateX(-PI / 2).translate(0, 0.335, 0).applyMatrix4(M), new THREE.MeshStandardMaterial({ map: tex(canvas(256, 384, rug)), roughness: 1 })); m.receiveShadow = true; group.add(m); }); const cs = ['#b3263a', '#d98a2b', '#2c5a8a', '#3a7a4a']; for (let i = 0; i < 4; i++) { this.soft(0.58, 0.1, 0.55, -0.9 + i * 0.6, 0.39, -0.75, cs[i], 0.04); this.soft(0.55, 0.3, 0.13, -0.9 + i * 0.6, 0.56, -0.99, cs[(i + 2) % 4], 0.05); } for (const s of [-1, 1]) this.soft(0.5, 0.1, 1.1, s * 0.99, 0.39, 0.15, cs[s + 1], 0.04); this.soft(1.1, 0.05, 0.7, 0, 0.62, 0.05, '#9b6a3f', 0.02); for (const a of [-1, 1]) for (const b of [-1, 1]) this.box(0.05, 0.28, 0.05, a * 0.48, 0.47, 0.05 + b * 0.28, '#5b3a22'); this.solid(2.6, 2.2); if (T) this.food('tea', 0, 0.645, 0.05); });
      },
      food(kind, x, y, z) { const p = (r, h, X, Y, Z, c) => this.cyl(r, r * 0.8, h, x + X, y + Y, z + Z, c, true); if (kind === 'tea') { this.ball(0.075, x, y + 0.075, z, '#2b4f9c'); this.cyl(0.012, 0.02, 0.1, x + 0.1, y + 0.09, z, '#2b4f9c', true, 6); for (const s of [-1, 1]) p(0.045, 0.045, s * 0.22, 0.025, 0.05, '#e8eef5'); this.cyl(0.15, 0.15, 0.035, x - 0.02, y + 0.02, z - 0.22, '#c98a45'); this.cyl(0.08, 0.1, 0.02, x - 0.02, y + 0.04, z - 0.22, '#e0a860'); } else { p(0.13, 0.03, 0, 0.015, 0, '#f1f3f5'); this.ball(0.1, x, y + 0.03, z, '#d9982f', 0.5); for (let i = 0; i < 4; i++) this.box(0.03, 0.02, 0.03, x + Math.cos(i * 1.6) * 0.04, y + 0.08, z + Math.sin(i * 1.6) * 0.04, '#7a3d1c'); } },
      done() { for (const [list, mat] of [[flat, solidMat], [shiny, shinyMat]]) if (list.length) { const m = new THREE.Mesh(mergeGeometries(list.map(g => { for (const k of Object.keys(g.attributes)) if (!['position', 'normal', 'color'].includes(k)) g.deleteAttribute(k); return g; })), mat); m.castShadow = m.receiveShadow = true; group.add(m); } this.own = own; return this; },
      // люди: где, какая модель, что делает
      who(id, x, z, yaw, act, wear, color) { this.people.push({ id, x, z, yaw, act, wear, color, y: 0 }); }, guest(id, seat, act = 'sit') { seat.taken = true; this.people.push({ id, x: seat.x, z: seat.z, yaw: seat.yaw, act, y: seat.y }); },
    };
    return B;
  }

  const PLANS = {
    home0() {
      const b = builder(4.4, 5.4, 2.7); b.shell('lino', '#e3dcc6', '#8fa893'); b.door(1.2);
      b.window(0, 1.55, 1.3, 1.2, 'n'); b.curtains(0, 1.55, 1.3, 1.5, '#c9a86a');
      b.bed(-1.65, -1.55, PI, 0.95, '#35608c'); b.bed(1.65, -1.55, PI, 0.95, '#9a4a3a'); b.table(0, -2.2, 0.95, 0.6); b.at(0, -2.2, 0, () => b.food('tea', 0, 0.765, 0)); b.chair(0, -1.55, 0, 'desk');
      b.wardrobe(-2.2 + 0.3, 1.0, -PI / 2); b.fridge(-1.85, 2.3, -PI / 2, 0.55); b.rug(1.3, 2, 0, 0.1); b.lamp(0, 0, 0.2, 0.35); b.pic(0.9, 0.6, 2.18, 1.6, 0.8, -PI / 2, canvas(256, 170, outside)); b.who('m3', 1.5, 0.55, 1.9, 'phone');
      return b;
    },
    home1() {
      const b = builder(6.6, 6.4, 2.75); b.shell('wood', '#ece4d2'); b.door(2.2);
      b.window(-1.7, 1.55, 1.5, 1.3, 'n'); b.window(1.6, 1.55, 1.2, 1.1, 'n'); b.curtains(-1.7, 1.55, 1.5, 1.7, '#7c8f6a');
      b.bed(-2.45, -2.05, PI, 1.5, '#8d3b45'); b.kitchen(3.0, -1.6, PI / 2, 2.4); b.fridge(2.98, 0.05, PI / 2);
      b.table(1.2, -1.7, 1.0, 0.7, '#9b6a3f', '#e9dfc4'); b.at(1.2, -1.7, 0, () => b.food('tea', 0, 0.775, 0)); b.chair(0.45, -1.7, -PI / 2, 'eat'); b.chair(1.2, -1.1, 0, 'eat');
      b.sofa(-2.7, 1.4, -PI / 2, 1.9, '#5e7387'); b.tv(0.2, 1.4, PI / 2, 1.0); b.rug(1.9, 2.4, -1.2, 1.4); b.wardrobe(-0.6, 2.9, 0); b.plant(-2.9, 0.05, 0.9); b.lamp(0, 0, 0.25, 0.4); b.pic(1.5, 0.95, -3.28, 1.65, 1.4, PI / 2, canvas(384, 256, suzani)); shower(b, 3.28, 0.95);
      return b;
    },
    home2() {
      const b = builder(9.4, 7.8, 2.9); b.shell('wood', '#f0e9da'); b.door(3.4);
      for (const x of [-3, 0.2, 3]) { b.window(x, 1.6, 1.7, 1.5, 'n'); b.curtains(x, 1.6, 1.7, 1.9, '#a3423f'); }
      b.bed(-3.6, -2.7, PI, 1.7, '#2f4f6f'); b.box(0.1, 1.5, 2.4, -1.75, 0.75, -2.7, '#efe7d6'); b.at(-1.75, -2.7, 0, () => b.solid(0.1, 2.4)); b.wardrobe(-4.42, 0.1, -PI / 2);
      b.kitchen(4.38, -1.9, PI / 2, 3.0); b.fridge(4.36, 0.1, PI / 2); b.table(2.0, -2.2, 1.5, 0.85, '#9b6a3f', '#f1e7cf'); b.at(2.0, -2.2, 0, () => b.food('tea', 0.2, 0.775, 0)); b.chair(1.55, -1.5, 0, 'eat'); b.chair(2.45, -1.5, 0, 'eat'); b.chair(0.95, -2.2, -PI / 2, 'eat');
      b.kurpacha(-3.2, 2.6, true); b.sofa(0, 3.3, 0, 2.2, '#8b6f52'); b.tv(0, 0.55, 0 + PI, 1.3); b.rug(2.4, 2.1, 0, 1.95); b.pic(1.9, 1.2, -3.2, 1.75, 3.88, PI, canvas(384, 256, suzani)); b.pic(1.5, 0.95, -4.68, 1.7, 2.4, PI / 2, canvas(384, 256, suzani));
      b.plant(4.3, 2.0, 1.2); b.plant(-1.35, -0.9, 0.9); b.lamp(0, 1.4, 0.3, 0.4); b.lamp(2, -2.2, 0.24, 0.7); shower(b, 4.68, 1.0); return b;
    },
    cafe() {
      const b = builder(9.6, 8.6, 3.1); b.shell('tile', '#efe3c8', '#8a5a34'); b.door(0);
      for (const z of [-0.9, 2.3]) { b.window(z, 1.65, 1.8, 1.5, 'w'); b.window(z, 1.65, 1.8, 1.5, 'e'); }
      b.box(5.2, 1.0, 0.6, 0.6, 0.5, -2.75, '#7a4a2a'); b.box(5.3, 0.06, 0.72, 0.6, 1.03, -2.75, '#3a2a20', true); for (let i = 0; i < 9; i++) b.box(0.5, 0.8, 0.02, -1.7 + i * 0.575, 0.5, -2.44, '#93602f'); b.at(0.6, -2.75, 0, () => b.solid(5.2, 0.6));
      b.box(0.5, 0.36, 0.4, 2.4, 1.24, -2.75, '#dfe6ea', true); b.cyl(0.16, 0.13, 0.34, -0.9, 1.24, -2.8, '#c9973a', true); b.cyl(0.05, 0.12, 0.12, -0.9, 1.46, -2.8, '#c9973a', true); for (let i = 0; i < 5; i++) b.cyl(0.14, 0.14, 0.035, 1.35, 1.08 + i * 0.036, -2.75, i % 2 ? '#c98a45' : '#d79a55');
      b.box(4.6, 1.5, 0.3, 0.6, 1.6, -4.15, '#6a4529'); for (let i = 0; i < 14; i++) b.cyl(0.05, 0.06, 0.2, -1.4 + i * 0.31, 1.2 + (i % 2) * 0.62, -3.92, ['#2b4f9c', '#f1f3f5', '#b5443a', '#3a7a4a'][i % 4], true); b.box(4.4, 0.03, 0.3, 0.6, 1.72, -3.92, '#8a5a34');
      b.pic(2.6, 0.62, 0.6, 2.68, -4.27, 0, lettering([['ОШХОНА · КАФЕ', 62, 58]], '#3a2417', '#f2d79a', 512, 124)); b.pic(1.15, 1.5, -3.6, 1.75, -4.28, 0, lettering([['МЕНЮ', 46, 44], ['Плов  8', 130, 38], ['Шурбо  6', 190, 38], ['Самбуса  3', 250, 38], ['Лепёшка и чай  2', 310, 30]], '#20302a', '#f1ead6', 330, 400));
      const T = []; for (const [x, z] of [[-0.9, -0.2], [1.6, -0.2], [-0.9, 2.1], [1.9, 2.1]]) { T.push(b.table(x, z, 0.95, 0.8, '#9b6a3f', '#b3263a')); }
      const c = '#8a5a34', S = T.flatMap((t, i) => [b.chair(t.x - 0.72, t.z, -PI / 2, t, c), b.chair(t.x + 0.72, t.z, PI / 2, t, c)]);
      b.guest('m2', S[0]); b.guest('f1', S[1]); b.at(T[0].x, T[0].z, 0, () => b.food('tea', 0, 0.775, 0)); b.guest('m4', S[7], 'eat'); b.at(T[3].x + 0.18, T[3].z, 0, () => b.food('plov', 0, 0.775, 0));
      b.kurpacha(-3.35, 1.1, true); b.who('f3', 0.4, -3.35, PI, 'idle', 'apron', '#9c2f35'); b.who('m1', 3.9, 3.1, 2.2, 'phone'); b.spot('counter', 0.6, -2.05, 1.5); T.forEach((t, i) => { t.spot = i; }); b.serve = T.filter((_, i) => i !== 2);
      for (const [x, z] of [[-0.9, -0.2], [1.6, -0.2], [0.5, 2.1], [0.6, -2.75]]) b.lamp(x, z, 0.24, 0.75); b.plant(4.4, -3.6, 1.2); b.plant(-4.4, 3.8, 1.1); b.rug(1.6, 2.6, 0.5, 1.0); return b;
    },
    hospital() {
      const b = builder(11, 9, 3); b.shell('clinic', '#eef3f0', '#b9d3cc'); b.door(-1);
      b.window(-3.6, 1.65, 1.8, 1.4, 'n'); b.window(3.4, 1.65, 1.8, 1.4, 'n'); b.window(2.2, 1.65, 1.6, 1.4, 'w');
      // регистратура
      b.box(3.0, 1.05, 0.55, -3.3, 0.52, -1.9, '#f4f6f5'); b.box(3.1, 0.05, 0.7, -3.3, 1.07, -1.9, '#6fa3a0', true); b.at(-3.3, -1.9, 0, () => b.solid(3.0, 0.55)); b.box(0.5, 0.34, 0.04, -2.6, 1.32, -2.0, '#20262b', true); b.box(0.2, 0.12, 0.16, -2.6, 1.12, -2.0, '#20262b'); b.box(0.3, 0.05, 0.22, -3.9, 1.12, -1.85, '#ffffff');
      b.pic(2.2, 0.44, -3.3, 2.5, -4.48, 0, lettering([['РЕГИСТРАТУРА', 52, 54]], '#2f7f7a', '#ffffff', 512, 104)); b.box(2.6, 1.7, 0.35, -3.3, 0.85, -4.3, '#dfe7e4'); for (let i = 0; i < 10; i++) b.box(0.18, 0.28, 0.25, -4.4 + i * 0.25, 1.86, -4.28, ['#d98a2b', '#2c5a8a', '#3a7a4a', '#b3263a'][i % 4]); b.who('f5', -3.3, -2.75, PI, 'idle', 'scrubs', '#dfeef0'); b.spot('desk', -3.3, -1.2, 1.4);
      // кабинет врача за перегородкой
      b.box(0.1, 2.3, 3.6, 0.6, 1.15, -2.7, '#dfe9e6'); b.at(0.6, -2.7, 0, () => b.solid(0.1, 3.6, 0, 0, true)); b.pic(1.0, 0.34, 0.54, 1.95, -1.6, -PI / 2, lettering([['ВРАЧ', 44, 54]], '#2f7f7a', '#ffffff', 256, 88));
      b.table(3.1, -3.0, 1.5, 0.75, '#cfd9d6'); b.box(0.5, 0.34, 0.04, 3.55, 0.98, -3.0, '#20262b', true); b.box(0.34, 0.02, 0.24, 2.9, 0.78, -2.9, '#ffffff'); b.guest('m5', b.chair(3.1, -3.7, PI, null, '#4f7d7a'), 'sit'); Object.assign(b.people[b.people.length - 1], { wear: 'scrubs', color: '#f3f7f7' }); b.doctorSeat = b.chair(2.5, -2.2, 0, 'doctor', '#4f7d7a');
      b.box(0.75, 0.55, 1.9, 5.0, 0.28, -2.6, '#cfd9d6'); b.soft(0.75, 0.12, 1.9, 5.0, 0.6, -2.6, '#4f7d7a', 0.05); b.at(5.0, -2.6, 0, () => b.solid(0.75, 1.9)); b.box(0.9, 1.8, 0.4, 1.2, 0.9, -4.28, '#eef2f1'); b.at(1.2, -4.28, 0, () => b.solid(0.9, 0.4)); b.pic(0.6, 0.9, 5.48, 1.7, -1.1, -PI / 2, lettering([['Ш Б', 60, 80], ['М Н К', 150, 60], ['Ы М Б Ш', 230, 42], ['Б Ы Н К М', 295, 30], ['И Н Ш М К', 345, 20]], '#ffffff', '#15171a', 256, 384));
      // ожидание
      const row = [0, 1, 2, 3].map(i => b.chair(5.0, 0.7 + i * 0.75, PI / 2, 'wait', '#3f8f8a')); b.guest('f2', row[1]); b.guest('m3', row[3]); b.plant(5.0, 4.0, 1.1); b.pic(1.5, 1.0, 5.48, 1.75, 1.8, -PI / 2, lettering([['Мойте руки', 80, 56], ['Ешьте вовремя', 160, 48], ['Спите 7–8 часов', 235, 46]], '#dff0ea', '#1f5f5a', 512, 320));
      // палата
      for (const [i, z] of [[0, 0.7], [1, 2.9]]) { b.at(-4.5, z, 0, () => { b.box(1.9, 0.1, 0.95, 0, 0.45, 0, '#c4cccc', true); for (const a of [-1, 1]) for (const c of [-1, 1]) b.cyl(0.03, 0.03, 0.45, a * 0.85, 0.22, c * 0.4, '#9aa3a5', true, 8); b.soft(1.9, 0.18, 0.92, 0, 0.57, 0, '#f7f9f9', 0.06); b.soft(1.2, 0.08, 0.95, 0.3, 0.66, 0, '#9cc7c2', 0.03); b.soft(0.36, 0.12, 0.6, -0.7, 0.7, 0, '#ffffff', 0.05); b.box(0.05, 0.9, 0.95, -0.96, 0.6, 0, '#c4cccc', true); b.solid(1.95, 0.95); b.cyl(0.015, 0.015, 1.8, -0.8, 0.9, 0.65, '#b9c0c2', true, 6); b.soft(0.14, 0.22, 0.06, -0.8, 1.75, 0.65, '#cfe6ef', 0.02); }); if (!i) b.ward = { x: -4.5 + 0.92, z, yaw: -PI / 2, y: 0.74 }; }
      b.who('f4', -1.9, 1.7, 1.2, 'talk', 'scrubs', '#5fa8a2'); b.who('m1', -2.8, 1.35, -1.9, 'talk'); for (const [x, z] of [[-3, -2.6], [3, -2.6], [-3, 2], [2, 1.6]]) { const m = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.04, 0.35).translate(x, 2.97, z), glowMat); b.group.add(m); }
      return b;
    },
  };
  function shower(b, x, z) { b.at(x, z, -PI / 2, () => { b.box(0.85, 2.0, 0.04, 0, 1.0, 0.03, '#dfe9ec'); b.box(0.98, 0.07, 0.07, 0, 2.04, 0.04, '#8fa5ad'); for (const s of [-1, 1]) b.box(0.07, 2.06, 0.07, s * 0.46, 1.03, 0.04, '#8fa5ad'); b.ball(0.03, 0.32, 1.0, 0.08, '#9aa0a5'); b.pic(0.5, 0.18, 0, 1.6, 0.055, 0, lettering([['ВАННАЯ', 34, 40]], '#8fa5ad', '#ffffff', 220, 68)); b.spot('shower', 0, 0.7, 0.9); }); }

  function clear() { token++; if (!R) return; for (const p of R.live || []) p.dispose(); R.group.traverse(o => { if (o.geometry) o.geometry.dispose(); if (o.material && ![solidMat, shinyMat, glowMat, viewMat].includes(o.material)) o.material.dispose(); }); for (const t of R.own) t.dispose(); scene.remove(R.group); if (tray) { tray.removeFromParent(); tray = null; } R = null; ring.visible = false; }

  // ---------- вход, шаг, выход ----------
  function enter(kind, h, opts = {}) {
    clear(); hero = h; R = PLANS[kind]().done(); R.kind = kind; R.live = []; scene.add(R.group, hero.mesh); hero.mesh.visible = true;
    const door = R.spots.find(s => s.id === 'door'); Object.assign(me, { x: door.x, z: door.z - 0.35, yaw: 0, v: 0, pose: null, seat: null }); hero.pose = null;
    Object.assign(view, { yaw: 0, pitch: 0.3, dist: 3.1, idle: 0 }); if (opts.ward && R.ward) lie(R.ward);
    const t = token; for (const p of R.people) createPerson(p.id, p.wear, p.color).then(m => { // люди приходят по мере загрузки
      if (t !== token) return m.dispose(); const sit = p.act === 'sit' || p.act === 'eat'; m.play(sit ? 'idle' : p.act, 0, 0); m.seek(Math.random() * 9); m.pose = sit ? p.act : null; m.mesh.position.set(p.x, p.y, p.z); m.mesh.rotation.y = p.yaw; scene.add(m.mesh); R.live.push(m); if (!sit) R.solids.push({ x: p.x, z: p.z, w: 0.22, d: 0.22 });
    }).catch(e => console.warn('люди в комнате', e));
    step(0.001, true); return R;
  }
  function lie(p, back) { me.back = back ? { x: me.x, z: me.z } : null; Object.assign(me, { x: p.x, z: p.z, yaw: p.yaw, v: 0, pose: 'lie', seat: null, y: p.y }); hero.pose = null; }
  function sit(s, how = 'sit') { me.back = { x: me.x, z: me.z }; Object.assign(me, { x: s.x, z: s.z, yaw: s.yaw, v: 0, pose: how, seat: s, y: s.y }); hero.pose = how; }
  function stand() { if (!me.pose || me.pose === 'carry') return; const b = me.back; me.pose = null; hero.pose = null; me.seat = null; if (b && !blocked(b.x, b.z)) { me.x = b.x; me.z = b.z; } else free(); me.back = null; }
  function free() { for (let r = 0.3; r < 3; r += 0.2) for (let a = 0; a < 12; a++) { const x = me.x + Math.cos(a * PI / 6) * r, z = me.z + Math.sin(a * PI / 6) * r; if (!blocked(x, z)) { me.x = x; me.z = z; return; } } }
  const blocked = (x, z) => Math.abs(x) > R.w / 2 - 0.3 || Math.abs(z) > R.d / 2 - 0.3 || R.solids.some(s => Math.abs(x - s.x) < s.w + 0.24 && Math.abs(z - s.z) < s.d + 0.24);
  const goal = new THREE.Vector3(), look = new THREE.Vector3();
  function step(dt, snap) {
    const sx = clamp((keys.right ? 1 : 0) - (keys.left ? 1 : 0) + stick.x, -1, 1), sy = clamp((keys.up ? 1 : 0) - (keys.down ? 1 : 0) - stick.y, -1, 1), len = Math.hypot(sx, sy), still = me.pose && me.pose !== 'carry';
    if (still && len > 0.3 && !me.lock) stand();
    const want = len < 0.15 || me.pose && me.pose !== 'carry' || me.lock ? 0 : len > 0.85 ? 2 : 1.2;
    me.v += (want - me.v) * Math.min(1, dt * 9); if (!want && me.v < 0.05) me.v = 0;
    if (want) me.yaw = turn(me.yaw, view.yaw - Math.atan2(sx, sy), Math.min(1, dt * 10));
    const nx = me.x - Math.sin(me.yaw) * me.v * dt, nz = me.z - Math.cos(me.yaw) * me.v * dt;
    if (me.v) { if (!blocked(nx, nz)) { me.x = nx; me.z = nz; } else if (!blocked(nx, me.z)) me.x = nx; else if (!blocked(me.x, nz)) me.z = nz; else if (blocked(me.x, me.z)) free(); }
    const lying = me.pose === 'lie', m = hero.mesh; hero.play(me.v < 0.2 ? 'idle' : 'walk', me.v); hero.update(dt);
    m.rotation.set(lying ? PI / 2 : 0, me.yaw, 0, 'YXZ'); m.position.set(me.x, me.pose && me.pose !== 'carry' ? me.y || 0 : 0, me.z);
    for (const p of R.live) p.update(dt);
    if (tray) { tray.position.set(me.x - Math.sin(me.yaw) * 0.42, 1.08, me.z - Math.cos(me.yaw) * 0.42); tray.rotation.y = me.yaw; }
    if (ring.visible) ring.scale.setScalar(1 + 0.08 * Math.sin(performance.now() / 180));
    view.idle += dt; if (me.v > 0.5 && view.idle > 1.6 && sy > -0.3) view.yaw = turn(view.yaw, me.yaw, Math.min(1, dt * 1.1));
    const pitch = clamp(view.pitch, 0.05, 0.95), cp = Math.cos(pitch), bx = Math.sin(view.yaw), bz = Math.cos(view.yaw), hy = lying ? 0.8 : me.pose && me.pose !== 'carry' ? 1.0 : 1.35;
    let d = clamp(view.dist, 1.8, 4.5); // не дальше 0,8 м за стену
    for (const [p, b, half] of [[me.x, bx, R.w / 2], [me.z, bz, R.d / 2]]) if (Math.abs(b) > 0.01) d = Math.max(1.3, Math.min(d, (half + 0.8 - p * Math.sign(b)) / (Math.abs(b) * cp)));
    for (let k = 0.5; k < d; k += 0.2) if (R.solids.some(s => s.tall && Math.abs(me.x + bx * cp * k - s.x) < s.w + 0.1 && Math.abs(me.z + bz * cp * k - s.z) < s.d + 0.1)) { d = Math.max(0.9, k - 0.2); break; }
    goal.set(me.x + bx * cp * d, hy + Math.sin(pitch) * d, me.z + bz * cp * d); look.set(me.x, hy, me.z);
    if (snap) camera.position.copy(goal); else camera.position.lerp(goal, 1 - Math.exp(-dt * 12)); camera.lookAt(look);
    const c = camera.position, hw = R.w / 2, hd = R.d / 2; [c.x < -hw, c.x > hw, c.z < -hd, c.z > hd].forEach((out, i) => { planes[i].constant = out ? (i < 2 ? hw : hd) - 0.14 : 99; });
  }
  return {
    scene, me, planes, enter, step, sit, lie, stand,
    get kind() { return R?.kind; }, get room() { return R; },
    leave() { clear(); hero.pose = null; hero.mesh.rotation.set(0, 0, 0); hero.mesh.removeFromParent(); },
    near() { // ближайшее, что можно сделать; место, на которое смотрят, важнее
      const fx = -Math.sin(me.yaw), fz = -Math.cos(me.yaw), list = [...R.spots.map(s => [s, s.r]), ...R.seats.filter(s => !s.taken).map(s => [{ id: 'seat', seat: s, x: s.x, z: s.z }, 0.85])]; let best = 9, hit = null;
      for (const [s, r] of list) { const dx = s.x - me.x, dz = s.z - me.z, l = Math.hypot(dx, dz); if (l > r) continue; const k = l / r - 0.35 * (dx * fx + dz * fz) / (l || 1); if (k < best) { best = k; hit = s; } } return hit;
    },
    dish(kind, s) { // еда на столе перед местом
      const b = builder(1, 1, 1); b.food(kind, 0, 0, 0); b.done(); const t = s.table; b.group.position.set(t?.x !== undefined ? t.x + (s.x - t.x) * 0.38 : s.x - Math.sin(s.yaw) * 0.5, 0.775, t?.z !== undefined ? t.z + (s.z - t.z) * 0.38 : s.z - Math.cos(s.yaw) * 0.5); R.group.add(b.group); return () => b.group.removeFromParent();
    },
    carry(on) { me.pose = hero.pose = on ? 'carry' : null; if (tray) { tray.removeFromParent(); tray = null; } if (on) { const b = builder(1, 1, 1); b.box(0.44, 0.025, 0.3, 0, 0, 0, '#b9834a', true); b.food('plov', -0.08, 0.015, 0); b.cyl(0.04, 0.035, 0.06, 0.14, 0.045, 0.02, '#e8eef5', true); b.done(); tray = b.group; scene.add(tray); } },
    mark(t, dz = 0) { ring.visible = !!t; if (t) ring.position.set(t.x, 0.03, t.z + dz); },
    light(h) { const k = clamp(Math.min(h - 5.5, 19.5 - h) / 1.5, 0, 1); day.intensity = 0.5 + 1.5 * k; day.color.set(k > 0.4 ? '#fff3df' : '#ffcf8f'); hemi.intensity = (0.85 + 0.75 * k) * (R?.kind === 'hospital' ? 1.45 : 1); bulb.color.set(R?.kind === 'hospital' ? '#f2f8ff' : '#ffd9a0'); bulb.intensity = 5 + 9 * (1 - k); viewMat.color.setRGB(0.06 + 0.94 * k, 0.08 + 0.92 * k, 0.16 + 0.84 * k); },
  };
}
