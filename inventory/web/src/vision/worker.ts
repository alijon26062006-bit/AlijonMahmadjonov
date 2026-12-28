// Отдельный поток для зрения: интерфейс и видео не тормозят, пока модели думают.
import type * as Ort from 'onnxruntime-web/wasm'
import gpuWasm from 'onnxruntime-web/ort-wasm-simd-threaded.asyncify.wasm?url'
import cpuWasm from 'onnxruntime-web/ort-wasm-simd-threaded.wasm?url'
import { Engine, type Frame, type Run } from './engine'
import { type Box, type Img, resample } from './image'
import { unpack } from './memory'
import { ctc, priceInput } from './ocr'
import type { FromWorker, ToWorker } from './types'

const send = (m: FromWorker, tr: Transferable[] = []) => (self as unknown as Worker).postMessage(m, tr)
const FILES = { tag: 'tag_detector.onnx', text: 'text_detector.onnx', rec: 'text_reader.onnx', price: 'price_reader.onnx', hand: 'hand_reader.onnx' } as const
type Name = keyof typeof FILES
let engine: Engine | null = null

// Библиотека просит у браузера место сразу под 4 ГБ общей памяти, iPhone может в этом отказать. Модулю хватает намного меньше
const Memory = WebAssembly.Memory
WebAssembly.Memory = new Proxy(Memory, { construct: (T, [d]) => new T(d.shared && d.maximum > 16384 ? { ...d, maximum: 16384 } : d) })
let busy = false
let idleAsked = false

async function load(base: string): Promise<{ models: Record<Name, Uint8Array>; chars: string[] }> {
  const sizes: Record<string, number> = await (await fetch(base + 'sizes.json', { cache: 'no-cache' })).json()
  const names = (Object.keys(FILES) as Name[]).filter(n => n !== 'hand' || sizes[FILES.hand])         // без модели почерка остальное работает как прежде
  const total = names.reduce((s, n) => s + (sizes[FILES[n]] ?? 0), 0) || 1
  let got = 0
  const models = {} as Record<Name, Uint8Array>
  await Promise.all(names.map(async n => {
    const r = await fetch(base + FILES[n] + '?v=' + (sizes.version ?? 0))
    if (!r.ok || !r.body) throw new Error('модель ' + FILES[n] + ': ' + r.status)
    const parts: Uint8Array[] = [], rd = r.body.getReader()
    for (;;) { const { done, value } = await rd.read(); if (done) break; parts.push(value); got += value.length; send({ t: 'progress', value: Math.min(0.95, got / total) }) }
    const all = new Uint8Array(parts.reduce((s, p) => s + p.length, 0))
    let o = 0
    for (const p of parts) { all.set(p, o); o += p.length }
    models[n] = all
  }))
  return { models, chars: ['', ...(await (await fetch(base + 'chars.json')).json() as string[]), ' '] }
}

async function sessions(ort: typeof Ort, models: Record<Name, Uint8Array>, gpu: boolean): Promise<Run> {
  const s = {} as Record<Name, Ort.InferenceSession>
  for (const n of Object.keys(models) as Name[]) {
    // модели цен маленькие и рекуррентные, на видеокарте им нечего ускорять
    s[n] = await ort.InferenceSession.create(models[n], { executionProviders: gpu && n !== 'price' && n !== 'hand' ? ['webgpu', 'wasm'] : ['wasm'], graphOptimizationLevel: 'all' })
    delete (models as Partial<typeof models>)[n]                        // память на телефоне дорогая: копия больше не нужна
  }
  return async (n, x, dims) => {
    const r = await s[n].run({ x: new ort.Tensor('float32', x, dims) }), o = r[s[n].outputNames[0]]
    return { data: (await o.getData()) as Float32Array, dims: o.dims }
  }
}

// Готовый рисунок «1250», 132×48, 4 бита на точку, без пустых строк. Рисовать его шрифтом телефона нельзя: на iPhone цифры другой формы
const SAMPLE = '////////////////////////////////////z/3////////////////////////O7P///////////////////////////////////////////+9GRLT//////98lAABS/f///0xERERERESU/////wcAAGL+/////////////////////////////////////////xoAAKD//////wcAAAAAcP///wkAAAAAAABg////HQAAAACx////////////////////////////////////////TgAAAKD/////fwAAAAAAAPb//wgAAAAAAABg///fAgAAAAAQ/f////////////////////////////////////+fAQAAAKD/////CgAAMAIAAKD//wcAAAAAAABg//9PAAAgAgAA9P////////////////////////////////////8IAAACAKD/////AgBA/u8FADD//wcA0P////////8LADD93wMAsP////////////////////////////////////8HAOQGAKD////fAADh//8OAAD//wYA4P////////8FAND//wwAYP////////////////////////////////////8Hof8GAKD///+fAAD2//8vAAD9/wUA8P////////8BAPL//x8AEP////////////////////////////////////9n//8GAKD/////783+//8fAAD+/wQA8f///////98AAPX//08AAP7///////////////////////////////////////8GAKD///////////8MAAD//wMA8t+K2////78AAPf//28AAPv///////////////////////////////////////8GAKD///////////8EAFD//wIAwwMAAML//68AAPn//48AAPn///////////////////////////////////////8GAKD//////////28AAMD//wEAAAAAAAD3/58AAPr//58AAPj///////////////////////////////////////8GAKD//////////wYAAPf//wAAAAAAAACg/38AAPr//58AAPf///////////////////////////////////////8GAKD/////////XwAAQP///wAAAGE3AAAQ/n8AAPr//58AAPf///////////////////////////////////////8GAKD/////////BAAA8///7wAAcP//CQAA+n8AAPn//58AAPj///////////////////////////////////////8GAKD///////8uAABg/////7u7/P//XwAA948AAPn//48AAPj///////////////////////////////////////8GAKD//////98CAAD5////////////vwAA9J8AAPn//38AAPr///////////////////////////////////////8GAKD//////y0AAMH/////////////7wAA8b8AAPf//28AAPz///////////////////////////////////////8GAKD/////7wIAMP7/////////////3wAA8t8AAPb//08AAP7///////////////////////////////////////8GAKD/////TwAA4///////z6qJ/v//rwAA9f8BAPP//w8AIP////////////////////////////////////////8GAKD/////BwAg/v//////bwAA+P//TwAA9/8GAOD//wwAcP////////////////////////////////////////8GAKD////PAACg////////vwAAsP//CAAA/f8MAFD/7wIA0P////////////////////////////////////9HREQBACBERPRfAAAAAAAAAAD2/wEAAHM2AACA//9fAABiFgAA9P////////////////////////////////////8EAAAAAAAAAPBPAAAAAAAAAAD2/woAAAAAAADy///fAQAAAAAA/P////////////////////////////////////8EAAAAAAAAAPBPAAAAAAAAAAD2/68AAAAAAFD+////GwAAAACg//////////////////////////////////////8EAAAAAAAAAPBPAAAAAAAAAAD2//9+AQAAQfz/////7ycAADD8////////////////////////////////////////////////////////////////////7839///////////Ou/7/////////////////////', SAMPLE_TOP = 9
/** Проверка на известной картинке: если видеокарта считает неверно, переходим на процессор. */
async function selfTest(run: Run): Promise<number> {
  const ink = Uint8Array.from(atob(SAMPLE), c => c.charCodeAt(0)), data = new Uint8ClampedArray(132 * 48 * 4).fill(255)
  for (let i = 0; i < ink.length * 2; i++) data.fill((ink[i >> 1] >> (i & 1 ? 4 : 0) & 15) * 17, (SAMPLE_TOP * 132 + i) * 4, (SAMPLE_TOP * 132 + i) * 4 + 3)
  const { x, W } = priceInput({ data, w: 132, h: 48 }), o = await run('price', x, [1, 1, 48, W])
  const got = ctc(o.data, o.dims[1], o.dims[2], ['', ...'0123456789.₸₽~']).text
  if (got !== '1250') throw new Error('самопроверка чтения: ' + got)
  const t = performance.now(), d = await run('tag', new Float32Array(3 * 512 * 288).fill(128), [1, 3, 512, 288])
  for (let i = 0; i < 288 * 512 / 64; i++) if (!(d.data[i] >= 0 && d.data[i] < 0.5)) throw new Error('самопроверка поиска не прошла')
  return performance.now() - t
}

async function init(m: Extract<ToWorker, { t: 'init' }>) {
  if (m.gpu) {                                                        // до загрузки моделей: без видеокарты качать для неё нечего
    const ad = await (navigator as any).gpu?.requestAdapter()
    if (!ad || ad.info?.isFallbackAdapter || ad.isFallbackAdapter) throw new Error('нет видеокарты')
  }
  const { models, chars } = await load(m.base), notes = 'hand' in models      // после запуска models пустеет
  let run: Run, backend = 'wasm', info = ''
  if (m.gpu) {
    const ort = await import('onnxruntime-web/webgpu') as unknown as typeof Ort
    ort.env.wasm.numThreads = 1; ort.env.wasm.wasmPaths = { wasm: gpuWasm }
    run = await sessions(ort, models, true)
    await selfTest(run); const ms = await selfTest(run)
    if (ms >= 250) throw new Error(`видеокарта медленная, ${ms.toFixed(0)} мс`)
    backend = 'webgpu'; info = `${ms.toFixed(0)} мс`
  } else {
    const ort = await import('onnxruntime-web/wasm')
    ort.env.wasm.numThreads = m.threads; ort.env.wasm.wasmPaths = { wasm: cpuWasm }
    run = await sessions(ort, models, false)
    await selfTest(run)
    info = `${(await selfTest(run)).toFixed(0)} мс, потоков ${m.threads}`
  }
  engine = new Engine(run, chars, m.options, notes)
  for (const w of waiting.splice(0)) handle(w)                          // уже учтённые ценники приходят раньше, чем загрузятся модели
  send({ t: 'ready', backend, info })
}

// Кадр: вырезаем только нужные куски, целиком в память он не копируется
let canvas: OffscreenCanvas | null = null
function bitmapFrame(bm: ImageBitmap): Frame {
  canvas ??= new OffscreenCanvas(640, 640)
  const g = canvas.getContext('2d', { willReadFrequently: true, alpha: false })!
  return { w: bm.width, h: bm.height, part(b: Box, W: number, H: number) {
    if (canvas!.width < W || canvas!.height < H) { canvas!.width = Math.max(canvas!.width, W); canvas!.height = Math.max(canvas!.height, H) }
    g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'medium'
    g.fillStyle = '#808080'; g.fillRect(0, 0, W, H)
    g.drawImage(bm, b.x, b.y, b.w, b.h, 0, 0, W, H)
    return { data: g.getImageData(0, 0, W, H).data, w: W, h: H }
  } }
}

async function idle() {
  busy = true
  try { const result = await engine!.idle(performance.now()); for (const e of result.events) engine!.rememberAsked(e); send({ t: 'step', result }) } finally { busy = false }
}

self.onmessage = async (ev: MessageEvent<ToWorker>) => {
  const m = ev.data
  try {
    if (m.t === 'init') return await init(m)
    if (!engine) { if (m.t === 'frame') m.bitmap?.close(); else if (m.t !== 'idle') waiting.push(m); return }
    if (m.t === 'frame') {
      if (busy) { m.bitmap?.close(); return }
      busy = true
      try {
        const raw = m.raw as Img | undefined
        const f = m.bitmap ? bitmapFrame(m.bitmap) : { w: raw!.w, h: raw!.h, part: (b: Box, W: number, H: number) => resample(raw!, b, W, H) }
        const result = await engine.step(f, m.now, m.zoom)
        for (const e of result.events) engine.rememberAsked(e)
        send({ t: 'step', result })
      } finally { busy = false; m.bitmap?.close() }
    } else if (m.t === 'idle') { if (busy) idleAsked = true; else await idle()
    } else handle(m)
  } catch (e) { send({ t: 'error', message: String((e as Error)?.message ?? e), idle: m.t === 'idle' }) }
  // просьба дочитать пришла, пока шёл кадр: выполняем, даже если кадр не удался
  if (idleAsked && !busy && engine) { idleAsked = false; await idle().catch(e => send({ t: 'error', message: String(e?.message ?? e), idle: true })) }
}

const waiting: ToWorker[] = []
function handle(m: ToWorker) {
  if (!engine) return
  if (m.t === 'options') Object.assign(engine.opt, m.options)
  else if (m.t === 'known') { for (const k of m.items) { const look = unpack(k.look); if (look) engine.memory.add({ key: k.key, value: k.value, look }) } }
  else if (m.t === 'decide') { const event = engine.decide(m.key, m.value, m.state); if (m.state === 'retry') send({ t: 'event', event }) }
  else if (m.t === 'resolve') { const event = engine.resolve(m.key, m.value, m.confidence); send({ t: 'event', event }) }
  else if (m.t === 'hold') engine.hold(m.id)
  else if (m.t === 'release') engine.release(m.id)
  else if (m.t === 'manual') send({ t: 'event', event: engine.manual(m.id, m.value) })
  else if (m.t === 'forget') engine.forget(m.key)
}
