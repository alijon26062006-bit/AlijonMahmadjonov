// Сверка двух моделей и уровень уверенности. Те же правила, что в server/app/vision/reader.py.
import { type Currency, type Line, type Parsed, parseNumber } from './priceParser'

export const STRAY = 'рядом с ценой есть ещё цифры'
export type Level = 'high' | 'medium' | 'low'
export interface ReadLine extends Line { reader?: number | null; readerConf?: number; alone?: boolean }
export interface Reading { value: number | null; level: Level; confidence: number; currency: Currency | null; alternatives: number[]; reasons: string[]; text: string }

export function readerValue(s: string): number | null {
  s = s.replace(/^[~₸₽.]+|[~₸₽.]+$/g, '')
  return /^\d+(\.\d{1,2})?$/.test(s) ? parseNumber(s) : null
}

/** Дополняет строку OCR тем, что умеет только модель цен: копейки и знак валюты. */
export function applyReader(ln: ReadLine, text: string, conf: number) {
  ln.reader = readerValue(text); ln.readerConf = conf
  if (conf < 0.8) return
  if (!/[\p{L}\d₸₽]/u.test(ln.text)) {                                    // общий OCR не увидел ничего: одиночная цифра или знак валюты
    const t = text.replace(/^~+|~+$/g, '')
    if (t) { ln.text = t; ln.score = Math.min(conf, 0.9); ln.alone = /\d/.test(t) }
    return
  }
  if (/^~*[₸₽]~*$/.test(text) && ln.text.trim().length <= 2) { ln.text = text.replace(/~/g, ''); return }      // отдельный знак ₸ OCR читает как «1» или «т»
  const od = ln.text.replace(/\D/g, ''), rd = text.replace(/\D/g, ''), letters = (ln.text.match(/\p{L}/gu) ?? []).length
  if (od && od === rd && text.includes('.') && !/\d\s*[.,=\-–]\s*\d/.test(ln.text) && letters <= 4 && !ln.text.includes('%')) ln.text = text.replace(/^~+|~+$/g, '')
  else if (text.includes('₸') && !ln.text.includes('₸') && letters <= 2) ln.text += ' ₸'
  else if (text.includes('₽') && !ln.text.includes('₽') && letters <= 2) ln.text += ' ₽'
}

/** Нужно ли читать строку моделью цен: есть цифры или OCR не разобрал ничего. */
export const wantsReader = (text: string) => /\d/.test(text) || !/\p{L}/u.test(text)

/** Вплотную к цене стоят цифры, которые в неё не вошли: «12» и «990» по отдельности или потерянная «1». */
function strayDigits(p: Parsed, lines: ReadLine[]): boolean {
  return p.ids.some(i => {
    const a = lines[i]
    return lines.some((b, j) => {
      if (p.ids.includes(j) || b.h < 0.33 * a.h) return false
      // модель цен уверена, что это не число (знак ₸, мусор); крупным кускам не верим
      const t = b.text.trim(), junk = b.reader === null && (b.readerConf ?? 0) >= 0.6 && b.h < 0.8 * a.h
      if (junk || (t && !/^[\d\s.,]+$/.test(t) && !(b.h >= 0.8 * a.h && /^[оОoOзЗбБlI|!]{1,2}$/.test(t)))) return false      // крупная «о» вплотную это скорее 0 или 9
      const gap = Math.max(b.x - a.x - a.w, a.x - b.x - b.w), my = b.y + b.h / 2
      return gap < 0.45 * Math.max(a.h, b.h) && gap > -0.6 * Math.max(a.h, b.h) && my > a.y - 0.2 * a.h && my < a.y + 1.05 * a.h
    })
  })
}

/** Что увидела геометрия: мелкие копейки в слитном числе и непрочитанные цифры рядом. */
export interface Shape { kopecks: boolean; lost: boolean }

export function judge(p: Parsed, lines: ReadLine[], union: { value: number | null; conf: number } | null, shape: Shape = { kopecks: false, lost: false }): Reading {
  const r: Reading = { value: p.value, level: 'low', confidence: 0, currency: p.currency, alternatives: [...p.alternatives], reasons: [...p.reasons], text: lines.map(l => l.text).join(' | ').slice(0, 300) }
  if (p.value === null) return r
  const one = p.ids.length === 1 ? lines[p.ids[0]] : null
  const second = one ? one.reader ?? null : union?.value ?? null, sc = one ? one.readerConf ?? 0 : union?.conf ?? 0
  const agree = second !== null && second === p.value
  r.confidence = Math.round((agree ? Math.min(p.score, sc) : Math.min(p.score, 0.6) * (second === null ? 0.8 : 0.6)) * 1000) / 1000
  const stray = strayDigits(p, lines), alone = p.ids.some(i => lines[i].alone)
  if (shape.kopecks) {                                                  // обе модели слили «129⁹⁰» в 12990
    r.alternatives = [r.value!, ...r.alternatives].slice(0, 3); r.value = Math.round(r.value! / 100); r.level = 'medium'; r.confidence = Math.min(r.confidence, 0.6)
    r.reasons.push('последние цифры мелкие, похоже на копейки')
    return r
  }
  if (stray || shape.lost) r.reasons.push(STRAY)
  // цена обычно самая крупная надпись. Мелкое число без знака валюты похоже на код, а сама цена могла не прочитаться
  const top = Math.max(0, ...lines.filter((l, i) => !p.ids.includes(i) && /\p{L}{2}/u.test(l.text)).map(l => l.h))
  const minor = Math.max(...p.ids.map(i => lines[i].h)) < 1.1 * top && !p.ids.some(i => /[₸₽]|тг|тенге|руб/i.test(lines[i].text))
  if (minor) r.reasons.push('это не самая крупная надпись на ценнике')
  const tiny = p.value < 1000                                           // «8»: скорее обрывок числа, чем цена
  if (alone) r.reasons.push('цифры увидела только одна проверка')
  if (tiny) r.reasons.push('слишком маленькая цена')
  if (agree && !stray && !shape.lost && !alone && !minor && !tiny && !p.ambiguous && p.score >= 0.85 && sc >= 0.85) r.level = 'high'
  else if (agree || p.score >= 0.75) {
    r.level = 'medium'
    if (second !== null && !agree) { r.reasons.push('две проверки прочитали по-разному'); if (!r.alternatives.includes(second)) r.alternatives.unshift(second) }
  }
  return r
}
