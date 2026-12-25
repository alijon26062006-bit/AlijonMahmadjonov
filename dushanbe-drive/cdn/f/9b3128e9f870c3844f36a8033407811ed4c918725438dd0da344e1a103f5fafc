// Живая сцена главного экрана: гараж с видом на вечерний Душанбе, спорткар и герой.
// Свет комнаты запечён в Blender Cycles (tools/title), отражения на кузове — с поправкой на размеры комнаты, пол — настоящее зеркало.
// Оси как в игре: x — вправо, y — вверх, к окну — в -z.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { Reflector } from 'three/addons/objects/Reflector.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { getProfile } from './profile.js';
import { createPerson } from './people.js';

const DIR = 'data/title/', rad = THREE.MathUtils.degToRad, clamp = THREE.MathUtils.clamp;
const ROOM = { min: [-7, 0, -5], max: [7, 3.7, 9], probe: [0.2, 0.95, 0.4] }; // стены комнаты и точка, откуда снята карта отражений
const HERO = { x: 1.98, z: 1.55, yaw: rad(152) }, CAR = { x: 0.35, z: -0.1, yaw: rad(-34) };
// Где стоит камера: at — откуда, to — куда, w — угол обзора по ширине, градусы
const SHOTS = {
  menu: { land: { at: [2.3, 1.2, 7.3], to: [-1.15, 1.0, 0], w: 56 }, port: { at: [-1.75, 1.45, 8.5], to: [0.74, 0.62, 0], w: 31 } },
  form: { land: { at: [0.9, 1.5, 5.6], to: [0.95, 1.22, 1.0], w: 50 }, port: { at: [0.75, 1.5, 6.5], to: [1.78, 0.52, 1.5], w: 18 } },
  go: { land: { at: [-0.5, 0.75, 5.6], to: [0.15, 0.62, 0], w: 50 }, port: { at: [-1.6, 0.95, 6.6], to: [0.25, 0.7, 0], w: 30 } },
};

const image = u => new Promise((ok, bad) => { const im = new Image(); im.onload = () => ok(im); im.onerror = () => bad(new Error('не загрузилась ' + u)); im.src = u; });
async function texture(name, aniso, flip = false) { const t = new THREE.Texture(await image(DIR + name)); t.flipY = flip; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = aniso; t.needsUpdate = true; return t; }

// Карта отражений хранится логарифмом: 8 бит на яркости от 0 до 30
async function unpackEnv() {
  const im = await image(DIR + 'env.webp'), w = im.width, h = im.height, c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(im, 0, 0); const s = g.getImageData(0, 0, w, h).data, d = new Uint16Array(w * h * 4), one = THREE.DataUtils.toHalfFloat(1);
  const lut = Uint16Array.from({ length: 256 }, (_, i) => THREE.DataUtils.toHalfFloat((2 ** (i / 255 * Math.log2(1 + 30 * 64)) - 1) / 64));
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { // центр снимка — окно (-z), в three.js центр — это +x
    const a = (y * w + (x + w / 4) % w) * 4, b = ((h - 1 - y) * w + x) * 4; d[b] = lut[s[a]]; d[b + 1] = lut[s[a + 1]]; d[b + 2] = lut[s[a + 2]]; d[b + 3] = one;
  }
  const t = new THREE.DataTexture(d, w, h, THREE.RGBAFormat, THREE.HalfFloatType); t.mapping = THREE.EquirectangularReflectionMapping; t.minFilter = t.magFilter = THREE.LinearFilter; t.needsUpdate = true; return t;
}

// Отражения с поправкой на стены комнаты: светильники на кузове стоят на своих местах и скользят, когда камера движется
const vec = a => `vec3(${a.map(v => v.toFixed(3)).join(',')})`;
function boxed(m) {
  m.onBeforeCompile = sh => {
    sh.fragmentShader = sh.fragmentShader.replace('#include <envmap_physical_pars_fragment>', THREE.ShaderChunk.envmap_physical_pars_fragment
      .replace('vec3 getIBLRadiance(', `vec3 inRoom( vec3 d ) {
        vec3 p = cameraPosition - inverseTransformDirection( vViewPosition, viewMatrix ) * length( vViewPosition );
        vec3 a = ( ${vec(ROOM.max)} - p ) / d, b = ( ${vec(ROOM.min)} - p ) / d, m = max( a, b );
        return normalize( p + d * max( 0.0, min( min( m.x, m.y ), m.z ) ) - ${vec(ROOM.probe)} );
      }
      vec3 getIBLRadiance(`).replace('envMapRotation * reflectVec', 'envMapRotation * inRoom( reflectVec )'));
  };
  m.customProgramCacheKey = () => 'boxed'; return m;
}

const FLOOR = {
  name: 'Floor', uniforms: { color: { value: null }, tDiffuse: { value: null }, textureMatrix: { value: null }, bake: { value: null }, scale: { value: 1 }, soft: { value: 1 } },
  vertexShader: `uniform mat4 textureMatrix; varying vec4 vP; varying vec3 vW; varying vec2 vB; attribute vec2 bakeUv;
    void main() { vB = bakeUv; vP = textureMatrix * vec4(position, 1.0); vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`,
  fragmentShader: `uniform sampler2D tDiffuse, bake; uniform float scale, soft; varying vec4 vP; varying vec3 vW; varying vec2 vB;
    float h(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
    float n(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(h(i), h(i + vec2(1, 0)), f.x), mix(h(i + vec2(0, 1)), h(i + vec2(1, 1)), f.x), f.y); }
    void main() {
      vec3 V = normalize(cameraPosition - vW); float c = clamp(V.y, 0.0, 1.0), wear = n(vW.xz * 1.4) * 0.6 + n(vW.xz * 5.3) * 0.28 + n(vW.xz * 21.0) * 0.12;
      vec2 e = abs(fract((vW.xz + vec2(0.0, 0.4)) / 2.333) - 0.5), w = fwidth(vW.xz) / 2.333; float seam = max(smoothstep(0.5 - 0.0016 - w.x, 0.5 - 0.0008, e.x), smoothstep(0.5 - 0.0016 - w.y, 0.5 - 0.0008, e.y));
      vec2 uv = vP.xy / vP.w; float lod = (1.2 + wear * 1.8) * soft, s = (0.004 + 0.010 * wear) * soft; vec3 r = vec3(0.0);
      for (int i = -3; i <= 3; i++) { float k = float(i); r += textureLod(tDiffuse, uv + vec2(k * 0.0008, k * s * 0.6), lod + abs(k) * 0.35).rgb * (1.0 - abs(k) * 0.2); }
      r = min(r / 4.6, vec3(6.0));
      float F = 0.035 + (0.94 - 0.38 * wear) * pow(1.0 - c, 3.8);
      vec3 base = texture2D(bake, vB).rgb * scale;
      gl_FragColor = vec4(mix(base * (1.0 - F) + r * F, base * 0.35, seam * 0.6), 1.0);
      #include <tonemapping_fragment>
      #include <colorspace_fragment>
    }`,
};

export async function createStage(box, { gfx = 'auto', motion = true, step = () => {} } = {}) {
  const phone = matchMedia('(pointer: coarse)').matches, renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1; renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const el = renderer.domElement, aniso = Math.min(8, renderer.capabilities.getMaxAnisotropy()), scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(30, 1, 0.1, 200);
  let dead = false, composer = null, bloom = null, level = 0, px = 1, who = getProfile()?.look || 'hero'; // в гараже стоит тот, кого выбрал игрок
  const glb = async f => (await new GLTFLoader().parseAsync(await (await fetch(DIR + f)).arrayBuffer(), DIR)).scene;
  const [scales, env, room, car, floorT, roomT, panelT, cityT, hero, skin, skinN] = await Promise.all([fetch(DIR + 'scales.json').then(r => r.json()), unpackEnv(), glb('room.glb'), glb('car.glb'),
    texture('floor.webp', aniso), texture('room.webp', aniso), texture('panel.webp', 4), texture('city.webp', 4, true), createPerson(who).catch(() => createPerson(who = 'hero')), texture('hero.webp', aniso, true), texture('hero_n.webp', aniso, true)].map(p => p.then(v => { step(); return v; })));
  { const pm = new THREE.PMREMGenerator(renderer); scene.environment = pm.fromEquirectangular(env).texture; pm.dispose(); env.dispose(); }

  // --- комната ---
  const lit = (map, scale) => new THREE.MeshBasicMaterial({ map, color: new THREE.Color().setScalar(scale) }); let floor = null;
  const part = n => { let r = null; room.traverse(o => { if (o.name === n) r = o; }); return r; };
  scene.add(room); part('room').material = lit(roomT, scales.room * 1.5); part('panel').material = lit(panelT, scales.panel * 1.15); part('panel').material.side = THREE.DoubleSide; part('lattice').material = boxed(part('lattice').material);
  room.traverse(o => { if (o.isMesh && o.material.name === 'soft') o.material.emissiveIntensity = 1.5; else if (o.isMesh && o.material.name === 'led') o.material.emissiveIntensity = 9; }); // в кадре лампы мягче, чем в отражениях
  { // пол: сетка Reflector смотрит вдоль +z, поэтому лежит повёрнутой; развёртка запечённого света — по комнате
    const w = 14, d = 14.3, g = new THREE.PlaneGeometry(w, d), p = g.attributes.position, uv = new Float32Array(p.count * 2); for (let i = 0; i < p.count; i++) { uv[i * 2] = p.getX(i) / w + 0.5; uv[i * 2 + 1] = 0.5 - p.getY(i) / d; }
    g.setAttribute('bakeUv', new THREE.BufferAttribute(uv, 2)); const old = part('floor'); old.removeFromParent(); old.geometry.dispose();
    floor = new Reflector(g, { textureWidth: 512, textureHeight: 512, clipBias: 0.001, shader: FLOOR, multisample: 0 }); floor.rotation.x = -Math.PI / 2; floor.position.z = 1.85;
    const t = floor.getRenderTarget().texture; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter;
    floor.material.uniforms.bake.value = floorT; floor.material.uniforms.scale.value = scales.floor * 1.5; scene.add(floor);
  }
  { const w = 2 * 67.4 * Math.tan(rad(50)), city = new THREE.Mesh(new THREE.PlaneGeometry(w, w * cityT.image.height / cityT.image.width), lit(cityT, scales.city)); city.position.set(0, 1.35 + 0.045 * w, -60); scene.add(city); }

  // --- машина ---
  const get = n => car.getObjectByName(n), body = new THREE.Group(), lamps = {}; car.position.set(CAR.x, 0, CAR.z); car.rotation.y = CAR.yaw; scene.add(car); car.add(body); body.add(get('Body'));
  car.traverse(o => { if (!o.isMesh) return; o.castShadow = true; o.receiveShadow = false; const m = o.material, n = m.name;
    if (n === 'Glass') o.material = boxed(new THREE.MeshPhysicalMaterial({ name: n, color: '#000', roughness: 0.02, metalness: 0, opacity: 0.5, transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, specularIntensity: 1, ior: 1.55 })), o.castShadow = false;
    else { boxed(m); if (/^(Head|Brake|Signal)light/.test(n)) lamps[n] = m; }
    if (/^Paint/.test(n) && m.normalScale) m.normalScale.setScalar(0.35);
  });
  for (const n of ['WheelFrontL', 'WheelFrontR', 'BrakeFrontL', 'BrakeFrontR']) get(n).rotation.y = -0.2; // руль чуть повёрнут
  const lampsAt = { Headlight: 5, Brakelight: 1.2, Signallight: 0.15 }; const setLamps = k => { for (const n in lamps) lamps[n].emissiveIntensity = lampsAt[n] * (n === 'Signallight' ? 1 : 1 + k * 2.2); }; setLamps(0);

  // --- герой ---
  const h = hero.mesh; h.position.set(HERO.x, 0, HERO.z); h.rotation.y = HERO.yaw; scene.add(h); hero.play('idle');
  h.material = h.material.clone(); if (who === 'hero') { h.material.map = skin; h.material.normalMap = skinN; } skinN.colorSpace = THREE.NoColorSpace; h.material.envMapIntensity = 1.1; h.material.roughness = 0.72;
  const key = new THREE.SpotLight('#eef3ff', 26, 9, 0.5, 0.8, 2); key.position.set(0.7, 3.25, 4.6); key.target.position.set(HERO.x, 0.9, HERO.z); key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.radius = 5; key.shadow.bias = -0.0006; key.shadow.normalBias = 0.012; Object.assign(key.shadow.camera, { near: 1, far: 8 });
  const rim = new THREE.SpotLight('#ffb48a', 22, 8, 0.6, 0.9, 2); rim.position.set(3.6, 2.6, -2.4); rim.target = key.target; scene.add(key, key.target, rim);
  const up = new THREE.Vector3(0, 1, 0), side = new THREE.Vector3(1, 0, 0), q = new THREE.Quaternion(), aim = { yaw: 0, pitch: 0, t: 0, was: [] }, v = new THREE.Vector3();
  function lookAtPlayer(dt) { // голова следит за камерой, иногда — на машину
    aim.t += dt; const atCar = motion && aim.t % 17 > 12.5; v.copy(atCar ? car.position : camera.position); if (atCar) v.y = 0.9; v.sub(h.position); v.y -= 1.62;
    v.applyAxisAngle(up, -HERO.yaw); const yaw = clamp(Math.atan2(-v.x, -v.z), -1.05, 1.05), pitch = clamp(Math.atan2(v.y, Math.hypot(v.x, v.z)), -0.3, 0.25), k = 1 - Math.exp(-dt * 2.4);
    aim.yaw += (yaw - aim.yaw) * k; aim.pitch += (pitch - aim.pitch) * k; const B = h.skeleton.bones;
    for (const [i, a] of [[3, 0.14], [4, 0.33], [5, 0.45]]) { aim.was.push([B[i], B[i].quaternion.clone()]); const w = new THREE.Quaternion(); for (let b = B[i].parent; b && b !== h; b = b.parent) w.premultiply(b.quaternion);
      q.setFromAxisAngle(up, aim.yaw * a).multiply(new THREE.Quaternion().setFromAxisAngle(side, aim.pitch * a)); B[i].quaternion.premultiply(w).premultiply(q).premultiply(w.invert()); }
  }

  // --- подвеска: кузов на пружинах, около 1,6 колебания в секунду, затухание 0,3 ---
  const sp = { y: [0.05, 0], pitch: [0.012, 0], roll: [0, 0] }, K = (2 * Math.PI * 1.6) ** 2, C = 2 * 0.3 * Math.sqrt(K); let engine = 0, rev = 0;
  function suspension(dt, time) {
    for (const s of Object.values(sp)) for (let i = 0; i < 4; i++) { const d = dt / 4; s[1] += (-K * s[0] - C * s[1]) * d; s[0] += s[1] * d; }
    const shake = engine * (0.0005 + 0.0012 * rev); body.position.y = sp.y[0] + Math.sin(time * 71) * shake; body.rotation.set(sp.pitch[0], 0, sp.roll[0] + Math.sin(time * 53) * shake * 0.6); rev *= Math.exp(-dt * 1.8);
  }

  // --- камера ---
  const cam = { at: new THREE.Vector3(), to: new THREE.Vector3(), w: 50 }, from = { at: new THREE.Vector3(), to: new THREE.Vector3(), w: 50 }, goal = { at: new THREE.Vector3(), to: new THREE.Vector3(), w: 50 };
  let shot = 'menu', t = 1, dur = 1.6; const drag = { x: 0, y: 0, tx: 0, ty: 0, id: null, px: 0, py: 0 };
  const aspect = () => box.clientWidth / Math.max(1, box.clientHeight), pick = n => SHOTS[n][aspect() < 0.85 ? 'port' : 'land'];
  function go(name, sec = 1.6) { shot = name; const s = pick(name); from.at.copy(cam.at); from.to.copy(cam.to); from.w = cam.w; goal.at.fromArray(s.at); goal.to.fromArray(s.to); goal.w = s.w; dur = sec; t = sec && motion ? 0 : 1; }
  function moveCamera(dt, time) {
    t = Math.min(1, t + dt / Math.max(dur, 0.01)); const e = t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2; cam.at.lerpVectors(from.at, goal.at, e); cam.to.lerpVectors(from.to, goal.to, e); cam.w = from.w + (goal.w - from.w) * e;
    const k = 1 - Math.exp(-dt * 5); drag.x += (drag.tx - drag.x) * k; drag.y += (drag.ty - drag.y) * k; if (drag.id === null) { drag.tx *= Math.exp(-dt * 0.35); drag.ty *= Math.exp(-dt * 0.35); }
    const sway = motion ? 1 : 0, a = Math.sin(time * 0.16) * 0.035 * sway + drag.x, r = Math.sin(time * 0.11) * 0.05 * sway + drag.y;
    v.copy(cam.at).sub(cam.to).applyAxisAngle(up, a); camera.position.copy(cam.to).add(v); camera.position.y = clamp(camera.position.y + r, 0.35, 2.6); camera.position.x = clamp(camera.position.x, -6.6, 6.6); camera.position.z = Math.min(camera.position.z, 8.8);
    camera.lookAt(cam.to); const A = aspect(); camera.aspect = A; camera.fov = 2 * Math.atan(Math.tan(rad(cam.w) / 2) / A) * 180 / Math.PI; camera.updateProjectionMatrix();
  }
  el.addEventListener('pointerdown', e => { if (shot !== 'menu') return; drag.id = e.pointerId; drag.px = e.clientX; drag.py = e.clientY; el.setPointerCapture(e.pointerId); });
  el.addEventListener('pointermove', e => { if (e.pointerId !== drag.id) return; drag.tx = clamp(drag.tx - (e.clientX - drag.px) * 0.0028, -0.5, 0.5); drag.ty = clamp(drag.ty + (e.clientY - drag.py) * 0.003, -0.6, 0.9); drag.px = e.clientX; drag.py = e.clientY; });
  for (const n of ['pointerup', 'pointercancel']) el.addEventListener(n, () => { drag.id = null; });

  // --- качество: 2 — всё, 1 — проще, 0 — без свечения; «авто» начинает по устройству и снижает, если кадры медленные ---
  function setLevel(n) {
    level = clamp(n, 0, 2); px = Math.min(devicePixelRatio, [1, phone ? 1.5 : 1.25, 2][level]); renderer.setPixelRatio(px); composer?.dispose(); composer = bloom = null;
    if (level) {
      composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 })); composer.addPass(new RenderPass(scene, camera)); composer.addPass(bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 0.13, 0.5, 1.6)); composer.addPass(new OutputPass());
    }
    resize();
  }
  function resize() {
    const w = box.clientWidth, H = box.clientHeight; if (!w || !H) return; renderer.setSize(w, H); if (composer) { composer.setPixelRatio(px); composer.setSize(w, H); }
    const k = [0.35, 0.5, 0.6][level] * px; floor.getRenderTarget().setSize(Math.round(w * k), Math.round(H * k)); floor.material.uniforms.soft.value = Math.log2(Math.max(1.6, H * k / 160)) / 1.6; go(shot, 0); t = 1; from.at.copy(goal.at); from.to.copy(goal.to); from.w = goal.w;
  }
  const watch = new ResizeObserver(resize); watch.observe(box);
  setLevel(gfx === 'high' ? 2 : gfx === 'low' ? 0 : phone ? 1 : 2); box.append(el);

  const clock = new THREE.Clock(); let slow = 0, seen = 0, auto = gfx === 'auto', lampK = 0, lampGoal = 0;
  function draw(dt, time) {
    moveCamera(dt, time); for (const [b, w] of aim.was) b.quaternion.copy(w); aim.was = []; hero.update(motion ? dt : 0); lookAtPlayer(dt); suspension(dt, time); lampK += (lampGoal - lampK) * (1 - Math.exp(-dt * 9)); setLamps(lampK);
    composer ? composer.render(dt) : renderer.render(scene, camera);
  }
  function frame() {
    if (dead) return; requestAnimationFrame(frame); if (document.hidden) { clock.getDelta(); return; }
    const raw = clock.getDelta(), dt = Math.min(raw, 0.05); draw(dt, clock.elapsedTime);
    if (auto && ++seen > 20) { slow = slow * 0.95 + raw * 0.05; if (seen > 90 && slow > 1 / 34) { seen = 0; slow = 0; if (level) setLevel(level - 1); else auto = false; } }
  }
  go('menu', 0); from.at.copy(goal.at); from.to.copy(goal.to); from.w = goal.w; draw(0, 0);
  return {
    el, go, start: frame, draw, get level() { return level; }, renderer, scene, camera,
    setMotion(on) { motion = on; }, setGfx(g) { auto = g === 'auto'; seen = 0; setLevel(g === 'high' ? 2 : g === 'low' ? 0 : phone ? 1 : 2); },
    ignite() { lampGoal = 1; engine = 1; rev = 1; sp.roll[1] += 0.075; sp.y[1] -= 0.05; sp.pitch[1] += 0.03; }, // запуск мотора: кузов качнуло
    dispose() {
      dead = true; watch.disconnect(); hero.dispose(); floor.dispose(); composer?.dispose(); scene.environment.dispose();
      scene.traverse(o => { if (!o.isMesh || o === h) return; o.geometry.dispose(); for (const m of [o.material].flat()) { for (const x of Object.values(m)) if (x?.isTexture) x.dispose(); m.dispose(); } });
      skin.dispose(); skinN.dispose(); renderer.dispose(); renderer.forceContextLoss(); el.remove();
    },
  };
}
