// Природа тестовой сцены: деревья Душанбе, розы, трава. Ветер, просвечивающие листья, три уровня подробности.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

export const wind = { t: { value: 0 }, power: { value: 1 } }; // общий ветер для листьев, травы и цветов
const D = 'data/poly/';
const image = (url, srgb, aniso = 8) => new Promise((ok, bad) => { const im = new Image(); im.onerror = () => bad(new Error(url)); im.onload = () => { const t = new THREE.Texture(im); t.wrapS = t.wrapT = THREE.RepeatWrapping; if (srgb) t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = aniso; t.needsUpdate = true; ok(t); }; im.src = D + url; });
export const texture = image;

const SWAY = `
  #ifdef USE_INSTANCING
    vec3 root = instanceMatrix[3].xyz;
  #else
    vec3 root = vec3(0.0);
  #endif
  float ph = root.x * 0.37 + root.z * 0.29, tall = position.y / uTall, gust = 0.55 + 0.45 * sin(uT * 0.7 + ph * 0.6) * sin(uT * 0.31 + ph);
  transformed.x += uWind * (pow(max(tall, 0.0), 1.8) * uTall * 0.014 * (gust + 0.5 * sin(uT * 1.7 + ph)) + sin(uT * 2.3 + position.z * 0.9 + position.y * 0.6 + ph) * 0.022 * tall * gust * length(position.xz));
  transformed.z += uWind * sin(uT * 1.9 + position.x * 0.8 + ph) * 0.02 * tall * gust * length(position.xz);
  #ifdef LEAFY
    transformed += normal * uWind * sin(uT * (5.0 + fract(position.x * 7.3) * 4.0) + position.y * 9.0 + position.x * 5.0) * 0.028 * (0.35 + gust);
  #endif`;
const sway = (sh, tall) => { sh.uniforms.uT = wind.t; sh.uniforms.uWind = wind.power; sh.uniforms.uTall = { value: tall }; sh.vertexShader = 'uniform float uT, uWind, uTall;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n' + SWAY); };

// Лист освещён мягко, а против солнца светится насквозь
const C = THREE.ShaderChunk;
const LEAF_LIGHT = C.lights_physical_pars_fragment.replace('vec3 irradiance = dotNL * directLight.color;', `vec3 irradiance = saturate(dot(geometryNormal, directLight.direction) * 0.62 + 0.38) * directLight.color * 0.92;
  irradiance += directLight.color * vec3(1.05, 1.2, 0.4) * pow(saturate(dot(-geometryViewDir, directLight.direction) * 0.6 + 0.4), 3.0) * 0.8;`).replace('directSpecular += irradiance *', 'directSpecular += dotNL * directLight.color *');
const LEAF_NORMAL = C.normal_fragment_begin.replace('gl_FrontFacing ? 1.0 : - 1.0', '1.0');
export function leafMaterial({ faded, ...o }, tall) {
  const m = new THREE.MeshStandardMaterial({ side: THREE.DoubleSide, vertexColors: true, roughness: 0.8, envMapIntensity: 0.5, alphaTest: 0.36, ...o }); m.defines = { ...m.defines, LEAFY: '' };
  m.onBeforeCompile = sh => { sway(sh, tall); sh.fragmentShader = sh.fragmentShader.replace('#include <lights_physical_pars_fragment>', LEAF_LIGHT).replace('#include <normal_fragment_begin>', LEAF_NORMAL)
    .replace('#include <map_fragment>', '#include <map_fragment>\n' + (faded ? 'diffuseColor.rgb /= max(sampledDiffuseColor.a, 0.06);' : '')).replace('#include <alphatest_fragment>', `{ vec2 px = fwidth(vMapUv) * 1024.0; diffuseColor.a *= 1.0 + 0.35 * clamp(log2(max(px.x, px.y)), 0.0, 4.0); }\n#include <alphatest_fragment>`); }; // вдали листва не редеет
  m.customProgramCacheKey = () => 'leaf' + tall + !!faded; return m;
}
export const barkMaterial = (map, normalMap, tall) => { const m = new THREE.MeshStandardMaterial({ map, normalMap, vertexColors: true, roughness: 0.93, normalScale: new THREE.Vector2(1.1, 1.1) }); m.onBeforeCompile = sh => sway(sh, tall); m.customProgramCacheKey = () => 'bark' + tall; return m; };
export const depthOf = (map, tall) => { const m = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking, map, alphaTest: map ? 0.4 : 0, side: THREE.DoubleSide }); if (map) m.defines = { LEAFY: '' }; m.onBeforeCompile = sh => sway(sh, tall); m.customProgramCacheKey = () => 'td' + tall + !!map; return m; };

export async function createTrees({ renderer, scene, spots, near = 34, far = 95, low = false }) {
  const kinds = [...new Set(spots.map(s => s.kind))], loader = new GLTFLoader();
  const [leaves, leavesN, pine] = await Promise.all([image('leaves.webp', true), low ? null : image('leaves_n.webp'), image('pine.webp', true)]), barks = {}, out = [];
  await Promise.all(kinds.map(async kind => {
    const g = await loader.parseAsync(await (await fetch(D + kind + '.glb')).arrayBuffer(), ''), info = g.parser.json.scenes[0].extras, geo = {}; g.scene.traverse(o => { if (o.isMesh) geo[o.name] = o.geometry; });
    const [bm, bn] = await (barks[info.bark] ??= Promise.all([image(`bark_${info.bark}.webp`, true), image(`bark_${info.bark}_n.webp`)])), map = info.cell === 4 ? pine : leaves;
    const bark = barkMaterial(bm, bn, info.height), leaf = leafMaterial({ map, normalMap: info.cell === 4 ? null : leavesN }, info.height), mine = spots.filter(s => s.kind === kind), n = mine.length;
    const imp = impostor(renderer, geo, bm, map, info), mesh = (gg, mat, depth, cast) => { const m = new THREE.InstancedMesh(gg, mat, n); m.count = 0; m.castShadow = cast; m.receiveShadow = true; m.customDepthMaterial = depth; m.frustumCulled = false; m.instanceMatrix.setUsage(THREE.DynamicDrawUsage); scene.add(m); return m; };
    const db = depthOf(null, info.height), dl = depthOf(map, info.height);
    const levels = [[mesh(geo.bark0, bark, db, true), mesh(geo.leaf0, leaf, dl, true)], [mesh(geo.bark1, bark, db, true), mesh(geo.leaf1, leaf, dl, true)], [mesh(imp.geo, imp.mat, depthOf(imp.map, info.height), true)]];
    const q = new THREE.Quaternion(), Y = new THREE.Vector3(0, 1, 0); for (const s of mine) { s.m = new THREE.Matrix4().compose(new THREE.Vector3(s.x, (s.y || 0) - 0.03, s.z), q.setFromAxisAngle(Y, s.yaw), new THREE.Vector3().setScalar(s.k || 1)); s.lod = -1; s.trunk = info.trunk * (s.k || 1); s.tint = new THREE.Color().setHSL(0.24 + (s.hue || 0), 0.18, 0.86 + (s.light || 0)); }
    out.push({ mine, levels, info });
  }));
  let wait = 0; const nearAt = low ? 15 : near, farAt = low ? 34 : far;
  return {
    kinds: out,
    update(cam, dt, dir) { // dir — куда смотрит камера: деревья за спиной не рисуются
      if ((wait -= dt) > 0) return; wait = 0.12;
      for (const { mine, levels } of out) {
        let dirty = false; for (const s of mine) { const d = Math.hypot(s.x - cam.x, s.z - cam.z), a = nearAt, b = farAt, back = dir && d > 24 && (s.x - cam.x) * dir.x + (s.z - cam.z) * dir.z < -0.12 * d, l = back ? 3 : d < a - (s.lod === 0 ? 0 : 3) ? 0 : d < b - (s.lod === 1 ? 0 : 5) ? 1 : 2; if (l !== s.lod) { s.lod = l; dirty = true; } }
        if (!dirty) continue;
        levels.forEach((ms, l) => { const list = mine.filter(s => s.lod === l); for (const m of ms) { list.forEach((s, i) => { m.setMatrixAt(i, s.m); m.setColorAt(i, s.tint); }); m.count = list.length; m.instanceMatrix.needsUpdate = true; if (m.instanceColor) m.instanceColor.needsUpdate = true; } });
      }
    },
    levels: () => out.flatMap(k => k.mine.map(s => s.lod)),
  };
}

// дальний вид: дерево, снятое один раз с двух сторон на два скрещённых листа
export function impostor(renderer, geo, bark, map, info) {
  const S = 512, rt = new THREE.WebGLRenderTarget(S * 2, S, { generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, colorSpace: THREE.NoColorSpace }), sc = new THREE.Scene(), W = Math.max(info.crown[0] * 1.35, info.height * 0.3), cam = new THREE.OrthographicCamera(-W, W, info.height * 1.06, 0, 0.1, 200);
  const flat = (m, o) => new THREE.MeshBasicMaterial({ map: m, vertexColors: true, side: THREE.DoubleSide, ...o }); sc.add(new THREE.Mesh(geo.bark0, flat(bark)), new THREE.Mesh(geo.leaf0, flat(map, { alphaTest: 0.4 })));
  const was = [renderer.getRenderTarget(), renderer.autoClear, renderer.toneMapping, renderer.getClearAlpha(), renderer.getClearColor(new THREE.Color())]; renderer.toneMapping = THREE.NoToneMapping; renderer.setClearColor('#6f8f45', 0); renderer.setRenderTarget(rt); renderer.clear(); renderer.autoClear = false;
  for (const i of [0, 1]) { rt.viewport.set(i * S, 0, S, S); renderer.setRenderTarget(rt); cam.position.set(i ? 90 : 0, 0, i ? 0 : 90); cam.lookAt(0, 0, 0); cam.updateMatrixWorld(); renderer.render(sc, cam); }
  rt.viewport.set(0, 0, S * 2, S); renderer.setRenderTarget(was[0]); renderer.autoClear = was[1]; renderer.toneMapping = was[2]; renderer.setClearColor(was[4], was[3]);
  const P = [], N = [], U = [], C2 = [], I = []; for (const i of [0, 1]) { const b = P.length / 3; for (const [u, v] of [[0, 0], [1, 0], [1, 1], [0, 1]]) { const a = (u * 2 - 1) * W, y = v * info.height * 1.06; P.push(i ? 0 : a, y, i ? -a : 0); const n = new THREE.Vector3(i ? 0.4 : (u * 2 - 1), 0.35 + v * 0.7, i ? -(u * 2 - 1) : 0.4).normalize(); N.push(n.x, n.y, n.z); U.push((i + u) / 2, v); C2.push(1.1, 1.1, 1.1); } I.push(b, b + 1, b + 2, b, b + 2, b + 3); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('normal', new THREE.Float32BufferAttribute(N, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(U, 2)); g.setAttribute('color', new THREE.Float32BufferAttribute(C2, 3)); g.setIndex(I);
  return { geo: g, map: rt.texture, mat: leafMaterial({ map: rt.texture, roughness: 0.85, alphaTest: 0.3, faded: true }, info.height) };
}

// ---------- трава: пучки следуют за камерой, растут только на газонах, расступаются под ногами и колёсами ----------
export function createGrass({ scene, lawns, count, radius, press, mask }) {
  const blades = 7, P = [], K = [], I = [], r = (() => { let s = 7; return () => (s = (s * 16807) % 2147483647) / 2147483647; })();
  for (let b = 0; b < blades; b++) { const a = r() * 6.283, d = r() * 0.13, x = Math.cos(a) * d, z = Math.sin(a) * d, h = 0.75 + r() * 0.5, w = 0.007 + r() * 0.006, t = r() * 6.283, cx = Math.cos(t), cz = Math.sin(t), lean = 0.25 + r() * 0.55, o = P.length / 3;
    for (const [y, ww] of [[0, 1], [0.45, 0.85], [1, 0]]) for (const s of ww ? [-1, 1] : [0]) { P.push(x + cx * w * ww * s - cz * lean * y * y * 0.12, y * h, z + cz * w * ww * s + cx * lean * y * y * 0.12); K.push(y, r()); }
    I.push(o, o + 1, o + 3, o, o + 3, o + 2, o + 2, o + 3, o + 4); }
  const g = new THREE.InstancedBufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('kind', new THREE.Float32BufferAttribute(K, 2)); g.setIndex(I); g.instanceCount = count;
  const at = new Float32Array(count * 4); for (let i = 0; i < count; i++) at.set([r() * radius * 2, r() * radius * 2, r() * 6.283, r()], i * 4); g.setAttribute('at', new THREE.InstancedBufferAttribute(at, 4)); g.setAttribute('normal', new THREE.Float32BufferAttribute(P.map((_, i) => i % 3 === 1 ? 1 : 0), 3));
  const m = new THREE.MeshStandardMaterial({ side: THREE.DoubleSide, roughness: 0.7 }), u = { uC: { value: new THREE.Vector2() }, uP: { value: press }, ...(mask ? { uM: { value: mask.tex }, uB: { value: mask.box } } : { uL: { value: lawns.map(l => new THREE.Vector4(...l)) } }) }; // mask — карта травы города: где растёт и на какой высоте
  m.onBeforeCompile = sh => { Object.assign(sh.uniforms, u, { uT: wind.t, uWind: wind.power });
    sh.vertexShader = `uniform float uT, uWind; uniform vec2 uC; ${mask ? 'uniform sampler2D uM; uniform vec4 uB;' : `uniform vec4 uL[${lawns.length}];`} uniform vec3 uP[${press.length}]; attribute vec4 at; attribute vec2 kind; varying vec3 vG;
      float h2(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); } float vn(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(h2(i), h2(i + vec2(1, 0)), f.x), mix(h2(i + vec2(0, 1)), h2(i + vec2(1, 1)), f.x), f.y); }\n` + sh.vertexShader
      .replace('#include <begin_vertex>', `float S = ${(radius * 2).toFixed(1)}; vec2 w = mod(at.xy - uC, S) - S * 0.5 + uC; float on = 0.0, gy = 0.13; ${mask ? 'vec4 gm = texture2D(uM, (w - uB.xy) / uB.z); on = smoothstep(0.55, 0.9, gm.r); gy = uB.w + gm.g - 0.01;' : `for (int i = 0; i < ${lawns.length}; i++) { vec4 l = uL[i]; on = max(on, step(l.x + 0.08, w.x) * step(w.x, l.z - 0.08) * step(l.y + 0.08, w.y) * step(w.y, l.w - 0.08)); }`}
        float dist = length(w - cameraPosition.xz), patchy = vn(w * 0.45), hh = (0.07 + 0.1 * at.w + 0.07 * patchy) * on * (1.0 - smoothstep(S * 0.36, S * 0.5, dist)), c = cos(at.z), s = sin(at.z);
        vec3 transformed = vec3(position.x * c - position.z * s, position.y * hh, position.x * s + position.z * c); transformed.xz *= step(0.001, hh) * (0.8 + smoothstep(4.0, S * 0.45, dist) * 1.6);
        float bend = kind.x * kind.x * hh; transformed.xz += (vec2(0.9, 0.35) * (0.35 + sin(uT * 1.6 + w.x * 0.35 + w.y * 0.2) * 0.45) + vec2(sin(uT * 4.0 + at.z * 9.0), cos(uT * 3.4 + at.z * 7.0)) * 0.12) * bend * uWind;
        for (int i = 0; i < ${press.length}; i++) { vec2 d = w - uP[i].xy; float q = 1.0 - smoothstep(uP[i].z * 0.5, uP[i].z, length(d)); transformed.xz += normalize(d + 0.001) * q * kind.x * 0.12; transformed.y *= 1.0 - 0.72 * q; }
        transformed.x += w.x; transformed.z += w.y; transformed.y += gy;
        vG = mix(vec3(0.032, 0.062, 0.012), mix(vec3(0.12, 0.2, 0.035), vec3(0.24, 0.26, 0.075), patchy * 0.7 + kind.y * 0.25), kind.x);${mask ? ' if (at.w > 0.955 && patchy > 0.42) vG = mix(vG, at.w > 0.985 ? vec3(0.62, 0.05, 0.03) : at.w > 0.97 ? vec3(0.75, 0.55, 0.05) : vec3(0.7, 0.7, 0.66), smoothstep(0.62, 0.8, kind.x));' : ''}`);
    sh.fragmentShader = 'varying vec3 vG;\n' + sh.fragmentShader.replace('#include <color_fragment>', 'diffuseColor.rgb = vG;').replace('#include <lights_physical_pars_fragment>', LEAF_LIGHT).replace('#include <normal_fragment_begin>', LEAF_NORMAL); };
  const mesh = new THREE.Mesh(g, m); mesh.frustumCulled = false; mesh.receiveShadow = true; scene.add(mesh);
  return { mesh, update: cam => u.uC.value.set(cam.x, cam.z) };
}

// ---------- розы на кустах ----------
export function createRoses({ scene, bushes, per = 16 }) {
  // цветок: плотный бутон внутри, дальше ряды широких лепестков, наружные отогнуты; число, радиус у бутона, радиус у края, высота, отгиб
  const P = [], C3 = [], I = [], v = new THREE.Vector3(), n = new THREE.Vector3();
  [[3, 0.006, 0.0035, 0.036, 0], [3, 0.011, 0.0095, 0.036, 0.001], [4, 0.0165, 0.0175, 0.034, 0.003], [5, 0.022, 0.0265, 0.029, 0.007], [5, 0.027, 0.036, 0.02, 0.012]].forEach(([k, mid, rim, tall, curl], ring) => { for (let i = 0; i < k; i++) { const a = i / k * 6.283 + ring * 1.05, o = P.length / 3, half = Math.min(1.5, 3.1416 / k * 1.45), one = 0.92 + ((i * 7 + ring * 3) % 5) * 0.04;
    for (let y = 0; y <= 3; y++) for (let x = -2; x <= 2; x++) { const s = x / 2, t = [0, 0.38, 0.8, 1][y], w = s * half * (0.5 + 0.5 * Math.min(1, t * 1.7)) * (y === 3 ? 0.8 : 1), low = s * s * 0.16 * t, rr = (t < 0.4 ? 0.003 + (mid - 0.003) * (t / 0.38) : mid + (rim - mid) * ((t - 0.38) / 0.62) ** 1.4 + (y === 3 ? curl * 0.45 : 0)) * one + s * 0.0022 * t; P.push(Math.cos(a + w) * rr, (t - low) * tall * one - (y === 3 ? curl * 0.4 : 0), Math.sin(a + w) * rr); const c = (0.3 + 0.55 * t + (y === 3 ? 0.15 : 0)) * (0.62 + ring * 0.095) * (1 - 0.18 * s * s); C3.push(c, c, c); }
    for (let y = 0; y < 3; y++) for (let x = 0; x < 4; x++) { const q = o + y * 5 + x; I.push(q, q + 6, q + 1, q, q + 5, q + 6); } } });
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3)); g.setAttribute('color', new THREE.Float32BufferAttribute(C3, 3)); g.setIndex(I); g.computeVertexNormals();
  const cup = []; for (let i = 0; i < 5; i++) { const a = i * 1.2566, b = a + 0.62, c = a - 0.62, R = 0.0075; cup.push(0, -0.008, 0, Math.cos(b) * R, 0.001, Math.sin(b) * R, Math.cos(c) * R, 0.001, Math.sin(c) * R, Math.cos(c) * R, 0.001, Math.sin(c) * R, Math.cos(b) * R, 0.001, Math.sin(b) * R, Math.cos(a) * 0.026, -0.004, Math.sin(a) * 0.026); } for (let i = 0; i < 3; i++) { const a = i * 2.094, b = a + 2.094, R = 0.0022; cup.push(Math.cos(a) * R, -0.004, Math.sin(a) * R, Math.cos(b) * R, -0.004, Math.sin(b) * R, Math.cos(a) * R, -0.13, Math.sin(a) * R, Math.cos(b) * R, -0.004, Math.sin(b) * R, Math.cos(b) * R, -0.13, Math.sin(b) * R, Math.cos(a) * R, -0.13, Math.sin(a) * R); }
  const gc = new THREE.BufferGeometry(); gc.setAttribute('position', new THREE.Float32BufferAttribute(cup, 3)); gc.computeVertexNormals(); // чашечка и стебель
  const mat = new THREE.MeshStandardMaterial({ side: THREE.DoubleSide, vertexColors: true, roughness: 0.6 }), m = new THREE.InstancedMesh(g, mat, bushes.length * per), green = new THREE.MeshStandardMaterial({ side: THREE.DoubleSide, color: '#4c6b2c', roughness: 0.7 }), stems = new THREE.InstancedMesh(gc, green, bushes.length * per), tones = ['#c3122f', '#d2204a', '#e86a86', '#f3e3d2'], q = new THREE.Quaternion(), M = new THREE.Matrix4(); let i = 0;
  mat.onBeforeCompile = sh => { sh.uniforms.uT = wind.t; sh.uniforms.uWind = wind.power; sh.vertexShader = 'uniform float uT, uWind;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n transformed.x += uWind * sin(uT * 2.1 + instanceMatrix[3].x * 3.0) * 0.012;'); }; green.onBeforeCompile = mat.onBeforeCompile;
  bushes.forEach((b, bi) => { const tone = tones[bi % tones.length]; for (let k = 0; k < per; k++) { const h = Math.sin((bi * 97 + k) * 12.9898) * 43758.5453, u = h - Math.floor(h), h2 = Math.sin((bi * 31 + k) * 78.233) * 24634.6345, w = h2 - Math.floor(h2), a = u * 6.283, y = 0.25 + 0.72 * w, r = Math.sqrt(Math.max(0, 1 - (y - 0.25) ** 2)); v.set(b.x + Math.cos(a) * r * 0.5 * b.k, 0.1 + (0.3 + y * 0.72) * b.k, b.z + Math.sin(a) * r * 0.5 * b.k); q.setFromUnitVectors(new THREE.Vector3(0, 1, 0), n.set(Math.cos(a) * r, 0.75, Math.sin(a) * r).normalize()); m.setMatrixAt(i, M.compose(v, q, new THREE.Vector3().setScalar(1.15 + u * 0.55))); m.setColorAt(i++, new THREE.Color(tone).multiplyScalar(0.85 + w * 0.3)); } });
  stems.instanceMatrix.copy(m.instanceMatrix); m.castShadow = true; scene.add(m, stems); return m;
}
