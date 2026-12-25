// Машина тестовой сцены: подвеска и шины, вмятины, стёкла, двери, капот, поломки и ремонт.
// Модель смотрит в +z; группа model повёрнута, поэтому машина, как и всё в игре, едет в −z.
import * as THREE from 'three';
import * as CANNON from 'cannon-es';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), lerp = (a, b, k) => a + (b - a) * k, rad = d => d * Math.PI / 180;
const HINGE = { DoorL: 1.12, DoorR: -1.12, Hood: -0.72, Hatch: -1.0 }; // полный угол, радианы
const WHEELS = ['FrontL', 'FrontR', 'RearL', 'RearR'], M = 1480, R = 0.384, REST = 0.12; // масса, радиус колеса, ход подвески в покое
const KS = M * 9.82 / 4 / REST, CS = 2 * 0.42 * Math.sqrt(KS * M / 4), H0 = 0.46; // жёсткость, затухание, высота центра масс
export const SEAT = new THREE.Vector3(0, 0.27, -0.44); // водитель сидит по центру: такой руль у этой модели

export async function createCar({ scene, world, height, low, effects, onHit }) {
  const gltf = await new GLTFLoader().loadAsync('data/poly/car.glb'), src = gltf.scene, group = new THREE.Group(), model = new THREE.Group(), sprung = new THREE.Group(); model.rotation.y = Math.PI; group.add(model); model.add(sprung); scene.add(group);
  const part = {}, pivots = {}, skins = [], glass = {}, lamps = {}, mats = new Map(), V = new THREE.Vector3();
  const paint = new THREE.MeshPhysicalMaterial({ name: 'Paint', color: '#8c0a0f', metalness: 0.45, roughness: 0.42, clearcoat: 1, clearcoatRoughness: 0.04, envMapIntensity: 0.85 });
  const scuffed = m => { m.onBeforeCompile = sh => { // содранная краска и грязь там, где металл смят
    sh.vertexShader = 'attribute float hurt; varying float vHurt; varying vec3 vAt;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvHurt = hurt; vAt = position;');
    sh.fragmentShader = `varying float vHurt; varying vec3 vAt; float hs(vec3 p) { return fract(sin(dot(p, vec3(12.99, 78.23, 37.72))) * 43758.55); } float ns(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(mix(hs(i), hs(i + vec3(1,0,0)), f.x), mix(hs(i + vec3(0,1,0)), hs(i + vec3(1,1,0)), f.x), f.y), mix(mix(hs(i + vec3(0,0,1)), hs(i + vec3(1,0,1)), f.x), mix(hs(i + vec3(0,1,1)), hs(i + vec3(1,1,1)), f.x), f.y), f.z); }\n` + sh.fragmentShader
      .replace('#include <color_fragment>', `#include <color_fragment>
        float line = ns(vAt * vec3(9.0, 95.0, 9.0)) * 0.6 + ns(vAt * 26.0) * 0.4, sc = smoothstep(0.42, 0.62, line * smoothstep(0.02, 0.2, vHurt) * 1.5), bare = smoothstep(0.62, 0.8, line * smoothstep(0.1, 0.3, vHurt) * 1.45);
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.2, 0.19, 0.185), sc * 0.75); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.36, 0.355, 0.35), bare * 0.85); diffuseColor.rgb *= 1.0 - 0.35 * smoothstep(0.03, 0.3, vHurt) * ns(vAt * 7.0);`)
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 0.62, sc);').replace('#include <metalnessmap_fragment>', '#include <metalnessmap_fragment>\nmetalnessFactor = mix(metalnessFactor, 0.85, bare);')
      .replace('#include <clearcoat_normal_fragment_maps>', '#include <clearcoat_normal_fragment_maps>').replace('material.clearcoat = clearcoat;', 'material.clearcoat = clearcoat * (1.0 - sc);'); }; m.customProgramCacheKey = () => 'scuff'; return m; };
  scuffed(paint);
  const glassMat = () => { // трещины расходятся от места удара
    const u = { uAt: { value: new THREE.Vector3() }, uCrack: { value: 0 } }, m = new THREE.MeshPhysicalMaterial({ color: '#05080a', roughness: 0.03, metalness: 0, transparent: true, opacity: 0.36, depthWrite: false, side: THREE.DoubleSide, envMapIntensity: 1.3 }); m.userData.u = u;
    m.onBeforeCompile = sh => { Object.assign(sh.uniforms, u); sh.vertexShader = 'varying vec3 vAt;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvAt = position;');
      sh.fragmentShader = 'varying vec3 vAt; uniform vec3 uAt; uniform float uCrack; float hg(float n) { return fract(sin(n * 91.17) * 43758.5453); }\n' + sh.fragmentShader.replace('#include <color_fragment>', `#include <color_fragment>
        float cr = 0.0; if (uCrack > 0.0) { vec3 d3 = vAt - uAt; vec2 d = vec2(d3.x, length(d3.yz) * sign(d3.z + d3.y * 0.2)); float r = length(d), a = atan(d.y, d.x) / 6.28318 * 23.0, wob = sin(r * 17.0 + floor(a) * 9.0) * 0.05 + sin(r * 7.0 + floor(a) * 4.0) * 0.12; float id = floor(a + wob), f = abs(fract(a + wob) - 0.5), w = fwidth(a) + 0.001;
          float ray = (1.0 - smoothstep(0.0, w * 1.1 + 0.006 / (r * 6.0 + 0.3), 0.5 - f)) * step(r, uCrack * (0.35 + 1.1 * hg(id))); float q = pow(r, 0.62) * 10.0 + hg(id) * 0.7, ring = (1.0 - smoothstep(0.0, fwidth(q) * 1.1 + 0.012, abs(fract(q) - 0.5))) * step(r, uCrack * 0.5 * (0.5 + hg(id + 7.0))) * step(0.35, hg(id * 3.0 + floor(q))); cr = max(max(ray, ring) * 0.85, (1.0 - smoothstep(0.02, 0.11, r)) * 0.9); }
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.82, 0.88, 0.88), cr); diffuseColor.a = max(diffuseColor.a, cr * 0.92);`).replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 0.8, cr);'); }; m.customProgramCacheKey = () => 'crack'; return m; };
  const convert = (o, holder) => { // точки — в метрах машины: вмятина не должна рваться на стыке деталей
    const g = o.geometry, p = g.attributes.position, n = g.attributes.normal, out = new THREE.BufferGeometry(), P = new Float32Array(p.count * 3), N = new Float32Array(p.count * 3); o.updateWorldMatrix(true, false); const nm = new THREE.Matrix3().getNormalMatrix(o.matrixWorld);
    for (let i = 0; i < p.count; i++) { V.fromBufferAttribute(p, i).applyMatrix4(o.matrixWorld).sub(holder).toArray(P, i * 3); V.fromBufferAttribute(n, i).applyMatrix3(nm).normalize().toArray(N, i * 3); }
    out.setAttribute('position', new THREE.BufferAttribute(P, 3)); out.setAttribute('normal', new THREE.BufferAttribute(N, 3)); if (g.attributes.uv) out.setAttribute('uv', g.attributes.uv); out.setIndex(g.index); return out;
  };
  src.updateWorldMatrix(true, true); const tops = ['Body', 'Engine', 'Steer', 'Hood', 'Hatch', 'DoorL', 'DoorR', 'MirrorL', 'MirrorR', 'GlassDoorL', 'GlassDoorR', 'GlassHatch', 'GlassWindshield', 'GlassWindowsRearSides', ...WHEELS.map(w => 'Wheel' + w), ...WHEELS.map(w => 'Brake' + w)];
  for (const name of tops) {
    const node = src.getObjectByName(name), at = new THREE.Vector3().setFromMatrixPosition(node.matrixWorld), g = part[name] = new THREE.Group(); g.position.copy(at); g.name = name; const isGlass = name.startsWith('Glass'), shell = /^(Body|Hood|Hatch|Door|Mirror|Engine)/.test(name);
    node.traverse(o => { if (!o.isMesh) return; const src0 = o.material, n = src0.name; let m = mats.get(n);
      if (!m) { m = /^Paint 1/.test(n) ? paint : n === 'Glass' ? null : src0; if (m && m !== paint) { m.envMapIntensity = 0.9; if (/^Paint 2/.test(n)) scuffed(m); if (/light$/.test(n)) lamps[n] = m; if (m.normalScale) m.normalScale.setScalar(0.5); } mats.set(n, m); }
      const mesh = new THREE.Mesh(convert(o, at), isGlass ? glassMat() : m); mesh.castShadow = !isGlass && (shell && /^(Paint|Mechanical|Material_2$)/.test(n) || /^Tire|Rim2/.test(n)) && !low || /^Paint 1|Tiretread/.test(n); mesh.receiveShadow = !isGlass && !low; g.add(mesh); if (isGlass) { mesh.renderOrder = 3; glass[name] = { mesh, state: 0, at }; }
      if (shell || isGlass) { const P = mesh.geometry.attributes.position; if (m === paint || /^Paint 2/.test(n)) mesh.geometry.setAttribute('hurt', new THREE.BufferAttribute(new Float32Array(P.count), 1)); skins.push({ name, mesh, at, base: P.array.slice(), baseN: mesh.geometry.attributes.normal.array.slice(), off: new Float32Array(P.count * 3), bentN: mesh.geometry.attributes.normal.array.slice(), soft: name === 'Engine' ? 0.9 : isGlass ? 0.5 : /Interior|Dash|Floor|Panel S|Hardware/.test(n) ? 0.55 : 1, touched: false }); } });
    if (!/^(Wheel|Brake)/.test(name)) sprung.add(g); else model.add(g);
  }
  for (const s of 'LR') { for (const n of ['GlassDoor' + s, 'Mirror' + s]) { part['Door' + s].add(part[n]); part[n].position.set(0, 0, 0); } } part.Hatch.add(part.GlassHatch); part.GlassHatch.position.set(0, 0, 0);
  const axle = Object.fromEntries(WHEELS.map(w => [w, part['Wheel' + w].position.clone()])); // оси колёс в координатах модели
  { const u = new THREE.Vector3(0, Math.cos(0.39 + Math.PI / 2 - 0.0), 0); u.set(0, 0.38, -0.925).normalize(); part.Steer.userData.axis = u; } // рулевая колонка смотрит на водителя
  // открытые двери, капот, крышка: угол, скорость, цель, замок
  const flaps = {}; for (const n in HINGE) flaps[n] = { a: 0, v: 0, want: 0, latched: true, loose: false, broken: false };
  const setFlap = n => { const g = part[n], a = flaps[n].a; if (n[0] === 'D') { g.rotation.set(0, 0, 0); g.rotateY(a * (1)); g.rotateZ(n === 'DoorL' ? Math.abs(a) * 0.16 : -Math.abs(a) * 0.16); } else g.rotation.x = -a; };

  // ---------- физика ----------
  const body = new CANNON.Body({ mass: M, linearDamping: 0.01, angularDamping: 0.12, allowSleep: false, material: new CANNON.Material({ friction: 0.35, restitution: 0.06 }) }), local = new CANNON.Vec3();
  body.addShape(new CANNON.Box(new CANNON.Vec3(1.02, 0.25, 2.1)), new CANNON.Vec3(0, 0.0, -0.02)); body.addShape(new CANNON.Box(new CANNON.Vec3(0.72, 0.17, 0.95)), new CANNON.Vec3(0, 0.42, 0.25)); // борта и крыша
  body.inertia.set(2300, 2500, 620); body.invInertia.set(1 / 2300, 1 / 2500, 1 / 620); body.updateMassProperties = () => {}; body.invMass = 1 / M; body.collisionFilterGroup = 2; body.collisionFilterMask = 1; world.addBody(body);
  const wheels = WHEELS.map(name => { const a = axle[name]; return { name, front: name[0] === 'F', left: name.endsWith('L'), x: -a.x, z: -a.z, comp: REST, spin: 0, w: 0, slip: 0, toe: 0, camber: 0, broken: false, ground: true, load: 1 }; }); // в осях игры
  const input = { gas: 0, brake: 0, steer: 0, hand: 0 }, st = { steer: 0, engine: 1, on: false, speed: 0, rpm: 0, coolant: 1, smoke: 0, steering: 0, km: 0, reverse: false, hits: 0, worst: 0, repairing: 0 };
  const f = new CANNON.Vec3(), rp = new CANNON.Vec3(), vp = new CANNON.Vec3(), up = new CANNON.Vec3(), fw = new CANNON.Vec3(), sd = new CANNON.Vec3(), Y = new CANNON.Vec3(0, 1, 0), tq = new CANNON.Vec3();
  const ax = (x, y, z, o) => { local.set(x, y, z); return body.quaternion.vmult(local, o); };

  function step(dt) { // силы от четырёх колёс, 120 раз в секунду
    ax(0, 1, 0, up); const vf = -(ax(0, 0, 1, fw), body.velocity.dot(fw)); st.speed = vf; const power = 235000 * (0.25 + 0.75 * st.engine) * (st.engine > 0.03 && st.on ? 1 : 0);
    st.steer += clamp(input.steer * lerp(rad(33), rad(7), clamp(Math.abs(vf) / 38, 0, 1)) - st.steer, -dt * 2.1, dt * 2.1);
    for (const w of wheels) {
      const steer = (w.front ? st.steer : 0) + w.toe, tire = w.broken ? R - 0.06 : R; ax(w.x, REST - H0 + R + 0.16, w.z, rp); const px = body.position.x + rp.x, py = body.position.y + rp.y, pz = body.position.z + rp.z; // верх стойки
      const g = height(px, pz), len = (py - g) / Math.max(0.5, up.y), comp = 0.16 + REST * 2 + tire - len, was = w.comp; w.comp = clamp(comp - 0, 0, 0.36); w.ground = comp > 0 && up.y > 0.25;
      if (!w.ground) { w.load = 0; w.slip = 0; w.w += clamp((input.gas * 60 - input.brake * 60 - w.w), -80 * dt, 80 * dt) * (w.front ? 0 : 1); w.spin += w.w * dt; continue; }
      const N = clamp(KS * w.comp + CS * clamp((w.comp - was) / dt, -3, 3) + (w.comp > 0.27 ? (w.comp - 0.27) * KS * 6 : 0), 0, 26000); w.load = N / (M * 9.82 / 4);
      const c = Math.cos(steer), s = Math.sin(steer); ax(-s, 0, -c, fw); fw.y = 0; fw.normalize(); sd.set(-fw.z, 0, fw.x); // вперёд и вправо по земле
      rp.set(px - body.position.x, g - body.position.y, pz - body.position.z); body.angularVelocity.cross(rp, vp); vp.vadd(body.velocity, vp); const vl = vp.dot(fw), vs = vp.dot(sd), mu = (w.broken ? 0.62 : 1.08) * (w.front ? 1 : 1.04);
      let drive = 0, brake = w.broken ? 420 : 45; const back = st.reverse ? -1 : 1;
      if (!w.front) { drive += input.gas * back * Math.min(power / Math.max(Math.abs(vl), 6), 9200) * 0.5 * (st.reverse && vl < -9 ? 0 : 1); if (input.gas < 0.05 && st.on) brake += 260; }
      brake += input.brake * (w.front ? 5200 : 3400) + (w.front ? 0 : input.hand * 6200) + (st.on || Math.abs(vf) > 0.6 ? 0 : 900);
      let Fx = drive - clamp(vl * M / 4 / dt * 0.5, -brake, brake), slip = Math.atan(vs / (Math.abs(vl) + 1.3)), Fy = -mu * N * Math.sin(1.5 * Math.atan(7.2 * slip)); if (!w.front && input.hand > 0.2 && Math.abs(vl) > 1) Fy *= 0.42; Fy = clamp(Fy, -Math.abs(vs) * M / 4 / dt * 0.6, Math.abs(vs) * M / 4 / dt * 0.6);
      const lim = mu * N, tot = Math.hypot(Fx, Fy); if (tot > lim) { Fx *= lim / tot; Fy *= lim / tot; } w.slip = clamp((tot / Math.max(lim, 1) - 0.92) * 2 + Math.abs(slip) * 1.4 - 0.14, 0, 1) * clamp(Math.hypot(vl, vs) / 5 + input.gas * 0.6, 0, 1);
      const lock = brake > 4000 && tot > lim && Math.abs(vl) > 1.5, target = lock ? 0 : vl / tire + (tot > lim && drive ? Math.sign(drive) * 14 : 0); w.w += (target - w.w) * Math.min(1, dt * 22); w.spin += w.w * dt;
      f.set(up.x * N * 0.25 + fw.x * Fx + sd.x * Fy, N * (0.75 + 0.25 * up.y), up.z * N * 0.25 + fw.z * Fx + sd.z * Fy); rp.y += (H0 - 0.12) * 0.45; body.force.vadd(f, body.force); rp.cross(f, tq); body.torque.vadd(tq, body.torque); // точка чуть выше земли — кузов меньше валится
    }
    const v = body.velocity.length(); if (v > 0.1) { f.copy(body.velocity); f.scale(-0.42 * v, f); body.force.vadd(f, body.force); } // воздух
    // дно не проваливается, а перевёрнутая машина лежит на крыше
    for (const [x, y, z] of [[1, -0.3, -2], [-1, -0.3, -2], [1, -0.3, 2], [-1, -0.3, 2], [0.7, 0.62, -0.5], [-0.7, 0.62, -0.5], [0.7, 0.62, 0.9], [-0.7, 0.62, 0.9]]) { ax(x, y, z, rp); const d = height(body.position.x + rp.x, body.position.z + rp.z) - (body.position.y + rp.y); if (d <= 0) continue; body.angularVelocity.cross(rp, vp); vp.vadd(body.velocity, vp); const N = clamp(d * 190000 - vp.y * 7000, 0, 60000), h = Math.hypot(vp.x, vp.z) + 0.05; f.set(-vp.x / h * N * 0.45, N, -vp.z / h * N * 0.45); body.force.vadd(f, body.force); rp.cross(f, tq); body.torque.vadd(tq, body.torque); }
  }

  // ---------- вмятины ----------
  const dents = [], tmp = new THREE.Vector3(), D = new THREE.Vector3(), A = new THREE.Vector3(), Bv = new THREE.Vector3(), T1 = new THREE.Vector3(), T2 = new THREE.Vector3(), Nn = new THREE.Vector3();
  const wave = p => Math.sin(p.x * 9.1 + p.y * 14.3) * 0.5 + Math.sin(p.z * 11.7 - p.y * 7.9 + 1.7) * 0.5;
  const field = (p, d, out) => { const dx = p.x - d.at.x, dy = (p.y - d.at.y) * 0.8, dz = p.z - d.at.z, q = (dx * dx + dy * dy + dz * dz) / (d.r * d.r); out.set(0, 0, 0); if (q >= 1) return out; const k = (1 - q) * (1 - q), c = 1 + 0.42 * wave(p) * (1 - k * 0.5); return out.copy(d.dir).multiplyScalar(d.depth * k * c).addScaledVector(d.side, d.depth * 0.22 * k * wave(tmp.set(p.y * 1.3, p.z, p.x))); };
  function dent(at, dir, speed) { // at, dir — в координатах модели; dir — куда вдавило
    const s = clamp((speed - 1.6) / 15, 0.03, 1), d = { at, dir, r: 0.34 + s * 0.85, depth: 0.045 + s * 0.36, side: new THREE.Vector3(dir.z, 0.35, -dir.x) }; if (Math.abs(dir.z) > 0.7) d.r *= 1.25; dents.push(d); const E = 0.012;
    for (const k of skins) {
      if (k.name.startsWith('Mirror') && part[k.name].userData.gone) continue; let hit = false; const n = k.base.length / 3, hurt = k.mesh.geometry.attributes.hurt; // двери и капот считаются в закрытом положении
      for (let i = 0; i < n; i++) {
        const j = i * 3; A.set(k.base[j] + k.off[j] + k.at.x, k.base[j + 1] + k.off[j + 1] + k.at.y, k.base[j + 2] + k.off[j + 2] + k.at.z); if (Math.abs(A.x - at.x) > d.r || Math.abs(A.z - at.z) > d.r) continue; field(A, d, D); if (D.lengthSq() < 1e-8) continue; hit = true;
        Nn.set(k.bentN[j], k.bentN[j + 1], k.bentN[j + 2]); T1.set(Math.abs(Nn.x) > 0.6 ? 0 : 1, Math.abs(Nn.x) > 0.6 ? 1 : 0, 0).cross(Nn).normalize(); T2.crossVectors(Nn, T1); const x0 = D.x, y0 = D.y, z0 = D.z;
        field(Bv.copy(A).addScaledVector(T1, E), d, D); T1.multiplyScalar(E).add(D); T1.x -= x0; T1.y -= y0; T1.z -= z0; const ta = T1.x, tb = T1.y, tc = T1.z; field(Bv.copy(A).addScaledVector(T2, E), d, D); T2.multiplyScalar(E).add(D); T2.x -= x0; T2.y -= y0; T2.z -= z0; Bv.set(ta, tb, tc).cross(T2).normalize(); if (Bv.dot(Nn) > -0.2) { k.bentN[j] = Bv.x; k.bentN[j + 1] = Bv.y; k.bentN[j + 2] = Bv.z; }
        let ox = k.off[j] + x0 * k.soft, oy = k.off[j + 1] + y0 * k.soft, oz = k.off[j + 2] + z0 * k.soft; const L = Math.hypot(ox, oy, oz), cap = 0.46; if (L > cap) { ox *= cap / L; oy *= cap / L; oz *= cap / L; } k.off[j] = ox; k.off[j + 1] = oy; k.off[j + 2] = oz; if (hurt) hurt.array[i] = Math.min(1, hurt.array[i] + Math.hypot(x0, y0, z0) * 0.95);
      }
      if (hit) { k.touched = true; apply(k, 1); if (hurt) { k.hurt0 = hurt.array.slice(); hurt.needsUpdate = true; } }
    }
  }
  function apply(k, amount) { const P = k.mesh.geometry.attributes.position, N = k.mesh.geometry.attributes.normal; for (let i = 0; i < k.base.length; i++) { P.array[i] = k.base[i] + k.off[i] * amount; N.array[i] = k.baseN[i] + (k.bentN[i] - k.baseN[i]) * amount; } P.needsUpdate = N.needsUpdate = true; const h = k.mesh.geometry.attributes.hurt; if (h && k.hurt0) { for (let i = 0; i < h.count; i++) h.array[i] = k.hurt0[i] * amount; h.needsUpdate = true; } }

  const toWorld = (p, o = new THREE.Vector3()) => sprung.localToWorld(o.copy(p));
  function breakGlass(name, at, hard) {
    const g = glass[name]; if (!g || g.state === 2) return; const u = g.mesh.material.userData.u; u.uAt.value.copy(at).sub(g.at); // лобовое — триплекс: трескается, но держится
    if (name === 'GlassWindshield' ? hard < 15 || g.state < 1 : hard < 5) { g.state = Math.max(g.state, 1); u.uCrack.value = Math.max(u.uCrack.value, name === 'GlassWindshield' ? 0.3 + hard * 0.07 : 0.7); effects.sound('crack', 0.6); if (name !== 'GlassWindshield' || hard < 15) return; }
    if (name === 'GlassWindshield') { u.uCrack.value = 2.4; return; } g.state = 2; g.mesh.visible = false; const c = new THREE.Vector3(); g.mesh.geometry.computeBoundingBox(); const bb = g.mesh.geometry.boundingBox;
    const n = low ? 40 : 110, pts = []; const P = g.mesh.geometry.attributes.position; for (let i = 0; i < n; i++) { c.fromBufferAttribute(P, Math.floor(Math.random() * P.count)); pts.push(g.mesh.localToWorld(c.clone())); } effects.shards(pts, new THREE.Vector3(body.velocity.x, body.velocity.y, body.velocity.z), bb); effects.sound('glass', 1);
  }
  function hit(worldPoint, worldNormal, speed) { // normal — внутрь машины
    group.updateMatrixWorld(true); const at = sprung.worldToLocal(worldPoint.clone()), dir = worldNormal.clone().transformDirection(new THREE.Matrix4().copy(sprung.matrixWorld).invert()); dir.y *= 0.4; dir.normalize(); at.x = clamp(at.x, -1.1, 1.1); at.z = clamp(at.z, -2.05, 2.33); at.y = clamp(at.y, 0.2, 1.1);
    if (speed < 1.8) { if (speed > 0.7) effects.sound('bump', speed / 4); return; } st.hits++; st.worst = Math.max(st.worst, speed); dent(at, dir, speed); effects.sound('crash', clamp(speed / 12, 0.2, 1)); effects.sparks(worldPoint, worldNormal, clamp(speed / 10, 0.2, 1));
    const front = at.z > 1.3, rear = at.z < -1.2, side = Math.abs(at.x) > 0.75 && Math.abs(dir.x) > 0.5, k = clamp((speed - 3) / 12, 0, 1);
    if (front && Math.abs(dir.z) > 0.4) { st.engine = Math.max(0, st.engine - k * 0.85); if (speed > 6) { st.coolant = Math.min(st.coolant, 1 - k); if (flaps.Hood.latched) { flaps.Hood.latched = false; flaps.Hood.loose = true; flaps.Hood.v = 1.2; } } if (speed > 5) lampsOut(at.x > 0 ? 1 : -1, true); if (speed > 6.5) breakGlass('GlassWindshield', new THREE.Vector3(clamp(at.x, -0.6, 0.6), 0.98, 0.75), speed); if (speed > 12) for (const s of 'LR') breakGlass('GlassDoor' + s, at, speed); }
    if (rear) { if (speed > 6 && flaps.Hatch.latched) { flaps.Hatch.latched = false; flaps.Hatch.loose = true; flaps.Hatch.v = 0.9; } if (speed > 5.5) { breakGlass('GlassHatch', new THREE.Vector3(at.x * 0.5, 1.06, -1.1), speed); lampsOut(1, false); } }
    if (side) { const s = at.x > 0 ? 'L' : 'R'; if (speed > 4 && at.z > -1 && at.z < 1) breakGlass('GlassDoor' + s, new THREE.Vector3(at.x, 1, at.z), speed); if (speed > 4.5) mirrorOff(s); if (speed > 6 && at.z < 0) breakGlass('GlassWindowsRearSides', at, speed); if (speed > 8 && flaps['Door' + s].latched && at.z > -1 && at.z < 1.1) { flaps['Door' + s].broken = true; } }
    if (front && Math.abs(at.x) > 0.8 && speed > 5) mirrorOff(at.x > 0 ? 'L' : 'R', speed > 11);
    for (const w of wheels) { const dx = -w.x - at.x, dz = -w.z - at.z, d = Math.hypot(dx, dz); if (d < 0.75 && speed > 4.5) { const q = k * (1 - d / 0.75); w.toe = clamp(w.toe + (w.left ? 1 : -1) * q * 0.22, -0.2, 0.2); w.camber = clamp(w.camber + q * 0.3, 0, 0.3); if (speed > 10 && !w.broken) { w.broken = true; effects.sound('bump', 1); } } }
    onHit?.(speed, front ? 'front' : rear ? 'rear' : side ? 'side' : 'other');
  }
  function mirrorOff(s, sure = true) { const g = part['Mirror' + s]; if (!sure || g.userData.gone) return; g.userData.gone = true; g.visible = false; const m = new THREE.Group(); g.children.forEach(c => { const k = new THREE.Mesh(c.geometry, c.material); k.position.set(-c.geometry.boundingSphere?.center.x || 0, -c.geometry.boundingSphere?.center.y || 0, -c.geometry.boundingSphere?.center.z || 0); k.castShadow = true; m.add(k); }); const c = new THREE.Vector3(s === 'L' ? 0.05 : -0.05, 0.44, -0.5); effects.debris(m, part['Door' + s].localToWorld(c), body.velocity, 0.12); }
  const dark = { front: false, rear: false }; function lampsOut(side, front) { dark[front ? 'front' : 'rear'] = true; const m = lamps[front ? 'Headlight' : 'Brakelight']; if (m) m.userData.dead = Math.min(1, (m.userData.dead || 0) + 0.7); }
  const hits = []; body.addEventListener('collide', e => { const c = e.contact, own = c.bi === body, v = Math.abs(c.getImpactVelocityAlongNormal()); if (v < 0.6) return; const p = own ? c.ri : c.rj, light = e.body.mass > 0 ? e.body.mass / (e.body.mass + 260) : 1; hits.push({ x: body.position.x + p.x, y: body.position.y + p.y, z: body.position.z + p.z, n: new THREE.Vector3(c.ni.x, c.ni.y, c.ni.z).multiplyScalar(own ? -1 : 1), v: v * light }); });

  // ---------- кадр ----------
  const alpha = { p: new THREE.Vector3(), q: new THREE.Quaternion() }, tone = new THREE.Vector3(), smokeAt = new THREE.Vector3(); let shake = 0, smokeT = 0, prevV = new THREE.Vector3(), acc = 0;
  function update(dt) {
    if (hits.length) { hits.sort((a, b) => b.v - a.v); const used = []; for (const h of hits) if (!used.some(u => Math.hypot(u.x - h.x, u.z - h.z) < 0.7) && used.length < 2) { used.push(h); tone.set(h.x, h.y, h.z); hit(tone, h.n, h.v); } hits.length = 0; }
    const q = body.quaternion; ax(0, -H0, 0, f); group.position.set(body.position.x + f.x, body.position.y + f.y, body.position.z + f.z); group.quaternion.set(q.x, q.y, q.z, q.w);
    shake += dt; const idle = st.on ? 0.0008 * (1 + 3 * (1 - st.engine)) : 0; sprung.position.y = Math.sin(shake * 74) * idle;
    for (const w of wheels) { const g = part['Wheel' + w.name], b = part['Brake' + w.name], a = axle[w.name], y = clamp(R - REST + (w.ground ? w.comp : 0.02) - (w.broken ? 0.06 : 0), 0.2, 0.62), turn = (w.front ? st.steer : 0) + w.toe; for (const o of [g, b]) { o.position.set(a.x, y, a.z); o.rotation.set(0, 0, 0); o.rotateY(turn); o.rotateZ((w.left ? 1 : -1) * w.camber); } g.rotateX(w.spin); }
    part.Steer.rotation.set(0, 0, 0); part.Steer.quaternion.setFromAxisAngle(part.Steer.userData.axis, st.steer * 5.2);
    acc = lerp(acc, (st.speed - (prevV.x || 0)) / Math.max(dt, 1e-3), 0.3); prevV.x = st.speed;
    for (const n in flaps) { const s = flaps[n], max = Math.abs(HINGE[n]); if (s.latched && s.want === 0 && s.a < 0.02) { s.a = s.broken ? 0.05 : 0; s.v = 0; } else { // незапертые болтаются на ходу
        const free = s.loose && s.want === 0; let force = free ? n === 'Hood' ? -6 + Math.max(0, st.speed) * 0.55 : n === 'Hatch' ? -5 : acc * 1.3 - 0.4 : (s.want * max - s.a) * 26; s.v += (force - s.v * (free ? 2.2 : 8.5)) * dt; s.a += s.v * dt; const lo = free ? n === 'Hood' ? 0.07 : 0.05 : 0; if (s.a < lo) { s.a = lo; if (s.v < -1.2 && s.want === 0) effects.sound('door', 0.7); s.v = free && n === 'Hood' ? Math.abs(s.v) * 0.3 : 0; if (!free && s.want === 0) s.latched = true; } if (s.a > max) { s.a = max; s.v *= -0.2; } }
      const keep = s.a; s.a = keep * Math.sign(HINGE[n]) * (n[0] === 'D' ? -1 : 1); setFlap(n); s.a = keep; }
    const L = lamps, on = st.on; if (L.Headlight) L.Headlight.emissiveIntensity = (on ? 7 : 0.4) * (1 - (L.Headlight.userData.dead || 0)); if (L.Brakelight) L.Brakelight.emissiveIntensity = (input.brake > 0.05 || input.hand > 0.1 ? 9 : on ? 1.6 : 0.15) * (1 - (L.Brakelight.userData.dead || 0)); if (L.Signallight) L.Signallight.emissiveIntensity = st.worst > 9 && Math.sin(performance.now() / 160) > 0 ? 8 : 0.1; if (L.Dashboard) L.Dashboard.emissiveIntensity = on ? 3 : 0;
    // после удара: пар из радиатора, дым, глохнет мотор
    if (st.on && st.coolant < 0.6) st.engine = Math.max(0, st.engine - dt * (0.6 - st.coolant) * 0.05); if (st.engine <= 0.03 && st.on) { st.on = false; effects.sound('stall', 1); }
    smokeT -= dt; const steam = st.coolant < 0.75 ? 1 - st.coolant : 0; if (steam && smokeT < 0 && !st.repairing) { smokeT = 0.09 / (steam + 0.2); smokeAt.set((Math.random() - 0.5) * 0.7, 0.72, 1.75); effects.smoke(toWorld(smokeAt), st.engine < 0.35 ? '#55534f' : '#dfe3e4', 0.5 + steam); }
    for (const w of wheels) if (w.slip > 0.35 && w.ground && Math.random() < w.slip * dt * 45) { smokeAt.set(axle[w.name].x, 0.08, axle[w.name].z); effects.smoke(model.localToWorld(smokeAt.clone()), '#c9c9c7', 0.5, 0.35); }
    const kmh = Math.abs(st.speed) * 3.6; st.km += Math.abs(st.speed) * dt / 1000; st.rpm = lerp(st.rpm, st.on ? 850 + (kmh % 48) / 48 * 4600 * clamp(kmh / 20, 0, 1) + input.gas * 1500 : 0, 0.15);
  }
  // ---------- ремонт: металл возвращается к заводской форме ----------
  function repair(k) { // k от 0 до 1
    st.repairing = k < 1 ? k : 0; const left = 1 - k; for (const s of skins) if (s.touched) apply(s, left); if (k < 1) return; for (const s of skins) if (s.touched) { s.off.fill(0); s.bentN.set(s.baseN); s.touched = false; s.hurt0 = null; const h = s.mesh.geometry.attributes.hurt; if (h) { h.array.fill(0); h.needsUpdate = true; } }
    dents.length = 0; for (const n in glass) { const g = glass[n]; g.state = 0; g.mesh.visible = true; g.mesh.material.userData.u.uCrack.value = 0; } for (const w of wheels) { w.toe = w.camber = 0; w.broken = false; } for (const s of 'LR') { part['Mirror' + s].visible = true; part['Mirror' + s].userData.gone = false; } for (const n in flaps) { flaps[n].broken = flaps[n].loose = false; }
    for (const n in lamps) lamps[n].userData.dead = 0; Object.assign(st, { engine: 1, coolant: 1, worst: 0, hits: 0 }); dark.front = dark.rear = false;
  }
  const report = () => { let max = 0; for (const k of skins) if (k.touched) for (let i = 0; i < k.off.length; i += 9) max = Math.max(max, Math.hypot(k.off[i], k.off[i + 1], k.off[i + 2])); return { dent: max, engine: st.engine, coolant: st.coolant, glass: Object.entries(glass).filter(([, g]) => g.state).map(([n, g]) => [n, g.state]), wheels: wheels.filter(w => w.toe || w.broken).map(w => w.name), mirrors: 'LR'.split('').filter(s => part['Mirror' + s].userData.gone), hood: flaps.Hood.latched, damaged: dents.length > 0 }; };
  const place = (x, z, yaw) => { body.position.set(x, height(x, z) + H0 + 0.01, z); body.quaternion.setFromAxisAngle(Y, yaw); body.velocity.setZero(); body.angularVelocity.setZero(); st.steer = 0; for (const w of wheels) { w.comp = REST; w.w = 0; } };
  const flap = (n, open) => { const s = flaps[n]; s.want = open ? 1 : 0; if (open) { s.latched = false; effects.sound('latch', 0.7); } };
  return { group, model, sprung, part, body, wheels, input, state: st, step, update, hit, repair, report, place, flap, flaps, glass, dents, paint, axle, lamps, toWorld, H0, tris: () => { let n = 0; group.traverse(o => { if (o.isMesh) n += o.geometry.index.count / 3; }); return n; } };
}
