// Лёгкие модели для браузера. node assets.mjs <godot/game> <куда> (пакеты @gltf-transform/core, functions, extensions, meshoptimizer)
import { NodeIO, Document } from '@gltf-transform/core'; import { ALL_EXTENSIONS, EXTMeshoptCompression, KHRMeshQuantization } from '@gltf-transform/extensions';
import { MeshoptEncoder, MeshoptDecoder, MeshoptSimplifier } from 'meshoptimizer'; import { quantize, reorder, dedup, prune, weld } from '@gltf-transform/functions';
await MeshoptEncoder.ready; await MeshoptDecoder.ready; await MeshoptSimplifier.ready;
const [G, O] = process.argv.slice(2), io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder });
const SEM = ['POSITION', 'NORMAL', 'TEXCOORD_0', 'COLOR_0', 'TEXCOORD_2', 'TEXCOORD_3'];
const get = (d, n) => { const r = []; for (const p of d.getRoot().listNodes().find(x => x.getName() === n).getMesh().listPrimitives()) r.push(p); return r; };
function grab(prims, off = [0, 0, 0], sem = SEM) { // несколько кусков -> один
  const V = Object.fromEntries(sem.map(s => [s, []])), I = []; let n = 0;
  for (const p of prims) { const c = p.getAttribute('POSITION').getCount(); for (const s of sem) { const a = p.getAttribute(s); for (let i = 0; i < c; i++) { const e = a ? a.getElement(i, []) : s === 'COLOR_0' ? [1, 1, 1, 1] : [0, 0]; if (s === 'POSITION') e.forEach((v, k) => e[k] = v + off[k]); V[s].push(...e); } } const ix = p.getIndices(); for (let i = 0; i < ix.getCount(); i++) I.push(ix.getScalar(i) + n); n += c; }
  return { V, I: new Uint32Array(I), n };
}
function thin(m, target, err) { const pos = new Float32Array(m.V.POSITION), uv = m.V.TEXCOORD_3, at = new Float32Array(m.n * 5); for (let i = 0; i < m.n; i++) { for (let k = 0; k < 3; k++) at[i * 5 + k] = m.V.NORMAL[i * 3 + k]; at[i * 5 + 3] = uv ? uv[i * 2] : 0; at[i * 5 + 4] = uv ? uv[i * 2 + 1] : 0; }
  let [ix, e] = MeshoptSimplifier.simplifyWithAttributes(m.I, pos, 3, at, 5, [.3, .3, .3, .5, 1], null, target * 3, err, []); if (ix.length > target * 3 * 1.25) [ix, e] = MeshoptSimplifier.simplifySloppy(m.I, pos, 3, null, target * 3, err * 3); return compact(m, ix); }
function whole(d, names) { const V = Object.fromEntries(SEM.map(s => [s, []])), I = []; let n = 0; for (const k of names) { const g = grab(get(d, k), d.getRoot().listNodes().find(x => x.getName() === k).getTranslation()); for (const s of SEM) for (const v of g.V[s]) V[s].push(v); for (const i of g.I) I.push(i + n); n += g.n; } return { V, I: new Uint32Array(I), n }; }
function fine(m, target, err) { // упрощение, при котором хром, краска и стекло не смешиваются
  const pos = new Float32Array(m.V.POSITION), W = 11, at = new Float32Array(m.n * W); for (let i = 0; i < m.n; i++) { for (let k = 0; k < 3; k++) { at[i * W + k] = m.V.NORMAL[i * 3 + k]; at[i * W + 3 + k] = m.V.COLOR_0[i * 4 + k]; } for (let k = 0; k < 2; k++) { at[i * W + 6 + k] = m.V.TEXCOORD_2[i * 2 + k]; at[i * W + 8 + k] = Math.min(1, m.V.TEXCOORD_3[i * 2 + k]); } at[i * W + 10] = m.V.TEXCOORD_0[i * 2] + m.V.TEXCOORD_0[i * 2 + 1]; }
  const [ix, e] = MeshoptSimplifier.simplifyWithAttributes(m.I, pos, 3, at, W, [.35, .35, .35, 1, 1, 1, 1.5, 1.5, 2, 2, .8], null, target * 3, err, []); console.log('  ', m.I.length / 3, '->', ix.length / 3, 'ошибка', e.toFixed(5)); return compact(m, ix); }
function compact(m, ix) { const map = new Int32Array(m.n).fill(-1); let n = 0; const V = Object.fromEntries(Object.keys(m.V).map(k => [k, []])), I = new Uint32Array(ix.length); ix.forEach((a, k) => { if (map[a] < 0) { map[a] = n++; for (const s in V) { const w = m.V[s].length / m.n; for (let q = 0; q < w; q++) V[s].push(m.V[s][a * w + q]); } } I[k] = map[a]; }); return { V, I, n }; }
async function out(file, list, q = {}) {
  const d = new Document(), b = d.createBuffer(), sc = d.createScene();
  for (const [name, m, pos] of list) { const p = d.createPrimitive().setIndices(d.createAccessor().setType('SCALAR').setArray(m.n < 65536 ? new Uint16Array(m.I) : m.I).setBuffer(b)); for (const s in m.V) { const w = m.V[s].length / m.n, col = s === 'COLOR_0', a = d.createAccessor().setType(w === 3 ? 'VEC3' : w === 4 ? 'VEC4' : 'VEC2').setBuffer(b); col ? a.setArray(new Uint8Array(m.V[s].map(v => Math.round(Math.min(1, v) * 255)))).setNormalized(true) : a.setArray(new Float32Array(m.V[s])); p.setAttribute(s, a); } const nd = d.createNode(name).setMesh(d.createMesh(name).addPrimitive(p)); if (pos) nd.setTranslation(pos); sc.addChild(nd); }
  await d.transform(weld(), reorder({ encoder: MeshoptEncoder }), quantize({ pattern: /^(POSITION|NORMAL|TEXCOORD_0)$/, quantizePosition: 14, quantizeNormal: 9, quantizeTexcoord: 13, ...q })); d.createExtension(EXTMeshoptCompression).setRequired(true).setEncoderOptions({ method: EXTMeshoptCompression.EncoderMethod.QUANTIZE });
  const g = await io.writeBinary(d); const fs = await import('node:fs'); fs.writeFileSync(file, g); console.log(file.split('/').pop(), (g.length / 1024 | 0) + ' КБ', list.map(([n, m]) => n + ' ' + m.I.length / 3).join(', '));
}
const only = process.argv[4];
for (const c of ['vaz2106', 'vaz2107', 'w124', 'w210', 'w212', 'sedan', 'hatch', 'suv', 'van', 'bus']) {
  if (only && only !== c) continue; const d = await io.read(`${G}/cars/${c}.glb`), wh = ['wheelFL', 'wheelFR', 'wheelRL', 'wheelRR'], nodes = d.getRoot().listNodes();
  let body = c === 'vaz2106' ? fine(whole(d, ['shell', 'hood', 'trunk', 'doorFL', 'doorFR', 'doorRL', 'doorRR', 'steer']), 46000, .012) : grab(get(d, 'shell')); const w = grab(get(d, 'wheelFR')), W = w.I.length / 3 > 2600 ? thin(w, 2000, .01) : w;
  const list = [['body', body], ['wheel', W]]; // колесо одно, ставится четыре раза
  const all = { V: Object.fromEntries(SEM.map(s => [s, []])), I: [], n: 0 }; const add = (m, off, flip) => { for (const s of SEM) for (let i = 0; i < m.V[s].length; i++) { const k = i % 3; all.V[s].push(s === 'POSITION' ? (flip && (k !== 1) ? -m.V[s][i] : m.V[s][i]) + off[k] : s === 'NORMAL' && flip && k !== 1 ? -m.V[s][i] : m.V[s][i]); } for (const i of m.I) all.I.push(i + all.n); all.n += m.n; };
  const lw = thin(W, 90, .08); const lb = thin(body, c === 'bus' ? 1500 : 2200, .02); add(lb, [0, 0, 0]); for (const n of wh) add(lw, nodes.find(x => x.getName() === n).getTranslation(), /L$/.test(n)); all.I = new Uint32Array(all.I); list.push(['low', all]); if (c === 'vaz2106') list.push(['mid', fine(body, 9000, .03)]);
  await out(`${O}/cars/${c}.glb`, list);
}
if (!only || only === 'trees') for (const t of ['chinar', 'chinar2', 'ash', 'poplar', 'pine', 'bush']) { const d = await io.read(`${G}/nature/${t}.glb`), S = ['POSITION', 'NORMAL', 'TEXCOORD_0']; await out(`${O}/trees/${t}.glb`, [['bark', grab(get(d, 'bark1'), [0, 0, 0], S)], ['leaf', grab(get(d, 'leaf1'), [0, 0, 0], S)]], { quantizePosition: 13, quantizeTexcoord: 14 }); }
