// Быстрый сканер: ценник в рамке, один снимок, цену читает Claude. На телефоне никаких нейросетей, снимок нигде не хранится.
// Замерла картинка или прошла секунда: снимаем. Не прочиталось: приближаем и снимаем ещё. Прочиталось: ждём, пока ценник уберут.
import { B, findTag, type Tag, whole } from './tag'
import { api, ApiError } from '../lib/api'
import { fmt, toMinor } from '../lib/money'
import { uuid } from '../vision/engine'
import type { Img } from '../vision/image'
import { compare, lookOf, type Look, pack, unpack, wordsOf } from '../vision/memory'
import type { Currency } from '../vision/priceParser'
import type { Hint, Options, StepResult, TagEvent, TagState, ToWorker } from '../vision/types'

const PAUSE = 2000                               // столько после посчитанного ценника та же цена без названия не берётся
const T = 24, STILL = 6, MOVE = 28, GONE = 2, HOLD = 16, FLAT = 7, MAX_FLY = 6, ZOOM = [1, 1.7, 2.6]
export interface Answer { value: number | null; currency: Currency | null; sure: boolean; name?: string; torn?: boolean }     // torn: ценник есть, а цифры не разобрать
export interface Shot { jpeg: Blob; crop: TagEvent['crop']; look: Look }
export interface View { grey: Float32Array; mean: number; spread: number; tag?: Tag | null; box: { x: number; y: number; w: number; h: number } }
interface Scene {
  id: number; key: string; state: TagState; value: number | null; ref: Float32Array; moved: number; tries: number; fly: number; at: number
  reads: Answer[]; shot: Shot | null; done: boolean; gone: boolean; failed: string; peek: number | null; peekAt: number
  sent: number
  same: string                                    // под каким ключом посчитан ценник, который сейчас в кадре
  track: Tag | null                               // где сейчас этот ценник: пока он едет через рамку, это он же
  snapped: boolean                                // ценник снят целиком: можно убирать, цена дочитается сама
  moving: boolean                                 // сняли на ходу: цену могло обрезать краем, нужен второй снимок
}
const diff = (a: Float32Array, b: Float32Array) => { let s = 0; for (let i = 0; i < a.length; i++) s += Math.abs(a[i] - b[i]); return s / a.length }

const alike = (a: Look, b: Look) => compare({ ...a, words: [] }, { ...b, words: [] }).verdict === 'same'

/** Учтённые ценники. Название от Claude надёжнее картинки: разные товары по одной цене не путаются. Без названия сравниваем облик. */
class Memory {
  private list = new Map<string, { key: string; value: number; look: Look; at?: number }>()
  add(k: { key: string; value: number; look: Look; at?: number }) { this.list.delete(k.key); this.list.set(k.key, k) }
  forget(key: string) { this.list.delete(key) }
  /** Ценник до этой минуты был в кадре: пауза отсчитывается, когда его убрали. */
  seen(key: string, at: number) { const k = this.list.get(key); if (k) k.at = at }
  /** key: этот ценник уже посчитан, второй раз не берём. ask: похож на посчитанный раньше, решит человек. */
  has(value: number, look: Look, now: number, moving: boolean): { key: string } | 'ask' | null {
    let r: 'ask' | null = null
    for (const k of [...this.list.values()].reverse()) {
      if (k.value !== value) continue
      const a = look.words, b = k.look.words, both = Math.min(a.length, b.length), since = now - (k.at ?? -1e9)
      const like = (x: string[], y: string[]) => x.filter(w => y.some(v => v.includes(w) || w.includes(v))).length      // название могло попасть в кадр не целиком
      if (both ? like(a, b) === a.length || like(b, a) === b.length : since < PAUSE) return { key: k.key }
      if ((both && like(a, b) / both >= 0.5) || ((!both || moving) && (since < (moving ? 8000 : 4000) || alike(look, k.look)))) r = 'ask'
    }
    return r
  }
}

/** Когда снимать, что считать и что спрашивать. Камера и сеть снаружи, поэтому проверяется без телефона. */
export class SnapLogic {
  private scene: Scene | null = null
  private memory = new Memory()
  private once: { s: Scene; r: Answer; at: number }[] = []        // прочитаны один раз на ходу: ждём второй снимок, потом спросим
  private prev: Float32Array | null = null
  private still = 0
  private tag: Tag | null = null
  private past: Float32Array[] = []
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
  onShot: (key: string, shot: Shot) => void = () => {}            // снято: показать фото
  took = 0

  constructor(public opt: Options, private snap: (tight: number, long: number, tag: Tag | null) => Promise<Shot>, private ask: (jpeg: Blob, key: string) => Promise<Answer>, private clock = () => performance.now()) {}

  get backlog() { return this.flying + this.once.length }

  step(v: View, zoom: number, canZoom: boolean): StepResult {
    const now = this.clock()
    if (Math.abs(zoom - this.zoom) > 0.02) { this.zoom = zoom; this.settle = now + 350; this.rebase = true }
    this.overdue(3000)
    if (now >= this.settle && !this.held) this.look(v, now, canZoom)
    const s = this.scene, state: TagState = !s ? 'seen' : s.state
    const text = this.trouble && now < this.blocked + 1500 ? this.trouble : !s ? 'Поднесите ценник в рамку' : s.state === 'counted' ? 'Готово. Следующий ценник' : s.state === 'known' ? 'Этот уже посчитан. Следующий ценник' : s.state === 'reading' && s.snapped && !s.tries ? 'Снято! Можно следующий' : s.state === 'reading' ? (s.tries > 2 ? 'Не вижу цену. Поднесите ближе' : s.tries ? 'Приближаю, читаю ещё раз…' : 'Читаю цену…') : s.state === 'ask' ? 'Проверьте цену' : 'Следующий ценник'
    const hint: Hint = v.mean < 40 ? 'dark' : null
    return { tags: [{ id: s?.id ?? 0, box: v.box, state, value: s?.value ?? null }], events: this.events.splice(0), hint, text, backlog: this.backlog, idle: false, ms: { total: this.took, detect: 0, read: this.took },
      zoom: !canZoom ? 1 : s && !s.gone ? (s.done ? this.zoom : ZOOM[s.moving ? 0 : Math.min(s.tries, 2)]) : 1 }
  }

  private look(v: View, now: number, canZoom: boolean) {
    let s = this.scene
    if (s && this.rebase) s.ref = v.grey
    if (this.rebase) { this.rebase = false; this.prev = null; this.still = 0; this.past = [] }
    const jump = this.prev ? diff(v.grey, this.prev) : 0
    this.still = this.prev && jump < STILL ? this.still + 1 : 0
    // рука дрожит, но держит на месте: кадр почти тот же, что треть секунды назад. При проводке по полке он уже другой
    const t = v.tag ?? null, was = this.tag, full = whole(t) && !!was && Math.hypot(t!.x - was.x, t!.y - was.y) < 0.1 && Math.abs(t!.w - was.w) < 0.15
    this.tag = t
    // весь ценник в рамке два кадра подряд: снимаем сразу, замирать не нужно
    const calm = full || this.still >= 2 || (this.past.length === 4 && this.past.every(p => diff(v.grey, p) < HOLD))
    this.past.push(v.grey); if (this.past.length > 4) this.past.shift()
    if (s) {
      const d = diff(v.grey, s.ref)
      const k = s.track, near = t && k && Math.abs(t.x + t.w / 2 - k.x - k.w / 2) < 0.14 && Math.abs(t.y + t.h / 2 - k.y - k.h / 2) < 0.14
      if (near && jump < MOVE) s.track = t
      s.moved = (near ? jump > MOVE : d > MOVE) ? s.moved + 1 : 0
      if (near && jump > MOVE) s.track = null                               // на том же месте вдруг другая картинка: положили новый
      if (s.moved >= GONE) { this.leave(s); s = this.scene = null; this.armed = now }
      else if (!s.done && !s.moved) {
        // сняли на ходу, а теперь картинка замерла: сразу чёткий снимок, ответа на прошлый не ждём
        if (s.moving && calm && s.fly < MAX_FLY && now >= this.blocked) { s.moving = false; s.tries = 0; this.shoot(s, v, canZoom) }
        else if ((!s.fly || (s.moving && s.sent === 1 && now - this.last > 330)) && now >= s.at && now >= this.blocked) this.shoot(s, v, canZoom)
      }
      else if (s.done && s.state === 'counted' && d > 9 && d <= MOVE && !s.fly && now - s.peekAt > PAUSE && now >= this.blocked) { s.peekAt = now; void this.peek(s) }
    } else {
      this.armed ||= now
      if ((calm || now - this.armed > 700) && v.spread > FLAT && this.flying < MAX_FLY && now - this.last > 150 && now >= this.blocked) {
        this.scene = s = { id: this.next++, key: uuid(), state: 'reading', value: null, ref: v.grey, moved: 0, tries: 0, fly: 0, at: 0, reads: [], shot: null, done: false, gone: false, failed: '', peek: null, peekAt: 0, moving: false, snapped: false, track: null, sent: 0, same: '' }
        s.moving = !calm
        this.shoot(s, v, canZoom)
      }
    }
    this.prev = v.grey
  }

  /** Зум камеры добавляет деталей сам. Без него сначала шлём снимок крупнее, потом вырезаем середину. */
  private shoot(s: Scene, v: View, canZoom: boolean) {
    const n = s.moving ? 0 : s.tries, calm = !s.moving
    let mine: Shot
    if (!s.sent) s.ref = v.grey                                            // меняем образец позже, и два ценника смешаются в одну запись
    if (!s.sent && v.tag) s.track = v.tag
    if (calm && !n && whole(v.tag ?? null)) s.snapped = true
    const tag = calm && n < 2 && whole(v.tag ?? null) ? v.tag! : null
    s.sent++; s.fly++; this.flying++; this.last = this.clock()
    void this.read(canZoom || !n ? 1 : n % 2 ? 1 : 1.7, n ? 1280 : 800, s.key, sh => { mine = sh; s.shot ??= sh; if (calm && !n) this.onShot(s.key, sh) }, tag).then(r => this.answer(s, r, mine, calm), e => this.failed(s, e)).finally(() => { s.fly--; this.flying--; if (s.gone && !s.fly) this.close(s) })
  }

  private async read(tight: number, long: number, key: string, got: (s: Shot) => void, tag: Tag | null = null): Promise<Answer> {
    const shot = await this.snap(tight, long, tag), t0 = this.clock()
    got(shot)
    const r = await this.ask(shot.jpeg, key)
    shot.look.words = wordsOf([r.name ?? ''], '')                          // название отличает товары с одинаковой ценой
    this.took = this.clock() - t0; this.trouble = ''
    return r
  }

  private answer(s: Scene, r: Answer, shot: Shot, calm: boolean) {
    if (s.done) return
    s.failed = ''; s.shot = shot; s.reads.push(r)
    if (r.value === null) { s.tries++; s.at = this.clock() + (s.tries < 3 ? 0 : s.tries < 7 ? 1200 : 3000); return }
    const same = s.reads.filter(x => x.value === r.value && x.sure).length, other = s.reads.some(x => x.value !== null && x.value !== r.value)
    if (r.sure && same >= (this.opt.strict || other || !calm ? 2 : 1)) return this.settleOn(s, r)
    if (!r.sure || other) s.tries++
    if (s.reads.filter(x => x.value !== null).length >= 4 || (s.tries >= 3 && !r.sure)) return this.doubt(s, 'Claude не уверен в цене')
    s.at = this.clock()
  }

  private settleOn(s: Scene, r: Answer) {
    const { currency, maxPrice, rescan } = this.opt, v = r.value!
    if (r.currency && r.currency !== currency) return this.doubt(s, r.currency === 'RUB' ? 'На ценнике рубли, а магазин считает в тенге' : 'На ценнике тенге, а магазин считает в рублях')
    if (v > maxPrice) return this.doubt(s, `Цена больше предела магазина: ${fmt(maxPrice, currency)}`)
    const seen = rescan ? null : this.memory.has(v, s.shot!.look, this.clock(), s.moving)
    if (seen && seen !== 'ask') { s.done = true; s.value = v; s.state = 'known'; s.same = seen.key; this.memory.seen(seen.key, this.clock()); return this.emit('known', s, v, 0.95, r.currency) }
    if (seen) return this.doubt(s, 'Похожий ценник уже учтён. Это другой товар?')
    s.done = true; s.value = v; s.state = 'counted'; s.same = s.key; s.peekAt = this.clock()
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

  private leave(s: Scene) { s.gone = true; if (s.same) this.memory.seen(s.same, this.clock()); if (!s.fly) this.close(s) }
  /** Ценник убрали, а решения нет: молча он не пропадает, если на нём были цифры или подвела связь. */
  private close(s: Scene) {
    if (s.done) return
    const read = s.reads.filter(r => r.value !== null), v = read[0]?.value ?? null, seen = v !== null && read.every(r => r.value === v) && !this.opt.rescan ? this.memory.has(v, s.shot!.look, this.clock(), true) : null
    if (seen && seen !== 'ask') { s.done = true; return }                    // это тот, что только что посчитан
    if (read.length && !this.opt.strict && read.every(r => r.value === v && r.sure)) {
      const a = s.shot!.look.words, i = this.once.findIndex(o => { const b = o.s.shot!.look.words; return o.r.value === v && (!a.length || !b.length || a.some(w => b.some(x => x.includes(w) || w.includes(x)))) })
      if (i >= 0) { this.once.splice(i, 1); this.settleOn(s, read[0]) } else { this.once.push({ s, r: read[0], at: this.clock() }); s.done = true }
      return
    }
    if (read.length) this.doubt(s, 'Ценник убрали раньше, чем цена прочиталась точно')
    else if (s.shot && (s.failed || (s.snapped && s.reads.some(r => r.torn)))) this.doubt(s, s.failed || 'Цифры не разобрать')
    s.done = true
  }

  private overdue(ms: number) {
    const now = this.clock()
    for (const o of this.once.filter(o => now - o.at > ms)) {
      this.once.splice(this.once.indexOf(o), 1)
      const seen = this.opt.rescan ? null : this.memory.has(o.r.value!, o.s.shot!.look, now, true)
      if (!seen || seen === 'ask') this.doubt(o.s, 'Ценник убрали раньше, чем цена прочиталась точно')
    }
  }

  /** Тот же ценник, только цена попала в кадр куском или прочитана иначе. */
  private partOf(r: Answer, s: Scene, shot: Shot) {
    const a = shot.look.words, b = s.shot!.look.words, x = String(r.value! / 100), y = String((s.value ?? 0) / 100)
    return y.includes(x) || x.includes(y) || (a.length > 0 && b.length > 0 && a.some(w => b.includes(w)))
  }

  /** Учтённый листок могли подменить похожим: дважды подряд другая цена значит, что это новый. */
  private async peek(s: Scene) {
    s.fly++; this.flying++
    const key = uuid()
    let shot: Shot | null = null
    try {
      const r = await this.read(1, 900, key, x => { shot = x })
      if (this.scene !== s || r.value === null || !r.sure || r.value === s.value || this.partOf(r, s, shot!)) { s.peek = null; return }
      if (s.peek !== r.value) { s.peek = r.value; s.peekAt = 0; return }
      this.scene = { ...s, id: this.next++, key, state: 'reading', value: null, reads: [r], shot, done: false, fly: 0, tries: 0, sent: 1, moving: false, snapped: true, same: '', at: 0, peek: null }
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
    if (!this.flying) this.overdue(-1)
    return { tags: [], events: this.events.splice(0), hint: null, zoom: 1, backlog: this.backlog, idle: true, ms: { total: 0, detect: 0, read: 0 } }
  }

  tell(m: ToWorker): TagEvent | null {
    const s = this.scene
    if (m.t === 'options') Object.assign(this.opt, m.options)
    else if (m.t === 'known') for (const k of m.items) { const look = unpack(k.look); if (look) this.memory.add({ key: k.key, value: k.value, look }) }
    else if (m.t === 'forget') this.memory.forget(m.key)
    else if (m.t === 'hold') this.held = true
    else if (m.t === 'release') this.held = false
    else if (m.t === 'decide') {
      if (s?.key === m.key) { s.state = m.state === 'counted' ? 'counted' : 'skipped'; if (m.state === 'counted') s.same = m.key; s.value = m.value; s.peekAt = this.clock() }
      const k = this.looks.get(m.key); this.looks.delete(m.key)
      if (k && m.state === 'counted' && m.value !== null) this.memory.add({ key: m.key, value: m.value, look: k.look })
    } else if (m.t === 'manual') {
      this.held = false
      const x: Scene = s && !s.done ? s : { id: this.next++, key: uuid(), state: 'reading', value: null, ref: this.prev ?? new Float32Array(T * T), moved: 0, tries: 0, fly: 0, at: 0, reads: [], shot: null, done: false, gone: false, failed: '', peek: null, peekAt: 0, moving: false, snapped: false, track: null, sent: 0, same: '' }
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
  private mid = document.createElement('canvas')
  private big = document.createElement('canvas')
  private after = 0
  private lastAt = 0
  private canZoom = false
  readonly logic: SnapLogic

  constructor(readonly scope: string, options: Options, store: number) {
    this.tiny.width = this.tiny.height = T; this.mid.width = this.mid.height = B
    this.logic = new SnapLogic({ ...options }, (tight, long, tag) => this.shot(tight, long, tag), async (jpeg, key) => {
      const r = await api<{ value: string | null; currency: Currency | null; sure: boolean; name: string; torn: boolean }>('POST', `/stores/${store}/snap?key=${key}`, jpeg, 16000)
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
    const m = this.mid.getContext('2d', { willReadFrequently: true })!
    m.drawImage(v, a.x, a.y, a.w, a.h, 0, 0, B, B)
    const tag = findTag(m.getImageData(0, 0, B, B).data)
    const r = this.logic.step({ grey, tag, mean, spread: Math.sqrt(dev / grey.length), box: { x: a.x / v.videoWidth, y: a.y / v.videoHeight, w: a.w / v.videoWidth, h: a.h / v.videoHeight } }, zoom, this.canZoom)
    this.onStep(r)
    return true
  }

  private async shot(tight: number, long: number, tag: Tag | null): Promise<Shot> {
    const v = this.video!, a = this.area(v), m = tight > 1 ? 0 : 0.12          // с запасом по бокам: обрезанную цену видно, что она обрезана
    let w = Math.min(v.videoWidth, a.w / tight * (1 + 2 * m)), h = a.h / tight * (1 + m / 2), x = Math.max(0, a.x + a.w / 2 - w / 2), y = Math.max(0, a.y + a.h / 2 - h / 2)
    if (tag) {                                                            // ценник крупно, с полями: почерк читается лучше, а снимок легче
      const px = Math.max(tag.w * 0.3, 0.05), py = Math.max(tag.h * 0.3, 0.05), l = Math.max(0, tag.x - px), t = Math.max(0, tag.y - py)
      x = Math.max(0, a.x + l * a.w); y = Math.max(0, a.y + t * a.h)
      w = Math.min(v.videoWidth - x, (Math.min(1, tag.x + tag.w + px) - l) * a.w); h = Math.min(v.videoHeight - y, (Math.min(1, tag.y + tag.h + py) - t) * a.h)
    }
    const c = this.big, k = Math.min(1.5, long / Math.max(w, h)), g = c.getContext('2d', { willReadFrequently: true })!
    c.width = Math.round(w * k); c.height = Math.round(h * k); g.imageSmoothingQuality = 'high'
    g.drawImage(v, x, y, w, h, 0, 0, c.width, c.height)
    const small = (sx: number, sy: number, sw: number, sh: number, W: number): Img => {
      const t = document.createElement('canvas'); t.width = W; t.height = Math.round(W * sh / sw)
      const q = t.getContext('2d')!; q.imageSmoothingQuality = 'high'; q.drawImage(v, sx, sy, sw, sh, 0, 0, t.width, t.height)
      return { data: q.getImageData(0, 0, t.width, t.height).data, w: t.width, h: t.height }
    }
    const crop = small(x, y, w, h, 360), around = small(0, 0, v.videoWidth, v.videoHeight, 48)
    const jpeg = await new Promise<Blob | null>(r => c.toBlob(r, 'image/jpeg', 0.75))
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
