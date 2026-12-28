// Память об учтённых ценниках: узнаёт ценник, к которому вернулись.
// Время не используется: сравнивается облик, текст и то, что вокруг.
import { type Box, type Img, resample, toGray } from './image'

export interface Look { tag: string; around: string; color: number[]; words: string[] }
export type Verdict = 'new' | 'same' | 'maybe'
export interface Known { key: string; value: number | null; look: Look }

function dhash(im: Img, W: number, H: number): string {
  const g = toGray(resample(im, { x: 0, y: 0, w: im.w, h: im.h }, W + 1, H))
  let s = '', nib = 0, n = 0
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = y * (W + 1) + x
    nib = (nib << 1) | (g[i] > g[i + 1] ? 1 : 0)
    if (++n % 4 === 0) { s += nib.toString(16); nib = 0 }
  }
  return s
}

const BITS = [0, 1, 1, 2, 1, 2, 2, 3, 1, 2, 2, 3, 2, 3, 3, 4]
function differ(a: string, b: string): number {
  if (!a || a.length !== b.length) return 1
  let d = 0
  for (let i = 0; i < a.length; i++) d += BITS[parseInt(a[i], 16) ^ parseInt(b[i], 16)]
  return d / (a.length * 4)
}

function short(w: string): string {
  let h = 2166136261
  for (let i = 0; i < w.length; i++) h = Math.imul(h ^ w.charCodeAt(i), 16777619)
  return (h >>> 0).toString(36).slice(-5)
}

/** Штрихкод хранится цифрами: у соседних вкусов одной марки отличаются только последние. */
const CODE = /^N\d{8,14}$/
function ean(d: string): boolean {
  if (d.length !== 13 && d.length !== 8) return false
  let s = 0
  for (let i = 0; i < d.length - 1; i++) s += +d[i] * ((d.length - i) % 2 ? 1 : 3)
  return (10 - s % 10) % 10 === +d[d.length - 1]
}
/** Сравнение штрихкодов: тот же, точно другой, возможно другой, или сказать нельзя (OCR ошибается на цифру). */
function codes(a: string[], b: string[]): 'same' | 'other' | 'doubt' | null {
  const x = a.filter(w => CODE.test(w)).map(w => w.slice(1)), y = b.filter(w => CODE.test(w)).map(w => w.slice(1))
  let r: 'other' | 'doubt' | null = null
  for (const p of x) for (const q of y) {
    if (p === q) return 'same'
    if (p.length !== q.length) continue
    let d = 0
    for (let i = 0; i < p.length; i++) if (p[i] !== q[i]) d++
    if (d > 1) r = (ean(p) && ean(q)) || d > 3 ? 'other' : r ?? 'doubt'
  }
  return r
}

/** Слова, которые отличают товар: название, штрихкод, артикул. Служебные слова и сама цена не в счёт. */
export function wordsOf(lines: string[], priceDigits: string): string[] {
  const skip = /^(цена|тенге|теңге|баға|старая|новая|акция|скидка|руб|рублей|тг|шт|штука|каз|рф|tjs|kzt|rub)$/
  const out = new Set<string>()
  for (const l of lines) for (const w of l.toLowerCase().replace(/ё/g, 'е').match(/\p{L}{4,}|\d{5,}/gu) ?? []) if (!skip.test(w) && w !== priceDigits) out.add(/^\d{8,14}$/.test(w) ? 'N' + w : /^\d/.test(w) ? 'n' + short(w) : short(w))
  return [...out].slice(0, 14)
}

export function lookOf(tag: Img, around: Img, words: string[]): Look {
  const c = resample(around, { x: 0, y: 0, w: around.w, h: around.h }, 4, 3), color: number[] = []
  for (let i = 0; i < c.data.length; i += 4) {                             // цвет без яркости: свет меняется, товар нет
    const s = c.data[i] + c.data[i + 1] + c.data[i + 2] + 30
    color.push(Math.round((c.data[i] + 10) * 99 / s), Math.round((c.data[i + 1] + 10) * 99 / s))
  }
  return { tag: dhash(tag, 12, 8), around: dhash(around, 12, 12), color, words }
}

export const pack = (l: Look) => ['1', l.tag, l.around, l.color.join('.'), l.words.join('.')].join('|')
export function unpack(s: string): Look | null {
  const p = s.split('|')
  return p[0] === '1' && p.length === 5 ? { tag: p[1], around: p[2], color: p[3].split('.').map(Number), words: p[4] ? p[4].split('.') : [] } : null
}

/** Насколько отличается рисунок самих ценников, без окружения: 0 тот же, около 0.5 другой. */
export const unlike = (a: Look, b: Look) => differ(a.tag, b.tag)

/** Окружение отличается сильнее, чем бывает у того же ценника с другого ракурса. */
const ELSEWHERE = 0.44

export function compare(a: Look, b: Look): { verdict: Verdict; score: number } {
  const code = codes(a.words, b.words), A = a.words.filter(w => !CODE.test(w)), B = b.words.filter(w => !CODE.test(w)), one = code === 'same' ? 1 : 0
  const both = Math.min(A.length, B.length) + one, shared = A.filter(w => B.includes(w)).length + one
  const tag = differ(a.tag, b.tag), ctx = differ(a.around, b.around)
  const col = a.color.reduce((s, v, i) => s + Math.abs(v - (b.color[i] ?? 0)), 0) / Math.max(a.color.length, 1)
  if (code === 'other') return { verdict: 'new', score: 0 }
  if (both >= 2) {                                                          // на ценнике есть текст: он надёжнее картинки
    const t = shared / both
    // слова совпали не все («вишня» и «клубника»), или место на полке другое: возможно, это другой товар. Решит человек
    const odd = A.some(w => !B.includes(w)) && B.some(w => !A.includes(w))
    if (t >= 0.6) return { verdict: code === 'doubt' || (code !== 'same' && odd) || ctx > ELSEWHERE ? 'maybe' : 'same', score: 1 + t }
    if (t <= 0.2) return { verdict: 'new', score: t }
  } else if (shared === 1 && both === 1 && tag < 0.35) return { verdict: 'same', score: 1 }
  // рукописные и пустые ценники различаются по тому, что вокруг
  const s = 1 - (0.35 * Math.min(1, tag / 0.45) + 0.45 * Math.min(1, ctx / 0.45) + 0.2 * Math.min(1, col / 6))
  // название совпало, а картинка нет: возможно, это другой ракурс того же ценника. Решит человек
  return { verdict: s > 0.52 ? 'same' : s > 0.33 || shared > 0 ? 'maybe' : 'new', score: s }
}

export class Memory {
  private list: Known[] = []
  private keys = new Set<string>()

  add(k: Known) { if (this.keys.has(k.key)) return; this.keys.add(k.key); this.list.push(k); if (this.list.length > 6000) this.keys.delete(this.list.shift()!.key) }
  forget(key: string) { if (this.keys.delete(key)) this.list = this.list.filter(k => k.key !== key) }
  get size() { return this.list.length }

  /** open: ищем среди ждущих ответа, у них цена ещё не точная.
   *  Был ли такой ценник учтён. visible: ключи ценников, которые видны прямо сейчас отдельно от этого. */
  check(value: number | null, look: Look, visible: Set<string>, open = false): { verdict: Verdict; key?: string } {
    let best: { verdict: Verdict; key?: string; score: number } = { verdict: 'new', score: -1 }
    let twin = false                                                         // рядом стоит точно такой же: ряд одинаковых ценников
    for (const k of this.list) {
      if (visible.has(k.key)) { twin ||= k.value === value && compare(look, k.look).verdict !== 'new'; continue }                                     // оба в кадре одновременно: это два разных ценника
      const r = compare(look, k.look)
      // тот же товар, но прочитана другая цена: одно из чтений неверно, решит человек
      if (k.value !== value) { if (r.verdict === 'same' && Math.min(look.words.length, k.look.words.length) >= 3) r.verdict = open ? 'same' : 'maybe'; else continue }
      if (r.verdict !== 'new' && r.score > best.score && !(best.verdict === 'same' && r.verdict === 'maybe')) best = { ...r, key: k.key }
    }
    if (twin && best.verdict === 'same') best.verdict = 'maybe'
    return best
  }
}

/** Область вокруг ценника: по ней отличаются одинаковые бирки на разных вещах. */
export function surround(b: Box): Box {
  const w = b.w * 2.4, h = b.h * 3.2
  return { x: b.x + b.w / 2 - w / 2, y: b.y + b.h / 2 - h / 2, w, h }
}
