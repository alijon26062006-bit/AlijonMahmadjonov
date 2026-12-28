// Чтение многих листков без камеры: по четыре чуть сдвинутых снимка на каждый. node votes.js набор модели куда
import { readFileSync, writeFileSync } from 'node:fs'
import { Engine, type Run } from '../src/vision/engine'
import { type Img, resample } from '../src/vision/image'
const ort = await import('onnxruntime-web/wasm'); ort.env.wasm.numThreads = 1
const [data, models, out] = process.argv.slice(2), F = { text: 'text_detector.onnx', rec: 'text_reader.onnx', price: 'price_reader.onnx', hand: 'hand_reader.onnx' } as const, S: any = {}
for (const k of Object.keys(F) as (keyof typeof F)[]) S[k] = await ort.InferenceSession.create(readFileSync(`${models}/${F[k]}`), { executionProviders: ['wasm'], graphOptimizationLevel: 'all' })
const run: Run = async (n, x, dims) => { const r = await S[n].run({ x: new ort.Tensor('float32', x, dims) }), o = r[S[n].outputNames[0]]; return { data: o.data as Float32Array, dims: o.dims } }
const chars = ['', ...JSON.parse(readFileSync(`${models}/chars.json`, 'utf8')), ' '], meta = JSON.parse(readFileSync(data + '.json', 'utf8')), bin = readFileSync(data + '.bin'), all: any[] = []
const e: any = new Engine(run, chars, { currency: 'KZT', maxPrice: 1e9, rescan: false, strict: false }, true)
for (const m of meta) {
  const im: Img = { data: new Uint8ClampedArray(bin.buffer, bin.byteOffset + m.o, m.w * m.h * 4), w: m.w, h: m.h }, w = Math.round(m.w * 0.92), h = Math.round(m.h * 0.92), reads: any[] = []
  for (let i = 0; i < 4; i++) {
    const X = m.w * 0.04 * (1 + 0.6 * Math.sin(i * 1.9)), Y = m.h * 0.04 * (1 + 0.6 * Math.sin(i * 2.7 + 1)), f = { w, h, part: (b: any, W: number, H: number) => resample(im, { x: b.x + X, y: b.y + Y, w: b.w, h: b.h }, W, H) }
    const b = (await e.findNotes(f, 1e7 * (all.length + 1) + i * 1000, [])).find((t: any) => t.note); if (!b) { reads.push(null); continue }
    const g = e.readNote(f.part(b, Math.round(b.w), Math.round(b.h))); let r = await g.next(); while (!r.done) r = await g.next()
    reads.push({ value: r.value.reading.value, level: r.value.reading.level, reasons: r.value.reading.reasons })
  }
  all.push({ k: m.k, p: m.p, reads })
}
writeFileSync(out, JSON.stringify(all))
const high = (x: any) => x.reads.filter((r: any) => r?.level === 'high' && !r.reasons.length), sure = all.filter(x => high(x).length > 1)
console.log(`листков ${all.length}, уверенно ${sure.length}, из них неверно ${sure.filter(x => high(x).some((r: any) => r.value !== x.p * 100)).length}`)
