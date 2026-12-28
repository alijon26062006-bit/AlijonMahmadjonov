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
const FILES = { tag: 'tag_detector.onnx', text: 'text_detector.onnx', rec: 'text_reader.onnx', price: 'price_reader.onnx' } as const
type Name = keyof typeof FILES
let engine: Engine | null = null
let busy = false
let idleAsked = false

async function load(base: string): Promise<{ models: Record<Name, Uint8Array>; chars: string[] }> {
  const names = Object.keys(FILES) as Name[], sizes: Record<string, number> = await (await fetch(base + 'sizes.json', { cache: 'no-cache' })).json()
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
    // модель цен маленькая и рекуррентная, на видеокарте ей нечего ускорять
    s[n] = await ort.InferenceSession.create(models[n].slice(), { executionProviders: gpu && n !== 'price' ? ['webgpu', 'wasm'] : ['wasm'], graphOptimizationLevel: 'all' })
  }
  return async (n, x, dims) => {
    const r = await s[n].run({ x: new ort.Tensor('float32', x, dims) }), o = r[s[n].outputNames[0]]
    return { data: (await o.getData()) as Float32Array, dims: o.dims }
  }
}

/** Проверка на известной картинке: если видеокарта считает неверно, переходим на процессор. */
async function selfTest(run: Run): Promise<number> {
  if (typeof OffscreenCanvas === 'undefined') return 0
  const c = new OffscreenCanvas(132, 48), g = c.getContext('2d', { willReadFrequently: true })
  if (!g) return 0
  g.fillStyle = '#fff'; g.fillRect(0, 0, 132, 48); g.fillStyle = '#000'; g.font = 'bold 40px Arial, sans-serif'; g.textBaseline = 'middle'; g.fillText('1250', 14, 26)
  const im: Img = { data: g.getImageData(0, 0, 132, 48).data, w: 132, h: 48 }, { x, W } = priceInput(im), o = await run('price', x, [1, 1, 48, W])
  if (ctc(o.data, o.dims[1], o.dims[2], ['', ...'0123456789.₸₽~']).text !== '1250') throw new Error('самопроверка чтения не прошла')
  const t = performance.now(), d = await run('tag', new Float32Array(3 * 512 * 288).fill(128), [1, 3, 512, 288])
  for (let i = 0; i < 288 * 512 / 64; i++) if (!(d.data[i] >= 0 && d.data[i] < 0.5)) throw new Error('самопроверка поиска не прошла')
  return performance.now() - t
}

async function init(m: Extract<ToWorker, { t: 'init' }>) {
  const { models, chars } = await load(m.base)
  let run: Run | null = null, backend = 'wasm', info = ''
  if (m.gpu && 'gpu' in navigator) {
    try {
      const ad = await (navigator as any).gpu.requestAdapter()
      if (ad && !ad.info?.isFallbackAdapter && !ad.isFallbackAdapter) {
        const ort = await import('onnxruntime-web/webgpu') as unknown as typeof Ort
        ort.env.wasm.numThreads = 1; ort.env.wasm.wasmPaths = { wasm: gpuWasm }
        const r = await sessions(ort, models, true)
        await selfTest(r); const ms = await selfTest(r)
        if (ms < 250) { run = r; backend = 'webgpu'; info = `${ms.toFixed(0)} мс` }
      }
    } catch (e) { info = 'видеокарта не подошла: ' + String((e as Error).message).slice(0, 80) }
  }
  if (!run) {
    const ort = await import('onnxruntime-web/wasm')
    ort.env.wasm.numThreads = m.threads; ort.env.wasm.wasmPaths = { wasm: cpuWasm }
    run = await sessions(ort, models, false)
    await selfTest(run)
    info = `${(await selfTest(run)).toFixed(0)} мс, потоков ${m.threads}` + (info ? `; ${info}` : '')
  }
  engine = new Engine(run, chars, m.options)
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
