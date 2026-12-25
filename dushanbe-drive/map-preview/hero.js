// Подробная машина (ВАЗ-2106): отдельные детали со своими осями — двери, капот, багажник, стёкла, дворники, педали, рычаг, стрелки, подвеска.
// Модель собирает tools/cars/vaz2106 (Blender). Ступени: hi — осмотр, mid — езда, low — издалека.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';

export const HEROES = ['vaz2106'];
const Q = 1 / 8192, PI = Math.PI, clamp = (v, a, b) => Math.max(a, Math.min(b, v)), num = n => new Float32Array(n);
const SHELL = ['body', 'bodyL', 'centre', 'quartRR', 'quartRL', 'glass_ws', 'glass_rs']; // не двигаются: рисуются одним куском
const INSIDE = /^(needle|clock|pedal|crank|lever$|handbrake)/, DEEP = /^(engine|fan|boot)$/, SUSP = /^(larm|uarm|fspring|rspring|hub)/;
const files = new Map(), once = (k, f) => { if (!files.has(k)) { const p = f(); files.set(k, p); p.catch(() => files.delete(k)); } return files.get(k); };

// ---------- загрузка ----------
const flat = a => { const d = a.data ? a.data : a, n = a.data ? a.data.stride : a.itemSize; return { array: d.array, n, normalized: a.normalized }; };
function geometry(parts) { // сложить куски в одну геометрию; положение остаётся целым числом (1/8192 м)
  const out = new THREE.BufferGeometry(), keys = ['position', 'normal', 'uv', 'color', '_mat'], total = parts.reduce((s, p) => s + p.g.attributes.position.count, 0);
  for (const k of keys) { const f = flat(parts[0].g.attributes[k]), A = new f.array.constructor(total * f.n); let o = 0; for (const p of parts) { const s = flat(p.g.attributes[k]).array, len = p.g.attributes[k].count * f.n; A.set(s.length === len ? s : s.subarray(0, len), o); if (k === 'position' && p.at) for (let i = o; i < o + len; i += f.n) { A[i] += Math.round(p.at.x / Q); A[i + 1] += Math.round(p.at.y / Q); A[i + 2] += Math.round(p.at.z / Q); } o += len; } out.setAttribute(k, new THREE.BufferAttribute(A, f.n, f.normalized)); }
  const I = new (total > 65535 ? Uint32Array : Uint16Array)(parts.reduce((s, p) => s + p.g.index.count, 0)); let o = 0, b = 0; for (const p of parts) { const a = p.g.index.array, c = p.base ? 0 : b; for (let i = 0; i < p.g.index.count; i++) I[o++] = a[i] + c; b += p.g.attributes.position.count; } out.setIndex(new THREE.BufferAttribute(I, 1));
  const P = out.attributes.position, c = new THREE.Vector3(), lo = new THREE.Vector3(1e9, 1e9, 1e9), hi = lo.clone().negate(); for (let i = 0; i < P.count; i++) { c.fromBufferAttribute(P, i); lo.min(c); hi.max(c); } out.boundingBox = new THREE.Box3(lo, hi); out.boundingSphere = out.boundingBox.getBoundingSphere(new THREE.Sphere()); return out;
}
async function glb(url) {
  const l = new GLTFLoader(); l.setMeshoptDecoder(MeshoptDecoder); const r = await fetch(url); if (!r.ok) throw Error(url + ' ' + r.status); const g = await l.parseAsync(await r.arrayBuffer(), ''), J = g.parser.json, nodes = {};
  await Promise.all(J.nodes.map(async (n, i) => { const o = await g.parser.getDependency('node', i), e = nodes[n.name] = { at: new THREE.Vector3(...n.translation), x: n.extras || {}, solid: null, glass: null }; o.traverse(m => { if (m.isMesh) e[m.material.name === 'glass' ? 'glass' : 'solid'] = m.geometry; }); }));
  return { info: J.scenes[0].extras, nodes };
}
const image = (url, srgb) => new THREE.TextureLoader().loadAsync(url).then(t => { t.flipY = false; t.anisotropy = 4; if (srgb) t.colorSpace = THREE.SRGBColorSpace; t.needsUpdate = true; return t; });
const shellOf = N => ({ solid: geometry(SHELL.filter(k => N[k]?.solid).map(k => ({ g: N[k].solid, at: N[k].at }))), glass: geometry(SHELL.filter(k => N[k]?.glass).map(k => ({ g: N[k].glass, at: N[k].at }))) });
function lod(f) { // узлы ступени: неподвижное — в shell, остальное по деталям
  const N = f.nodes, out = { shell: { at: new THREE.Vector3(), x: {}, ...shellOf(N) } }; for (const k in N) if (!SHELL.includes(k)) out[k] = { at: N[k].at, x: N[k].x, solid: N[k].solid && geometry([{ g: N[k].solid }]), glass: N[k].glass && geometry([{ g: N[k].glass }]) }; return out;
}
export const loadHero = (k, base = 'data/cars/') => once(k, async () => {
  const [mid, low, map] = await Promise.all([glb(`${base}${k}_mid.glb`), glb(`${base}${k}_low.glb`), image(`${base}${k}_atlas.webp`, true)]), far = []; for (const n in low.nodes) for (const m of ['solid', 'glass']) if (low.nodes[n][m]) far.push({ g: low.nodes[n][m], at: low.nodes[n].at });
  return { hero: k, base, info: mid.info, mid: lod(mid), far: geometry(far), map };
});
export const loadHi = m => once(m.hero + '/hi', async () => { const [f, n] = await Promise.all([glb(`${m.base}${m.hero}_hi.glb`), image(`${m.base}${m.hero}_atlas_n.webp`, false)]); m.normal = n; return m.hi = lod(f); });

// ---------- материал ----------
// огни: 1 ближний, 2 стоп, 3/4 поворотники, 7 дальний, 8 габариты, 9 задний ход, 10 подсветка приборов, 11 красные лампы, 12 зелёные, 13 синяя, 14 плафон
function paintMaterial(map, normal, look) {
  const u = { uLamp: { value: num(16) }, uPaint: { value: new THREE.Color('#ece6d3') } }, mat = look ? new THREE.MeshPhysicalMaterial({ map, normalMap: normal, clearcoat: 1, clearcoatRoughness: 0.04 }) : new THREE.MeshStandardMaterial({ map }); mat.vertexColors = true; mat.side = THREE.DoubleSide; mat.shadowSide = THREE.DoubleSide; mat.userData = u; if (look) mat.normalScale.set(0.7, 0.7);
  mat.onBeforeCompile = sh => { Object.assign(sh.uniforms, u);
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 _mat; varying vec3 vRMP; varying float vGlow, vAO; varying vec3 vObj; uniform float uLamp[16]; uniform vec3 uPaint;')
      .replace('#include <color_vertex>', '#include <color_vertex>\nvAO = color.a; vColor.a = 1.0; vObj = position / 8192.0; vRMP = _mat.xyz / 255.0; vColor.rgb *= mix(vec3(1.0), uPaint, vRMP.z); vGlow = uLamp[int(_mat.w + 0.5)];');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
varying vec3 vRMP, vObj; varying float vGlow, vAO; float h31(vec3 p) { p = fract(p * 0.1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
float grain(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(mix(h31(i), h31(i + vec3(1, 0, 0)), f.x), mix(h31(i + vec3(0, 1, 0)), h31(i + vec3(1, 1, 0)), f.x), f.y), mix(mix(h31(i + vec3(0, 0, 1)), h31(i + vec3(1, 0, 1)), f.x), mix(h31(i + vec3(0, 1, 1)), h31(i + vec3(1, 1, 1)), f.x), f.y), f.z); }`)
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = vRMP.x;').replace('#include <metalnessmap_fragment>', 'float metalnessFactor = vRMP.y;').replace('#include <emissivemap_fragment>', 'totalEmissiveRadiance += diffuseColor.rgb * vGlow;')
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
#ifdef USE_CLEARCOAT
{ float g = step(vRMP.z, 0.1) * step(vRMP.y, 0.1) * smoothstep(0.52, 0.6, vRMP.x) * step(dot(diffuseColor.rgb, vec3(0.333)), 0.12); if (g > 0.0) { vec3 q = vObj * 520.0; float w = max(length(dFdx(q)), length(dFdy(q))), k = g * smoothstep(1.4, 0.35, w); if (k > 0.0) { float h = grain(q) + 0.5 * grain(q * 2.1); vec3 dx = dFdx(-vViewPosition), dy = dFdy(-vViewPosition), r1 = cross(dy, normal), r2 = cross(normal, dx); float dt = dot(dx, r1); normal = normalize(abs(dt) * normal - sign(dt) * 0.00042 * k * (dFdx(h) * r1 + dFdy(h) * r2)); } } }
#endif`)
      .replace('#include <lights_physical_fragment>', '#include <lights_physical_fragment>\n#ifdef USE_CLEARCOAT\nmaterial.clearcoat *= vRMP.z;\n#endif')
      .replace('#include <aomap_fragment>', 'reflectedLight.indirectDiffuse *= vAO; reflectedLight.indirectSpecular *= vAO; reflectedLight.directDiffuse *= 0.55 + 0.45 * vAO; reflectedLight.directSpecular *= 0.3 + 0.7 * vAO;\n#ifdef USE_CLEARCOAT\nclearcoatSpecularIndirect *= vAO;\n#endif'); };
  mat.customProgramCacheKey = () => 'hero' + look; return mat;
}

// ---------- машина ----------
const X = new THREE.Vector3(1, 0, 0), qa = new THREE.Quaternion(), ONE = new THREE.Quaternion(), ax = new THREE.Vector3();
export function buildHero(m, { plate, plateMat, plateNo } = {}) {
  const g = new THREE.Group(), tilt = new THREE.Group(), near = new THREE.Group(), N = {}, mats = { mid: paintMaterial(m.map, null, false), hi: null }, lamp = mats.mid.userData.uLamp.value, dents = [], rest = new Map();
  const glassMat = new THREE.MeshPhysicalMaterial({ color: '#223330', roughness: 0.03, metalness: 0, transparent: true, opacity: 0.2, envMapIntensity: 1.6, depthWrite: false, side: THREE.DoubleSide }); g.add(tilt); tilt.add(near);
  for (const k in m.mid) { const s = m.mid[k], o = new THREE.Group(); o.name = k; o.position.copy(s.at); const n = N[k] = { o, at: s.at, x: s.x, solid: null, glass: null, v: 0, to: 0 }; for (const t of ['solid', 'glass']) if (s[t]) { const h = n[t] = new THREE.Mesh(s[t], t === 'glass' ? glassMat : mats.mid); h.scale.setScalar(Q); h.userData.part = k; h.castShadow = t === 'solid' && !INSIDE.test(k) && !SUSP.test(k); h.receiveShadow = t === 'solid'; if (t === 'glass') h.renderOrder = 3; o.add(h); } if (s.x.axis) n.axis = new THREE.Vector3(...s.x.axis); if (s.x.open) n.open = new THREE.Quaternion(...s.x.open); if (s.x.slide) n.slide = new THREE.Vector3(...s.x.slide); }
  for (const k in N) { const p = N[k].x.parent && N[N[k].x.parent]; if (p) { N[k].home = N[k].at.clone().sub(p.at); N[k].o.position.copy(N[k].home); p.o.add(N[k].o); } else { N[k].home = N[k].at; near.add(N[k].o); } }
  N.shell.solid.castShadow = true; const far = new THREE.Mesh(m.far, mats.mid); far.scale.setScalar(Q); far.castShadow = true; far.visible = false; tilt.add(far);
  // номера: рисунок общий с остальными машинами
  const plates = new THREE.Group(); tilt.add(plates); if (plate) for (const [k, a] of [['pf', PI], ['pr', 0]]) { const im = new THREE.InstancedMesh(plate, plateMat, 1), p = m.info[k]; im.setMatrixAt(0, new THREE.Matrix4().makeRotationY(a).setPosition(0, p[0], -p[1])); im.setColorAt(0, new THREE.Color().setRGB((plateNo + 0.5) / 32, 0, 0)); im.frustumCulled = false; plates.add(im); }
  for (const k of ['plateF', 'plateR']) if (N[k]) N[k].o.visible = !plate;
  const S = { lod: 'mid', head: 0, high: false, park: false, rear: false, hazard: false, turn: 0, wipe: 0, wipeT: 0, wipeA: 0, temp: 0.12, oil: 0, need: {}, stop: 0, blink: 0, on: false, clock: 9.2, inside: false, deep: false, all: false, dome: false, distance: 0 };
  const spin = (n, a, axis = n.axis) => n.o.quaternion.setFromAxisAngle(axis, a), dial = (k, a, dt, r = 9) => { const n = N[k]; if (!n) return; const v = S.need[k] ?? n.x.a0; S.need[k] = v + (a - v) * Math.min(1, dt * r); spin(n, (S.need[k] - n.x.a0) * PI / 180); }, at = (a, b, t) => a + (b - a) * clamp(t, 0, 1);

  function show() { // что рисовать: приборы и педали — из салона, мотор и багаж — когда открыто
    const a = S.all, hood = a || N.hood.v > 0.01, boot = a || N.trunk.v > 0.01; near.visible = !far.visible; for (const k in N) { const o = N[k].o; if (INSIDE.test(k)) o.visible = a || S.inside || /^lever|handbrake|crank/.test(k) && S.distance < 7; else if (k === 'engine' || k === 'fan') o.visible = hood || S.deep; else if (k === 'boot') o.visible = boot; else if (SUSP.test(k)) o.visible = a || S.deep || S.distance < 6; }
  }
  const H = { g, tilt, info: m.info, N, S, mats, taxi: [], wheelsOf: null, hero: true, k: m.hero, plates,
    color(c) { for (const q of Object.values(mats)) q?.userData.uPaint.value.set(c); H.paint = c; },
    // открыть: имя детали (doorFL, hood, trunk, winFR…) → 0…1
    set(k, v) { if (N[k]) N[k].to = clamp(v, 0, 1); }, get(k) { return N[k]?.to ?? 0; },
    async detail(level) { if (level === S.lod) return; if (level === 'hi') { const hi = await loadHi(m); if (!mats.hi) { mats.hi = paintMaterial(m.map, m.normal, true); mats.hi.userData.uLamp.value = lamp; mats.hi.userData.uPaint.value.copy(mats.mid.userData.uPaint.value); mats.hood = paintMaterial(m.map, m.normal, true); mats.hood.side = THREE.FrontSide; mats.hood.userData.uLamp.value = lamp; mats.hood.userData.uPaint.value.copy(mats.mid.userData.uPaint.value); } for (const k in N) for (const t of ['solid', 'glass']) if (N[k][t] && hi[k]?.[t]) { N[k][t].geometry = hi[k][t]; if (t === 'solid') N[k][t].material = k === 'hood' ? mats.hood : mats.hi; } } else for (const k in N) for (const t of ['solid', 'glass']) if (N[k][t]) { N[k][t].geometry = m.mid[k][t]; if (t === 'solid') N[k][t].material = mats.mid; } S.lod = level; },
    // колёса и подвеска: W — [перёд лев., перёд прав., зад лев., зад прав.] с ходом up и углом a
    wheels(W, steer) {
      const h = 0.2845; ['FL', 'FR', 'RL', 'RR'].forEach((s, i) => { const n = N['wheel' + s], w = W[i]; n.o.position.y = n.at.y + w.up; n.o.rotation.set(-w.a, i < 2 ? -steer : 0, 0, 'YXZ'); });
      if (N.hubL.o.visible) for (const [s, i, d] of [['L', 0, 1], ['R', 1, -1]]) { const up = clamp(W[i].up, -0.1, 0.09), a = -Math.asin(up / 0.26) * d; N['hub' + s].o.position.y = N['hub' + s].at.y + up; N['hub' + s].o.rotation.y = -steer; N['larm' + s].o.rotation.z = a; N['uarm' + s].o.rotation.z = a * 1.35; N['fspring' + s].o.scale.y = 1 - up / 0.26; N['rspring' + s].o.scale.y = 1 - clamp(W[i + 2].up, -0.09, 0.08) / 0.155; }
      N.axle.o.position.y = N.axle.at.y + (W[2].up + W[3].up) / 2; N.axle.o.rotation.z = Math.atan((W[3].up - W[2].up) / 1.321);
    },
    // d: { steer, gas, brake, clutch, hand, gear, rpm, on, kmh, fuel, left, right, light, high, park, stop, rear, hour }
    drive(d, dt) {
      S.on = d.on; if (N.steer) spin(N.steer, -d.steer * 13.5); const ped = (k, v, a) => N[k] && (N[k].v += (v - N[k].v) * Math.min(1, dt * 18), N[k].o.rotation.x = N[k].v * a); ped('pedalClutch', d.clutch || 0, 0.36); ped('pedalBrake', d.brake || 0, 0.26); ped('pedalGas', d.gas || 0, -0.28); ped('handbrake', d.hand || 0, 0.38);
      { const g = d.gear || 0, c = g < 0 ? -1.7 : g === 0 ? 0 : g < 3 ? -1 : g < 5 ? 1 : 2.2, r = g === 0 ? 0 : g < 0 ? 1 : g % 2 ? -1 : 1, o = N.lever?.o, k = Math.min(1, dt * 14); if (o) { o.rotation.x += (r * 0.17 - o.rotation.x) * k; o.rotation.z += (-c * 0.1 - o.rotation.z) * k; } }
      if (N.fan.o.visible && d.on) N.fan.o.rotation.z -= d.rpm * 0.105 * dt * 0.8;
      S.temp += ((d.on ? 0.56 + clamp(d.rpm / 6000 - 0.5, 0, 0.5) * 0.14 : 0.1) - S.temp) * Math.min(1, dt * (d.on ? 0.02 : 0.004)); S.clock = d.hour ?? S.clock; const A = 225, B = -45, a = 215, b = -35, live = d.on || d.key;
      dial('needleSpeed', at(A, B, d.kmh / 180), dt); dial('needleTach', at(A, B, d.rpm / 8000), dt, 14); dial('needleFuel', at(a, b, live ? d.fuel : 0), dt, 2.5); dial('needleTemp', at(a, b, S.temp), dt, 3); dial('needleOil', at(a, b, d.on ? 0.24 + Math.min(1, d.rpm / 3500) * 0.32 : 0), dt, 5); if (N.clockH) { spin(N.clockH, -S.clock / 6 * PI); spin(N.clockM, -(S.clock % 1) * 2 * PI); }
      S.stop += ((d.stop ? 1 : 0) - S.stop) * Math.min(1, dt * 18); const low = d.light ? 1 : 0, park = low || d.park ? 1 : 0; lamp[1] = low * 2.6; lamp[7] = d.high ? 3.0 : 0; lamp[8] = park * 0.9; lamp[2] = S.stop * 3.2 + park * 0.55; lamp[3] = d.left ? 2.6 : 0; lamp[4] = d.right ? 2.6 : 0; lamp[9] = d.rear ? 2.2 : 0; lamp[10] = park * 1.7; lamp[11] = !d.on && live !== false && d.key ? 9 : d.hand > 0.5 && d.on ? 9 : 0; lamp[12] = d.left || d.right ? 9 : 0; lamp[13] = d.high ? 9 : 0; lamp[14] = S.dome || N.doorFL.v > 0.05 || N.doorFR.v > 0.05 ? 1.6 : 0;
    },
    tick(dt) { // плавные ходы дверей, стёкол, дворников
      for (const k in N) { const n = N[k]; if (!n.open && !n.slide) continue; if (n.v !== n.to) { const r = n.slide ? 0.42 : 1.5; n.v += clamp(n.to - n.v, -dt * r, dt * r); } const e = n.slide ? n.v : n.v * n.v * (3 - 2 * n.v); if (n.open) n.o.quaternion.copy(ONE).slerp(n.open, e); else { n.o.position.copy(n.home).addScaledVector(n.slide, e); const c = N['crank' + k.slice(3)]; if (c) spin(c, e * 25 * (k.endsWith('L') ? -1 : 1)); } }
      if (S.wipe || S.wipeA > 0.003) { S.wipeT += dt * (S.wipe === 2 ? 6.4 : 4.1); if (!S.wipe && S.wipeA < 0.03) { S.wipeA = 0; S.wipeT = 0; } else S.wipeA = (1 - Math.cos(S.wipeT)) / 2; for (const k of ['wiperL', 'wiperR']) spin(N[k], S.wipeA * WIPE); }
      show();
    },
    // издалека — один лёгкий кусок
    range(d, inside, deep) { S.distance = d; S.inside = inside; S.deep = deep; far.visible = d > 32 && !inside; },
    dent(x, y, z, nx, nz, h) { const a = [x, y, z, nx, nz, h]; dents.push(a); if (dents.length > 60) dents.shift(); for (const k in N) if (/^(shell|door|hood|trunk)/.test(k)) { bend(N[k], m.mid[k].solid, a); if (m.hi) bend(N[k], m.hi[k].solid, a); } },
    repair() { for (const [geo, a] of rest) { geo.attributes.position.array.set(a); geo.attributes.position.needsUpdate = true; } rest.clear(); dents.length = 0; }, get dented() { return dents.length > 0; },
  };
  function bend(n, geo, [x, y, z, nx, nz, h]) { // вмятина в целых координатах детали; чем дальше от удара, тем меньше
    const P = geo.attributes.position, s = P.itemSize, r = (0.32 + Math.min(0.5, h * 0.045)) / Q, cx = (x - n.at.x) / Q, cy = (y - n.at.y) / Q, cz = (z - n.at.z) / Q; if (geo.boundingBox.distanceToPoint(ax.set(cx, cy, cz)) > r) return; if (!rest.has(geo)) rest.set(geo, P.array.slice()); const a = P.array, b = rest.get(geo), depth = Math.min(0.2, h * 0.014) / Q, lim = 0.24 / Q;
    for (let i = 0; i < a.length; i += s) { const d = Math.hypot(a[i] - cx, (a[i + 1] - cy) * 0.8, a[i + 2] - cz); if (d > r || Math.hypot(a[i] - b[i], a[i + 2] - b[i + 2]) > lim) continue; const X0 = a[i] * Q, Y0 = a[i + 1] * Q, Z0 = a[i + 2] * Q, k = (1 - d / r) ** 2 * depth * (0.75 + 0.5 * Math.abs(Math.sin(X0 * 23 + Y0 * 31 + Z0 * 17))); a[i] += nx * k; a[i + 2] += nz * k; a[i + 1] -= k * 0.12; } P.needsUpdate = true;
  }
  const WIPE = -1.72; H.color('#ece6d3'); show(); return H;
}
