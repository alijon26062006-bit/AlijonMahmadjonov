// Неподвижный лист с ценой и дрожащая рука: сколько секунд до ответа. node still.js набор модели [от до]
import { readFileSync } from 'node:fs'
import { Engine, type Run } from '../src/vision/engine'
import { type Img, resample } from '../src/vision/image'
const ort = await import('onnxruntime-web/wasm'); ort.env.wasm.numThreads = 1
const [data, models, from = '0', to = '99'] = process.argv.slice(2)
const F = { tag: 'tag_detector.onnx', text: 'text_detector.onnx', rec: 'text_reader.onnx', price: 'price_reader.onnx', hand: 'hand_reader.onnx' } as const, S: any = {}
for (const k of Object.keys(F) as (keyof typeof F)[]) S[k] = await ort.InferenceSession.create(readFileSync(`${models}/${F[k]}`), { executionProviders: ['wasm'], graphOptimizationLevel: 'all' })
const run: Run = async (n, x, dims) => { const r = await S[n].run({ x: new ort.Tensor('float32', x, dims) }), o = r[S[n].outputNames[0]]; return { data: o.data as Float32Array, dims: o.dims } }
const chars = ['', ...JSON.parse(readFileSync(`${models}/chars.json`, 'utf8')), ' ']
const meta = JSON.parse(readFileSync(data + '.json', 'utf8')), bin = readFileSync(data + '.bin')
const load = (m: any): Img => ({ data: new Uint8ClampedArray(bin.buffer, bin.byteOffset + m.o, m.w * m.h * 4), w: m.w, h: m.h })
if (process.env.SEQ) {                      // листки по очереди кладут на одно место перед неподвижной камерой, на каждый T мс
  const T = +(process.env.T ?? 5000), order = process.env.SEQ.split(',').map(Number), e = new Engine(run, chars, { currency: 'KZT', maxPrice: 1e9, rescan: false, strict: false }, true), t0 = performance.now()
  for (let now = 0, last = 0; now < T * order.length;) {
    const m = meta[order[Math.floor(now / T)]], im = load(m), w = 662, h = 1178, k = Math.min(m.w / 720, m.h / 1280), X = m.w - 720 * k + 28 * k * (1 + 0.5 * Math.sin(now / 330)), Y = 50 * k * (1 + 0.4 * Math.sin(now / 410 + 1))
    const r = await e.step({ w, h, part: (b, W, H) => resample(im, { x: b.x * k + X / 2, y: b.y * k + Y, w: b.w * k, h: b.h * k }, W, H) }, t0 + now, 1)
    for (const x of r.events) { e.rememberAsked(x); console.log((now / 1000).toFixed(1), 'лежит', m.p, '|', x.kind, x.value === null ? '?' : x.value / 100, x.id, x.reasons[0] ?? '') }
    if (process.env.DBG) for (const t of (e as any).tracker.tracks) console.log((now / 1000).toFixed(1), m.p, t.id, t.data.note, t.data.state, t.data.value, t.data.reads.map((x: any) => x.value / 100 + x.level[0]).join(' '), JSON.stringify(Object.values(t.box).map((v: any) => Math.round(v))))
    last = now; while ((now = performance.now() - t0) < last + 33) await new Promise(f => setTimeout(f, 5))
  }
  process.exit()
}
for (let i = +from; i < Math.min(+to, meta.length); i++) {
  const m = meta[i], im: Img = { data: new Uint8ClampedArray(bin.buffer, bin.byteOffset + m.o, m.w * m.h * 4), w: m.w, h: m.h }
  const e = new Engine(run, chars, { currency: 'KZT', maxPrice: 1e9, rescan: false, strict: false }, true), ev: string[] = []
  const w = Math.round(m.w * 0.92), h = Math.round(m.h * 0.92), t0 = performance.now(); let now = 0, last = 0, boxes = 0, n = 0
  while (now < +(process.env.T ?? 6000)) {
    const away = process.env.BACK && now > 4000 && now < 7000 ? Math.min(1, (now - 4000) / 500, (7000 - now) / 500) * m.h : 0          // листок уводят из кадра и возвращают
    const X = m.w * 0.04 * (1 + 0.5 * Math.sin(now / 330)), Y = m.h * 0.04 * (1 + 0.4 * Math.sin(now / 410 + 1))
    const r = await e.step({ w, h, part: (b, W, H) => resample(im, { x: b.x + X, y: b.y + Y + away, w: b.w, h: b.h }, W, H) }, t0 + now, 1)
    for (const x of r.events) { e.rememberAsked(x); ev.push(`${x.kind} ${x.value === null ? '?' : x.value / 100} на ${(now / 1000).toFixed(1)} c${x.reasons.length ? ` (${x.reasons[0]})` : ''}`) }
    boxes += r.tags.length; n++; last = now; while ((now = performance.now() - t0) < last + 33) await new Promise(f => setTimeout(f, 5))
  }
  if (process.env.DBG) for (const t of (e as any).tracker.tracks) console.log('   ', t.data.lastSharp.toFixed(2), t.speed.toFixed(2), t.hits, JSON.stringify(t.box), t.data.state, t.data.reads.map((x: any) => [x.text, x.value, x.level, x.confidence]))
  console.log(`${m.k} ${m.p}: кадров ${n} | ${ev.join('; ') || 'НИЧЕГО'} | рамок ${(boxes / n).toFixed(1)}`)
}
