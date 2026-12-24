// Сжатие готовых моделей: npm i @gltf-transform/core @gltf-transform/extensions @gltf-transform/functions; node quantize.mjs ../../data/landmarks/*.glb
import { NodeIO } from '@gltf-transform/core'; import { ALL_EXTENSIONS } from '@gltf-transform/extensions'; import { weld, quantize, dedup, prune } from '@gltf-transform/functions'; import fs from 'fs';
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
for (const f of process.argv.slice(2)) { const a = fs.statSync(f).size, d = await io.read(f); await d.transform(dedup(), weld(), quantize({ quantizePosition: 14, quantizeNormal: 8, quantizeColor: 8 }), prune()); await io.write(f, d); console.log(f.split('/').pop(), a >> 10, '→', fs.statSync(f).size >> 10, 'КБ'); }
