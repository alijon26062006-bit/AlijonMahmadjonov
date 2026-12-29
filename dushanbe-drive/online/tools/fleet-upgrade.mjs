// Rebuild from the original packed CarView assets (git 5011a845, web/data/cars).
// node tools/fleet-upgrade.mjs original/ staging/ [car ...]
// Uses @gltf-transform/{core,extensions,functions} and meshoptimizer as in cls63.mjs.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { Document, NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, EXTMeshoptCompression } from '@gltf-transform/extensions';
import { quantize, reorder } from '@gltf-transform/functions';
import { MeshoptDecoder, MeshoptEncoder } from 'meshoptimizer';
import { FLEET } from '../web/src/fleet.js';
import { body } from './fleet-body.mjs';
import { wheels } from './fleet-wheels.mjs';
import { optics } from './fleet-optics.mjs';

const [, , source, target, ...ids] = process.argv;
assert(source && target, 'Specify original and staging directories');
fs.mkdirSync(target, {recursive:true});
assert.notEqual(fs.realpathSync(source), fs.realpathSync(target));
await Promise.all([MeshoptDecoder.ready, MeshoptEncoder.ready]);
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({
  'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder
});
const channels = { pos:'POSITION', nor:'NORMAL', rgba:'COLOR_0', uv:'TEXCOORD_0', rm:'TEXCOORD_2', fx:'TEXCOORD_3' };
const garage = Object.keys(FLEET).filter(id => !['bus','amb','sedan','truck'].includes(id));

function decode(g) {
  const parts = {};
  for (const n of g.getRoot().listNodes()) {
    const [p] = n.getMesh().listPrimitives(), m = n.getWorldMatrix();
    assert.equal(n.getMesh().listPrimitives().length, 1);
    assert(n.getRotation()[3] === 1 && m[0] > 0 && Math.abs(m[0]-m[5]) < 1e-5 && Math.abs(m[0]-m[10]) < 1e-5);
    const part = parts[n.getName()] = {ix: Array.from(p.getIndices().getArray())};
    for (const [key, semantic] of Object.entries(channels)) {
      const a = p.getAttribute(semantic), v = [], q = part[key] = [];
      for (let i=0; i<a.getCount(); i++) q.push(...a.getElement(i,v));
    }
    // Units are metres in each articulated part's own reference frame.
    for (let j=0; j<part.pos.length; j++) part.pos[j] = part.pos[j]*m[5*(j%3)] + m[12+j%3];
  }
  return parts;
}

async function encode(parts, extras) {
  const d = new Document(), buf = d.createBuffer(), scene = d.createScene(), mat = d.createMaterial('car');
  d.getRoot().getAsset().extras = extras;
  const attr = (a, type) => d.createAccessor().setBuffer(buf).setArray(a).setType(type);
  for (const [name, part] of Object.entries(parts)) {
    const count = part.pos.length/3;
    assert(count && part.ix.length%3===0 && part.ix.every(i => Number.isInteger(i) && i>=0 && i<count), name);
    const Index = count < 65535 ? Uint16Array : Uint32Array;
    const p = d.createPrimitive().setMaterial(mat).setIndices(attr(new Index(part.ix), 'SCALAR'));
    for (const [k, semantic] of Object.entries(channels)) {
      const a = part[k], size = k==='rgba' ? 4 : k==='pos'||k==='nor' ? 3 : 2;
      assert(a.length===size*count && a.every(Number.isFinite), name+' '+k);
      const bytes = k==='rgba';
      const data = bytes ? Uint8Array.from(a, v => Math.round(255*Math.max(0,Math.min(1,v)))) : new Float32Array(a);
      p.setAttribute(semantic, attr(data, 'VEC'+size).setNormalized(bytes));
    }
    scene.addChild(d.createNode(name).setMesh(d.createMesh(name).addPrimitive(p)));
  }
  await d.transform(reorder({encoder:MeshoptEncoder}), quantize({
    pattern:/^(POSITION|NORMAL)$/, quantizePosition:16, quantizeNormal:12
  }));
  d.createExtension(EXTMeshoptCompression).setRequired(true).setEncoderOptions({
    method:EXTMeshoptCompression.EncoderMethod.QUANTIZE
  });
  const bin = await io.writeBinary(d);
  assert(bin.byteLength < 3000000);
  const check = (await io.readBinary(bin)).getRoot();
  assert.equal(check.listNodes().length, Object.keys(parts).length);
  assert.equal(check.getAsset().extras.finishVersion, 1);
  for (const node of check.listNodes()) {
    const p = node.getMesh().listPrimitives()[0];
    assert.equal(p.getIndices().getCount(), parts[node.getName()].ix.length);
    for (const ch of Object.values(channels)) assert(p.getAttribute(ch).getArray().every(Number.isFinite));
  }
  return bin;
}

for (const id of ids.length ? ids : garage) {
  assert(garage.includes(id), id);
  const g = await io.read(path.join(source, id+'.glb'));
  const extras = {...g.getRoot().getAsset().extras, polished:true};
  assert(!extras.finishVersion, id+' already processed');
  extras.finishVersion = 1;
  const parts = decode(g);
  const total = () => Object.values(parts).reduce((n,p)=>n+p.ix.length/3,0);
  const before = total();
  body(id,FLEET[id],parts,extras);
  optics(id,FLEET[id],parts);
  wheels(id,FLEET[id],parts);
  const bin = await encode(parts,extras);
  fs.writeFileSync(path.join(target,id+'.glb'),bin);
  console.log(id, bin.byteLength, 'bytes,', total()-before, 'added triangles across all nodes');
}
