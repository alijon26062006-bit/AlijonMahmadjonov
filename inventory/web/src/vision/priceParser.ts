// Какое из чисел на ценнике является текущей ценой.
// Те же правила, что в server/app/vision/price_parser.py; общие примеры: shared/price_cases.json.
// Деньги здесь это целые копейки (тиыны), чтобы не было ошибок округления.

export interface Line { text: string; score: number; x: number; y: number; w: number; h: number }
export type Currency = 'KZT' | 'RUB'

interface Cand {
  value: number; raw: string; score: number; h: number; weight: number; line: number
  old: boolean; isNew: boolean; perUnit: boolean; sign: boolean; split: boolean
}

export interface Parsed {
  value: number | null; raw: string; score: number; currency: Currency | null
  ambiguous: boolean; alternatives: number[]; reasons: string[]; ids: number[]
}

export const MAX_PRICE = 9_999_999_999
// \b в JavaScript не понимает кириллицу, поэтому границы слов заданы явно
const L = 'a-zа-яёәғқңөұүһі'
const B = `(?<![${L}0-9])`, E = `(?![${L}0-9])`
const re = (s: string, f = 'i') => new RegExp(s, f)

const KZT = re(`₸|${B}(тг|тнг|тенге|теңге|kzt)${E}|\\d\\s*тг|тенге|теңге`)
const RUB = re(`₽|${B}(руб|rub)${E}|руб\\.|рублей|\\d\\s*руб|\\d\\s*[рp]\\.?(?![${L}]|\\.?\\s*-\\s*[рp])`)
const NEW = /нов(ая|ой)|акци|(со|с уч[её]том) скидк|по карте|с картой|спец\s*цена|sale|жаңа|итог/i
const OLD = re(`стар(ая|ой)|${B}было${E}|без скидки|без карты|обычная|регулярная|ескі|до скидки|прежн`)
const PRICE_WORD = /цена|баға|стоимость|price/i
const NOT_PRICE = re(`${B}арт${E}|артикул|${B}код${E}|штрих|№|${B}(sku|id|тел|дата|гост|размер|р-р|size)${E}|since|${B}est${E}|${B}(инн|бин)${E}|скидка\\s*\\d+\\s*%|${B}кол-?во${E}|количество|${B}(остаток|срок)${E}|годен`)
// «Скидка 500 ₸»: это размер скидки, а не цена
const SAVING = /(скидка|экономия|выгода|экономите|жеңілдік)[^\d%]{0,12}$/i
const SAVING_WORD = /(?<!со )(?<!учетом )(?<!учётом )(скидк|экономи|выгод)/i
const UNTIL = /(?<!\p{L})(до|с|по|срок|годен|действ[\p{L}\d_]*)\s*(\d{1,2}[./-]|$)/imu
const DAY = /^(0?[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])$/
const PER_UNIT = re(`(${B}за${E}|/)\\s*(1|100|1000|10)?\\s*(кг|kg|г|гр|g|л|l|мл|ml|м|шт)${E}`)
const UNIT_AFTER = re(`^\\s*(кг|kg|гр|г|g|мл|ml|л|l|см|cm|мм|mm|м|m|шт|pcs|уп|%|°|вт|w|xl|мес|дн|сут|лет|в|v|гб|gb|тб|tb|мб|mb|мач|mah|гц|hz|квт|kw|дюйм|[рp]\\.?\\s*-\\s*[рp]|размер)(?![${L}])`)
const DATE = /(?<![\p{L}\d])\d{1,2}[./-]\d{1,2}[./-](\d{4}|\d{2})(?![\p{L}\d])|(?<![\p{L}\d])\d{1,2}:\d{2}(:\d{2})?(?![\p{L}\d])/gu
const NUMBER = /\d[\d \u00a0]*(?:[.,]\d+)*/g
const O_IN_NUMBER = /(?<=\d)[oоOОQ](?=[\doоOОQ.,\s]|$)/g

export function detectCurrency(text: string): Currency | null {
  const k = KZT.test(text), r = RUB.test(text)
  return k && !r ? 'KZT' : r && !k ? 'RUB' : null
}

/** «1 250», «125,50», «1.250,00» -> копейки. Непонятное -> null. */
export function parseNumber(raw: string): number | null {
  let s = raw.replace(/[ \u00a0]+/g, ' ').replace(/^[ .,]+|[ .,]+$/g, '')
  if (!s) return null
  s = s.replace(/\s*([.,])\s*/g, '$1')
  const at = Math.max(s.lastIndexOf('.'), s.lastIndexOf(','))
  let frac = ''
  if (at >= 0) {
    const tail = s.slice(at + 1)
    if (/^\d{1,2}$/.test(tail)) { frac = tail; s = s.slice(0, at) } else if (!/^\d{3}$/.test(tail)) return null
  }
  const g = s.split(/[ .,]/)
  if (g.some(p => !/^\d+$/.test(p))) return null
  if (g.length > 1 && (g[0].length > 3 || g.slice(1).some(p => p.length !== 3))) return null
  const d = g.join('')
  if (d.length > 8 || (d.length > 1 && d[0] === '0')) return null
  const v = Number(d) * 100 + Number((frac + '00').slice(0, 2))
  return v > 0 && v <= MAX_PRICE ? v : null
}

function fixO(t: string): string {
  for (;;) { const n = t.replace(O_IN_NUMBER, '0'); if (n === t) return t; t = n }
}

type L2 = Line & { ids: number[] }

/** Крупное «129» и мелкое «90» справа вверху: это 129.90. */
function mergeKopecks(lines: Line[]): L2[] {
  const used = new Set<number>(), out: L2[] = []
  lines.forEach((a, i) => {
    const ta = a.text.trim()
    if (!/^(\d{1,3}(?:[ \u00a0]\d{3})*|\d{1,6})$/.test(ta)) return
    for (let j = 0; j < lines.length; j++) {
      const b = lines[j]
      if (i === j || used.has(j)) continue
      const m = /^[.,]?(\d{2})\s*(₽|₸|р\.?|руб\.?|тг\.?|коп\.?|к\.?)?$/i.exec(b.text.trim())
      if (!m) continue
      const gap = b.x - (a.x + a.w), mid = b.y + b.h / 2
      if (b.h > 0.25 * a.h && b.h < 0.75 * a.h && gap > -0.35 * a.h && gap < 0.6 * a.h && mid > a.y - 0.35 * a.h && mid < a.y + a.h * 0.75) {
        used.add(i); used.add(j)
        out.push({ ...a, ids: [i, j], text: `${ta}.${m[1]} ${m[2] ?? ''}`.trim(), score: Math.min(a.score, b.score), w: b.x + b.w - a.x })
        break
      }
    }
  })
  return [...lines.map((l, k) => ({ ...l, ids: [k] })).filter((_, k) => !used.has(k)), ...out]
}

export function parsePrice(input: Line[]): Parsed {
  const lines = mergeKopecks(input)
  const res: Parsed = { value: null, raw: '', score: 0, currency: detectCurrency(lines.map(l => l.text).join('\n')), ambiguous: false, alternatives: [], reasons: [], ids: [] }
  const all = lines.map(l => l.text).join('\n'), dated = UNTIL.test(all), cands: Cand[] = []
  lines.forEach((ln, idx) => {
    let text = fixO(ln.text).replace(DATE, ' ')
    text = text.replace(/(?<=\d)\s*[=\-–—]\s*(\d{2})(?!\d)/g, '.$1')
    for (const m of text.matchAll(NUMBER)) {
      const raw = m[0].trim(), at = m.index
      const before = text.slice(Math.max(0, at - 24), at), after = text.slice(at + m[0].length)
      if (/\p{L}$/u.test(before) && !/(цена|баға|price|руб|тг|тенге)$/i.test(before)) continue
      const base = { score: ln.score, h: ln.h, line: idx, old: false, isNew: false, perUnit: false, sign: false, split: false, weight: 0 }
      const value = parseNumber(raw)
      if (value === null) {
        for (const part of raw.split(/[ \u00a0]+/)) {
          const v = parseNumber(part)
          if (v !== null && part.length >= 2) cands.push({ ...base, value: v, raw: part, weight: -0.35, split: true })
        }
        continue
      }
      if (UNIT_AFTER.test(after)) continue
      const c: Cand = { ...base, value, raw }
      if (NOT_PRICE.test(before) || (NOT_PRICE.test(ln.text) && !PRICE_WORD.test(ln.text))) c.weight -= 1
      if (SAVING.test(before) && !/^\s*%/.test(after)) c.weight -= 1.5
      if (dated && DAY.test(raw)) c.weight -= 2                               // «акция до 31.12»
      if (/[₸₽]|тг|тнг|тенге|теңге|руб|kzt|rub/i.test(before.slice(-4) + after.slice(0, 8)) || /^\s*[рp]\.?(\s|$)/i.test(after)) { c.weight += 0.35; c.sign = true }
      if (PRICE_WORD.test(before)) c.weight += 0.35
      const tail = after.slice(0, 14)
      c.perUnit = PER_UNIT.test(before.slice(-14) + '|' + tail) || /^\s*(₸|₽|тг|руб\.?)?\s*\//i.test(tail)
      c.isNew = NEW.test(ln.text); c.old = OLD.test(ln.text)
      const digits = raw.replace(/\D/g, '')
      if (digits.length === 1) c.weight -= 0.5
      if (digits.length >= 7 && !/[ .,\u00a0]/.test(raw)) c.weight -= 0.6
      cands.push(c)
    }
  })
  if (!cands.length) { res.reasons.push('цена не найдена'); return res }

  lines.forEach(ln => {
    const kind = NEW.test(ln.text) ? 'new' : OLD.test(ln.text) ? 'old' : PRICE_WORD.test(ln.text) ? 'price' : NOT_PRICE.test(ln.text) ? 'code' : ''
    if (!kind || /\d/.test(ln.text.replace(/\d+\s*%/g, ''))) return
    let best: Cand | null = null, bd = 1e9
    for (const c of cands) {
      const o = lines[c.line]
      const dx = Math.max(0, o.x - (ln.x + ln.w), ln.x - (o.x + o.w))
      const dy = o.y + o.h / 2 - (ln.y + ln.h / 2)
      if (dy < -0.6 * Math.max(ln.h, o.h)) continue
      const d = dx + Math.abs(dy) - o.h / 2
      if (d < bd) { best = c; bd = d }
    }
    if (best && bd < 3.5 * Math.max(ln.h, lines[best.line].h)) {
      for (const c of cands) if (c.line === best.line) {
        if (kind === 'price') c.weight += 0.3
        else if (kind === 'code') c.weight -= c.sign ? 0 : 1                 // «Артикул» отдельной строкой, число под ним
        else if (kind === 'new') c.isNew = true
        else c.old = true
      }
    }
  })

  const good = cands.filter(c => c.weight > -0.8)
  const top = Math.max(...(good.length ? good : cands).map(c => c.h), 1)
  for (const c of cands) {
    c.weight += 1.2 * Math.min(1, c.h / top)
    if (c.isNew && !c.old) c.weight += 0.9
    if (c.old) c.weight -= 1.1
    if (c.perUnit) c.weight -= 0.6
  }
  cands.sort((a, b) => b.weight - a.weight || b.h - a.h)
  const best = cands[0]
  if (best.weight < 0.45 && !(best.old && best.weight > -0.3)) {
    res.reasons.push('похоже на код, вес или дату, а не на цену')
    res.alternatives = [...new Set(cands.slice(0, 3).map(c => c.value))]
    return res
  }
  const others = cands.slice(1).filter(c => c.value !== best.value && c.weight > 0.3)
  Object.assign(res, { value: best.value, raw: best.raw, score: best.score, ids: lines[best.line].ids })
  res.alternatives = [...new Set(others.map(c => c.value))].slice(0, 3)
  if (others.length && best.weight - others[0].weight < 0.35) { res.ambiguous = true; res.reasons.push('на ценнике несколько похожих цен') }
  if (SAVING_WORD.test(all.replace(/скидк[аи]\s*[-–]?\s*\d+\s*%|\d+\s*%\s*скидк[аи]/gi, ''))) { res.ambiguous = true; res.reasons.push('на ценнике указана скидка, проверьте, что это цена') }
  if (best.perUnit) { res.ambiguous = true; res.reasons.push('это цена за вес или объём') }
  if (best.old) { res.ambiguous = true; res.reasons.push('видна только старая цена') }
  if (best.split) { res.ambiguous = true; res.reasons.push('непонятно, где кончается число') }
  return res
}
