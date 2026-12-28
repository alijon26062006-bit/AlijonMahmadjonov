// Быстрый сканер: ценник в рамке, один снимок, цену читает Claude. На телефоне никаких нейросетей, снимок нигде не хранится.
// Замерла картинка или прошла секунда: снимаем. Не прочиталось: приближаем и снимаем ещё. Прочиталось: ждём, пока ценник уберут.
import { api, ApiError } from '../lib/api'
import { fmt, toMinor } from '../lib/money'
import { uuid } from '../vision/engine'
import type { Img } from '../vision/image'
import { compare, lookOf, type Look, pack, unpack, wordsOf } from '../vision/memory'
import type { Currency } from '../vision/priceParser'
import type { Hint, Options, StepResult, TagEvent, TagState, ToWorker } from '../vision/types'

const T = 24, STILL = 6, MOVE = 28, GONE = 3, FLAT = 7, MAX_FLY = 3, ZOOM = [1, 1.7, 2.6]
export interface Answer { value: number | null; currency: Currency | null; sure: boolean; name?: string }
export interface Shot { jpeg: Blob; crop: TagEvent['crop']; look: Look }
export interface View { grey: Float32Array; mean: number; spread: number; box: { x: number; y: number; w: number; h: number } }
interface Scene {
  id: number; key: string; state: TagState; value: number | null; ref: Float32Array; moved: number; tries: number; fly: number; at: number
  reads: Answer[]; shot: Shot | null; done: boolean; gone: boolean; failed: string; peek: number | null; peekAt: number
  sent: number
  moving: boolean                                 // сняли на ходу: цену могло обрезать краем, нужен второй снимок
}
const diff = (a: Float32Array, b: Float32Array) => { let s = 0; for (let i = 0; i < a.length; i++) s += Math.abs(a[i] - b[i]); return s / a.length }

const alike = (a: Look, b: Look) => compare({ ...a, words: [] }, { ...b, words: [] }).verdict === 'same'

/** Учтённые ценники. Название от Claude надёжнее картинки: разные товары по одной цене не путаются. Без названия сравниваем облик. */
class Memory {
  private list = new Map<string, { key: string; value: number; look: Look; at?: number }>()
  add(k: { key: string; value: number; look: Look; at?: number }) { this.list.delete(k.key); this.list.set(k.key, k) }
  forget(key: string) { this.list.delete(key) }
  /** Ценник всё ещё в кадре: отсчёт заново. */
  seen(value: number, at: number) { for (const k of this.list.values()) if (k.value === value && k.at && at - k.at < 4000) k.at = at }
  /** known: тот же ценник ещё в кадре; ask: похож на учтённый раньше, решит человек. */
  has(value: number, look: Look, now: number, moving: boolean): 'known' | 'ask' | null {
    let r: 'ask' | null = null
    for (const k of this.list.values()) {
      if (k.value !== value) continue
      const a = look.words, b = k.look.words, both = Math.min(a.length, b.length)
      const near = now - (k.at ?? -1e9) < 4000                              // та же цена сразу следом: телефон мог просто съехать по тому же ценнику
      const same = a.filter(w => b.some(x => x.includes(w) || w.includes(x))).length      // название могло попасть в кадр не целиком
      if (near && same) return 'known'
      if (near && (moving || both < 2) || (both && same / both >= 0.5) || ((!both || moving) && alike(look, k.look))) r = 'ask'
    }
    return r
  }
}

/** Когда снимать, что считать и что спрашивать. Камера и сеть снаружи, поэтому проверяется без телефона. */
export class SnapLogic {
  private scene: Scene | null = null
  private memory = new Memory()
  private prev: Float32Array | null = null
  private still = 0
  private armed = 0
  private last = -1e9
  private blocked = 0
  private settle = 0
  private zoom = 1
  private rebase = false
  private held = false
  private next = 1
  private flying = 0
  private events: TagEvent[] = []
  private looks = new Map<string, { value: number; look: Look }>()
  trouble = ''
  took = 0

  constructor(public opt: Options, private snap: (tight: number, long: number) => Promise<Shot>, private ask: (jpeg: Blob, key: string) => Promise<Answer>, private clock = () => performance.now()) {}

  get backlog() { return this.flying }

  step(v: View, zoom: number, canZoom: boolean): StepResult {
    const now = this.clock()
    if (Math.abs(zoom - this.zoom) > 0.02) { this.zoom = zoom; this.settle = now + 350; this.rebase = true }
    if (now >= this.settle && !this.held) this.look(v, now, canZoom)
    const s = this.scene, state: TagState = !s ? 'seen' : s.state
    const text = this.trouble && now < this.blocked + 1500 ? this.trouble : !s ? 'Поднесите ценник в рамку' : s.state === 'counted' ? 'Готово. Следующий ценник' : s.state === 'reading' ? (s.tries > 2 ? 'Не вижу цену. Поднесите ближе' : s.tries ? 'Приближаю, читаю ещё раз…' : 'Читаю цену…') : s.state === 'ask' ? 'Проверьте цену' : 'Следующий ценник'
    const hint: Hint = v.mean < 40 ? 'dark' : null
    return { tags: [{ id: s?.id ?? 0, box: v.box, state, value: s?.value ?? null }], events: this.events.splice(0), hint, text, backlog: this.flying, idle: false, ms: { total: this.took, detect: 0, read: this.took },
      zoom: !canZoom ? 1 : s && !s.gone ? (s.done ? this.zoom : ZOOM[Math.min(s.tries, 2)]) : 1 }
  }

  private look(v: View, now: number, canZoom: boolean) {
    let s = this.scene
    if (s && this.rebase) s.ref = v.grey
    if (this.rebase) { this.rebase = false; this.prev = null; this.still = 0 }
    if (s) {
      const d = diff(v.grey, s.ref)
      s.moved = d > MOVE ? s.moved + 1 : 0
      if (s.moved >= GONE) { this.leave(s); s = this.scene = null; this.prev = null; this.still = 0; this.armed = now }
      else if (!s.done) { if ((!s.fly || (s.moving && s.sent === 1 && now - this.last > 330)) && now >= s.at && now >= this.blocked) this.shoot(s, v, canZoom) }
      else if (s.state === 'counted' && d > 9 && !s.fly && now - s.peekAt > 1500 && now >= this.blocked) { s.peekAt = now; void this.peek(s) }
    } else {
      this.armed ||= now
      this.still = this.prev && diff(v.grey, this.prev) < STILL ? this.still + 1 : 0
      if ((this.still >= 2 || now - this.armed > 1000) && v.spread > FLAT && this.flying < MAX_FLY && now - this.last > 300 && now >= this.blocked) {
        this.scene = s = { id: this.next++, key: uuid(), state: 'reading', value: null, ref: v.grey, moved: 0, tries: 0, fly: 0, at: 0, reads: [], shot: null, done: false, gone: false, failed: '', peek: null, peekAt: 0, moving: false, sent: 0 }
        s.moving = this.still < 2
        this.shoot(s, v, canZoom)
      }
    }
    this.prev = v.grey
  }

  /** Зум камеры добавляет деталей сам. Без него сначала шлём снимок крупнее, потом вырезаем середину. */
  private shoot(s: Scene, v: View, canZoom: boolean) {
    const n = s.tries
    if (!n) s.ref = v.grey
    s.sent++; s.fly++; this.flying++; this.last = this.clock()
    void this.read(canZoom || !n ? 1 : n % 2 ? 1 : 1.7, n ? 1400 : 1000, s.key, sh => { s.shot = sh }).then(r => this.answer(s, r), e => this.failed(s, e)).finally(() => { s.fly--; this.flying--; if (s.gone && !s.fly) this.close(s) })
  }

  private async read(tight: number, long: number, key: string, got: (s: Shot) => void): Promise<Answer> {
    const shot = await this.snap(tight, long), t0 = this.clock()
    got(shot)
    const r = await this.ask(shot.jpeg, key)
    shot.look.words = wordsOf([r.name ?? ''], '')                          // название отличает товары с одинаковой ценой
    this.took = this.clock() - t0; this.trouble = ''
    return r
  }

  private answer(s: Scene, r: Answer) {
    if (s.done) return
    s.failed = ''; s.reads.push(r)
    if (r.value === null) { s.tries++; s.at = this.clock() + (s.tries < 3 ? 0 : s.tries < 7 ? 1200 : 3000); return }
    const same = s.reads.filter(x => x.value === r.value && x.sure).length, other = s.reads.some(x => x.value !== null && x.value !== r.value)
    if (r.sure && same >= (this.opt.strict || other || s.moving ? 2 : 1)) return this.settleOn(s, r)
    if (!r.sure || other) s.tries++
    if (s.reads.filter(x => x.value !== null).length >= 4 || (s.tries >= 3 && !r.sure)) return this.doubt(s, 'Claude не уверен в цене')
    s.at = this.clock()
  }

  private settleOn(s: Scene, r: Answer) {
    const { currency, maxPrice, rescan } = this.opt, v = r.value!
    if (r.currency && r.currency !== currency) return this.doubt(s, r.currency === 'RUB' ? 'На ценнике рубли, а магазин считает в тенге' : 'На ценнике тенге, а магазин считает в рублях')
    if (v > maxPrice) return this.doubt(s, `Цена больше предела магазина: ${fmt(maxPrice, currency)}`)
    const seen = rescan ? null : this.memory.has(v, s.shot!.look, this.clock(), s.moving)
    if (seen === 'known') { s.done = true; s.value = v; s.state = 'known'; this.memory.seen(v, this.clock()); return this.emit('known', s, v, 0.95, r.currency) }
    if (seen) return this.doubt(s, 'Похожий ценник уже учтён. Это другой товар?')
    s.done = true; s.value = v; s.state = 'counted'; s.peekAt = this.clock()
    this.memory.add({ key: s.key, value: v, look: s.shot!.look, at: this.clock() })
    this.emit('add', s, v, 0.95, r.currency)
  }

  private doubt(s: Scene, why: string) {
    const n = new Map<number, number>()
    for (const r of s.reads) if (r.value !== null) n.set(r.value, (n.get(r.value) ?? 0) + (r.sure ? 2 : 1))
    const all = [...n].sort((a, b) => b[1] - a[1]).map(x => x[0]), v = all[0] ?? null
    s.done = true; s.state = 'ask'; s.value = v
    if (v !== null) this.looks.set(s.key, { value: v, look: s.shot!.look })
    this.emit('ask', s, v, 0.5, s.reads.find(r => r.currency)?.currency ?? null, [why], all.slice(1, 4))
  }

  private failed(s: Scene, e: unknown) {
    const x = e instanceof ApiError ? e : null
    this.trouble = x?.code === 'offline' ? 'Нет связи: цены не читаются' : x?.message ?? 'Снимок не получился'
    this.blocked = s.at = this.clock() + (x ? 1500 : 500); s.failed = this.trouble
  }

  private leave(s: Scene) { s.gone = true; if (!s.fly) this.close(s) }
  /** Ценник убрали, а решения нет: молча он не пропадает, если на нём были цифры или подвела связь. */
  private close(s: Scene) {
    if (s.done) return
    if (s.reads.some(r => r.value !== null)) this.doubt(s, 'Ценник убрали раньше, чем цена прочиталась точно')
    else if (s.failed && s.shot) this.doubt(s, s.failed)
    s.done = true
  }

  /** Учтённый листок могли подменить похожим: дважды подряд другая цена значит, что это новый. */
  private async peek(s: Scene) {
    s.fly++; this.flying++
    const key = uuid()
    let shot: Shot | null = null
    try {
      const r = await this.read(1, 900, key, x => { shot = x })
      if (this.scene !== s || r.value === null || !r.sure || r.value === s.value) { s.peek = null; return }
      if (s.peek !== r.value) { s.peek = r.value; s.peekAt = 0; return }
      this.scene = { ...s, id: this.next++, key, state: 'reading', value: null, reads: [r], shot, done: false, fly: 0, tries: 0, sent: 1, moving: false, at: 0, peek: null }
      this.scene.ref = this.prev ?? s.ref
      this.opt.strict ? 0 : this.settleOn(this.scene, r)
    } catch (e) { this.failed(s, e) } finally { s.fly--; this.flying-- }
  }

  private emit(kind: TagEvent['kind'], s: Scene, value: number | null, confidence: number, currency: Currency | null, reasons: string[] = [], alternatives: number[] = []) {
    this.events.push({ kind, id: s.id, key: s.key, value, confidence, currency, reasons, alternatives, text: value === null ? '' : `${value / 100} ${s.reads.find(r => r.name)?.name ?? ''}`.trim(), look: s.shot ? pack(s.shot.look) : '', crop: s.shot?.crop ?? null })
  }

  /** Камера стоит на паузе: дождаться ответов и спросить про недочитанное. */
  idle(): StepResult {
    const s = this.scene
    if (s && !s.done && !s.fly) { this.close(s); this.scene = null }
    return { tags: [], events: this.events.splice(0), hint: null, zoom: 1, backlog: this.flying, idle: true, ms: { total: 0, detect: 0, read: 0 } }
  }

  tell(m: ToWorker): TagEvent | null {
    const s = this.scene
    if (m.t === 'options') Object.assign(this.opt, m.options)
    else if (m.t === 'known') for (const k of m.items) { const look = unpack(k.look); if (look) this.memory.add({ key: k.key, value: k.value, look }) }
    else if (m.t === 'forget') this.memory.forget(m.key)
    else if (m.t === 'hold') this.held = true
    else if (m.t === 'release') this.held = false
    else if (m.t === 'decide') {
      if (s?.key === m.key) { s.state = m.state === 'counted' ? 'counted' : 'skipped'; s.value = m.value; s.peekAt = this.clock() }
      const k = this.looks.get(m.key); this.looks.delete(m.key)
      if (k && m.state === 'counted' && m.value !== null) this.memory.add({ key: m.key, value: m.value, look: k.look })
    } else if (m.t === 'manual') {
      this.held = false
      const x: Scene = s && !s.done ? s : { id: this.next++, key: uuid(), state: 'reading', value: null, ref: this.prev ?? new Float32Array(T * T), moved: 0, tries: 0, fly: 0, at: 0, reads: [], shot: null, done: false, gone: false, failed: '', peek: null, peekAt: 0, moving: false, sent: 0 }
      this.scene = x; x.done = true; x.state = 'counted'; x.value = m.value; x.peekAt = this.clock() + 1e9
      if (x.shot) this.memory.add({ key: x.key, value: m.value, look: x.shot.look })
      this.emit('manual', x, m.value, 0, null)
      return this.events.pop()!
    }
    return null
  }
}

/** Снаружи выглядит как обычное зрение, поэтому экран сканера один. */
export class Snap {
  readonly snap = true
  ready = true; error = ''; progress = 1; backend = 'Claude'
  onStep: (r: StepResult) => void = () => {}
  onEvent: (e: TagEvent | null) => void = () => {}
  onState: () => void = () => {}
  private video: HTMLVideoElement | null = null
  private tiny = document.createElement('canvas')
  private big = document.createElement('canvas')
  private after = 0
  private lastAt = 0
  private canZoom = false
  readonly logic: SnapLogic

  constructor(readonly scope: string, options: Options, store: number) {
    this.tiny.width = this.tiny.height = T
    this.logic = new SnapLogic({ ...options }, (tight, long) => this.shot(tight, long), async (jpeg, key) => {
      const r = await api<{ value: string | null; currency: Currency | null; sure: boolean; name: string }>('POST', `/stores/${store}/snap?key=${key}`, jpeg, 10000)
      return { ...r, value: r.value === null ? null : toMinor(r.value) }
    })
  }
  zooms(on: boolean) { this.canZoom = on }

  /** Рамка по центру видимой части видео, в точках кадра. */
  private area(v: HTMLVideoElement) {
    const vw = v.videoWidth, vh = v.videoHeight, cw = v.clientWidth || vw, ch = v.clientHeight || vh, k = Math.max(cw / vw, ch / vh)
    const w = Math.min(0.88 * cw, 640) / k, h = Math.min(0.42 * ch, 0.8 * w * k) / k
    return { x: (vw - w) / 2, y: vh / 2 - h / 2 - 0.02 * ch / k, w, h }
  }

  async frame(v: HTMLVideoElement, zoom: number): Promise<boolean> {
    if (!v.videoWidth || v.readyState < 2) return false
    const wait = 80 - (performance.now() - this.lastAt)                   // 12 проверок в секунду хватает, телефон не греется
    if (wait > 0) await new Promise(r => setTimeout(r, wait))
    this.lastAt = performance.now(); this.video = v
    const a = this.area(v), g = this.tiny.getContext('2d', { willReadFrequently: true })!
    g.drawImage(v, a.x, a.y, a.w, a.h, 0, 0, T, T)
    const d = g.getImageData(0, 0, T, T).data, grey = new Float32Array(T * T)
    let mean = 0, dev = 0
    for (let i = 0; i < grey.length; i++) mean += grey[i] = 0.299 * d[i * 4] + 0.587 * d[i * 4 + 1] + 0.114 * d[i * 4 + 2]
    mean /= grey.length
    for (const x of grey) dev += (x - mean) ** 2
    const r = this.logic.step({ grey, mean, spread: Math.sqrt(dev / grey.length), box: { x: a.x / v.videoWidth, y: a.y / v.videoHeight, w: a.w / v.videoWidth, h: a.h / v.videoHeight } }, zoom, this.canZoom)
    this.onStep(r)
    return true
  }

  private async shot(tight: number, long: number): Promise<Shot> {
    const v = this.video!, a = this.area(v), m = tight > 1 ? 0 : 0.2           // с запасом по бокам: обрезанную цену видно, что она обрезана
    const w = Math.min(v.videoWidth, a.w / tight * (1 + 2 * m)), h = a.h / tight * (1 + m / 2), x = Math.max(0, a.x + a.w / 2 - w / 2), y = Math.max(0, a.y + a.h / 2 - h / 2)
    const c = this.big, k = Math.min(1.5, long / Math.max(w, h)), g = c.getContext('2d', { willReadFrequently: true })!
    c.width = Math.round(w * k); c.height = Math.round(h * k); g.imageSmoothingQuality = 'high'
    g.drawImage(v, x, y, w, h, 0, 0, c.width, c.height)
    const small = (sx: number, sy: number, sw: number, sh: number, W: number): Img => {
      const t = document.createElement('canvas'); t.width = W; t.height = Math.round(W * sh / sw)
      const q = t.getContext('2d')!; q.imageSmoothingQuality = 'high'; q.drawImage(v, sx, sy, sw, sh, 0, 0, t.width, t.height)
      return { data: q.getImageData(0, 0, t.width, t.height).data, w: t.width, h: t.height }
    }
    const crop = small(x, y, w, h, 360), around = small(0, 0, v.videoWidth, v.videoHeight, 48)
    const jpeg = await new Promise<Blob | null>(r => c.toBlob(r, 'image/jpeg', 0.8))
    if (!jpeg) throw new Error('снимок пустой')
    return { jpeg, crop, look: lookOf(crop, around, []) }
  }

  send(m: ToWorker) {
    if (m.t === 'idle') { setTimeout(() => this.onStep(this.logic.idle()), 150); return }
    const e = this.logic.tell(m)
    if (m.t === 'manual') queueMicrotask(() => this.onEvent(e))
  }
  close() { /* нечего закрывать */ }

  async learn(store: number, revision: number) {
    const rows = await api<{ id: number; key: string; fp: string | null; value: string | null; gone: boolean }[]>('GET', `/stores/${store}/revisions/${revision}/fingerprints?after=${this.after}`)
    if (!rows.length) return
    this.after = Math.max(this.after, ...rows.map(r => r.id))
    this.send({ t: 'known', items: rows.filter(r => !r.gone && r.fp && r.value !== null).reverse().map(r => ({ key: r.key, value: toMinor(r.value!), look: r.fp! })) })
    for (const r of rows) if (r.gone) this.send({ t: 'forget', key: r.key })
  }
}
let current: Snap | null = null
export function snapper(scope: string, options: Options, store: number): Snap {
  if (current?.scope !== scope) current = new Snap(scope, options, store)
  current!.send({ t: 'options', options })
  return current!
}
export const forgetSnap = (key: string) => current?.send({ t: 'forget', key })
