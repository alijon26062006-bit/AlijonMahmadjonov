// Модели машин: загрузка data/cars/*.glb и один материал на всё — краска, стекло, хром, резина и огни различаются атрибутом _mat.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { HEROES, loadHero, buildHero } from './hero.js';

export const CAR_KINDS = ['sedan', 'classic', 'hatch', 'suv', 'van', 'truck', 'bus'];
export const night = { value: 0 }; // 0 — день, 1 — ночь: габариты и вывески светятся сильнее

export function carMaterial() { // огни экземпляра: iLamp = (фары, стоп, левый, правый поворотник)
  const mat = new THREE.MeshStandardMaterial({ vertexColors: true });
  mat.onBeforeCompile = sh => {
    sh.uniforms.uNight = night;
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute vec4 _mat; attribute vec4 iLamp; varying vec2 vRM; varying vec3 vGlow; uniform float uNight;')
      .replace('#include <color_vertex>', `vColor.rgb = color.rgb;
        #ifdef USE_INSTANCING_COLOR
          vColor.rgb *= mix(vec3(1.0), instanceColor, _mat.z / 255.0);
        #endif
        vRM = _mat.xy / 255.0; vGlow = vec3(0.0); int lampNo = int(_mat.w + 0.5);
        if (lampNo == 1) vGlow = vec3(1.0, 0.95, 0.82) * iLamp.x * 2.2;
        else if (lampNo == 2) vGlow = vec3(1.0, 0.03, 0.02) * (iLamp.x * 0.35 + iLamp.y * 1.9);
        else if (lampNo == 3) vGlow = vec3(1.0, 0.36, 0.02) * iLamp.z * 2.2;
        else if (lampNo == 4) vGlow = vec3(1.0, 0.36, 0.02) * iLamp.w * 2.2;
        else if (lampNo == 5) vGlow = color.rgb * (0.7 + uNight * 0.8);
        else if (lampNo == 6) vGlow = vec3(1.0, 0.88, 0.55) * (0.12 + uNight * 0.7);`);
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec2 vRM; varying vec3 vGlow;')
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = vRM.x;').replace('#include <metalnessmap_fragment>', 'float metalnessFactor = vRM.y;')
      .replace('#include <emissivemap_fragment>', 'totalEmissiveRadiance += vGlow;');
  };
  return mat;
}

export async function loadCars(base = 'data/cars/', kinds = CAR_KINDS) {
  const loader = new GLTFLoader(), get = async k => { const g = await loader.parseAsync(await (await fetch(base + k + '.glb')).arrayBuffer(), ''); const o = { info: g.parser.json.scenes[0].extras || {} }; g.scene.traverse(m => { if (m.isMesh) o[m.name] = m.geometry; }); return o; };
  const names = [...kinds, 'alloy', 'steel'], all = await Promise.all(names.map(get)), out = { mat: carMaterial(), kinds: {}, wheels: {} };
  names.forEach((k, i) => { if (all[i].wheel) out.wheels[k] = all[i].wheel; else out.kinds[k] = all[i]; });
  return out;
}

// набор одинаковых деталей с огнями
export function carBatch(geo, mat, n) {
  const g = geo.clone(), lamp = new THREE.InstancedBufferAttribute(new Float32Array(n * 4), 4); lamp.setUsage(THREE.DynamicDrawUsage); g.setAttribute('iLamp', lamp);
  const m = new THREE.InstancedMesh(g, mat, n); m.lamp = lamp; m.frustumCulled = false; m.castShadow = m.receiveShadow = true; m.setColorAt(0, new THREE.Color('#fff')); return m;
}

const PI = Math.PI, _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _e = new THREE.Euler(0, 0, 0, 'YXZ'), _p = new THREE.Vector3(), _s = new THREE.Vector3();
// колёса машины: повёрнуты рулём (передние), крутятся по пути roll; put(матрица) кладёт каждое в набор
export function eachWheel(info, steer, roll, put) {
  info.wheels.forEach(([x, u, r = info.r], i) => { for (const sx of [1, -1]) {
    _e.set(sx * -roll / r, (sx < 0 ? PI : 0) + (i === 0 ? steer : 0), 0); put(_m.compose(_p.set(sx * x, r, -u), _q.setFromEuler(_e), _s.setScalar(r)));
  } });
}
export const signText = tex => { // надпись «ТАКСИ» на фонаре с двух сторон
  const g = new THREE.PlaneGeometry(0.5, 0.115), f = g.clone().rotateY(PI).translate(0, 1.56, 0.28 - 0.0875), b = g.translate(0, 1.56, 0.28 + 0.0875), pos = new Float32Array([...f.attributes.position.array, ...b.attributes.position.array]), uv = new Float32Array([...f.attributes.uv.array, ...b.attributes.uv.array]), o = new THREE.BufferGeometry();
  o.setAttribute('position', new THREE.BufferAttribute(pos, 3)); o.setAttribute('uv', new THREE.BufferAttribute(uv, 2)); o.setIndex([...f.index.array, ...[...b.index.array].map(i => i + 4)]); return [o, new THREE.MeshBasicMaterial({ map: tex, transparent: true })];
};

const tex = (w, h, draw) => { const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t; };
const flat = (o, geo, n) => { const m = new THREE.InstancedMesh(geo, new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -12, polygonOffsetUnits: -60, ...o }), n); m.frustumCulled = false; return m; };
// мягкая тень под днищем; единичный квадрат растягивается под размер машины
export const underShadow = n => { const m = flat({ map: tex(64, 128, (g, w, h) => { g.filter = 'blur(7px)'; g.fillStyle = 'rgba(4,6,10,0.92)'; g.fillRect(12, 14, w - 24, h - 28); }), fog: false }, new THREE.PlaneGeometry(1.75, 1.3).rotateX(-PI / 2), n); m.renderOrder = 1; return m; };
// свет фар на асфальте — картинкой, без настоящего источника: так телефону легче
export const headBeam = (n, power = 1) => { const m = flat({ color: new THREE.Color().setScalar(power), blending: THREE.AdditiveBlending, map: tex(64, 128, (g, w, h) => { g.fillStyle = '#000'; g.fillRect(0, 0, w, h); for (const x of [0.32, 0.68]) { const r = g.createRadialGradient(w * x, h * 0.8, 1, w * x, h * 0.62, h * 0.36); r.addColorStop(0, '#d8c9a0'); r.addColorStop(0.45, '#5a5038'); r.addColorStop(1, '#000'); g.globalCompositeOperation = 'lighter'; g.fillStyle = r; g.fillRect(0, 0, w, h); } }) }, new THREE.PlaneGeometry(13, 30).rotateX(-PI / 2).translate(0, 0.12, -14), n); m.renderOrder = 2; return m; };

// Машина игрока: непрозрачный кузов, настоящее стекло, салон, руль, стрелки приборов. Стоит так, как её поставила физика.
const INNER = new THREE.MeshStandardMaterial({ color: '#4a4744', roughness: 0.95, side: THREE.BackSide });
const isGlass = (m, i) => m.getX(i) === 13 && m.getY(i) === 140 && m.getZ(i) === 0 && m.getW(i) === 0;
function splitGlass(geo) { // стёкла кузова — отдельным прозрачным куском
  const I = geo.index.array, m = geo.attributes._mat, a = [], b = []; for (let i = 0; i < I.length; i += 3) (isGlass(m, I[i]) ? b : a).push(I[i], I[i + 1], I[i + 2]);
  const make = list => { const g = new THREE.BufferGeometry(); for (const k in geo.attributes) g.setAttribute(k, geo.attributes[k]); g.setIndex(list); g.boundingSphere = geo.boundingSphere; return g; }; return [make(a), make(b)];
}
const loadedKinds = new Map(), REST = { steer: 0, gas: 0, brake: 0, clutch: 0, hand: 1, gear: 0, rpm: 0, on: false, key: false, kmh: 0, fuel: 0 };
export async function loadKind(models, k, base = 'data/cars/') { // новые машины загружаются, когда их выбрали
  if (models.kinds[k]) return models.kinds[k]; if (HEROES.includes(k)) return models.kinds[k] = await loadHero(k, base); if (!loadedKinds.has(k)) loadedKinds.set(k, new GLTFLoader().parseAsync(await (await fetch(base + k + '.glb')).arrayBuffer(), '').then(g => { const o = { info: g.parser.json.scenes[0].extras || {} }; g.scene.traverse(m => { if (m.isMesh) o[m.name] = m.geometry; }); return models.kinds[k] = o; }));
  return loadedKinds.get(k);
}
export function createPlayerCar(models, { sign, plate, plateMat, plateNo }) {
  const car = new THREE.Group(), kinds = {}, glassMat = new THREE.MeshPhysicalMaterial({ color: '#1d2a2c', roughness: 0.03, metalness: 0, transparent: true, opacity: 0.34, envMapIntensity: 1.5, depthWrite: false }); let cur = null, blink = 0, stop = 0, wash = 0;
  const beam = headBeam(1), under = underShadow(1), eul = new THREE.Euler(0, 0, 0, 'YXZ'), qu = new THREE.Quaternion(), M = new THREE.Matrix4(), P = new THREE.Vector3(), S = new THREE.Vector3(), O = new THREE.Vector3(), Z = new THREE.Vector3(0, 0, 1);
  function make(k) {
    if (kinds[k]) return kinds[k]; if (models.kinds[k].hero) { const h = buildHero(models.kinds[k], { plate, plateMat, plateNo }); h.g.visible = false; car.add(h.g); return kinds[k] = h; }
    const m = models.kinds[k], i = m.info, g = new THREE.Group(), tilt = new THREE.Group(), [solid, glass] = splitGlass(m.body), body = carBatch(solid, models.mat, 1), wheels = carBatch(models.wheels[i.wheel] || m[i.wheel], models.mat, i.wheels.length * 2), taxi = [];
    body.setMatrixAt(0, M.identity()); const inner = new THREE.Mesh(body.geometry, INNER), panes = new THREE.Mesh(glass, glassMat); panes.renderOrder = 3; tilt.add(body, inner, panes); g.add(tilt, wheels); for (let j = 0; j < wheels.count; j++) wheels.setColorAt(j, new THREE.Color('#fff'));
    if (m.taxi) { const t = carBatch(m.taxi, models.mat, 1); t.setMatrixAt(0, M.identity()); taxi.push(t, new THREE.Mesh(...signText(sign))); tilt.add(...taxi); }
    const im = new THREE.InstancedMesh(plate, plateMat, 2); im.setMatrixAt(0, new THREE.Matrix4().makeRotationY(PI).setPosition(0, i.pf[0], -i.pf[1])); im.setMatrixAt(1, new THREE.Matrix4().setPosition(0, i.pr[0], -i.pr[1])); for (const j of [0, 1]) im.setColorAt(j, new THREE.Color().setRGB((plateNo + 0.5) / 32, 0, 0)); im.frustumCulled = false; tilt.add(im);
    let cabin = null, helm = null, lever = null, dial = null; const plain = geo => { const b = carBatch(geo, models.mat, 1); b.setMatrixAt(0, M.identity()); b.castShadow = false; return b; };
    if (m.cabin) { cabin = plain(m.cabin); tilt.add(cabin); const c = i.cab; helm = new THREE.Group(); helm.position.set(c.wheel[0], c.wheel[1], -c.wheel[2]); helm.rotation.x = -c.tilt; const spin = new THREE.Group(); spin.add(plain(m.helm)); helm.add(spin); helm.spin = spin; tilt.add(helm);
      if (m.lever) { lever = plain(m.lever); lever.position.set(c.lever[0], c.lever[1], -c.lever[2]); tilt.add(lever); }
      dial = { canvas: document.createElement('canvas'), key: '' }; dial.canvas.width = 512; dial.canvas.height = Math.round(512 * c.dial[4] / c.dial[3]); dial.tex = new THREE.CanvasTexture(dial.canvas); dial.tex.colorSpace = THREE.SRGBColorSpace; const d = new THREE.Mesh(new THREE.PlaneGeometry(c.dial[3], c.dial[4]), new THREE.MeshBasicMaterial({ map: dial.tex })); d.position.set(c.dial[0], c.dial[1], -c.dial[2]); d.rotation.x = -c.dial[5]; tilt.add(d); }
    const posA = body.geometry.attributes.position; g.visible = false; car.add(g); return kinds[k] = { g, tilt, body, wheels, taxi, info: i, cabin, helm, lever, dial, posA, rest: null, k };
  }
  beam.setMatrixAt(0, M.identity()); beam.visible = false; car.add(beam, under);
  const lamps = (head, brake, l, r) => { if (cur.hero) return; const a = cur.body.lamp; a.array[0] = head; a.array[1] = brake; a.array[2] = l; a.array[3] = r; a.needsUpdate = true; };
  const W4 = [0, 1, 2, 3].map(() => ({ a: 0, up: 0 }));
  function poseHero(V, dt, s, W) { // подробная машина: те же физика и мигание, но всё движется своими деталями
    blink = (blink + dt * 1.45) % 1; const on = blink < 0.55, T = V.st, I = V.input, k = cur, d = s.dash || {}; u.blinkOn = on; for (let n = 0; n < 4; n++) { W4[n].a = W[n].a; W4[n].up = W[n].up; } k.tick(dt); k.wheels(W4, T.steer);
    k.drive({ steer: T.steer, gas: I.gas, brake: I.brake, clutch: T.box === 'manual' && T.assist === 'none' ? I.clutch : T.clutch || 0, hand: I.hand, gear: T.gear, rpm: d.rpm ?? (T.on ? T.rpm : 0), on: T.on, key: !!s.dash, kmh: Math.abs(T.speed) * 3.6, fuel: d.fuel ?? 0, left: on && (s.turn < 0 || s.hazard), right: on && (s.turn > 0 || s.hazard), light: u.on, high: u.on && u.high, stop: s.brake, rear: T.gear < 0 && T.on, hour: d.hour }, dt);
  }
  const u = car.userData = { beam, on: false, high: false, plateSet: { plate, plateMat, plateNo }, blinkOn: false, make, get cur() { return cur; }, get kind() { return cur.k; },
    dress(c) { cur = make(c?.kind || 'sedan'); for (const k in kinds) kinds[k].g.visible = kinds[k] === cur; if (cur.hero) cur.color(c ? c.color : '#ece6d3'); else { cur.body.setColorAt(0, new THREE.Color(c ? c.color : '#f4b90d')); cur.body.instanceColor.needsUpdate = true; } for (const t of cur.taxi) t.visible = !c; u.taxi = !c; under.setMatrixAt(0, new THREE.Matrix4().makeScale(cur.info.w, 1, cur.info.L * 2)); under.instanceMatrix.needsUpdate = true; },
    park() { stop = 0; lamps(u.on ? 1 : 0, 0, 0, 0); if (cur.hero) cur.drive({ ...REST, light: u.on }, 1); },
    // V — физика; s: { brake, turn: −1/0/1, hazard }
    pose(V, dt, s) {
      V.origin(O); car.position.copy(O); car.quaternion.set(V.q.x, V.q.y, V.q.z, V.q.w); const W = V.wheels, i = cur.info; let j = 0; if (cur.hero) return poseHero(V, dt, s, W);
      i.wheels.forEach(([x, uu, r = i.r], a) => { for (const sx of [1, -1]) { const o = W[a * 2 + (sx > 0 ? 1 : 0)]; eul.set(sx * -o.a, (sx < 0 ? PI : 0) - (a === 0 ? V.st.steer : 0), 0); cur.wheels.setMatrixAt(j++, M.compose(P.set(sx * x, r + o.up, -uu), qu.setFromEuler(eul), S.setScalar(r))); } }); cur.wheels.instanceMatrix.needsUpdate = true;
      blink = (blink + dt * 1.45) % 1; const on = blink < 0.55; u.blinkOn = on; stop += ((s.brake ? 1 : 0) - stop) * Math.min(1, dt * 18); lamps(u.on ? 1 : 0, stop, on && (s.turn < 0 || s.hazard) ? 1 : 0, on && (s.turn > 0 || s.hazard) ? 1 : 0);
      if (cur.helm) cur.helm.spin.rotation.z = -V.st.steer * 13.5; if (cur.lever && V.st.box === 'manual') { const g = V.st.gear, col = g < 0 ? 1 : g ? Math.floor((g - 1) / 2) - 1 : 0, row = g === 0 ? 0 : g < 0 ? 1 : g % 2 ? -1 : 1; cur.lever.rotation.x += (row * 0.2 - cur.lever.rotation.x) * Math.min(1, dt * 14); cur.lever.rotation.z += (-col * 0.16 - cur.lever.rotation.z) * Math.min(1, dt * 14); }
    },
    gauges(d) { if (cur.hero) return; const D = cur.dial; if (!D) return; const key = [Math.round(d.kmh), Math.round(d.rpm / 60), Math.round(d.fuel * 40), d.left, d.right, d.gear, d.light].join(); if (key === D.key) return; D.key = key; drawGauges(D.canvas, d); D.tex.needsUpdate = true; },
    // вмятина: вершины кузова у места удара уходят внутрь; x, z — в осях машины
    dent(x, y, z, nx, nz, h) { if (cur.hero) return cur.dent(x, y, z, nx, nz, h); const A = cur.posA; cur.rest ??= A.array.slice(); const a = A.array, r = 0.32 + Math.min(0.5, h * 0.045), depth = Math.min(0.2, h * 0.014); for (let i = 0; i < a.length; i += 3) { const d = Math.hypot(a[i] - x, (a[i + 1] - y) * 0.8, a[i + 2] - z); if (d > r) continue; const k = (1 - d / r) ** 2 * depth * (0.75 + 0.5 * Math.abs(Math.sin(a[i] * 23 + a[i + 1] * 31 + a[i + 2] * 17))); const have = Math.hypot(a[i] - cur.rest[i], a[i + 2] - cur.rest[i + 2]); if (have > 0.24) continue; a[i] += nx * k; a[i + 2] += nz * k; a[i + 1] -= k * 0.12; } A.needsUpdate = true; },
    repair() { if (cur.hero) return cur.repair(); if (cur.rest) { cur.posA.array.set(cur.rest); cur.posA.needsUpdate = true; cur.rest = null; } }, get dented() { return cur.hero ? cur.dented : !!cur.rest; },
  };
  u.dress(null); return car;
}
function drawGauges(c, d) { // спидометр, тахометр, бензин и лампы — живая картинка на щитке
  const g = c.getContext('2d'), W = c.width, H = c.height, R = H * 0.44; g.fillStyle = '#0b0c0e'; g.fillRect(0, 0, W, H); const ink = d.light ? '#ffd9a0' : '#eef1f2';
  const dial = (x, y, r, max, step, val, name, red) => { const A = v => (0.78 + 1.44 * v / max) * PI; g.strokeStyle = ink; g.fillStyle = ink; g.lineWidth = 2; g.beginPath(); g.arc(x, y, r, A(0), A(max)); g.stroke(); if (red) { g.strokeStyle = '#ff4030'; g.lineWidth = 6; g.beginPath(); g.arc(x, y, r - 4, A(red), A(max)); g.stroke(); } g.strokeStyle = ink; g.font = `600 ${Math.round(r * 0.19)}px sans-serif`; g.textAlign = 'center'; g.textBaseline = 'middle';
    for (let v = 0; v <= max + 0.01; v += step / 2) { const a = A(v), big = Math.abs(v / step - Math.round(v / step)) < 0.01, q = r - (big ? r * 0.13 : r * 0.07); g.lineWidth = big ? 3 : 1.5; g.beginPath(); g.moveTo(x + Math.cos(a) * r, y + Math.sin(a) * r); g.lineTo(x + Math.cos(a) * q, y + Math.sin(a) * q); g.stroke(); if (big) g.fillText(String(Math.round(v)), x + Math.cos(a) * r * 0.7, y + Math.sin(a) * r * 0.7); }
    g.font = `500 ${Math.round(r * 0.15)}px sans-serif`; g.fillText(name, x, y + r * 0.42); const a = A(Math.max(0, Math.min(max * 1.02, val))); g.strokeStyle = '#ff5a2a'; g.lineWidth = 5; g.beginPath(); g.moveTo(x - Math.cos(a) * r * 0.14, y - Math.sin(a) * r * 0.14); g.lineTo(x + Math.cos(a) * r * 0.86, y + Math.sin(a) * r * 0.86); g.stroke(); g.fillStyle = '#1c1e21'; g.beginPath(); g.arc(x, y, r * 0.12, 0, 7); g.fill(); };
  dial(W * 0.27, H * 0.52, R, d.max, d.max > 200 ? 40 : 20, d.kmh, 'км/ч'); dial(W * 0.73, H * 0.52, R, d.tach, 1, d.rpm / 1000, '×1000', d.red / 1000);
  g.fillStyle = ink; g.font = `700 ${Math.round(H * 0.13)}px sans-serif`; g.fillText(d.gear, W * 0.5, H * 0.46); g.fillStyle = '#ffffff28'; g.fillRect(W * 0.46, H * 0.86, W * 0.08, H * 0.05); g.fillStyle = d.fuel < 0.15 ? '#ff5a3c' : ink; g.fillRect(W * 0.46, H * 0.86, W * 0.08 * d.fuel, H * 0.05);
  g.fillStyle = '#4be06a'; g.font = `700 ${Math.round(H * 0.17)}px sans-serif`; if (d.left) g.fillText('◄', W * 0.465, H * 0.17); if (d.right) g.fillText('►', W * 0.535, H * 0.17);
}
