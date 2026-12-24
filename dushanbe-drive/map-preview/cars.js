// Модели машин: загрузка data/cars/*.glb и один материал на всё — краска, стекло, хром, резина и огни различаются атрибутом _mat.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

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

// Машина игрока: такси, «Варзоб» (хэтчбек) или «Памир-1» (внедорожник)
export function createPlayerCar(models, { sign, plate, plateMat, plateNo }) {
  const car = new THREE.Group(), kinds = {}; let cur = null, roll = 0, steer = 0, pitch = 0, lean = 0, brake = 0, blink = 0, held = 0;
  for (const k of ['sedan', 'hatch', 'suv']) {
    const m = models.kinds[k], i = m.info, g = new THREE.Group(), tilt = new THREE.Group(), body = carBatch(m.body, models.mat, 1), wheels = carBatch(models.wheels[i.wheel], models.mat, i.wheels.length * 2), taxi = [];
    body.setMatrixAt(0, new THREE.Matrix4()); tilt.add(body); g.add(tilt, wheels); for (let j = 0; j < wheels.count; j++) wheels.setColorAt(j, new THREE.Color('#fff'));
    if (m.taxi) { const t = carBatch(m.taxi, models.mat, 1); t.setMatrixAt(0, new THREE.Matrix4()); taxi.push(t, new THREE.Mesh(...signText(sign))); tilt.add(...taxi); }
    const im = new THREE.InstancedMesh(plate, plateMat, 2); im.setMatrixAt(0, new THREE.Matrix4().makeRotationY(PI).setPosition(0, i.pf[0], -i.pf[1])); im.setMatrixAt(1, new THREE.Matrix4().setPosition(0, i.pr[0], -i.pr[1])); for (const j of [0, 1]) im.setColorAt(j, new THREE.Color().setRGB((plateNo + 0.5) / 32, 0, 0)); im.frustumCulled = false; tilt.add(im);
    g.visible = false; car.add(g); kinds[k] = { g, tilt, body, wheels, taxi, info: i };
  }
  const beam = headBeam(1), under = underShadow(1); beam.setMatrixAt(0, new THREE.Matrix4()); beam.visible = false; car.add(beam, under);
  car.userData = { beam, on: false,
    dress(c) { cur = kinds[c?.kind || 'sedan']; for (const k in kinds) kinds[k].g.visible = kinds[k] === cur; cur.body.setColorAt(0, new THREE.Color(c ? c.color : '#f4b90d')); cur.body.instanceColor.needsUpdate = true; for (const t of cur.taxi) t.visible = !c; under.setMatrixAt(0, new THREE.Matrix4().makeScale(cur.info.w, 1, cur.info.L * 2)); under.instanceMatrix.needsUpdate = true; },
    park() { held = 0; brake = 0; pitch = lean = 0; this.update(0, 1, 0, 0); }, // стоит без водителя: огни погашены
    update(dt, v, turn, acc) { // руль, вращение колёс, крен и клевок, стоп-сигналы и поворотники
      const k = Math.min(1, dt * 8); steer += (turn * 0.52 / (1 + Math.abs(v) * 0.055) - steer) * k; roll = (roll + v * dt) % 1e4; pitch += (Math.max(-9, Math.min(7, acc)) * 0.0042 - pitch) * Math.min(1, dt * 5); lean += (turn * Math.min(Math.abs(v), 16) * 0.0032 - lean) * Math.min(1, dt * 5);
      brake += ((acc < -4 || Math.abs(v) < 0.2 ? 1 : 0) - brake) * Math.min(1, dt * 14); held = turn ? (Math.sign(turn) === Math.sign(held) || !held ? held + turn * dt : 0) : held * Math.max(0, 1 - dt * 1.4); blink = (blink + dt * 1.5) % 1;
      const on = blink < 0.55 && Math.abs(v) < 14 ? 1 : 0, l = cur.body.lamp; l.array[0] = this.on ? 1 : 0; l.array[1] = brake; l.array[2] = held > 0.3 ? on : 0; l.array[3] = held < -0.3 ? on : 0; l.needsUpdate = true;
      cur.tilt.rotation.set(pitch, 0, lean); let j = 0; eachWheel(cur.info, steer, roll, m => cur.wheels.setMatrixAt(j++, m)); cur.wheels.instanceMatrix.needsUpdate = true;
    } };
  car.userData.dress(null); car.userData.update(0, 0, 0, 0); return car;
}
