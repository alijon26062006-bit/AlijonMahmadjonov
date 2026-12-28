// Точность чтения на настоящих фото ценников тем же кодом и теми же моделями, что в телефоне.
import { readFileSync, writeFileSync } from 'node:fs'
import * as ort from 'onnxruntime-web/wasm'
import { Engine, type Run } from '../src/vision/engine'
const [data, models, from, to, out] = process.argv.slice(2)
ort.env.wasm.numThreads = 1
const S: any = {}, ms: any = { tag: [0, 0], text: [0, 0], rec: [0, 0], price: [0, 0] }
for (const [k, f] of Object.entries({ text: 'text_detector.onnx', rec: process.env.REC ?? 'text_reader.onnx', price: 'price_reader.onnx' })) S[k] = await ort.InferenceSession.create(readFileSync(f.startsWith('/') ? f : `${models}/${f}`), { executionProviders: ['wasm'] })
const run: Run = async (n, x, dims) => { const t = performance.now(), r = await S[n].run({ x: new ort.Tensor('float32', x, dims) }), o = r[S[n].outputNames[0]]; ms[n][0] += performance.now() - t; ms[n][1]++; return { data: o.data as Float32Array, dims: o.dims } }
const chars = ['', ...JSON.parse(readFileSync(process.env.CHARS ?? `${models}/chars.json`, 'utf8')), ' ']
const e = new Engine(run, chars, { currency: 'KZT', maxPrice: 1e9, rescan: false, strict: false })
const meta = JSON.parse(readFileSync(data + '.json', 'utf8')), bin = readFileSync(data + '.bin'), res: any[] = []
for (let i = +from; i < Math.min(+to, meta.length); i++) {
  const m = meta[i], g = e.readImage({ data: new Uint8ClampedArray(bin.buffer, bin.byteOffset + m.o, m.w * m.h * 4), w: m.w, h: m.h })
  let r = await g.next(); while (!r.done) r = await g.next()
  const v: any = r.value; res.push({ i, value: v.reading.value, level: v.reading.level, conf: v.reading.confidence, alts: v.reading.alternatives, text: v.reading.text, reasons: v.reading.reasons, lineH: v.lineH, prices: m.prices })
}
writeFileSync(out, JSON.stringify({ res, ms }))
