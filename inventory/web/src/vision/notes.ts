// Цена от руки на листке: рамки, названия и штрихкода нет, поэтому детектор ценников её не видит.
// Здесь ищется сама надпись: одна строка на ровном листе, вокруг которой больше ничего не написано.
import type { Box, Img, Quad } from './image'
import type { Reading } from './judge'
import { type Currency, parseNumber } from './priceParser'

const bounds = (q: Quad): Box => { const x = Math.min(...q.map(p => p[0])), y = Math.min(...q.map(p => p[1])); return { x, y, w: Math.max(...q.map(p => p[0])) - x, h: Math.max(...q.map(p => p[1])) - y } }
const join = (a: Box, b: Box): Box => { const x = Math.min(a.x, b.x), y = Math.min(a.y, b.y); return { x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, h: Math.max(a.y + a.h, b.y + b.h) - y } }
const gapX = (a: Box, b: Box) => Math.max(a.x - b.x - b.w, b.x - a.x - a.w), gapY = (a: Box, b: Box) => Math.max(a.y - b.y - b.h, b.y - a.y - a.h)

/** Строки текста кадра -> возможные цены от руки и все куски текста, оба в координатах карты. */
export function findNotes(quads: Quad[], im: Img): { notes: Box[]; texts: Box[] } {
  const texts = quads.map(bounds)
  // размашистые цифры находятся по одной: собираем их в строку
  const lines = texts.map(b => ({ ...b }))
  for (let again = true; again;) {
    again = false
    outer: for (let i = 0; i < lines.length; i++) for (let j = i + 1; j < lines.length; j++) {
      const a = lines[i], b = lines[j], big = Math.max(a.h, b.h), small = Math.min(a.h, b.h)
      if (small < 0.45 * big || gapX(a, b) > 0.8 * big || -gapY(a, b) < 0.5 * small) continue
      lines[i] = join(a, b); lines.splice(j, 1); again = true
      break outer
    }
  }
  const notes = lines.filter(b => b.h >= Math.max(10, 0.02 * im.h) && b.h < 0.4 * im.h && b.w > 0.8 * b.h && b.w < 9 * b.h
    && lines.every(o => o === b || o.h < 0.25 * b.h || Math.max(gapX(b, o), gapY(b, o)) > 1.2 * b.h) && paper(im, b))
  // запас вокруг цифр не должен упираться в край кадра: обрезанной считается только сама надпись
  const side = (from: number, to: number, pad: number, size: number) => {
    const m = 0.012 * size, a = from > m ? Math.max(m, from - pad) : 0, b = to < size - m ? Math.min(size - m, to + pad) : size
    return [a, b - a]
  }
  return { notes: notes.map(b => { const [x, w] = side(b.x, b.x + b.w, 0.45 * b.h, im.w), [y, h] = side(b.y, b.y + b.h, 0.2 * b.h, im.h); return { x, y, w, h } }), texts }
}

/** Вокруг надписи светлый одноцветный лист, клетка и линейка не мешают. */
function paper(im: Img, b: Box): boolean {
  const x0 = Math.max(0, Math.round(b.x - 0.6 * b.h)), x1 = Math.min(im.w, Math.round(b.x + b.w + 0.6 * b.h)), y0 = Math.max(0, Math.round(b.y - 0.4 * b.h)), y1 = Math.min(im.h, Math.round(b.y + 1.4 * b.h))
  const c: number[][] = [[], [], []], d = im.data
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) for (let k = 0; k < 3; k++) c[k].push(d[(y * im.w + x) * 4 + k])
  const n = c[0].length
  if (n < 60) return false
  const m = c.map(v => Float64Array.from(v).sort()[Math.floor(n * 0.6)])
  if (0.3 * m[0] + 0.59 * m[1] + 0.11 * m[2] < 85) return false
  let near = 0
  for (let i = 0; i < n; i++) if (Math.abs(c[0][i] - m[0]) < 34 && Math.abs(c[1][i] - m[1]) < 34 && Math.abs(c[2][i] - m[2]) < 34) near++
  return near > 0.55 * n
}

/** Сразу за надписью кончается бумага: край листа, палец или другой листок мог закрыть цифру. */
export function covered(im: Img, q: Quad): boolean {
  const b = bounds(q), d = im.data, y0 = Math.max(0, Math.round(b.y)), y1 = Math.min(im.h, Math.round(b.y + b.h)), c: number[][] = [[], [], []]
  for (let y = 0; y < im.h; y += 2) for (let x = 0; x < im.w; x += 2) for (let k = 0; k < 3; k++) c[k].push(d[(y * im.w + x) * 4 + k])
  const m = c.map(v => Float64Array.from(v).sort()[Math.floor(v.length * 0.6)])
  return [[b.x - 0.32 * b.h, b.x - 0.08 * b.h], [b.x + b.w + 0.08 * b.h, b.x + b.w + 0.32 * b.h]].some(([from, to]) => {
    let n = 0, far = 0
    for (let y = y0; y < y1; y++) for (let x = Math.max(0, Math.round(from)); x < Math.min(im.w, to); x++) { const i = (y * im.w + x) * 4; n++; if ([0, 1, 2].some(k => Math.abs(d[i + k] - m[k]) > 48)) far++ }
    return n < 4 || far > 0.3 * n
  })
}

/** Клетка и линейка бледнее чернил: всё, что ближе к бумаге, чем к чернилам, становится белым. */
export function bleach(im: Img): Img {
  const n = im.w * im.h, g = new Float32Array(n), d = im.data
  for (let i = 0; i < n; i++) g[i] = Math.min(d[i * 4], d[i * 4 + 1], d[i * 4 + 2]) * 0.4 + (d[i * 4] * 0.3 + d[i * 4 + 1] * 0.59 + d[i * 4 + 2] * 0.11) * 0.6
  // свет на листе неровный: бумагу измеряем по клеткам 5×3 и сглаживаем между ними
  const GX = 5, GY = 3, cell: number[] = []
  for (let j = 0; j < GY; j++) for (let i = 0; i < GX; i++) {
    const v: number[] = []
    for (let y = Math.floor(j * im.h / GY); y < (j + 1) * im.h / GY; y += 2) for (let x = Math.floor(i * im.w / GX); x < (i + 1) * im.w / GX; x += 2) v.push(g[y * im.w + x])
    v.sort((a, b) => a - b); cell.push(v[Math.floor(v.length * 0.75)] ?? 200)
  }
  const at = (x: number, y: number) => {
    const u = Math.min(GX - 1, Math.max(0, x * GX / im.w - 0.5)), w = Math.min(GY - 1, Math.max(0, y * GY / im.h - 0.5)), i = Math.min(GX - 2, u | 0), j = Math.min(GY - 2, w | 0), a = u - i, b = w - j
    return (cell[j * GX + i] * (1 - a) + cell[j * GX + i + 1] * a) * (1 - b) + (cell[(j + 1) * GX + i] * (1 - a) + cell[(j + 1) * GX + i + 1] * a) * b
  }
  const depth = new Float32Array(n)
  for (let y = 0, i = 0; y < im.h; y++) for (let x = 0; x < im.w; x++, i++) depth[i] = at(x, y) - g[i]
  const ink = Math.max(30, Float32Array.from(depth).sort()[Math.floor(n * 0.985)]), out = new Uint8ClampedArray(n * 4)
  for (let i = 0; i < n; i++) { out[i * 4] = out[i * 4 + 1] = out[i * 4 + 2] = 245 - 225 * Math.min(1, Math.max(0, (depth[i] / ink - 0.42) / 0.4)); out[i * 4 + 3] = 255 }
  return { data: out, w: im.w, h: im.h }
}

export const DISPUTE = 'проверки прочитали почерк по-разному'
export interface Vote { text: string; conf: number }
/** Число из ответа модели. Общая модель путает цифры от руки с похожими буквами. */
export function digits(s: string, letters = false): number | null {
  if (letters) s = s.replace(/[оОoODQ]/g, '0').replace(/[бb]/g, '6').replace(/[зЗ]/g, '3').replace(/[lI|!]/g, '1').replace(/(тг|тенге|руб|р|т)\.?$/i, '')
  s = s.replace(/[\s~₸₽]+/g, '').replace(/[-=.,]+$/, '')
  return /^\d+(\.\d{1,2})?$/.test(s) && !/^0\d/.test(s) ? parseNumber(s) : null
}

/** Три независимых мнения о цене от руки. Уверенно, только если с моделью почерка согласна ещё одна и никто твёрдо не спорит. */
export function agree(hand: Vote, price: Vote, ocr: Vote, cut: boolean): Reading {
  const v = [digits(hand.text), digits(price.text), digits(ocr.text, true)], c = [hand.conf, price.conf, Math.min(ocr.conf, 0.95)], sum = new Map<number, number>()
  v.forEach((x, i) => { if (x !== null) sum.set(x, (sum.get(x) ?? 0) + c[i] * [1.2, 1, 0.8][i]) })
  const top = [...sum].sort((a, b) => b[1] - a[1]), value = top[0]?.[0] ?? null, all = hand.text + price.text + ocr.text
  const currency: Currency | null = /₽|руб/i.test(price.text + ocr.text) ? 'RUB' : /₸|тг|тенге/i.test(all) ? 'KZT' : null
  const r: Reading = { value, level: 'low', confidence: 0, currency, alternatives: top.slice(1, 4).map(x => x[0]), reasons: [], text: ocr.text || price.text || hand.text }
  if (value === null) return { ...r, text: [ocr.text, price.text, hand.text].find(t => /\d/.test(t)) ?? '' }
  const yes = v.map((x, i) => (x === value ? c[i] : 0)).filter(Boolean), against = v.some((x, i) => x !== null && x !== value && c[i] >= 0.75)
  // модель почерка сомневается, но обе другие видят одно и то же, причём общая почти без сомнений
  const others = v[1] === value && v[2] === value && price.conf >= 0.6 && ocr.conf >= 0.95
  r.confidence = Math.round((yes.length > 1 ? 1 - yes.reduce((p, x) => p * (1 - 0.9 * x), 1) : yes[0] * 0.6) * 1000) / 1000
  if (cut) r.reasons.push('цена у края снимка')
  if (value < 1000) r.reasons.push('слишком маленькая цена')
  if (against) r.reasons.push(DISPUTE)
  r.level = yes.length > 1 && ((v[0] === value && hand.conf >= 0.7) || others) && !r.reasons.length ? 'high' : yes.length > 1 || yes[0] >= 0.8 ? 'medium' : 'low'
  return r
}
