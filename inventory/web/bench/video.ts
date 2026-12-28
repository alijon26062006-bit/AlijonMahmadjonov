// Прогон движка по кадрам ролика без браузера: видно каждое решение и его причину.
import { readFileSync } from 'node:fs'
import * as ort from 'onnxruntime-web/wasm'
import { Engine, type Frame, type Run } from '../src/vision/engine'
import { type Img, resample } from '../src/vision/image'
const [base, models, cur = 'KZT', stepMs = '400'] = process.argv.slice(2), meta = JSON.parse(readFileSync(base + '.json', 'utf8')), bin = readFileSync(base + '.bin')
ort.env.wasm.numThreads = 1
const S: any = {}, chars = ['', ...JSON.parse(readFileSync(`${models}/chars.json`, 'utf8')), ' ']
for (const [k, f] of Object.entries({ tag: 'tag_detector.onnx', text: 'text_detector.onnx', rec: 'text_reader.onnx', price: 'price_reader.onnx', hand: 'hand_reader.onnx' })) S[k] = await ort.InferenceSession.create(readFileSync(`${models}/${f}`), { executionProviders: ['wasm'] })
const run: Run = async (n, x, dims) => { const o = (await S[n].run({ x: new ort.Tensor('float32', x, dims) }))[S[n].outputNames[0]]; return { data: o.data as Float32Array, dims: o.dims } }
// время ролика задаём сами: на результат не влияет загрузка процессора
let clock = 0; (globalThis as any).performance.now = () => clock
const e = new Engine(run, chars, { currency: cur as any, maxPrice: 1e9, rescan: false, strict: false }, !process.env.OLD), out: any = { add: [], known: [], ask: [], help: [] }
const orig = (e as any).readImage.bind(e); (e as any).readImage = async function* (im: Img, m: number) { const r = yield* orig(im, m); if (process.env.V) console.log(`  t=${clock | 0} ${im.w}x${im.h}`, r.reading.value / 100, r.reading.level, r.reading.confidence, r.reading.reasons.join('; '), '|', r.reading.text.slice(0, 110)); return r }
const SZ = meta.w * meta.h * 4, slices = +(process.env.SLICES ?? 6)
const take = (r: any) => { for (const v of r.events) { out[v.kind].push(v.value / 100); if (process.env.V) console.log('ИТОГ', v.kind, v.value / 100, v.reasons.join('; ')) } }
for (let i = 0; i < meta.n; i++) {
  const t = i * 1000 / meta.fps; clock = t
  const im: Img = { data: new Uint8ClampedArray(bin.buffer, bin.byteOffset + i * SZ, SZ), w: meta.w, h: meta.h }, f: Frame = { w: im.w, h: im.h, part: (b, W, H) => resample(im, b, W, H) }
  take(await e.step(f, t, 1))
  for (let k = 1; k < slices; k++) { const ev: any[] = []; await (e as any).work(t, ev, 0); take({ events: ev }) }
}
for (let i = 0, r; i < 400; i++) { r = await e.idle(clock); take(r); clock += 20; if (!r.backlog) break }
const miss = [...meta.truth], bad: number[] = []
for (const v of out.add) { const i = miss.indexOf(v); if (i >= 0) miss.splice(i, 1); else bad.push(v) }
console.log(JSON.stringify({ ролик: base.split('/').pop(), всего: meta.truth.length, само_верно: out.add.length - bad.length, само_неверно_или_дважды: bad, повтор_замечен: out.known.length, спросил: [...out.help, ...out.ask], не_учтено_само: miss }))
