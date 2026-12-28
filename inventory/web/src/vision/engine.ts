// Автопилот: находит ценники, следит за ними, выбирает лучший кадр, читает,
// голосует по кадрам и решает, что можно добавить самому, а что спросить.
import { type Box, type Img, enhance, iou, minAreaRect, orderQuad, type Quad, quality, rectPoints, resample, warpQuad } from './image'
import { inkOf, leftOf, rightOf, smallTail, unread } from './ink'
import { applyReader, judge, STRAY, type Reading, type ReadLine, readerValue, wantsReader } from './judge'
import { type Look, lookOf, Memory, pack, surround, unlike, unpack, wordsOf } from './memory'
import { agree, bleach, covered, DISPUTE, findNotes } from './notes'
import { ctc, type Det, decodeTags, decodeText, priceInput, rgbNorm } from './ocr'
import { parsePrice } from './priceParser'
import { edge, Motion, type Track, Tracker } from './tracker'
import type { Hint, Options, StepResult, TagEvent, TagState } from './types'

export interface Frame { w: number; h: number; part(b: Box, W: number, H: number): Img }
export type Run = (model: 'tag' | 'text' | 'rec' | 'price' | 'hand', x: Float32Array, dims: number[]) => Promise<{ data: Float32Array; dims: readonly number[] }>

interface Shot { img: Img; around: Img; sharp: number; glare: number; px: number; at: number }
interface Memo {
  state: TagState; value: number | null; key: string
  reads: Reading[]; shots: Shot[]; shotAt: number; lastSharp: number; glare: number; best: Shot | null; beside: Set<string>; lastRead: number; since: number
  lineH: number; look: Look | null; helped: boolean; idAt: number; idBad: number; tries: number
  note: boolean                     // цена от руки на листке, найдена по самой надписи
  againAt: number; other: number     // когда учтённый листок перечитан и сколько раз подряд на нём видна другая цена
  doubt: boolean                    // камеру дёрнули: под рамкой может быть уже другой ценник
}

const SIMILAR = 'Похожий ценник уже учтён. Это другой товар?'
const PENDING = 'Похожий ценник уже ждёт ответа. Не учтите его дважды'
const DET_LONG = 512, NOTE_LONG = 480, TAG_THR = 0.38, CROP_LONG = 560, SHOTS = 4, SLICE = 60
const PRICE_CHARS = ['', ...'0123456789.₸₽~']

export class Engine {
  readonly memory = new Memory()
  /** Ценники, судьбу которых ещё решают сервер или человек, и те, что человек пропустил. */
  private open = new Memory()
  /** Только что видели ценник в чужой валюте: пока снова не попадётся своя, ценник без видимого знака сам не прибавляется. */
  private foreign = false
  private fate = new Map<string, TagState>()
  private motion = new Motion()
  private tracker = new Tracker<Memo>(() => ({ state: 'seen', value: null, key: uuid(), reads: [], shots: [], shotAt: 0, lastSharp: 1, glare: 0, best: null, beside: new Set(), lastRead: 0, since: 0, lineH: 0, look: null, helped: false, idAt: 0, idBad: 0, tries: 0, note: false, againAt: 0, other: 0, doubt: false }))
  private zoom = 1
  private nextDet = 0
  private gone: Track<Memo>[] = []                // ушли из кадра, но ещё не дочитаны
  private job: { t: Track<Memo>; run: AsyncGenerator<void, void> } | null = null
  private detMs = 80
  private frame = { w: 1, h: 1 }
  private bright = 120

  constructor(private run: Run, private chars: string[], public opt: Options, private notes = false) {}      // notes: есть модель почерка, можно искать цены на листках

  async step(f: Frame, now: number, zoom: number): Promise<StepResult> {
    const t0 = performance.now()
    let detect = 0, read = 0
    if (f.w !== this.frame.w || f.h !== this.frame.h) { this.frame = { w: f.w, h: f.h }; this.motion.reset(); this.leave(this.tracker.tracks); this.tracker.tracks = [] }
    const sw = 40 * Math.max(2, Math.round((f.w >= f.h ? 160 * f.w / f.h : 160) / 40)), sh = Math.round(sw * f.h / f.w / 4) * 4
    const small = f.part({ x: 0, y: 0, w: f.w, h: f.h }, sw, sh)
    this.bright = 0.7 * this.bright + 0.3 * quality(resample(small, { x: 0, y: 0, w: sw, h: sh }, sw >> 1, sh >> 1)).mean
    if (Math.abs(zoom / this.zoom - 1) > 0.01) { this.tracker.rescale(zoom / this.zoom, f.w, f.h); this.zoom = zoom; this.motion.reset(); this.motion.update(small); this.nextDet = 0 } else {
      const m = this.motion.update(small)
      if (m.ok) this.tracker.shift(m.dx, m.dy, f.w, f.h)
      if (!m.first && (!m.ok || Math.abs(m.dx) > 0.1 || Math.abs(m.dy) > 0.15)) { this.rush = now; for (const t of this.tracker.tracks) t.data.doubt = true }
    }
    if (now >= this.nextDet) {
      const t = performance.now()
      const dets: (Det & { note?: boolean })[] = this.notes ? await this.findNotes(f, now, await this.findTags(f)) : await this.findTags(f)
      this.leave(this.tracker.update(dets, now, f.w, f.h))
      for (const t of this.tracker.tracks) if (t.seen === now) t.data.note = dets.some(d => d.note && iou(d, t.box) > 0.4)
      this.meet()
      detect = performance.now() - t
      this.detMs = 0.7 * this.detMs + 0.3 * detect
      this.nextDet = now + Math.min(400, Math.max(70, this.detMs * 1.3))    // слабый телефон реже ищет, но проверки те же
    }
    this.watchIdentity(f, now)
    if (this.notes) await this.recheck(f, now)
    this.collect(f, now)
    read = await this.work(now, this.job?.t.data.note ? 3 * SLICE : SLICE)               // листок в кадре один, рамке отставать не от чего
    if (this.fails > 5) { this.fails = 0; throw new Error('модель не отвечает') }
    const events = this.late.splice(0)                                  // события забираются последними: сбой чтения их не теряет
    return {
      tags: this.tracker.tracks.filter(t => t.hits > 1 && now - t.seen < 500).map(t => ({
        id: t.id, state: t.data.state, value: t.data.value, box: { x: t.box.x / f.w, y: t.box.y / f.h, w: t.box.w / f.w, h: t.box.h / f.h } })),
      events, hint: this.hint(f, now), zoom: this.wantZoom(f, now), backlog: this.backlog(), idle: false, ms: { total: performance.now() - t0, detect, read },
    }
  }

  /** Без нового кадра: дочитать то, что уже снято. */
  async idle(now: number): Promise<StepResult> {
    const t0 = performance.now()
    if (this.tracker.tracks.length) { this.leave(this.tracker.tracks); this.tracker.tracks = [] }
    const read = await this.work(now, 150), events = this.late.splice(0)
    return { tags: [], events, hint: null, zoom: this.zoom, backlog: this.backlog(), idle: true, ms: { total: performance.now() - t0, detect: 0, read } }
  }

  private unread(t: Track<Memo>) { return (t.data.state === 'seen' || t.data.state === 'reading') && t.data.shots.length > 0 }
  private backlog() { return this.gone.length + (this.job && !this.gone.includes(this.job.t) && !this.tracker.tracks.includes(this.job.t) ? 1 : 0) }

  private late: TagEvent[] = []
  /** Ценник, который так и не прочитали, ушёл из кадра. Молча он не пропадает: решит человек. */
  private lost(t: Track<Memo>): TagEvent | null {
    const e = this.asked.get(t.data.key)
    if (!e || !/\d/.test(e.text)) return null
    return { ...e, kind: 'ask', reasons: ['Ценник ушёл из кадра, цена не прочитана'] }
  }
  private leave(list: Track<Memo>[]) {
    for (const t of list) if (t.data.state === 'unreadable') { const e = this.lost(t); if (e) this.late.push(e) } else if (t.hits > 2 && (t.data.state === 'seen' || t.data.state === 'reading') && (t.data.shots.length || t.data.reads.length)) this.gone.push(t)
  }

  /** Кого видели одновременно, те точно разные ценники, даже если выглядят одинаково. */
  private meet() {
    const v = this.tracker.tracks.filter(t => !t.missed && t.hits > 1)
    for (const a of v) for (const b of v) if (a !== b && !overlap(a.box, b.box)) a.data.beside.add(b.data.key)
  }

  /** Чтение идёт кусочками между кадрами, чтобы рамки не отставали от камеры. */
  private async work(now: number, ms: number): Promise<number> {
    const t0 = performance.now()
    do {
      if (!this.job) { const t = this.pick(now); if (!t) break; this.job = { t, run: this.readTag(t) } }
      try { if ((await this.job.run.next()).done) { this.job = null; this.fails = 0 } } catch (e) {      // одна неудача не должна терять ни этот ценник, ни соседние
        console.error('чтение:', e); this.job = null
        if (++this.fails > 5) break
      }
    } while (performance.now() - t0 < ms)
    return performance.now() - t0
  }
  private fails = 0
  private rush = -1e9

  private async findTags(f: Frame) {
    const k = DET_LONG / Math.max(f.w, f.h), W = Math.round(f.w * k / 32) * 32, H = Math.round(f.h * k / 32) * 32
    const im = f.part({ x: 0, y: 0, w: f.w, h: f.h }, W, H), n = W * H, x = new Float32Array(n * 3)
    for (let i = 0, j = 0; i < n; i++, j += 4) { x[i] = im.data[j]; x[n + i] = im.data[j + 1]; x[2 * n + i] = im.data[j + 2] }
    const o = await this.run('tag', x, [1, 3, H, W])
    const sx = f.w / W, sy = f.h / H
    return decodeTags(o.data, W / 8, H / 8, 1, TAG_THR).map(d => ({ ...d, x: d.x * sx, y: d.y * sy, w: d.w * sx, h: d.h * sy })).filter(d => d.w > 14 && d.h > 9)
  }

  private lastTag = -1e9
  /** Обычных ценников сейчас не читаем: ищем цену, написанную на листке, а пустые рамки (клетки бумаги, узоры) отбрасываем. */
  private async findNotes(f: Frame, now: number, tags: Det[]): Promise<(Det & { note?: boolean })[]> {
    for (const t of this.tracker.tracks) if (!t.data.note && now - t.seen < 300 && (t.data.value !== null || t.data.reads.some(r => r.value !== null))) this.lastTag = now
    if (now - this.lastTag < 1500) return tags
    const k = NOTE_LONG / Math.max(f.w, f.h), W = Math.round(f.w * k / 32) * 32, H = Math.round(f.h * k / 32) * 32, im = f.part({ x: 0, y: 0, w: f.w, h: f.h }, W, H)
    const o = await this.run('text', rgbNorm(im, W, H, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]), [1, 3, H, W])
    const { notes, texts } = findNotes(decodeText(o.data, W, H, 1, 1), im), sx = f.w / W, sy = f.h / H, real = (b: Box): Box => ({ x: b.x * sx, y: b.y * sy, w: b.w * sx, h: b.h * sy })
    if (!notes.length) return tags
    const words = texts.map(real), full = tags.filter(d => words.some(w => cover(w, d) > 0.5))
    return [...full, ...notes.map(real).filter(b => !full.some(d => cover(b, d) > 0.4 || cover(d, b) > 0.4)).map(b => {
      const x = Math.max(0, b.x), y = Math.max(0, b.y)
      return { x, y, w: Math.min(f.w, b.x + b.w) - x, h: Math.min(f.h, b.y + b.h) - y, score: 0.5, note: true }
    })]
  }

  /** Номер ценника не должен «перейти» к соседнему: иногда, а после рывка камеры сразу, сверяем облик. */
  private watchIdentity(f: Frame, now: number) {
    for (const t of [...this.tracker.tracks]) {
      const d = t.data, base = d.look ?? (d.shots[0] && lookOf(d.shots[0].img, d.shots[0].img, []))
      if (!base) { d.doubt = false; continue }
      if (t.missed || t.seen !== now || !this.inside(t, f)) continue
      if (!d.doubt && (t.speed > 1.2 || now - d.idAt < 600 || (!d.note && (d.state === 'seen' || d.state === 'reading')))) continue
      if (d.note && d.state !== 'seen' && d.state !== 'reading') { d.doubt = false; continue }           // белые листы по облику не различить: учтённые сверяет recheck по цене
      d.idAt = now
      const im = f.part(t.box, 160, Math.max(16, Math.round(160 * t.box.h / t.box.w)))
      if (quality(im).sharp < (d.note ? 0.03 : 0.1)) continue
      const far = unlike(lookOf(im, im, []), base) > 0.36                // у чужого ценника около половины
      d.idBad = far ? d.idBad + 1 : 0
      if (far && (d.doubt || d.idBad >= 3)) { this.tracker.split(t); this.leave([t]) }
      d.doubt = false
    }
  }

  /** Листки похожи друг на друга, и один могут положить на место другого. Учтённый листок изредка перечитываем: несколько раз подряд другая цена значит, что листок новый. */
  private async recheck(f: Frame, now: number) {
    const t = this.tracker.tracks.find(t => t.data.note && t.data.value !== null && !['seen', 'reading'].includes(t.data.state) && t.seen === now && this.inside(t, f) && now - t.data.againAt > (t.data.other ? 250 : 900))
    if (!t || this.job) return
    const d = t.data, b = grow(t.box, 0.05, f), k = Math.min(2, CROP_LONG / Math.max(b.w, b.h)), im = f.part(b, Math.round(b.w * k), Math.round(b.h * k))
    d.againAt = now
    const g = this.readNote(im); let r = await g.next()
    while (!r.done) r = await g.next()
    const { value, level } = r.value.reading
    if (value === null || value === d.value) { d.other = 0; return }
    d.other += level === 'high' ? 1.5 : 1                                // листок сам ничего не прибавит: его прочитают с начала, а знакомый узнают
    if (d.other >= 3) { this.tracker.split(t); this.leave([t]) }
  }

  /** Ценник виден целиком и на последнем кадре, и с учётом движения камеры. */
  private inside(t: Track<Memo>, f: { w: number; h: number }) { return !t.cut && !edge(t.box, f.w, f.h) }

  private pending(now: number) { return this.tracker.tracks.filter(t => (t.data.state === 'seen' || t.data.state === 'reading' || (t.data.state === 'unreadable' && now - t.data.lastRead > 1200)) && t.hits > 1 && !t.missed) }

  /** Для каждого ждущего ценника копим несколько самых резких кадров, снятых в разное время. */
  private collect(f: Frame, now: number) {
    const q = this.pending(now).filter(t => this.inside(t, f) && now - t.data.shotAt > 110).sort((a, b) => a.data.reads.length + a.data.shots.length - b.data.reads.length - b.data.shots.length || this.offCentre(a) - this.offCentre(b)).slice(0, 4)
    for (const t of q) {
      const d = t.data, b = grow(t.box, 0.05, f)
      if (!d.since) d.since = now
      const probe = f.part(b, 192, Math.max(24, Math.round(192 * b.h / b.w))), s = quality(probe), sharp = s.sharp * Math.min(1, b.w / 150)
      d.shotAt = now; d.lastSharp = sharp; d.glare = s.glare
      if (sharp < (d.note ? 0.03 : 0.05) || (d.shots.length >= SHOTS && sharp <= d.shots[SHOTS - 1].sharp)) continue
      const k = Math.min(2, CROP_LONG / Math.max(b.w, b.h)), a = surround(t.box)
      d.shots.push({ img: f.part(b, Math.round(b.w * k), Math.round(b.h * k)), around: f.part(a, 48, 36), sharp, glare: s.glare, px: k, at: now })
      d.shots.sort((x, y) => y.sharp - x.sharp)
      d.shots.length = Math.min(d.shots.length, SHOTS)
    }
  }

  private offCentre(t: Track<Memo>) { return Math.hypot(t.box.x + t.box.w / 2 - this.frame.w / 2, t.box.y + t.box.h / 2 - this.frame.h / 2) }

  private pick(now: number): Track<Memo> | null {
    const list = this.pending(now).filter(t => {
      const d = t.data
      if (!d.shots.length) return false
      const waited = now - Math.max(d.since, d.lastRead), sharp = d.shots[0].sharp * (d.note ? 3 : 1)        // бумага вокруг цены пустая, мерка резкости на ней занижена.
      // смазанному кадру даём время смениться резким
      return sharp > 0.34 ? waited > 60 : sharp > 0.16 ? waited > 260 : waited > 900
    })
    list.sort((a, b) => a.data.reads.length - b.data.reads.length || a.data.lastRead - b.data.lastRead || this.offCentre(a) - this.offCentre(b))
    if (list[0] && this.gone.length < 6) return list[0]
    while (this.gone.length) {
      const t = this.gone[0]
      if (this.unread(t)) return t
      this.gone.shift()
      if (t !== this.job?.t && t.data.state === 'reading' && t.data.reads.length) this.giveUp(t)      // снимков больше нет, но цену уже видели
    }
    return list[0] ?? null
  }

  private async *readTag(t: Track<Memo>): AsyncGenerator<void, void> {
    const d = t.data, shot = d.shots.shift()!, now = performance.now()
    d.lastRead = now; d.tries++
    if (d.state === 'unreadable') { d.reads = []; d.helped = false }
    d.state = 'reading'
    if (!d.best || shot.sharp > d.best.sharp) d.best = shot
    // название и штрихкод нужны один раз, дальше хватает крупных строк
    const { reading, lineH, lines } = yield* d.note ? this.readNote(shot.img) : this.readImage(shot.img, d.look?.words.length ? 5 : 9)
    if (d.state !== 'reading') return                                  // пока читали, человек уже ввёл цену сам
    d.lineH = lineH / shot.px
    this.guard(reading)
    const look = lookOf(shot.img, shot.around, reading.value !== null ? wordsOf(lines, String(Math.floor(reading.value / 100))) : [])
    if (!d.look || look.words.length > d.look.words.length) d.look = look
    d.reads.push(reading)
    if (d.reads.length > 8) d.reads.shift()
    const events = this.late, away = !this.tracker.tracks.includes(t)
    const vote = this.vote(d.reads)
    if (vote) { this.settle(t, vote, events); return this.finish(t) }
    const good = d.reads.some(r => r.level !== 'low'), last = away && !d.shots.length
    if (d.reads.length >= (good ? 4 : 3) || last || (performance.now() - d.since > 4500 && d.reads.length > 1)) {
      this.finish(t); this.giveUp(t)
    }
  }

  /** Сами решить не смогли: дальше сервер или человек. */
  private giveUp(t: Track<Memo>) {
    const d = t.data, best = this.bestGuess(d.reads), last = !this.tracker.tracks.includes(t)
    if (best.value === null && last && !d.reads.some(r => /\d/.test(r.text))) { d.state = 'skipped'; return }      // цифр не было вовсе: это не ценник
    if (d.helped || this.waiting(t, best.value)) return
    if (!this.opt.rescan && this.open.check(best.value, d.look!, d.beside).verdict === 'maybe') best.reasons.unshift(PENDING)
    this.pend(t, best.value)
    this.late.push(this.event('help', t, best))
  }

  /** Этот же ценник уже ждёт ответа или его пропустили: второй раз не спрашиваем и сами не добавляем. */
  private waiting(t: Track<Memo>, value: number | null): boolean {
    const d = t.data, m = this.opt.rescan ? null : this.open.check(value, d.look!, d.beside, true)
    if (m?.verdict !== 'same' || m.key === d.key) return false
    Object.assign(d, { key: m.key!, state: this.fate.get(m.key!) ?? 'ask', value, shots: [], helped: true })
    return true
  }

  private pend(t: Track<Memo>, value: number | null) {
    const d = t.data
    Object.assign(d, { helped: true, state: 'ask', value, shots: [] })
    this.open.add({ key: d.key, value, look: d.look! }); this.fate.set(d.key, 'ask')
  }

  private finish(t: Track<Memo>) { const i = this.gone.indexOf(t); if (i >= 0) this.gone.splice(i, 1) }

  /** Правила магазина: чужая валюта и слишком большая цена не проходят сами. */
  private guard(r: Reading) {
    if (r.value === null) return
    if (r.currency) this.foreign = r.currency !== this.opt.currency
    else if (this.foreign) { r.reasons.unshift(`Рядом ценники в ${this.opt.currency === 'KZT' ? 'рублях' : 'тенге'}, а здесь знак валюты не виден`); if (r.level === 'high') r.level = 'medium' }
    if (r.currency && r.currency !== this.opt.currency) { r.reasons.unshift(r.currency === 'RUB' ? 'На ценнике рубли, а магазин считает в тенге' : 'На ценнике тенге, а магазин считает в рублях'); if (r.level === 'high') r.level = 'medium' }
    if (r.value > this.opt.maxPrice) { r.reasons.unshift('Цена больше предела магазина'); if (r.level === 'high') r.level = 'medium' }
  }

  /** Цена принимается, только если совпала на разных кадрах и ни одна другая не набрала столько же. */
  private vote(reads: Reading[]): Reading | null {
    const need = this.opt.strict ? 3 : 2, clean = (r: Reading) => !r.reasons.length, by = new Map<number, Reading[]>()
    for (const r of reads) if (r.value !== null) by.set(r.value, [...(by.get(r.value) ?? []), r])
    const g = [...by.values()].sort((a, b) => b.length - a.length)
    if (!g.length) return null
    const a = g[0], high = a.filter(r => r.level === 'high'), other = g[1]?.length ?? 0
    if (reads.some(r => r.currency && r.currency !== this.opt.currency)) return null      // хоть раз увидели чужую валюту
    // знак ₸ иногда читается лишней цифрой. Одно такое сомнение или один спор о почерке перекрывают три чистых кадра с той же ценой
    const dirty = a.filter(r => !clean(r)).length, sure = dirty === 0 || (dirty === 1 && a.length - dirty >= 3 && a.every(r => r.reasons.every(x => x === STRAY || x === DISPUTE)))
    // ни разу не было полной уверенности, но две модели сошлись на одной цене четыре раза подряд: этого тоже достаточно
    const steady = !this.opt.strict && !other && a.length >= 4 && a.length === reads.length && a.every(r => r.confidence >= 0.5)
    if ((high.length < 1 && !steady) || a.length < need || other >= a.length || (other && a.length < other + 2) || !sure) return null
    if (high.length < need && a.length < need + 1) return null
    const top = high.length ? high : [...a].sort((x, y) => y.confidence - x.confidence)
    return { ...top[0], confidence: 1 - top.slice(0, 3).reduce((p, r) => p * (1 - Math.min(0.98, r.confidence)), 1), currency: a.find(r => r.currency)?.currency ?? null }
  }

  private bestGuess(reads: Reading[]): Reading {
    const n = new Map<number | null, number>()
    for (const r of reads) n.set(r.value, (n.get(r.value) ?? 0) + (r.value === null ? 0.1 : 0.5 + r.confidence))
    const v = [...n].sort((a, b) => b[1] - a[1])[0][0]
    const r = reads.filter(x => x.value === v).sort((a, b) => b.confidence - a.confidence)[0]
    const alt = [...new Set([...reads.map(x => x.value), ...reads.flatMap(x => x.alternatives)])].filter((x): x is number => x !== null && x !== v)
    return { ...r, alternatives: alt.slice(0, 3), reasons: [...new Set(reads.filter(x => x.value === v).flatMap(x => x.reasons))] }
  }

  private settle(t: Track<Memo>, r: Reading, events: TagEvent[]) {
    const d = t.data
    d.value = r.value; d.shots = []
    if (this.waiting(t, r.value)) return
    if (!this.opt.rescan) {
      const m = this.memory.check(r.value!, d.look!, d.beside)
      if (m.verdict === 'same') { d.state = 'known'; events.push(this.event('known', t, r)); return }
      if (m.verdict === 'maybe') { this.pend(t, r.value); events.push(this.event('ask', t, { ...r, reasons: [SIMILAR] })); return }
    }
    d.state = 'counted'
    this.memory.add({ key: d.key, value: r.value!, look: d.look! })
    events.push(this.event('add', t, r))
  }

  private event(kind: TagEvent['kind'], t: Track<Memo>, r: Reading): TagEvent {
    const im = t.data.best!.img
    return { kind, id: t.id, key: t.data.key, value: r.value, confidence: r.confidence, currency: r.currency, alternatives: r.alternatives, reasons: r.reasons, text: r.text,
      look: pack(t.data.look!), crop: { data: im.data, w: im.w, h: im.h } }
  }

  /** Ответ сверху: сотрудник или сервер решили судьбу ценника. На retry без ценника в кадре возвращает вопрос человеку. */
  decide(key: string, value: number | null, state: 'counted' | 'skipped' | 'known' | 'ask' | 'retry'): TagEvent | null {
    const t = this.tracker.tracks.find(x => x.data.key === key), e = this.asked.get(key)
    if (state === 'retry' && !t) {                                     // переснять уже нельзя
      if (!e || !/\d/.test(e.text)) { this.fate.set(key, 'skipped'); return null }      // цифр не видел никто: это не ценник
      this.fate.set(key, 'ask')
      return { ...e, kind: 'ask', reasons: ['Ценник ушёл из кадра, цена не прочитана'] }
    }
    if (state === 'counted' || state === 'known' || state === 'retry') { this.open.forget(key); this.fate.delete(key) } else this.fate.set(key, state)
    if (state === 'counted' && value !== null) {
      const look = t?.data.look ?? (e && unpack(e.look))
      if (look) this.memory.add({ key, value, look })
    }
    if (!t) return null
    t.data.value = value
    if (state === 'retry') { t.data.state = 'unreadable'; t.data.reads = []; t.data.shots = []; t.data.lastRead = t.seen } else t.data.state = state
    return null
  }

  /** Отменённая или не принятая сервером запись: этот ценник снова можно считать. */
  forget(key: string) {
    this.memory.forget(key); this.open.forget(key); this.fate.delete(key)
    for (const t of this.tracker.tracks) if (t.data.key === key) this.fresh(t.data, t.seen)
  }

  private fresh(d: Memo, now: number) { Object.assign(d, { state: 'seen', value: null, key: uuid(), reads: [], shots: [], best: null, beside: new Set(), look: null, helped: false, idBad: 0, since: now, tries: 0 }) }

  private held: Track<Memo> | null = null
  /** Человек вводит цену этого ценника руками. Пока он печатает, рамка может уйти из кадра. */
  hold(id: number) {
    const t = this.tracker.tracks.find(x => x.id === id)
    if (!t || t.data.state === 'counted' || t.data.state === 'known') return
    this.held = t
    if (!t.data.best && t.data.shots[0]) t.data.best = t.data.shots[0]
    if (!t.data.look && t.data.best) t.data.look = lookOf(t.data.best.img, t.data.best.around, [])
    t.data.state = 'ask'
  }
  release(id: number) { const t = this.held; this.held = null; if (t?.id === id && t.data.state === 'ask') this.fresh(t.data, t.seen) }
  private asked = new Map<string, TagEvent>()
  rememberAsked(e: TagEvent) { if (e.kind === 'add') return; this.asked.set(e.key, e); if (this.asked.size > 40) this.asked.delete(this.asked.keys().next().value!) }

  /** Сервер подтвердил цену. Проверка на повтор та же, что и для прочитанного телефоном. */
  resolve(key: string, value: number, confidence: number): TagEvent | null {
    const e = this.asked.get(key), look = e && unpack(e.look)
    if (!e || !look) return null
    const t = this.tracker.tracks.find(x => x.data.key === key), out: TagEvent = { ...e, kind: 'add', value, confidence, reasons: [] }
    if (!this.opt.rescan) {
      const m = this.memory.check(value, look, t?.data.beside ?? new Set())
      if (m.verdict === 'same') out.kind = 'known'
      if (m.verdict === 'maybe') { out.kind = 'ask'; out.reasons = [SIMILAR] }
    }
    if (out.kind === 'ask') this.fate.set(key, 'ask'); else { this.open.forget(key); this.fate.delete(key) }
    if (out.kind === 'add') this.memory.add({ key, value, look })
    if (t) { t.data.value = value; t.data.state = out.kind === 'add' ? 'counted' : out.kind === 'known' ? 'known' : 'ask' }
    return out
  }

  /** Цену ввели руками: ценник запоминается как учтённый, даже если он уже ушёл из кадра. */
  manual(id: number, value: number): TagEvent {
    const t = this.held?.id === id ? this.held : this.tracker.tracks.find(x => x.id === id)
    this.held = null
    const none: TagEvent = { kind: 'manual', id, key: uuid(), value, confidence: 0, currency: null, alternatives: [], reasons: [], text: '', look: '', crop: null }
    if (!t) return none
    const d = t.data
    Object.assign(d, { value, state: 'counted', shots: [] })
    if (d.look) this.memory.add({ key: d.key, value, look: d.look })
    const im = d.best?.img
    return { ...none, key: d.key, look: d.look ? pack(d.look) : '', crop: im ? { data: im.data, w: im.w, h: im.h } : null }
  }

  /** Прочитать один вырезанный ценник. */
  async *readImage(img: Img, max = 9): AsyncGenerator<void, { reading: Reading; lineH: number; lines: string[] }> {
    const im = enhance(img)
    const k = Math.min(3, 416 / Math.max(im.w, im.h)), W = Math.max(64, Math.round(im.w * k / 32) * 32), H = Math.max(64, Math.round(im.h * k / 32) * 32)
    const o = await this.run('text', rgbNorm(resample(im, { x: 0, y: 0, w: im.w, h: im.h }, W, H), W, H, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]), [1, 3, H, W])
    let quads = decodeText(o.data, W, H, im.w / W, im.h / H)
    const height = (q: Quad) => (Math.hypot(q[0][0] - q[3][0], q[0][1] - q[3][1]) + Math.hypot(q[1][0] - q[2][0], q[1][1] - q[2][1])) / 2
    quads = quads.map(q => [height(q), q] as const).sort((a, b) => b[0] - a[0]).slice(0, max).map(x => x[1])
    yield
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
      if (wantsReader(ln.text)) { const v = await this.price(crop); applyReader(ln, v.text, v.min) }
      lines.push(ln)
      yield
    }
    const p = parsePrice(lines)
    let union: { value: number | null; conf: number } | null = null
    if (p.ids.length > 1) {
      const q = orderQuad(rectPoints(minAreaRect(p.ids.flatMap(i => quads[i]))))
      const v = await this.price(warpQuad(im, q)); union = { value: readerValue(v.text), conf: v.min }
    }
    const shape = { kopecks: false, lost: false }
    if (p.ids.length === 1) shape.lost = unread(crops[p.ids[0]], lines[p.ids[0]].text)
    if (p.value !== null && p.value % 100 === 0) {                      // целое число: не потеряно ли что-то вокруг
      const q = quads[p.ids[0]], ink = inkOf(crops[p.ids[0]])
      shape.kopecks = p.ids.length === 1 && smallTail(crops[p.ids[0]], String(p.value / 100).length)
      const near = 0.3 * lines[p.ids[0]].h, all = p.ids.flatMap(i => quads[i])            // цена у самого края вырезки: дальше могли быть ещё цифры
      if (all.some(([x, y]) => x < near || x > im.w - near || y < 1 || y > im.h - 1)) shape.lost = true
      const read = quads.filter((_, i) => /[\p{L}\d]/u.test(lines[i].text))
      if (!shape.kopecks) for (const part of [leftOf(im, q, ink, read), rightOf(im, quads[p.ids[p.ids.length - 1]], ink)]) {
        if (!part || shape.lost) continue
        if ('big' in part && part.big) { shape.lost = true; continue }                // знак вдвое крупнее самой цены: «1» перед мелкими «42»
        const v = await this.price(part); shape.lost = /\d/.test(v.text) && v.min >= 0.5
      }
    }
    const lh = p.ids.length ? Math.max(...p.ids.map(i => lines[i].h)) : lines[0]?.h ?? 0
    return { reading: judge(p, lines, union, shape), lineH: lh, lines: lines.map(l => l.text) }
  }

  /** Цена от руки на листке: одна строка, три модели. Клетка перед чтением отбеливается. */
  private async *readNote(img: Img): AsyncGenerator<void, { reading: Reading; lineH: number; lines: string[] }> {
    const im = enhance(img), k = Math.min(3, 416 / Math.max(im.w, im.h)), W = Math.max(64, Math.round(im.w * k / 32) * 32), H = Math.max(64, Math.round(im.h * k / 32) * 32)
    const o = await this.run('text', rgbNorm(resample(im, { x: 0, y: 0, w: im.w, h: im.h }, W, H), W, H, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]), [1, 3, H, W])
    const height = (q: Quad) => Math.hypot(q[0][0] - q[3][0], q[0][1] - q[3][1]), all = decodeText(o.data, W, H, im.w / W, im.h / H), big = Math.max(0, ...all.map(height)), quads = all.filter(q => height(q) > 0.45 * big)
    yield
    const none: Reading = { value: null, level: 'low', confidence: 0, currency: null, alternatives: [], reasons: ['цена не найдена'], text: '' }
    if (!quads.length) return { reading: none, lineH: 0, lines: [] }
    const q = quads.length === 1 ? quads[0] : orderQuad(rectPoints(minAreaRect(quads.flat()))), crop = warpQuad(im, q), hand = await this.price(warpQuad(bleach(img), q), 'hand')
    yield
    const price = await this.price(crop), w = Math.max(160, Math.ceil(crop.w / 32) * 32)
    yield
    const r = await this.run('rec', rgbNorm(crop, w, 48, [0.5, 0.5, 0.5], [0.5, 0.5, 0.5]), [1, 3, 48, w]), t = ctc(r.data, r.dims[1], r.dims[2], this.chars), h = height(q)
    const reading = agree({ text: hand.text, conf: hand.min }, { text: price.text, conf: price.min }, { text: t.text, conf: t.mean }, q.some(p => p[0] < 0.03 * h || p[0] > im.w - 0.03 * h) || covered(img, q))
    return { reading, lineH: h, lines: [t.text] }
  }

  private async price(crop: Img, model: 'price' | 'hand' = 'price') {
    const im = crop.w > 384 ? resample(crop, { x: 0, y: 0, w: crop.w, h: 48 }, 384, 48) : crop
    const { x, W } = priceInput(im), o = await this.run(model, x, [1, 1, 48, W])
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
    if (this.gone.length > 4 || (now - this.rush < 700 && !this.tracker.tracks.some(t => t.data.note && !t.missed && t.speed < 1))) return 'fast'
    const p = this.pending(now).sort((a, b) => this.offCentre(a) - this.offCentre(b))[0]
    if (!p) return null
    if (!this.inside(p, f)) return 'cut'
    const waited = now - p.born
    if (waited < 900) return null
    if (p.speed > 3) return 'fast'
    if (p.data.lineH && p.data.lineH < 15) return 'far'
    if (p.data.glare > 0.45 && p.data.tries > 1) return 'glare'
    if (p.data.lastSharp < (p.data.note ? 0.05 : 0.16)) return 'blur'
    return null
  }
}

/** Какая доля a лежит внутри b. */
function cover(a: Box, b: Box): number {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  return w > 0 && h > 0 ? w * h / Math.max(1, a.w * a.h) : 0
}

function overlap(a: Box, b: Box): boolean {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  return w > 0 && h > 0 && w * h > 0.25 * Math.min(a.w * a.h, b.w * b.h)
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
