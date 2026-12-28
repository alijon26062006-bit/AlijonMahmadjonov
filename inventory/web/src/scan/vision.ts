// Связь с потоком зрения. Поток живёт, пока открыта та же ревизия: повторный вход в сканер мгновенный.
import { api } from '../lib/api'
import { toMinor } from '../lib/money'
import type { FromWorker, Options, StepResult, TagEvent, ToWorker } from '../vision/types'

let noGpu = false                               // видеокарта отказала посреди работы: дальше считаем на процессоре

export class Vision {
  private w: Worker
  ready = false
  backend = ''
  error = ''
  progress = 0
  onStep: (r: StepResult) => void = () => {}
  onEvent: (e: TagEvent | null) => void = () => {}
  onState: () => void = () => {}
  private after = 0
  private fails = 0
  private noBitmap = typeof OffscreenCanvas === 'undefined' || typeof createImageBitmap === 'undefined'
  private canvas: HTMLCanvasElement | null = null

  constructor(readonly scope: string, options: Options) {
    this.w = new Worker(new URL('../vision/worker.ts', import.meta.url), { type: 'module' })
    this.w.onmessage = (e: MessageEvent<FromWorker>) => {
      const m = e.data
      if (m.t === 'ready') { this.ready = true; this.backend = `${m.backend}: ${m.info}`; this.onState() } else if (m.t === 'progress') { this.progress = m.value; this.onState() } else if (m.t === 'step') { this.fails = 0; this.onStep(m.result) }
      else if (m.t === 'event') this.onEvent(m.event)
      else { console.error('зрение:', m.message); if (!this.ready || ++this.fails > 5) { if (this.ready && this.backend.startsWith('webgpu')) noGpu = true; this.ready = false; this.error = m.message; this.onState() } else this.onStep({ tags: [], events: [], hint: null, zoom: 1, backlog: 0, idle: !!m.idle, ms: { total: 0, detect: 0, read: 0 } }) }
    }
    this.w.onerror = () => { this.error = 'worker'; this.onState() }
    const cores = navigator.hardwareConcurrency || 4
    this.send({ t: 'init', base: new URL('/models/', location.href).href, threads: self.crossOriginIsolated ? Math.max(1, Math.min(4, cores - 1)) : 1, gpu: !noGpu && new URLSearchParams(location.search).get('gpu') !== '0', options })
  }

  send(m: ToWorker, tr: Transferable[] = []) { this.w.postMessage(m, tr) }
  close() { this.w.terminate() }

  async frame(v: HTMLVideoElement, zoom: number): Promise<boolean> {
    if (!v.videoWidth || v.readyState < 2) return false
    const now = performance.now()
    if (!this.noBitmap) try {
      const bitmap = await createImageBitmap(v)
      this.send({ t: 'frame', bitmap, now, zoom }, [bitmap])
      return true
    } catch { this.noBitmap = true }
    this.canvas ??= document.createElement('canvas')
    const c = this.canvas, k = Math.min(1, 1600 / Math.max(v.videoWidth, v.videoHeight))
    c.width = Math.round(v.videoWidth * k); c.height = Math.round(v.videoHeight * k)
    const g = c.getContext('2d', { willReadFrequently: true })!
    g.drawImage(v, 0, 0, c.width, c.height)
    const data = g.getImageData(0, 0, c.width, c.height).data
    this.send({ t: 'frame', raw: { data, w: c.width, h: c.height }, now, zoom }, [data.buffer])
    return true
  }

  /** Облики уже учтённых ценников ревизии, в том числе других сотрудников. */
  async learn(store: number, revision: number) {
    const rows = await api<{ id: number; key: string; fp: string | null; value: string | null; gone: boolean }[]>('GET', `/stores/${store}/revisions/${revision}/fingerprints?after=${this.after}`)
    if (!rows.length) return
    this.after = Math.max(this.after, ...rows.map(r => r.id))
    this.send({ t: 'known', items: rows.filter(r => !r.gone && r.fp && r.value !== null).reverse().map(r => ({ key: r.key, value: toMinor(r.value!), look: r.fp! })) })
    for (const r of rows) if (r.gone) this.send({ t: 'forget', key: r.key })          // запись отменил кто-то другой
  }
}

let current: Vision | null = null
export function vision(scope: string, options: Options): Vision {
  if (current && (current.scope !== scope || current.error)) { current.close(); current = null }
  if (current) current.send({ t: 'options', options })
  return (current ??= new Vision(scope, options))
}
export const forgetTag = (key: string) => current?.send({ t: 'forget', key })

export async function toJpeg(im: TagEvent['crop'], q = 0.82): Promise<Blob | null> {
  if (!im) return null
  const c = document.createElement('canvas')
  c.width = im.w; c.height = im.h
  c.getContext('2d')!.putImageData(new ImageData(new Uint8ClampedArray(im.data), im.w, im.h), 0, 0)
  return new Promise(r => c.toBlob(r, 'image/jpeg', q))
}
export async function base64(b: Blob): Promise<string> {
  const u = new Uint8Array(await b.arrayBuffer())
  let s = ''
  for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192))
  return btoa(s)
}
