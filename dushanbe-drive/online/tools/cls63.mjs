// Перенос оригинальных CLS63_LOD{0,1,2}.glb и textures/ из Blender в формат CarView.
// node tools/cls63.mjs <каталог экспорта> web   (зависимости такие же, как у car.mjs)
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { NodeIO, Document } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshoptCompression } from '@gltf-transform/extensions';
import { reorder, quantize } from '@gltf-transform/functions';
import { MeshoptEncoder, MeshoptDecoder } from 'meshoptimizer';
import sharp from 'sharp';

const [, , dir, web = 'web'] = process.argv;
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({
  'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder
});
await Promise.all([MeshoptEncoder.ready, MeshoptDecoder.ready]);
const d = new Document(), buf = d.createBuffer(), scene = d.createScene(), mat = d.createMaterial('car');
d.getRoot().getAsset().extras = { polished: true };
const parts = new Map();

// Левая половина атласа занимает 2x2 повтора сетки, справа протектор и кожа.
// Остальные поверхности читают белый пиксель с плоской нормалью.
const file = name => dir + '/textures/' + name + '.png';
const atlas = web + '/img/cars/cls63';
const blank = (background, width = 2048, height = 1024) => sharp({ create: { width, height, channels: 3, background } });
for (const normal of [false, true]) {
  const tile = await sharp(file(normal ? 'grille' : 'lattice')).resize(512, 512).png().toBuffer();
  const layers = [0, 512].flatMap(left => [0, 512].map(top => ({ input: tile, left, top })));
  if (normal) {
    const tyre = await sharp(file('tread')).resize(512, 256).png().toBuffer();
    for (let y = 0; y < 4; ++y) layers.push({ input: tyre, left: 1024, top: y * 256 });
    layers.push({ input: await sharp(file('leather')).resize(480, 960).png().toBuffer(), left: 1552, top: 0 });
  }
  await blank(normal ? '#8080ff' : '#ffffff').composite(layers).webp({ lossless: true }).toFile(atlas + (normal ? '_n' : '') + '.webp');
}
await blank('#00ffff', 4, 4).webp({ lossless: true }).toFile(atlas + '_r.webp');

function part(name, material, lod) {
  if (name === 'front_plate') return; // номера игрока ставит CarView
  if (name.startsWith('wheel_')) {
    if (lod) return lod === 1 && name === 'wheel_FR' ? 'wl' : null;
    return { wheel_FR: 'wheel', wheel_RR: 'wheelRear' }[name];
  }
  if (name === 'lens_front' && lod) return;
  if (lod) return lod === 1 ? 'mid' : 'low';
  if (name.startsWith('brake_')) {
    // Суппорты остаются на ступице. Диски и перфорация вращаются с колёсами.
    if (material === 'Optics') return name.replace('_', '');
    return { brake_FR: 'wheel', brake_RR: 'wheelRear' }[name];
  }
  if (name.startsWith('glass_')) return name.slice(6) + (material === 'Windows' ? 'g' : '');
  if (material === 'Windows') return 'glass';
  if (name === 'turn_L' || name === 'turn_R') return name === 'turn_L' ? 'dl' : 'dr';
  return ['dl', 'dr', 'rdl', 'rdr', 'hood', 'trunk', 'steer'].includes(name) ? name : 'body';
}
const base = { Silver: [1, 1, 1], Obsidian: [.006, .008, .012], Forged: [.057, .066, .078], Windows: [1, 1, 1] };
const byte = x => Math.round(Math.min(1, Math.max(0, x)) * 255);
for (let lod = 0; lod < 3; lod++) {
  const src = await io.read(dir + '/CLS63_LOD' + lod + '.glb');
  for (const node of src.getRoot().listNodes()) {
    const name = node.getName();
    // Поворот вокруг Y на 180°: перед автомобиля смотрит по -Z, водитель слева.
    assert.deepEqual(node.getRotation(), [0, 0, 0, 1]);
    assert.deepEqual(node.getScale(), [1, 1, 1]);
    for (const prim of node.getMesh().listPrimitives()) {
      const m = prim.getMaterial(), key = m.getName(), dest = part(name, key, lod);
      if (!dest) continue;
      if (!parts.has(dest)) parts.set(dest, { pos: [], nor: [], rgba: [], uv: [], rm: [], fx: [], ix: [] });
      const a = parts.get(dest), offset = a.pos.length / 3;
      const local = name.startsWith('wheel_') || (!lod && name.startsWith('brake_'));
      const [dx, dy, dz] = local ? [0, 0, 0] : node.getWorldTranslation();
      const P = prim.getAttribute('POSITION'), N = prim.getAttribute('NORMAL');
      const C = prim.getAttribute('COLOR_0'), T = prim.getAttribute('TEXCOORD_0');
      const color = base[key] || m.getBaseColorFactor();
      for (let i = 0; i < P.getCount(); i++) {
        const [x, y, z] = P.getElement(i, []), [nx, ny, nz] = N.getElement(i, []);
        const [u, v] = T.getElement(i, []);
        a.pos.push(-x - dx, y + dy, -z - dz);
        a.nor.push(-nx, ny, -nz);
        let [r, g, b] = key === 'Optics' ? C.getElement(i, []) : color;
        let light = 0, mask = key === 'Silver' || name === 'lens_front' ? 1 : 0;
        if (key === 'Optics') {
          if (name === 'light_front' && r > .4) light = r > .8 ? 1.2 : 1;
          if (name === 'light_rear') light = g > .25 ? 9 : 2;
          if (name.startsWith('turn_')) [r, g, b] = [.65, .19, .02];
          if (['interior', 'dl', 'dr', 'rdl', 'rdr'].includes(name)) light = 8;
        }
        if (key === 'Obsidian' && (name === 'grille' || name === 'air_intake')) {
          r = g = b = 1;
          a.uv.push((u + .5) / 4, (v + .5) / 2);
        } else if (key === 'Rubber' && name.startsWith('wheel_') && u > .04) {
          a.uv.push(.5 + u / 4, (v + 1.5) / 4);
        } else if (key === 'Nappa') {
          a.uv.push(.875 + u * .028, .42 + v * .085);
        } else a.uv.push(.93, .97);
        a.rgba.push(byte(r), byte(g), byte(b), 255);
        a.rm.push(key === 'Windows' ? .03 : m.getRoughnessFactor(), m.getMetallicFactor());
        a.fx.push(mask, light);
      }
      for (const j of prim.getIndices().getArray()) a.ix.push(offset + j);
    }
  }
}
const attr = (arr, type, normalized = false) => d.createAccessor().setBuffer(buf).setArray(arr).setType(type).setNormalized(normalized);
for (const [name, a] of parts) {
  assert(a.pos.length / 3 < 65535 && a.ix.every(i => i >= 0 && i < a.pos.length / 3));
  assert(a.uv.every(i => i >= 0 && i <= 1), name);
  const p = d.createPrimitive().setMaterial(mat).setIndices(attr(new Uint16Array(a.ix), 'SCALAR'));
  for (const [attrName, src, size] of [['POSITION', a.pos, 3], ['NORMAL', a.nor, 3],
    ['TEXCOORD_0', a.uv, 2], ['TEXCOORD_2', a.rm, 2], ['TEXCOORD_3', a.fx, 2]]) {
    p.setAttribute(attrName, attr(new Float32Array(src), 'VEC' + size));
  }
  p.setAttribute('COLOR_0', attr(new Uint8Array(a.rgba), 'VEC4', true));
  scene.addChild(d.createNode(name).setMesh(d.createMesh(name).addPrimitive(p)));
}
await d.transform(reorder({ encoder: MeshoptEncoder }), quantize({ pattern: /^(POSITION|NORMAL)$/, quantizePosition: 16, quantizeNormal: 12 }));
d.createExtension(EXTMeshoptCompression).setRequired(true).setEncoderOptions({ method: EXTMeshoptCompression.EncoderMethod.QUANTIZE });
const bin = await io.writeBinary(d);
const check = await io.readBinary(bin);
assert.equal(check.getRoot().listNodes().length, parts.size);
for (const node of check.getRoot().listNodes()) {
  const n = node.getMesh().listPrimitives()[0].getIndices().getCount();
  assert.equal(n, parts.get(node.getName()).ix.length);
  console.log(node.getName(), n / 3);
}
fs.writeFileSync(web + '/data/cars/cls63.glb', bin);
console.log(bin.byteLength, 'bytes');
