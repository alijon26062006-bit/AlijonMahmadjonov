// Деревья города: чинара, пирамидальный тополь, арча и небольшое круглое дерево.
// Вблизи — с листвой (карточки с листьями вокруг плотной кроны), вдали — простая крона: так выдерживает телефон.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { texture, leafMaterial, barkMaterial, depthOf, impostor, wind } from './poly/nature.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const PI = Math.PI;
function rng(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
const hash = (a, b) => { const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return s - Math.floor(s); };

// Одна картинка 2 × 2: листья чинары, листья тополя, хвоя, сплошной белый квадрат (для ствола и плотной кроны).
function leafAtlas() {
  const c = document.createElement('canvas'); c.width = c.height = 512; const g = c.getContext('2d'), rnd = rng(21);
  const blob = (ox, oy, n, size, hue, sat, l0, l1, shape) => {
    const leaves = []; for (let i = 0; i < n; i++) { const a = rnd() * 6.283, r = Math.sqrt(rnd()) * 96; leaves.push([ox + 128 + Math.cos(a) * r, oy + 128 + Math.sin(a) * r, rnd() * 6.283, l0 + (l1 - l0) * rnd() * rnd(), hue[0] + (hue[1] - hue[0]) * rnd(), size * (0.75 + rnd() * 0.5)]); }
    leaves.sort((p, q) => p[3] - q[3]);
    for (const [x, y, rot, l, h, s] of leaves) { g.save(); g.translate(x, y); g.rotate(rot); g.fillStyle = `hsl(${h},${sat}%,${l}%)`; g.beginPath(); shape(s); g.fill(); g.strokeStyle = `hsla(${h},${sat}%,${l + 14}%,0.5)`; g.lineWidth = 1; g.beginPath(); g.moveTo(-s * 0.8, 0); g.lineTo(s * 0.8, 0); g.stroke(); g.restore(); }
  };
  blob(0, 0, 170, 17, [84, 110], 44, 22, 40, s => { for (let i = 0; i < 10; i++) { const a = i * PI / 5, r = i % 2 ? s * 0.55 : s; g.lineTo(Math.cos(a) * r, Math.sin(a) * r * 0.9); } });   // лопасти чинары
  blob(256, 0, 230, 10, [74, 98], 42, 25, 44, s => g.ellipse(0, 0, s, s * 0.72, 0, 0, 7));                                                                                   // округлый лист тополя
  blob(0, 256, 260, 15, [105, 150], 30, 12, 31, s => g.rect(-s, -1.6, s * 2, 3.2));                                                                                           // хвоя арчи
  g.fillStyle = '#fff'; g.fillRect(256, 256, 256, 256);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}

// высоты и радиусы в метрах для дерева обычного размера; lobes — [x, y, z, rx, ry, rz]
const SPECIES = [
  { name: 'чинара', cell: 0, card: 2.7, bark: ['#8f8672', '#6f6757', '#b3aa95'], leaf: '#4c7a2c', th: 4.6, tr: [0.3, 0.18], share: 0.46,
    far: [[0.3, 7.6, 0, 3.0, 2.5, 3.0], [1.9, 6.3, 0.6, 2.2, 1.8, 2.2], [-1.6, 6.2, -0.7, 2.4, 1.9, 2.4]],
    lobes: [[0, 7.3, 0, 2.9, 2.3, 2.9], [2.0, 6.3, 0.5, 2.1, 1.7, 2.1], [-1.7, 6.1, 1.3, 2.1, 1.7, 2.1], [-0.5, 6.4, -2.0, 2.2, 1.7, 2.2], [0.5, 8.7, -0.2, 1.9, 1.5, 1.9]] },
  { name: 'тополь', cell: 1, card: 1.9, bark: ['#8f8a7c', '#777264', '#a9a493'], leaf: '#5d8a34', th: 3.2, tr: [0.24, 0.13], share: 0.2,
    far: [[0, 5.0, 0, 1.3, 2.6, 1.3], [0.1, 8.2, 0, 1.4, 2.6, 1.4], [0, 11.2, 0.1, 0.95, 2.1, 0.95]],
    lobes: [[0, 4.3, 0, 1.2, 1.9, 1.2], [0, 6.9, 0, 1.35, 2.0, 1.35], [0, 9.4, 0, 1.2, 1.9, 1.2], [0, 11.6, 0, 0.85, 1.7, 0.85]] },
  { name: 'арча', cell: 2, card: 1.5, bark: ['#6b5a48', '#5a4a3a', '#7c6a56'], leaf: '#2f5536', th: 1.3, tr: [0.17, 0.1], share: 0.14,
    far: [[0, 2.2, 0, 1.5, 1.5, 1.5], [0, 3.9, 0, 1.1, 1.4, 1.1], [0, 5.6, 0, 0.6, 1.3, 0.6]],
    lobes: [[0, 1.9, 0, 1.5, 1.1, 1.5], [0, 3.1, 0, 1.25, 1.1, 1.25], [0, 4.3, 0, 0.95, 1.0, 0.95], [0, 5.4, 0, 0.62, 0.9, 0.62], [0, 6.3, 0, 0.32, 0.65, 0.32]] },
  { name: 'клён', cell: 0, card: 2.2, bark: ['#6e6152', '#5b5044', '#857869'], leaf: '#5f8b2f', th: 2.8, tr: [0.19, 0.12], share: 0.2,
    far: [[0.3, 4.9, 0, 2.1, 1.8, 2.1], [-0.8, 4.2, 0.4, 1.7, 1.4, 1.7]],
    lobes: [[0, 4.8, 0, 2.2, 1.9, 2.2], [1.0, 4.1, 0.8, 1.4, 1.2, 1.4], [-1.0, 4.2, -0.7, 1.4, 1.2, 1.4]] },
  { name: 'куст', cell: 0, card: 0.6, bark: ['#6e6152', '#5b5044', '#857869'], leaf: '#4f7a30', th: 0.4, tr: [0.04, 0.03], share: 0,
    far: [[0, 0.75, 0, 0.62, 0.55, 0.62]], lobes: [[0, 0.75, 0, 0.62, 0.55, 0.62]] },
];

function treeGeo(sp, hi, seed, simple) {
  const rnd = rng(seed), parts = [], col = new THREE.Color(), leaf = new THREE.Color(sp.leaf);
  const finish = (g, color) => { // сплошная часть: цвет вершинами, картинка — белый квадрат
    g = g.index ? g.toNonIndexed() : g; const p = g.attributes.position, n = p.count, c = new Float32Array(n * 3), uv = new Float32Array(n * 2);
    for (let i = 0; i < n; i++) { color(col, p.getX(i), p.getY(i), p.getZ(i), g.attributes.normal.getY(i)); c.set([col.r, col.g, col.b], i * 3); uv.set([0.75, 0.25], i * 2); }
    g.setAttribute('color', new THREE.BufferAttribute(c, 3)); g.setAttribute('uv', new THREE.BufferAttribute(uv, 2)); parts.push(g);
  };
  const bark = sp.bark.map(h => new THREE.Color(h));
  finish(new THREE.CylinderGeometry(sp.tr[1], sp.tr[0], sp.th + 0.4, hi ? 7 : simple ? 4 : 5, hi ? 4 : 1, true).translate(0, sp.th / 2 - 0.2, 0), (c, x, y, z) => { const k = hash(Math.round(x * 9) + Math.round(y * 2.3), Math.round(z * 9)); c.copy(bark[0]).lerp(bark[k < 0.3 ? 1 : 2], k < 0.3 || k > 0.75 ? 0.75 : 0).multiplyScalar(y < 1.1 && sp.cell !== 2 ? 1.12 : 1); }); // низ ствола побелён
  if (hi && sp.lobes.length > 2 && sp.lobes[1][0]) for (const L of sp.lobes.slice(1, 4)) { // ветви к кроне
    const a = new THREE.Vector3(0, sp.th - 0.5, 0), b = new THREE.Vector3(L[0] * 0.8, L[1] - L[4] * 0.3, L[2] * 0.8), d = b.clone().sub(a), g = new THREE.CylinderGeometry(sp.tr[1] * 0.4, sp.tr[1] * 0.75, d.length(), 5, 1, true).translate(0, d.length() / 2, 0);
    g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.clone().normalize())).translate(a.x, a.y, a.z); finish(g, c => c.copy(bark[1]));
  }
  for (const [lx, ly, lz, rx, ry, rz] of simple ? sp.far : sp.lobes) { // плотная крона
    const g = new THREE.IcosahedronGeometry(1, 0), p = g.attributes.position, nr = g.attributes.normal, k = hi ? 0.74 : 0.98;
    for (let i = 0; i < p.count; i++) { const x = p.getX(i), y = p.getY(i), z = p.getZ(i), s = (0.82 + 0.34 * hash(Math.round(x * 50) + seed, Math.round(y * 50) * 7 + Math.round(z * 50))) * k; nr.setXYZ(i, x, y, z); p.setXYZ(i, lx + x * rx * s, ly + y * ry * s, lz + z * rz * s); }
    finish(g, (c, x, y, z, ny) => c.copy(leaf).multiplyScalar((hi ? 0.5 : 0.72) + (hi ? 0.3 : 0.42) * (ny * 0.5 + 0.5)));
  }
  if (hi) { // листва: карточки на поверхности кроны, с обеих сторон
    const pos = [], nrm = [], uv = [], colr = [], u0 = (sp.cell % 2) / 2, v0 = 1 - (Math.floor(sp.cell / 2) + 1) / 2, d = new THREE.Vector3(), n = new THREE.Vector3(), u = new THREE.Vector3(), v = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0), c = new THREE.Vector3();
    for (const L of sp.lobes) {
      const count = Math.round((treeGeo.cards || 11) * (L[3] / 2) * (L[4] / 2) * (sp.cell === 2 ? 1.5 : 1)) + 3;
      for (let q = 0; q < count; q++) {
        const y = rnd() * 1.6 - 0.62, a = rnd() * 6.283, r = Math.sqrt(Math.max(0, 1 - y * y)); d.set(Math.cos(a) * r, y, Math.sin(a) * r);
        const e = 0.74 + rnd() * 0.2; c.set(L[0] + d.x * L[3] * e, L[1] + d.y * L[4] * e, L[2] + d.z * L[5] * e);
        if (sp.lobes.some(M => M !== L && ((c.x - M[0]) / M[3]) ** 2 + ((c.y - M[1]) / M[4]) ** 2 + ((c.z - M[2]) / M[5]) ** 2 < 0.4)) continue; // внутри соседней части кроны
        n.set(d.x + (rnd() - 0.5) * 0.9, d.y + (rnd() - 0.5) * 0.9 + (sp.cell === 1 ? 0.5 : 0), d.z + (rnd() - 0.5) * 0.9).normalize();
        u.crossVectors(n, Math.abs(n.y) > 0.9 ? up.set(1, 0, 0) : up.set(0, 1, 0)).normalize().applyAxisAngle(n, rnd() * 6.283); v.crossVectors(n, u);
        const s = sp.card * (0.8 + rnd() * 0.45) / 2, shade = (0.62 + 0.5 * (d.y * 0.5 + 0.5)) * (0.88 + rnd() * 0.24), sn = d.clone().multiplyScalar(0.75).add(up.set(0, 0.55, 0)).normalize();
        const P = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([i, j]) => [c.x + (u.x * i + v.x * j) * s, c.y + (u.y * i + v.y * j) * s, c.z + (u.z * i + v.z * j) * s]), T = [[0, 0], [1, 0], [1, 1], [0, 1]];
        for (const k of [0, 1, 2, 0, 2, 3, 0, 2, 1, 0, 3, 2]) { pos.push(...P[k]); nrm.push(sn.x, sn.y, sn.z); uv.push(u0 + (0.02 + T[k][0] * 0.96) / 2, v0 + (0.02 + T[k][1] * 0.96) / 2); colr.push(shade, shade, shade); }
      }
    }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setAttribute('color', new THREE.Float32BufferAttribute(colr, 3)); parts.push(g);
  }
  return mergeGeometries(parts);
}

// Настоящие деревья: ствол с корой, ветви, отдельные листья (ez-tree, см. data/poly/LICENSES.txt) — три уровня подробности.
const REAL = ['chinar', 'chinar2', 'poplar', 'pine', 'ash', 'bush'], realOf = o => o.sp === 4 ? 5 : o.sp === 0 ? (o.shade > 1 ? 0 : 1) : o.sp === 1 ? 2 : o.sp === 2 ? 3 : 4, TOP = [13.5, 10.5, 15.5, 8.4, 8.6, 1.32], CAP = [[5, 34], [22, 120]];
export function createTrees({ MOBILE, H, scene }) {
  const map = leafAtlas(), time = { value: 0 };
  const mat = new THREE.MeshStandardMaterial({ map, alphaTest: 0.42, vertexColors: true, roughness: 0.9 });
  mat.onBeforeCompile = sh => { // ветер: крона слегка качается, листья дрожат
    sh.uniforms.treeTime = time;
    sh.vertexShader = 'uniform float treeTime;\n' + sh.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>
      #ifdef USE_INSTANCING
        float ph = instanceMatrix[3].x * 0.37 + instanceMatrix[3].z * 0.23, bend = max(position.y - 2.5, 0.0);
        float leafy = step(uv.x, 0.5) + step(0.5, uv.y);
        transformed.x += sin(treeTime * 1.1 + ph) * 0.011 * bend + sin(treeTime * 3.1 + position.x * 2.0 + position.y * 1.3 + ph) * 0.03 * min(leafy, 1.0);
        transformed.z += cos(treeTime * 0.9 + ph * 1.3) * 0.009 * bend;
      #endif`);
  };
  const depth = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking, map, alphaTest: 0.42 });
  treeGeo.cards = MOBILE ? 5 : 9;
  const HI = SPECIES.map((s, i) => treeGeo(s, true, 3 + i)), LO = SPECIES.map((s, i) => treeGeo(s, false, 3 + i, MOBILE));
  const mtx = new THREE.Matrix4(), quat = new THREE.Quaternion(), pos = new THREE.Vector3(), scl = new THREE.Vector3(), Y = new THREE.Vector3(0, 1, 0), tint = new THREE.Color(), none = new THREE.Matrix4().makeScale(0, 0, 0);
  // совсем далёкие кварталы: один ствол и один шар на дерево
  const VLO = SPECIES.map((s, i) => { const [a] = s.far.length > 2 ? [s.far[1]] : [s.far[0]], top = Math.max(...s.far.map(l => l[1] + l[4])), low = Math.min(...s.far.map(l => l[1] - l[4])); return treeGeo({ ...s, far: [[0, (top + low) / 2, 0, a[3] * 1.35, (top - low) / 2, a[5] * 1.35]] }, false, 3 + i, true); });
  const CH = 10, R = MOBILE ? 60 : 130, tiles = new Set();
  const matrix = o => { quat.setFromAxisAngle(Y, o.yaw); return mtx.compose(pos.set(o.x, o.y, o.z), quat, scl.set(o.k * o.wide, o.k * o.tall, o.k * o.wide)); };
  const mesh = (geo, n, cast) => { const m = new THREE.InstancedMesh(geo, mat, n); m.castShadow = cast; m.receiveShadow = true; if (cast) m.customDepthMaterial = depth; return m; };

  function build(tile, a, group, surface, clear) {
    const step = MOBILE ? 2 : 1, n = Math.ceil((a.t_s?.length || 0) / step), rnd = rng(tile.i * 31 + tile.j), list = [], count = [0, 0, 0, 0, 0], DM = 0.1;
    for (let q = 0; q < n; q++) {
      const i = q * step, x = tile.ox + a.t_xz[i * 2] * DM, z = tile.oz + a.t_xz[i * 2 + 1] * DM, k = a.t_s[i] / 100 * 0.9; if (clear && clear(x, z)) continue;
      // деревья одной породы растут рядом: порода зависит от места, иногда попадается другая
      let r = rnd() < 0.72 ? hash(Math.floor(x / 110), Math.floor(z / 110)) : rnd(), sp = 0; while (sp < 3 && r > SPECIES[sp].share) r -= SPECIES[sp++].share;
      const o = { x, z, y: surface(x, z) - 0.25, k, sp, yaw: rnd() * 6.283, wide: 0.88 + rnd() * 0.3, tall: 0.9 + rnd() * 0.28, shade: 0.86 + rnd() * 0.26, warm: rnd(), li: count[sp]++, chunk: Math.min(CH - 1, Math.floor((x - tile.ox) / (1000 / CH))) + CH * Math.min(CH - 1, Math.floor((z - tile.oz) / (1000 / CH))) };
      list.push(o);
    }
    for (let i = 0; i < (a.h_s?.length || 0); i++) { // кусты
      const x = tile.ox + a.h_xz[i * 2] * DM, z = tile.oz + a.h_xz[i * 2 + 1] * DM; if (clear && clear(x, z)) continue;
      list.push({ x, z, y: surface(x, z) - 0.25, k: a.h_s[i] / 100, sp: 4, yaw: rnd() * 6.283, wide: 0.95 + rnd() * 0.25, tall: 0.88 + rnd() * 0.2, shade: 0.82 + rnd() * 0.24, warm: rnd(), li: count[4]++, chunk: Math.min(CH - 1, Math.floor((x - tile.ox) / (1000 / CH))) + CH * Math.min(CH - 1, Math.floor((z - tile.oz) / (1000 / CH))) });
    }
    const lo = count.map((c, sp) => c ? mesh(LO[sp], c, !MOBILE) : null), chunks = Array.from({ length: CH * CH }, () => []);
    for (const o of list) { lo[o.sp].setMatrixAt(o.li, matrix(o)); lo[o.sp].setColorAt(o.li, tint.setRGB(o.shade * (0.94 + o.warm * 0.1), o.shade, o.shade * (0.9 + (1 - o.warm) * 0.12))); chunks[o.chunk].push(o); }
    for (const m of lo) if (m) group.add(m);
    tile.trees = { lo, chunks, hi: new Map(), group }; tiles.add(tile); if (real) plant(tile);
  }
  // --- подробные деревья: загружаются в фоне и заменяют простые ---
  let real = null, wait = 0; const A0 = MOBILE ? 13 : 26, A1 = MOBILE ? 36 : 88, seen = new Set();
  const real4 = o => { const k = o.k * TOP[o.r] / real[o.r].info.height * 1.05; quat.setFromAxisAngle(Y, o.yaw); return mtx.compose(pos.set(o.x, o.y + 0.2, o.z), quat, scl.set(k * o.wide, k * o.tall, k * o.wide)); };
  const toneOf = o => tint.setHSL(0.235 + o.warm * 0.03, 0.2, 0.8 + (o.shade - 0.86) * 0.7);
  async function load(renderer) {
    const loader = new GLTFLoader(), D = 'data/poly/', [leaves, leavesN, pine] = await Promise.all([texture('leaves.webp', true, 4), MOBILE ? null : texture('leaves_n.webp'), texture('pine.webp', true, 4)]), barks = {};
    const got = await Promise.all(REAL.map(async (name, i) => {
      const g = await loader.parseAsync(await (await fetch(D + name + '.glb')).arrayBuffer(), ''), info = g.parser.json.scenes[0].extras, geo = {}; g.scene.traverse(o => { if (o.isMesh) geo[o.name] = o.geometry; });
      const [bm, bn] = await (barks[info.bark] ??= Promise.all([texture(`bark_${info.bark}.webp`, true, 4), texture(`bark_${info.bark}_n.webp`)])), map = info.cell === 4 ? pine : leaves, bark = barkMaterial(bm, MOBILE ? null : bn, info.height), leaf = leafMaterial({ map, normalMap: info.cell === 4 ? null : leavesN }, info.height), imp = impostor(renderer, geo, bm, map, info), db = depthOf(null, info.height), dl = depthOf(map, info.height);
      const lev = [0, 1].map(l => [[geo['bark' + l], bark, db], [geo['leaf' + l], leaf, dl]].map(([gg, m, dm]) => { const n = new THREE.InstancedMesh(gg, m, name === 'bush' ? (MOBILE ? [6, 40] : [30, 170])[l] : CAP[MOBILE ? 0 : 1][l]); n.count = 0; n.castShadow = n.receiveShadow = true; n.customDepthMaterial = dm; n.frustumCulled = false; n.setColorAt(0, tint.set('#fff')); scene.add(n); return n; }));
      return { info, imp, depth: depthOf(imp.map, info.height), lev };
    }));
    real = got; for (const t of tiles) plant(t);
  }
  function plant(tile) {
    const T = tile.trees; if (!T || T.real) return; for (const c of [...T.hi.keys()]) setChunk(T, c, false); for (const m of T.lo) if (m) { T.group.remove(m); m.dispose(); }
    const by = REAL.map(() => []); for (const c of T.chunks) for (const o of c) { o.r = realOf(o); o.lod = 2; o.ri = by[o.r].push(o) - 1; }
    T.real = by.map((l, r) => { if (!l.length) return null; const m = new THREE.InstancedMesh(real[r].imp.geo, real[r].imp.mat, l.length); l.forEach((o, i) => { m.setMatrixAt(i, real4(o)); m.setColorAt(i, toneOf(o)); }); m.castShadow = !MOBILE; m.receiveShadow = true; m.customDepthMaterial = real[r].depth; T.group.add(m); return m; });
    if (T.gone) return; T.lo = [];
  }
  function lods(x, z, near, dx, dz) {
    const cand = [], S = 1000 / CH; if (near) for (const tile of tiles) { const T = tile.trees; if (!T?.real || x < tile.ox - A1 || x > tile.ox + 1000 + A1 || z < tile.oz - A1 || z > tile.oz + 1000 + A1) continue; for (let c = 0; c < CH * CH; c++) { const x0 = tile.ox + (c % CH) * S, z0 = tile.oz + Math.floor(c / CH) * S; if (x < x0 - A1 || x > x0 + S + A1 || z < z0 - A1 || z > z0 + S + A1) continue; for (const o of T.chunks[c]) { const ex = o.x - x, ez = o.z - z, d = Math.hypot(ex, ez); if (d < A1 && !(d > 22 && ex * dx + ez * dz < -0.15 * d)) cand.push([d, o, T]); } } }
    cand.sort((a, b) => a[0] - b[0]); const cap = CAP[MOBILE ? 0 : 1], n = REAL.map(() => [0, 0]), bush = MOBILE ? [6, 40] : [30, 170], now = new Set(), dirty = new Set();
    for (const [d, o, T] of cand) { const small = o.sp === 4, C = small ? bush : cap; if (small && d > A1 * 0.6) continue; let l = d < A0 * (small ? 0.4 : 1) + (o.lod === 0 ? 3 : 0) && n[o.r][0] < C[0] ? 0 : 1; if (n[o.r][l] >= C[l]) continue; const i = n[o.r][l]++; for (const m of real[o.r].lev[l]) { m.setMatrixAt(i, real4(o)); m.setColorAt(i, toneOf(o)); } now.add(o); if (o.lod === 2) { T.real[o.r].setMatrixAt(o.ri, none); dirty.add(T.real[o.r]); } o.lod = l; o.T = T; }
    for (const o of seen) if (!now.has(o)) { o.lod = 2; if (o.T.real) { o.T.real[o.r].setMatrixAt(o.ri, real4(o)); dirty.add(o.T.real[o.r]); } } seen.clear(); for (const o of now) seen.add(o);
    for (const m of dirty) m.instanceMatrix.needsUpdate = true; real.forEach((k, r) => k.lev.forEach((ms, l) => { for (const m of ms) { m.count = n[r][l]; m.visible = m.count > 0; m.instanceMatrix.needsUpdate = m.instanceColor.needsUpdate = true; } }));
  }
  function setChunk(T, c, on) {
    const list = T.chunks[c]; if (!list.length) return;
    for (const o of list) T.lo[o.sp].setMatrixAt(o.li, on ? none : matrix(o));
    for (const m of T.lo) if (m) m.instanceMatrix.needsUpdate = true;
    if (!on) { for (const m of T.hi.get(c)) { T.group.remove(m); m.dispose(); } T.hi.delete(c); return; }
    const made = [];
    for (let sp = 0; sp < SPECIES.length; sp++) {
      const mine = list.filter(o => o.sp === sp); if (!mine.length) continue;
      const m = mesh(HI[sp], mine.length, !MOBILE); mine.forEach((o, i) => { m.setMatrixAt(i, matrix(o)); m.setColorAt(i, tint.setRGB(o.shade * (0.94 + o.warm * 0.1), o.shade, o.shade * (0.9 + (1 - o.warm) * 0.12))); });
      T.group.add(m); made.push(m);
    }
    T.hi.set(c, made);
  }
  return {
    build, load, get real() { return real; }, count: () => real?.map(k => k.lev.map(l => l[0].count)), species: SPECIES.map(s => s.name),
    drop(tile) { if (tile.trees) { for (const list of tile.trees.hi.values()) for (const m of list) m.dispose(); tile.trees.real?.forEach(m => m?.dispose()); for (const o of seen) if (o.T === tile.trees) seen.delete(o); } tile.trees = null; tiles.delete(tile); },
    // рядом с игроком — деревья с листвой, дальше — простые
    update(x, z, near, t, dt = 0.016, dx = 0, dz = 0) {
      time.value = wind.t.value = t; if (real) { if ((wait -= dt) <= 0) { wait = 0.13; lods(x, z, near, dx, dz); } return; } const S = 1000 / CH;
      for (const tile of tiles) {
        const T = tile.trees; if (!T) continue;
        const td = Math.hypot(Math.max(tile.ox - x, 0, x - tile.ox - 1000), Math.max(tile.oz - z, 0, z - tile.oz - 1000)), far = td > (MOBILE ? 150 : 600); if (T.far !== far) { T.far = far; T.lo.forEach((m, sp) => { if (m) m.geometry = (far ? VLO : LO)[sp]; }); }
        for (let c = 0; c < CH * CH; c++) {
          const x0 = tile.ox + (c % CH) * S, z0 = tile.oz + Math.floor(c / CH) * S, d = Math.hypot(Math.max(x0 - x, 0, x - x0 - S), Math.max(z0 - z, 0, z - z0 - S)), has = T.hi.has(c);
          if (near && !has && d < R) setChunk(T, c, true); else if (has && (!near || d > R + 40)) setChunk(T, c, false);
        }
      }
    },
  };
}
