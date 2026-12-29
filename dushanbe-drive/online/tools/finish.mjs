// node tools/finish.mjs SOURCE_CARS OUTPUT_CARS [SCENE.blend]
// Run once on the original online GLBs with Blender 4.3 and meshoptimizer 1.3.
// The custom UV2/UV3 channels carry material parameters and lamp IDs.
import { MeshoptDecoder, MeshoptEncoder } from 'meshoptimizer';
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync, mkdtempSync, mkdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const [, , source, target, scene] = process.argv;
if (!source || !target || resolve(source) === resolve(target)) throw Error('Use separate source and output folders');
const ext = 'EXT_meshopt_compression';
const models = ['w124','w212','w222','g463'];
const tools = fileURLToPath(new URL('.', import.meta.url));
const dir = mkdtempSync(join(tmpdir(), 'dd-finish-'));
const align = n => (n + 3) & ~3;
await Promise.all([MeshoptDecoder.ready, MeshoptEncoder.ready]);

function unpack(name) {
  const src = readFileSync(join(source, name + '.glb'));
  const end = 20 + src.readUInt32LE(12);
  const doc = JSON.parse(src.subarray(20,end));
  if (doc.asset.extras?.polished) throw Error('Already processed: ' + name);
  for (const [i, v] of doc.bufferViews.entries()) {
    const e = v.extensions[ext], data = Buffer.alloc(v.byteLength);
    const pos = end + 8 + e.byteOffset;
    MeshoptDecoder.decodeGltfBuffer(data,e.count,e.byteStride,src.subarray(pos,pos+e.byteLength),e.mode,e.filter);
    writeFileSync(join(dir,name+i+'.bin'), data);
  }
  writeFileSync(join(dir,name+'.json'), JSON.stringify(doc));
}

function pack(name) {
  const doc = JSON.parse(readFileSync(join(dir,name+'.json')));
  doc.asset.extras = { ...doc.asset.extras, polished: true };
  const chunks = [];
  let total = 0, offset = 0;
  for (const [i,v] of doc.bufferViews.entries()) {
    const e = v.extensions[ext], data = readFileSync(join(dir,name+i+'.bin'));
    const count = data.length / e.byteStride;
    const blob = MeshoptEncoder.encodeGltfBuffer(data,count,e.byteStride,e.mode);
    delete e.filter;
    Object.assign(e,{count,byteOffset:total,byteLength:blob.length});
    Object.assign(v,{byteOffset:offset,byteLength:data.length});
    offset += align(data.length);
    chunks.push(blob,Buffer.alloc(align(blob.length)-blob.length));
    total += align(blob.length);
  }
  doc.buffers[0].byteLength = total;
  doc.buffers[1].byteLength = offset;
  const json = Buffer.from(JSON.stringify(doc));
  const header = Buffer.alloc(20), bin = Buffer.alloc(8);
  header.write('glTF'); header.writeUInt32LE(2,4);
  header.writeUInt32LE(28 + align(json.length) + total,8);
  header.writeUInt32LE(align(json.length),12); header.write('JSON',16);
  bin.writeUInt32LE(total); bin.write('BIN\0',4);
  writeFileSync(join(target,name+'.glb'),Buffer.concat([header,json,Buffer.alloc(align(json.length)-json.length,32),bin,...chunks]));
}

try {
  models.forEach(unpack);
  execFileSync('blender',['-b','--factory-startup','--python-exit-code','1','-P',join(tools,'finish.py'),'--',dir,scene ? resolve(scene) : ''],{stdio:'inherit'});
  mkdirSync(target,{recursive:true});
  models.forEach(pack);
} finally {
  rmSync(dir,{recursive:true,force:true});
}
