// Поверхности города вблизи: асфальт с зерном, трещинами, заплатами и следами шин, плитка, трава и земля;
// люки и ливневые решётки; живая трава вокруг игрока. Картинки — data/poly (откуда — data/poly/LICENSES.txt).
import * as THREE from 'three';
import { texture, createGrass, wind } from './poly/nature.js';

const NOISE = `
  float sh1(vec2 p){ p = fract(p * vec2(0.1031, 0.1130)); p += dot(p, p.yx + 33.33); return fract((p.x + p.y) * p.x); }
  float sn1(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(sh1(i), sh1(i + vec2(1, 0)), f.x), mix(sh1(i + vec2(0, 1)), sh1(i + vec2(1, 1)), f.x), f.y); }
  float sf1(vec2 p){ return sn1(p) * 0.55 + sn1(p * 2.3 + 7.1) * 0.3 + sn1(p * 5.1 + 3.7) * 0.15; }\n`;
const grey = new THREE.DataTexture(new Uint8Array([128, 128, 128, 255]), 1, 1); grey.needsUpdate = true;
const flat = new THREE.DataTexture(new Uint8Array([128, 128, 255, 255]), 1, 1); flat.needsUpdate = true;
const U = { sAsph: { value: grey }, sAsphN: { value: flat }, sLawn: { value: grey }, sDirt: { value: grey }, sPave: { value: grey }, sPaveN: { value: flat }, sOn: { value: 0 } };
const world = sh => { sh.vertexShader = 'varying vec3 vSw;\n' + sh.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\nvSw = (modelMatrix * vec4(position, 1.0)).xyz;'); };
const HEAD = 'varying vec3 vSw;\nuniform sampler2D sAsph, sAsphN, sLawn, sDirt, sPave, sPaveN; uniform float sOn;\n' + NOISE;
const BUMP = 'normal = normalize(normal + (viewMatrix * vec4(sBump.x, 0.0, sBump.y, 0.0)).xyz);';

export function roadDetail(m, wide) { // асфальт: мир в метрах, поэтому рисунок не тянется вместе с дорогой
  m.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, U); world(sh);
    sh.fragmentShader = HEAD + sh.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
      vec2 sBump = vec2(0.0); { float d = distance(cameraPosition, vSw), near = (1.0 - smoothstep(26.0, 95.0, d)) * sOn, mark = smoothstep(0.32, 0.5, diffuseColor.r);
        vec2 p = vSw.xz; vec3 a = texture2D(sAsph, p * 0.27).rgb; float grain = dot(a, vec3(0.333)) / 0.085;
        float wear = sf1(p * 0.11), patch1 = step(0.87, sh1(floor((p + vec2(sn1(p * 0.02) * 9.0, 0.0)) / vec2(5.2, 3.4)))) * step(0.42, sn1(p * 0.045 + 11.0));
        float far = mix(1.0, 1.02 + 0.3 * wear, sOn);
        float c1 = abs(sn1(p * 0.42 + sf1(p * 1.7) * 0.9) - 0.5), c2 = abs(sn1(p * 1.35 + sf1(p * 3.1) * 0.8 + 19.0) - 0.5), where1 = smoothstep(0.5, 0.62, sn1(p * 0.06 + 3.0)), where2 = smoothstep(0.62, 0.74, sn1(p * 0.085 + 31.0));
        float crack = max((1.0 - smoothstep(0.002, 0.009, c1)) * where1, (1.0 - smoothstep(0.003, 0.012, c2)) * where2) * near;
        ${wide ? `float ln = abs(fract((vMapUv.y * ${wide.toFixed(2)} - 0.3) / 3.5) - 0.5); float track = exp(-pow((ln - 0.24) * 11.0, 2.0)); far *= mix(1.0, 1.0 - 0.09 * track, sOn); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.055), exp(-pow(ln * 13.0, 2.0)) * 0.16 * sOn * (1.0 - mark));` : ''}
        diffuseColor.rgb *= far * mix(1.0, clamp(grain, 0.35, 1.9), near * (0.8 - 0.35 * mark)); diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * 0.8, patch1 * sOn * (1.0 - mark)); diffuseColor.rgb *= 1.0 - 0.6 * crack; diffuseColor.rgb *= 1.0 - mark * near * 0.35 * smoothstep(0.48, 0.7, sf1(p * 2.2));
        sBump = (texture2D(sAsphN, p * 0.27).rg - 0.5) * 1.1 * near; }`).replace('#include <normal_fragment_maps>', '#include <normal_fragment_maps>\n' + BUMP);
  };
  m.customProgramCacheKey = () => 'road-detail' + (wide || 0); return m;
}

export function groundDetail(m, water, walk) { // земля квартала: краска карты + настоящие рисунки травы, грунта и плитки вблизи
  m.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, U); world(sh); const v = c => `vec3(${c.r.toFixed(4)}, ${c.g.toFixed(4)}, ${c.b.toFixed(4)})`;
    sh.fragmentShader = HEAD + sh.fragmentShader.replace('#include <map_fragment>', `
      float gd = distance(cameraPosition, vSw), gnear = (1.0 - smoothstep(45.0, 170.0, gd)) * sOn; vec2 gp = vSw.xz, sBump = vec2(0.0);
      vec2 guv = clamp(vMapUv + (vec2(sf1(gp * 0.9), sf1(gp * 0.9 + 41.0)) - 0.5) * 0.0022 * gnear * sFine, vec2(0.0005), vec2(0.9995)); vec4 sampledDiffuseColor = texture2D(map, sFine > 0.5 ? guv : vMapUv); diffuseColor *= sampledDiffuseColor;
      float wm = 1.0 - smoothstep(0.03, 0.09, distance(diffuseColor.rgb, ${v(water)}));
      { vec3 b = diffuseColor.rgb; float green = smoothstep(0.015, 0.075, b.g - max(b.r, b.b)), pave = (1.0 - smoothstep(0.05, 0.13, distance(b / max(b.g, 0.01) * 0.5, ${v(walk)} / ${walk.g.toFixed(4)} * 0.5) + abs(b.g - ${walk.g.toFixed(4)}) * 0.75)) * (1.0 - green), big = sf1(gp * 0.05), mid = sf1(gp * 0.4);
        vec3 lawn = texture2D(sLawn, gp * 0.21).rgb, lawn2 = texture2D(sLawn, gp.yx * 0.071 + 0.3).rgb, dirt = texture2D(sDirt, gp * 0.24).rgb, tile = texture2D(sPave, gp * 0.62).rgb; tile = mix(vec3(dot(tile, vec3(0.333))), tile, 0.3);
        vec3 gcol = mix(lawn, lawn2, 0.45) * mix(vec3(1.75, 1.7, 1.2), vec3(2.2, 1.9, 1.15), big); gcol = mix(gcol, dirt * 1.05, smoothstep(0.62, 0.8, mid) * 0.55);
        vec3 dcol = b * clamp(dirt / 0.16, 0.45, 1.8) * (0.82 + 0.36 * big); dcol = mix(dcol, gcol, smoothstep(0.55, 0.72, sf1(gp * 0.17 + 9.0)) * 0.6);
        vec3 pcol = b * clamp(tile / 0.24, 0.6, 1.35) * (0.88 + 0.24 * mid);
        vec3 det = mix(dcol, pcol, pave); det = mix(det, gcol, green); float k = (1.0 - wm) * gnear; diffuseColor.rgb = mix(b * mix(1.0, 0.86 + 0.28 * big, (1.0 - wm) * sOn), det, k);
        sBump = (texture2D(sPaveN, gp * 0.62).rg - 0.5) * pave * k * 0.8 * (1.0 - smoothstep(12.0, 45.0, gd)); }`)
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 0.1, wm);').replace('#include <normal_fragment_maps>', '#include <normal_fragment_maps>\n' + BUMP);
    sh.uniforms.sFine = { value: m.userData.fine ? 1 : 0 }; sh.fragmentShader = 'uniform float sFine;\n' + sh.fragmentShader;
  };
  m.customProgramCacheKey = () => 'ground-detail'; return m;
}

export async function loadSurfaces() {
  const [a, an, l, d, p, pn] = await Promise.all([texture('asphalt.webp', true), texture('asphalt_n.webp'), texture('lawn.webp', true), texture('dirt.webp', true), texture('paving.webp', true), texture('paving_n.webp')]);
  Object.assign(U.sAsph, { value: a }); U.sAsphN.value = an; U.sLawn.value = l; U.sDirt.value = d; U.sPave.value = p; U.sPaveN.value = pn; U.sOn.value = 1;
}

// ---------- люки и ливневые решётки ----------
function ironTex() {
  const c = document.createElement('canvas'); c.width = 512; c.height = 256; const g = c.getContext('2d'); let r = 3; const rnd = () => (r = (r * 16807) % 2147483647) / 2147483647;
  g.translate(128, 128); g.fillStyle = '#3a3a3b'; g.beginPath(); for (let i = 0; i <= 40; i++) { const a = i / 40 * 6.283, q = 118 + rnd() * 9; g.lineTo(Math.cos(a) * q, Math.sin(a) * q); } g.fill(); // заделка вокруг
  g.fillStyle = '#57534d'; g.beginPath(); g.arc(0, 0, 104, 0, 7); g.fill(); g.lineWidth = 5; g.strokeStyle = '#1b1b1c'; g.beginPath(); g.arc(0, 0, 92, 0, 7); g.stroke();
  g.save(); g.beginPath(); g.arc(0, 0, 88, 0, 7); g.clip(); for (let i = -7; i < 8; i++) for (let j = -7; j < 8; j++) { const o = (i + j) % 2; g.fillStyle = o ? '#6a655e' : '#3f3c39'; g.fillRect(i * 14 - 5, j * 14 - 5, 10, 10); } g.restore(); g.strokeStyle = '#6d6860'; g.lineWidth = 4; g.beginPath(); g.arc(0, 0, 60, 0, 7); g.stroke();
  g.fillStyle = '#0d0d0e'; for (const s of [-1, 1]) g.fillRect(s * 70 - 8, -4, 16, 8); g.setTransform(1, 0, 0, 1, 256, 0);
  g.fillStyle = '#4a4946'; g.fillRect(8, 40, 240, 176); g.fillStyle = '#5f5b55'; g.fillRect(18, 50, 220, 156); g.fillStyle = '#0a0a0b'; for (let i = 0; i < 11; i++) for (const y of [58, 132]) g.fillRect(27 + i * 19, y, 10, 66);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
export function createIron({ MOBILE }) {
  const mat = new THREE.MeshStandardMaterial({ map: ironTex(), alphaTest: 0.4, roughness: 0.62, metalness: 0.35, polygonOffset: true, polygonOffsetFactor: -6, polygonOffsetUnits: -14 });
  const plane = (u, w, h) => { const g = new THREE.PlaneGeometry(w, h).rotateX(-Math.PI / 2), a = g.attributes.uv; for (let i = 0; i < 4; i++) a.setX(i, u + a.getX(i) * 0.5); return g; }, G = [plane(0, 0.78, 0.78), plane(0.5, 0.62, 0.42)];
  return (tile, group) => {
    const at = [[], []], M = new THREE.Matrix4(), q = new THREE.Quaternion(), n = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0), f = new THREE.Vector3(), r = new THREE.Vector3(), one = new THREE.Vector3(1, 1, 1);
    const onto = (x, z, hw, dx, dy, dz, y) => { f.set(dx, dy, dz).normalize(); r.crossVectors(f, up).normalize(); n.crossVectors(r, f); M.makeBasis(f, n, r); q.setFromRotationMatrix(M); return new THREE.Matrix4().compose(new THREE.Vector3(x, y + 0.006, z), q, one); };
    for (let cx = Math.ceil((tile.ox - 3) / 23) * 23 + 3; cx < tile.ox + 1000; cx += 23) for (let cz = Math.ceil((tile.oz + 5) / 23) * 23 - 5; cz < tile.oz + 1000; cz += 23) { // те же места, что чувствует подвеска
      let hit = null; for (const s of tile.roadGrid.get(Math.floor(cx / 16) + ',' + Math.floor(cz / 16)) || []) { if (s[8] > 4) continue; const dx = s[3] - s[0], dz = s[4] - s[1], l2 = dx * dx + dz * dz || 1, k = Math.max(0, Math.min(1, ((cx - s[0]) * dx + (cz - s[1]) * dz) / l2)), d = Math.hypot(s[0] + dx * k - cx, s[1] + dz * k - cz); if (d < s[6] - 0.7) { const y = s[2] + (s[5] - s[2]) * k; if (!hit || y > hit.y) hit = { y, dx, dy: s[5] - s[2], dz, s }; } }
      if (hit && !tile.ways.some(w => w.id === hit.s[9] && w.bridge)) at[0].push(onto(cx, cz, 0, hit.dx, hit.dy, hit.dz, hit.y));
    }
    for (const w of tile.ways) { if (w.bridge || w.code > 3) continue; let acc = 11; for (let i = 1; i < w.p.length; i++) { const [ax, az] = w.p[i - 1], dx = w.p[i][0] - ax, dz = w.p[i][1] - az, l = Math.hypot(dx, dz); while (acc < l) { const k = acc / l, y = w.ys[i - 1] + (w.ys[i] - w.ys[i - 1]) * k; for (const s of w.one ? [1] : [1, -1]) { const o = w.w / 2 - 0.32; at[1].push(onto(ax + dx * k - dz / l * o * s, az + dz * k + dx / l * o * s, 0, dx, w.ys[i] - w.ys[i - 1], dz, y)); } acc += 38; } acc -= l; } }
    at.forEach((l, i) => { if (!l.length) return; const m = new THREE.InstancedMesh(G[i], mat, l.length); l.forEach((x, j) => m.setMatrixAt(j, x)); m.receiveShadow = !MOBILE; group.add(m); });
  };
}

// ---------- трава вокруг игрока: где на карте зелёное и нет дороги ----------
export function createCityGrass({ scene, H, tiles, MOBILE, press }) {
  const N = 96, cell = 0.5, size = N * cell, data = new Uint16Array(N * N * 4), tex = new THREE.DataTexture(data, N, N, THREE.RGBAFormat, THREE.HalfFloatType), box = new THREE.Vector4(0, 0, size, 0), toH = THREE.DataUtils.toHalfFloat;
  tex.magFilter = tex.minFilter = THREE.LinearFilter; let bx = 1e9, bz = 1e9; const grass = createGrass({ scene, lawns: [], mask: { tex, box }, count: MOBILE ? 5200 : 15000, radius: MOBILE ? 13 : 19, press });
  const green = t => { if (t.green) return t.green; const c = t.near?.map?.image; if (!c?.getContext) return null; const S = c.width, d = c.getContext('2d').getImageData(0, 0, S, S).data, g = new Uint8Array(S * S); for (let i = 0; i < g.length; i++) { const r = d[i * 4], q = d[i * 4 + 1], b = d[i * 4 + 2]; g[i] = q - Math.max(r, b) > 9 ? 1 : 0; } t.greenS = S; return t.green = g; };
  function fill(x, z) {
    bx = x; bz = z; const x0 = x - size / 2, z0 = z - size / 2, base = H(x, z); box.set(x0, z0, size, base);
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const wx = x0 + (i + 0.5) * cell, wz = z0 + (j + 0.5) * cell, t = tiles.at(wx, wz); let on = 0;
      if (t && t.state === 2) { const g = green(t), S = t.greenS; if (g && g[Math.min(S - 1, Math.floor((wz - t.oz) / 1000 * S)) * S + Math.min(S - 1, Math.floor((wx - t.ox) / 1000 * S))]) { on = 1; for (const s of t.roadGrid.get(Math.floor(wx / 16) + ',' + Math.floor(wz / 16)) || []) { if (s[8] > 5) continue; const dx = s[3] - s[0], dz = s[4] - s[1], k = Math.max(0, Math.min(1, ((wx - s[0]) * dx + (wz - s[1]) * dz) / (dx * dx + dz * dz || 1))); if (Math.hypot(s[0] + dx * k - wx, s[1] + dz * k - wz) < s[6] + (s[10] ? 4.1 : 0.7)) { on = 0; break; } } } }
      const o = (j * N + i) * 4; data[o] = toH(on); data[o + 1] = toH(H(wx, wz) - base); data[o + 2] = 0; data[o + 3] = toH(1);
    }
    tex.needsUpdate = true;
  }
  return { mesh: grass.mesh, update(cam, show) { grass.mesh.visible = show; if (!show) return; if (Math.hypot(cam.x - bx, cam.z - bz) > 4) fill(cam.x, cam.z); grass.update(cam); }, reset() { bx = 1e9; } };
}
export { wind };
