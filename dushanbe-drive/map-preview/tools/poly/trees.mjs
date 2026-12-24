// Деревья из генератора ez-tree (MIT): три породы города, сосна и куст. На выходе *.glb: кора и листья, подробный и упрощённый вид (LOD).
// Запуск: node trees.mjs <файл ez-tree.es.js> <куда>   (рядом нужны three и @gltf-transform)
import fs from 'fs'; import path from 'path'; import { pathToFileURL } from 'url'; import { createRequire } from 'module';
const [ez, OUT] = process.argv.slice(2), req = createRequire(process.cwd() + '/x.js'); const load = m => import(pathToFileURL(req.resolve(m)));
const img = () => ({ addEventListener() {}, removeEventListener() {}, style: {} }); globalThis.document = { createElementNS: img, createElement: img }; globalThis.self = globalThis;
const THREE = await import(pathToFileURL(path.resolve('node_modules/three/build/three.module.js'))), { Tree } = await import(pathToFileURL(path.resolve(ez)));
const { Document, NodeIO } = await load('@gltf-transform/core'), { EXTMeshoptCompression, KHRMeshQuantization } = await load('@gltf-transform/extensions'), { quantize } = await load('@gltf-transform/functions');

const B = (levels, angle, children, force, gnarl, length, radius, start, taper, sections = [12, 8, 6, 4], segments = [12, 7, 5, 3]) => ({ levels, angle: { 1: angle[0], 2: angle[1], 3: angle[2] }, children: { 0: children[0], 1: children[1], 2: children[2] }, force: { direction: { x: 0, y: 1, z: 0 }, strength: force }, gnarliness: { ...gnarl }, length: { ...length }, radius: { ...radius }, sections: { ...sections }, segments: { ...segments }, start: { 1: start[0], 2: start[1], 3: start[2] }, taper: { ...taper }, twist: { 0: 0, 1: 0, 2: 0, 3: 0 } });
const leaf = (count, size, angle, start = 0, v = .45) => ({ type: 'ash', billboard: 'double', angle, count, start, size, sizeVariance: v, tint: 0xffffff, alphaTest: .5 });
// cell — клетка в leaves.webp; height — высота взрослого дерева, м
export const KINDS = {
  chinar: { cell: 0, bark: 'chinar', height: 16, seed: 36330, cut: 3, keep: .34, grow: 1.75, branch: B(3, [52, 58, 55], [7, 4, 3], .012, [.035, .16, .2, .12], [42, 27, 11, 5], [1.55, .66, .72, .7], [.34, .3, .1], [.55, .7, .7, .7]), leaves: leaf(12, 3.4, 52) },
  chinar2: { cell: 0, bark: 'chinar', height: 11, seed: 712, cut: 3, keep: .34, grow: 1.75, branch: B(3, [46, 60, 55], [6, 4, 3], .014, [.05, .2, .22, .12], [36, 24, 10, 5], [1.35, .66, .72, .7], [.3, .3, .1], [.55, .7, .7, .7]), leaves: leaf(12, 3.5, 52) },
  poplar: { cell: 1, bark: 'poplar', height: 21, seed: 18020, cut: 2, keep: .36, grow: 1.7, branch: B(2, [24, 28, 20], [34, 4, 0], .055, [.012, .05, .08, .1], [62, 15, 6, 2], [1.15, .32, .7, .7], [.1, .1, 0], [.86, .75, .7, .7], [16, 7, 5, 3], [10, 5, 3, 3]), leaves: leaf(12, 2.6, 28) },
  ash: { cell: 2, bark: 'ash', height: 10, seed: 5501, cut: 3, keep: .36, grow: 1.7, branch: B(3, [48, 62, 55], [6, 4, 3], .016, [.05, .17, .2, .1], [34, 23, 10, 5], [1.2, .62, .74, .7], [.32, .3, .1], [.6, .7, .7, .7]), leaves: leaf(10, 4.1, 50) },
  pine: { cell: 4, bark: 'pine', height: 12, type: 'evergreen', seed: 13977, cut: 9, keep: .4, grow: 1.6, branch: B(1, [96, 16, 60], [74, 3, 5], .004, [.02, .07, 0, 0], [50, 21, 10, 1], [1.05, .36, .7, .7], [.16, .14, .3], [.7, .7, .7, .7], [12, 8, 6, 4], [10, 5, 3, 3]), leaves: { ...leaf(20, 3.6, 42, .06, .3) } },
  bush: { cell: 3, bark: 'ash', height: 1.25, seed: 91, cut: 2, keep: .5, grow: 1.4, branch: B(2, [42, 45, 45], [9, 4, 0], .02, [.1, .2, .2, .1], [3.5, 11, 6, 2], [.35, .5, .7, .7], [.02, .2, 0], [.4, .7, .7, .7], [4, 6, 4, 3], [5, 4, 3, 3]), leaves: leaf(9, 2.7, 48, .1) },
};
const rnd = s => () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

for (const [name, k] of Object.entries(KINDS)) {
  const t = new Tree(); const marks = [], gb = t.generateBranch.bind(t); t.generateBranch = b => { const from = t.branches.indices.length; gb(b); marks.push([b.level, from, t.branches.indices.length]); };
  Object.assign(t.options, { seed: k.seed, type: k.type || 'deciduous', branch: k.branch, leaves: k.leaves }); t.options.bark.textureScale = { x: 1, y: 1 }; t.generate();
  const L = t.leaves, W = t.branches; let top = 0; for (let i = 1; i < L.verts.length; i += 3) top = Math.max(top, L.verts[i]); const s = k.height / top, n = L.verts.length / 12, c = new THREE.Vector3(), lo = new THREE.Vector3(1e9, 1e9, 1e9), hi = lo.clone().negate(), v = new THREE.Vector3();
  for (let i = 0; i < L.verts.length; i += 3) { v.fromArray(L.verts, i).multiplyScalar(s); lo.min(v); hi.max(v); } c.addVectors(lo, hi).multiplyScalar(.5); const R = hi.clone().sub(lo).multiplyScalar(.5);
  const leaves = (keep, grow) => { // нормали — как у округлой кроны, а внутри кроны темнее
    const r = rnd(5), P = [], N = [], U = [], C = [], I = []; const [cu, cv, cs] = k.cell === 4 ? [0, 0, 1] : [(k.cell % 2) / 2, 1 - ((k.cell >> 1) + 1) / 2, .5];
    for (let q = 0; q < n / 2; q++) { if (r() > keep) continue; for (const w of [0, 1]) { const o = (q * 2 + w) * 12, base = P.length / 3; if (o >= L.verts.length) break; const a = new THREE.Vector3((L.verts[o + 3] + L.verts[o + 6]) / 2, (L.verts[o + 4] + L.verts[o + 7]) / 2, (L.verts[o + 5] + L.verts[o + 8]) / 2);
      const fl = r() < .5, d = new THREE.Vector3(), nn = new THREE.Vector3().fromArray(L.normals, q * 2 * 12), shade = .82 + r() * .3;
      for (let j = 0; j < 4; j++) { v.fromArray(L.verts, o + j * 3).sub(a).multiplyScalar(grow).add(a).multiplyScalar(s); P.push(v.x, v.y, v.z); d.subVectors(v, c).divide(R); const out = Math.min(1, d.length()); d.y += .25; d.normalize().multiplyScalar(1.15).add(nn).normalize(); N.push(d.x, d.y, d.z); const ao = (.34 + .66 * out ** 1.7) * shade * (.86 + .14 * (v.y - lo.y) / (hi.y - lo.y)); C.push(ao, ao, ao); let u = L.uvs[(q * 2 + w) * 8 + j * 2]; if (fl) u = 1 - u; U.push(cu + u * cs, cv + L.uvs[(q * 2 + w) * 8 + j * 2 + 1] * cs); }
      I.push(base, base + 1, base + 2, base, base + 2, base + 3); } }
    return { P, N, U, C, I };
  };
  const bark = max => { const I = []; for (const [l, a, b] of marks) if (l < max) for (let i = a; i < b; i++) I.push(W.indices[i]); const map = new Map(), P = [], N = [], U = [], C = [], idx = []; const Rt = k.branch.radius[0] * s;
    for (const i of I) { if (!map.has(i)) { map.set(i, P.length / 3); v.fromArray(W.verts, i * 3).multiplyScalar(s); P.push(v.x, v.y, v.z); N.push(W.normals[i * 3], W.normals[i * 3 + 1], W.normals[i * 3 + 2]); const rad = Math.hypot(v.x, v.z), ao = rad < Rt * 1.6 ? 1 : .62 + .3 * Math.min(1, rad / R.x); U.push(W.uvs[i * 2] * (rad < Rt * 1.6 ? 1 : .5), rad < Rt * 1.6 ? v.y / (name.startsWith('chinar') ? 2.4 : 1.5) : W.uvs[i * 2 + 1] * .5); C.push(ao, ao, ao); } idx.push(map.get(i)); }
    return { P, N, U, C, I: idx }; };
  const doc = new Document(), buf = doc.createBuffer(), scene = doc.createScene(name).setExtras({ height: k.height, trunk: +(k.branch.radius[0] * s).toFixed(3), crown: [+R.x.toFixed(2), +lo.y.toFixed(2)], bark: k.bark, cell: k.cell }); const info = [];
  const put = (id, g) => { const acc = (a, ty, T = Float32Array) => doc.createAccessor().setArray(new T(a)).setType(ty).setBuffer(buf); info.push(id + ' ' + g.I.length / 3); scene.addChild(doc.createNode(id).setMesh(doc.createMesh(id).addPrimitive(doc.createPrimitive().setIndices(acc(g.I, 'SCALAR', g.P.length / 3 > 65535 ? Uint32Array : Uint16Array)).setAttribute('POSITION', acc(g.P, 'VEC3')).setAttribute('NORMAL', acc(g.N, 'VEC3')).setAttribute('TEXCOORD_0', acc(g.U, 'VEC2')).setAttribute('COLOR_0', acc(g.C, 'VEC3'))))); };
  put('bark0', bark(9)); put('leaf0', leaves(1, 1)); put('bark1', bark(k.cut)); put('leaf1', leaves(k.keep, k.grow));
  await doc.transform(quantize({ quantizePosition: 14, quantizeNormal: 8, quantizeTexcoord: 12, quantizeColor: 8, pattern: /^(?!POSITION).*$/ }));
  const io = new NodeIO().registerExtensions([KHRMeshQuantization]); fs.writeFileSync(`${OUT}/${name}.glb`, await io.writeBinary(doc)); console.log(name, info.join(', '), 'ствол', (k.branch.radius[0] * s).toFixed(2), 'крона', R.x.toFixed(1), 'низ', lo.y.toFixed(1), Math.round(fs.statSync(`${OUT}/${name}.glb`).size / 1024), 'КБ');
}
