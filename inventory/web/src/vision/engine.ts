// Автопилот: находит ценники, следит за ними, выбирает лучший кадр, читает,
// голосует по кадрам и решает, что можно добавить самому, а что спросить.
import { type Box, type Img, enhance, minAreaRect, orderQuad, type Quad, quality, rectPoints, resample, warpQuad } from './image'
import { applyReader, judge, type Reading, type ReadLine, readerValue } from './judge'
import { compare, type Look, lookOf, Memory, pack, surround, unpack, wordsOf } from './memory'
import { ctc, decodeTags, decodeText, priceInput, rgbNorm } from './ocr'
import { parsePrice } from './priceParser'
import { Motion, type Track, Tracker } from './tracker'
import type { Hint, Options, StepResult, TagEvent, TagState } from './types'

export interface Frame { w: number; h: number; part(b: Box, W: number, H: number): Img }
export type Run = (model: 'tag' | 'text' | 'rec' | 'price', x: Float32Array, dims: number[]) => Promise<{ data: Float32Array; dims: readonly number[] }>

interface Shot { img: Img; around: Img; sharp: number; glare: number; px: number }
interface Memo {
  state: TagState; value: number | null; key: string
  reads: Reading[]; shot: Shot | null; shotAt: number; lastRead: number; since: number
  lineH: number; look: Look | null; lastImg: Img | null; helped: boolean; idAt: number; idBad: number; tries: number
}

const SIMILAR = 'Похожий ценник уже учтён. Это другой товар?'
const DET_LONG = 512, TAG_THR = 0.38, CROP_LONG = 640
const PRICE_CHARS = ['', ...'0123456789.₸₽~']

export class Engine {
  readonly memory = new Memory()
  private motion = new Motion()
  private tracker = new Tracker<Memo>(() => ({ state: 'seen', value: null, key: uuid(), reads: [], shot: null, shotAt: 0, lastRead: 0, since: 0, lineH: 0, look: null, lastImg: null, helped: false, idAt: 0, idBad: 0, tries: 0 }))
  private zoom = 1
  private nextDet = 0
  private detMs = 80
  private readMs = 200
  private frame = { w: 1, h: 1 }
  private bright = 120

  constructor(private run: Run, private chars: string[], public opt: Options) {}

  async step(f: Frame, now: number, zoom: number): Promise<StepResult> {
    const t0 = performance.now()
    let detect = 0, read = 0
    if (f.w !== this.frame.w || f.h !== this.frame.h) { this.frame = { w: f.w, h: f.h }; this.motion.reset(); this.tracker.tracks = [] }
    const sw = 40 * Math.max(2, Math.round((f.w >= f.h ? 160 * f.w / f.h : 160) / 40)), sh = Math.round(sw * f.h / f.w / 4) * 4
    const small = f.part({ x: 0, y: 0, w: f.w, h: f.h }, sw, sh)
    this.bright = 0.7 * this.bright + 0.3 * quality(resample(small, { x: 0, y: 0, w: sw, h: sh }, sw >> 1, sh >> 1)).mean
    if (Math.abs(zoom / this.zoom - 1) > 0.01) { this.tracker.rescale(zoom / this.zoom, f.w, f.h); this.zoom = zoom; this.motion.reset(); this.motion.update(small); this.nextDet = 0 } else {
      const m = this.motion.update(small)
      if (m.ok) this.tracker.shift(m.dx, m.dy, f.w, f.h)
    }
    if (now >= this.nextDet) {
      const t = performance.now()
      this.tracker.update(await this.findTags(f), now, f.w, f.h)
      detect = performance.now() - t
      this.detMs = 0.7 * this.detMs + 0.3 * detect
      this.nextDet = now + Math.min(400, Math.max(70, this.detMs * 1.3))    // слабый телефон реже ищет, но проверки те же
    }
    const events: TagEvent[] = this.late.splice(0)
    this.watchIdentity(f, now)
    this.collect(f, now)
    const target = this.pick(now)
    if (target) {
      const t = performance.now()
      await this.readTag(target, now, events)
      read = performance.now() - t
      this.readMs = 0.7 * this.readMs + 0.3 * read
    }
    return {
      tags: this.tracker.tracks.filter(t => t.hits > 1 && now - t.seen < 500).map(t => ({
        id: t.id, state: t.data.state, value: t.data.value, box: { x: t.box.x / f.w, y: t.box.y / f.h, w: t.box.w / f.w, h: t.box.h / f.h } })),
      events, hint: this.hint(f, now), zoom: this.wantZoom(f, now), ms: { total: performance.now() - t0, detect, read },
    }
  }

  private async findTags(f: Frame) {
    const k = DET_LONG / Math.max(f.w, f.h), W = Math.round(f.w * k / 32) * 32, H = Math.round(f.h * k / 32) * 32
    const im = f.part({ x: 0, y: 0, w: f.w, h: f.h }, W, H), n = W * H, x = new Float32Array(n * 3)
    for (let i = 0, j = 0; i < n; i++, j += 4) { x[i] = im.data[j]; x[n + i] = im.data[j + 1]; x[2 * n + i] = im.data[j + 2] }
    const o = await this.run('tag', x, [1, 3, H, W])
    const sx = f.w / W, sy = f.h / H
    return decodeTags(o.data, W / 8, H / 8, 1, TAG_THR).map(d => ({ ...d, x: d.x * sx, y: d.y * sy, w: d.w * sx, h: d.h * sy })).filter(d => d.w > 14 && d.h > 9)
  }

  /** Учтённый ценник не должен «передать» свой номер соседнему: иногда сверяем облик. */
  private watchIdentity(f: Frame, now: number) {
    for (const t of this.tracker.tracks) {
      const d = t.data
      if (!d.look || t.missed || t.speed > 1.2 || now - d.idAt < 600 || d.state === 'seen' || d.state === 'reading' || !this.inside(t.box, f)) continue
      d.idAt = now
      const im = f.part(t.box, 160, Math.max(16, Math.round(160 * t.box.h / t.box.w)))
      if (quality(im).sharp < 0.1) continue
      const r = compare({ ...lookOf(im, im, []), around: '' }, { ...d.look, around: '', words: [] })
      const far = r.score < 0.3
      d.idBad = far ? d.idBad + 1 : 0
      if (d.idBad >= 3) { Object.assign(d, { state: 'seen', value: null, key: uuid(), reads: [], shot: null, look: null, helped: false, idBad: 0, since: now, tries: 0 }) }
    }
  }

  private inside(b: Box, f: { w: number; h: number }) { const m = 0.004; return b.x > -m * f.w && b.y > -m * f.h && b.x + b.w < f.w * (1 + m) && b.y + b.h < f.h * (1 + m) }

  private pending(now: number) { return this.tracker.tracks.filter(t => (t.data.state === 'seen' || t.data.state === 'reading' || (t.data.state === 'unreadable' && now - t.data.lastRead > 1200)) && t.hits > 1 && !t.missed) }

  /** Для каждого ждущего ценника держим самый резкий из последних кадров. */
  private collect(f: Frame, now: number) {
    const q = this.pending(now).filter(t => this.inside(t.box, f)).sort((a, b) => a.data.reads.length - b.data.reads.length || this.offCentre(a) - this.offCentre(b)).slice(0, 3)
    for (const t of q) {
      const d = t.data, b = grow(t.box, 0.05, f)
      if (!d.since) d.since = now
      const probe = f.part(b, 192, Math.max(24, Math.round(192 * b.h / b.w))), s = quality(probe)
      const sharp = s.sharp * Math.min(1, b.w / 150)
      if (d.shot && now - d.shotAt < 700 && sharp <= d.shot.sharp * 1.03) continue
      const k = Math.min(2, CROP_LONG / Math.max(b.w, b.h)), a = surround(t.box)
      d.shot = { img: f.part(b, Math.round(b.w * k), Math.round(b.h * k)), around: f.part(a, 48, 36), sharp, glare: s.glare, px: k }
      d.shotAt = now
    }
  }

  private offCentre(t: Track<Memo>) { return Math.hypot(t.box.x + t.box.w / 2 - this.frame.w / 2, t.box.y + t.box.h / 2 - this.frame.h / 2) }

  private pick(now: number): Track<Memo> | null {
    const list = this.pending(now).filter(t => {
      const d = t.data
      if (!d.shot || now - d.shotAt > 900) return false
      const waited = now - Math.max(d.since, d.lastRead)
      return d.shot.sharp > 0.34 ? waited > 60 : d.shot.sharp > 0.16 ? waited > 260 : waited > 900
    })
    list.sort((a, b) => a.data.reads.length - b.data.reads.length || a.data.lastRead - b.data.lastRead || this.offCentre(a) - this.offCentre(b))
    return list[0] ?? null
  }

  private async readTag(t: Track<Memo>, now: number, events: TagEvent[]) {
    const d = t.data, shot = d.shot!
    d.shot = null; d.lastRead = now; d.tries++
    if (d.state === 'unreadable') { d.reads = []; d.helped = false }
    d.state = 'reading'
    const { reading, lineH, lines } = await this.readImage(shot.img)
    d.lineH = lineH / shot.px
    d.lastImg = shot.img
    this.guard(reading)
    if (reading.value !== null) d.look = lookOf(shot.img, shot.around, wordsOf(lines, String(Math.floor(reading.value / 100))))
    else if (!d.look) d.look = lookOf(shot.img, shot.around, [])
    d.reads.push(reading)
    if (d.reads.length > 8) d.reads.shift()

    const vote = this.vote(d.reads)
    if (vote) return this.settle(t, vote, events, now)
    const highs = d.reads.filter(r => r.level !== 'low')
    if (d.reads.length >= (highs.length ? 4 : 3) || (now - d.since > 4000 && d.reads.length > 1)) {
      const best = this.bestGuess(d.reads)
      if (!d.helped) { d.helped = true; d.state = 'ask'; d.value = best.value; events.push(this.event('help', t, best)) }
    }
  }

  /** Правила магазина: чужая валюта и слишком большая цена не проходят сами. */
  private guard(r: Reading) {
    if (r.value === null) return
    if (r.currency && r.currency !== this.opt.currency) { r.reasons.unshift(r.currency === 'RUB' ? 'На ценнике рубли, а магазин считает в тенге' : 'На ценнике тенге, а магазин считает в рублях'); if (r.level === 'high') r.level = 'medium' }
    if (r.value > this.opt.maxPrice) { r.reasons.unshift('Цена больше предела магазина'); if (r.level === 'high') r.level = 'medium' }
  }

  /** Цена принимается, только если совпала на разных кадрах и ни одна другая не набрала столько же. */
  private vote(reads: Reading[]): Reading | null {
    const need = this.opt.strict ? 3 : 2, by = new Map<number, Reading[]>()
    for (const r of reads) if (r.value !== null) by.set(r.value, [...(by.get(r.value) ?? []), r])
    const g = [...by.values()].sort((a, b) => b.length - a.length)
    if (!g.length) return null
    const a = g[0], high = a.filter(r => r.level === 'high'), other = g[1]?.length ?? 0
    if (high.length < 1 || a.length < need || other >= a.length || (other && a.length < other + 2) || a.some(r => r.reasons.length)) return null
    if (high.length < need && a.length < need + 1) return null
    return { ...high[0], confidence: 1 - high.slice(0, 3).reduce((p, r) => p * (1 - Math.min(0.98, r.confidence)), 1), currency: a.find(r => r.currency)?.currency ?? null }
  }

  private bestGuess(reads: Reading[]): Reading {
    const n = new Map<number | null, number>()
    for (const r of reads) n.set(r.value, (n.get(r.value) ?? 0) + (r.value === null ? 0.1 : 0.5 + r.confidence))
    const v = [...n].sort((a, b) => b[1] - a[1])[0][0]
    const r = reads.filter(x => x.value === v).sort((a, b) => b.confidence - a.confidence)[0]
    const alt = [...new Set([...reads.map(x => x.value), ...reads.flatMap(x => x.alternatives)])].filter((x): x is number => x !== null && x !== v)
    return { ...r, alternatives: alt.slice(0, 3), reasons: [...new Set(reads.filter(x => x.value === v).flatMap(x => x.reasons))] }
  }

  private settle(t: Track<Memo>, r: Reading, events: TagEvent[], now: number) {
    const d = t.data
    d.value = r.value
    if (!this.opt.rescan) {
      const visible = new Set(this.tracker.tracks.filter(x => x !== t && x.data.state === 'counted' && now - x.seen < 500).map(x => x.data.key))
      const m = this.memory.check(r.value!, d.look!, visible)
      if (m.verdict === 'same') { d.state = 'known'; events.push(this.event('known', t, r)); return }
      if (m.verdict === 'maybe') { d.state = 'ask'; events.push(this.event('ask', t, { ...r, reasons: [SIMILAR] })); return }
    }
    d.state = 'counted'
    this.memory.add({ key: d.key, value: r.value!, look: d.look! })
    events.push(this.event('add', t, r))
  }

  private event(kind: TagEvent['kind'], t: Track<Memo>, r: Reading): TagEvent {
    const im = t.data.lastImg!
    return { kind, id: t.id, key: t.data.key, value: r.value, confidence: r.confidence, currency: r.currency, alternatives: r.alternatives, reasons: r.reasons, text: r.text,
      look: pack(t.data.look!), crop: { data: im.data, w: im.w, h: im.h } }
  }

  /** Ответ сверху: сотрудник или сервер решили судьбу ценника. */
  decide(id: number, key: string, value: number | null, state: 'counted' | 'skipped' | 'known' | 'ask' | 'retry') {
    const t = this.tracker.tracks.find(x => x.id === id && x.data.key === key)
    if (state === 'counted' && value !== null) {
      const e = this.asked.get(key), look = t?.data.look ?? (e && unpack(e.look))
      if (look) this.memory.add({ key, value, look })
    }
    if (!t) return
    t.data.value = value
    if (state === 'retry') { t.data.state = 'unreadable'; t.data.reads = []; t.data.lastRead = Math.max(t.data.lastRead, t.seen) } else t.data.state = state
  }
  private asked = new Map<string, TagEvent>()
  private late: TagEvent[] = []
  rememberAsked(e: TagEvent) { if (e.kind === 'add') return; this.asked.set(e.key, e); if (this.asked.size > 120) this.asked.delete(this.asked.keys().next().value!) }

  /** Сервер подтвердил цену. Проверка на повтор та же, что и для прочитанного телефоном. */
  resolve(key: string, value: number, confidence: number) {
    const e = this.asked.get(key), look = e && unpack(e.look)
    if (!e || !look) return
    const t = this.tracker.tracks.find(x => x.data.key === key), out: TagEvent = { ...e, kind: 'add', value, confidence, reasons: [] }
    if (!this.opt.rescan) {
      const visible = new Set(this.tracker.tracks.filter(x => x !== t && x.data.state === 'counted' && !x.missed).map(x => x.data.key))
      const m = this.memory.check(value, look, visible)
      if (m.verdict === 'same') out.kind = 'known'
      if (m.verdict === 'maybe') { out.kind = 'ask'; out.reasons = [SIMILAR] }
    }
    if (out.kind === 'add') this.memory.add({ key, value, look })
    if (t) { t.data.value = value; t.data.state = out.kind === 'add' ? 'counted' : out.kind === 'known' ? 'known' : 'ask' }
    this.late.push(out)
  }

  /** Цену этого ценника ввели руками: больше его не читаем. */
  manual(id: number, key: string, value: number) {
    const t = this.tracker.tracks.find(x => x.id === id)
    if (!t) return
    Object.assign(t.data, { key, value, state: 'counted' })
    if (t.data.look) this.memory.add({ key, value, look: t.data.look })
  }

  /** Прочитать один вырезанный ценник. */
  async readImage(img: Img): Promise<{ reading: Reading; lineH: number; lines: string[] }> {
    const im = enhance(img)
    const k = Math.min(3, 416 / Math.max(im.w, im.h)), W = Math.max(64, Math.round(im.w * k / 32) * 32), H = Math.max(64, Math.round(im.h * k / 32) * 32)
    const o = await this.run('text', rgbNorm(resample(im, { x: 0, y: 0, w: im.w, h: im.h }, W, H), W, H, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]), [1, 3, H, W])
    let quads = decodeText(o.data, W, H, im.w / W, im.h / H)
    const height = (q: Quad) => (Math.hypot(q[0][0] - q[3][0], q[0][1] - q[3][1]) + Math.hypot(q[1][0] - q[2][0], q[1][1] - q[2][1])) / 2
    quads = quads.map(q => [height(q), q] as const).sort((a, b) => b[0] - a[0]).slice(0, 9).map(x => x[1])
    // наклон всего ценника: координаты строк поворачиваются, чтобы «выше» и «правее» имели смысл
    const angs = quads.map(q => Math.atan2(q[1][1] - q[0][1], q[1][0] - q[0][0])).sort((a, b) => a - b), a = angs.length ? angs[angs.length >> 1] : 0, c = Math.cos(-a), s = Math.sin(-a)
    const lines: ReadLine[] = [], crops: Img[] = []
    for (const q of quads) {
      const crop = warpQuad(im, q); crops.push(crop)
      const w = Math.max(160, Math.ceil(crop.w / 32) * 32)
      const r = await this.run('rec', rgbNorm(crop, w, 48, [0.5, 0.5, 0.5], [0.5, 0.5, 0.5]), [1, 3, 48, w])
      const t = ctc(r.data, r.dims[1], r.dims[2], this.chars)
      const p = q.map(([x, y]) => [x * c - y * s, x * s + y * c]), xs = p.map(v => v[0]), ys = p.map(v => v[1])
      const ln: ReadLine = { text: t.text, score: t.mean, x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: height(q) }
      if (/\d/.test(ln.text)) { const v = await this.price(crop); applyReader(ln, v.text, v.min) }
      lines.push(ln)
    }
    const p = parsePrice(lines)
    let union: { value: number | null; conf: number } | null = null
    if (p.ids.length > 1) {
      const q = orderQuad(rectPoints(minAreaRect(p.ids.flatMap(i => quads[i]))))
      const v = await this.price(warpQuad(im, q)); union = { value: readerValue(v.text), conf: v.min }
    }
    const lh = p.ids.length ? Math.max(...p.ids.map(i => lines[i].h)) : lines[0]?.h ?? 0
    return { reading: judge(p, lines, union), lineH: lh, lines: lines.map(l => l.text) }
  }

  private async price(crop: Img) {
    const im = crop.w > 384 ? resample(crop, { x: 0, y: 0, w: crop.w, h: 48 }, 384, 48) : crop
    const { x, W } = priceInput(im), o = await this.run('price', x, [1, 1, 48, W])
    return ctc(o.data, o.dims[1], o.dims[2], PRICE_CHARS)
  }

  /** Насколько приблизить, чтобы цифры стали достаточно крупными, не потеряв ценник из кадра. */
  private wantZoom(f: Frame, now: number): number {
    const p = this.pending(now).sort((a, b) => this.offCentre(a) - this.offCentre(b))[0]
    if (!p) return this.tracker.tracks.some(t => now - t.seen < 900) ? this.zoom : 1
    const b = p.box, h = p.data.lineH || b.h * 0.3, need = h < 20 ? 30 / h : h > 90 ? 70 / h : 1
    if (need < 1) return Math.max(1, this.zoom * need)
    // приближение идёт от центра: ценник сбоку уедет за край раньше
    const room = Math.min(...[f.w / 2 / Math.max(f.w / 2 - b.x, b.x + b.w - f.w / 2, 1), f.h / 2 / Math.max(f.h / 2 - b.y, b.y + b.h - f.h / 2, 1)]) * 0.92
    return this.zoom * Math.max(1, Math.min(need, room))
  }

  private hint(f: Frame, now: number): Hint {
    if (this.bright < 42) return 'dark'
    const p = this.pending(now).sort((a, b) => this.offCentre(a) - this.offCentre(b))[0]
    if (!p) return null
    if (!this.inside(p.box, f)) return 'cut'
    const waited = now - p.born
    if (waited < 900) return null
    if (p.speed > 3) return 'fast'
    if (p.data.lineH && p.data.lineH < 15) return 'far'
    if (p.data.shot && p.data.shot.glare > 0.45 && p.data.tries > 1) return 'glare'
    if (p.data.shot && p.data.shot.sharp < 0.16) return 'blur'
    return null
  }
}

function grow(b: Box, k: number, f: { w: number; h: number }): Box {
  const x = Math.max(0, b.x - b.w * k), y = Math.max(0, b.y - b.h * k)
  return { x, y, w: Math.min(f.w, b.x + b.w * (1 + k)) - x, h: Math.min(f.h, b.y + b.h * (1 + k)) - y }
}

export function uuid(): string {
  if (crypto.randomUUID) return crypto.randomUUID()
  const b = crypto.getRandomValues(new Uint8Array(16)); b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128
  const h = [...b].map(x => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}
