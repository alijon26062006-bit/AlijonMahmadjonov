// Сверка двух моделей и уровень уверенности. Те же правила, что в server/app/vision/reader.py.
import { type Currency, type Line, type Parsed, parseNumber } from './priceParser'

export type Level = 'high' | 'medium' | 'low'
export interface ReadLine extends Line { reader?: number | null; readerConf?: number }
export interface Reading { value: number | null; level: Level; confidence: number; currency: Currency | null; alternatives: number[]; reasons: string[]; text: string }

export function readerValue(s: string): number | null {
  s = s.replace(/^[~₸₽.]+|[~₸₽.]+$/g, '')
  return /^\d+(\.\d{1,2})?$/.test(s) ? parseNumber(s) : null
}

/** Дополняет строку OCR тем, что умеет только модель цен: копейки и знак валюты. */
export function applyReader(ln: ReadLine, text: string, conf: number) {
  ln.reader = readerValue(text); ln.readerConf = conf
  if (conf < 0.8) return
  const od = ln.text.replace(/\D/g, ''), rd = text.replace(/\D/g, ''), letters = (ln.text.match(/\p{L}/gu) ?? []).length
  if (od && od === rd && text.includes('.') && !/\d\s*[.,=\-–]\s*\d/.test(ln.text) && letters <= 4 && !ln.text.includes('%')) ln.text = text.replace(/^~+|~+$/g, '')
  else if (text.includes('₸') && !ln.text.includes('₸') && letters <= 2) ln.text += ' ₸'
  else if (text.includes('₽') && !ln.text.includes('₽') && letters <= 2) ln.text += ' ₽'
}

export function judge(p: Parsed, lines: ReadLine[], union: { value: number | null; conf: number } | null): Reading {
  const r: Reading = { value: p.value, level: 'low', confidence: 0, currency: p.currency, alternatives: [...p.alternatives], reasons: [...p.reasons], text: lines.map(l => l.text).join(' | ').slice(0, 300) }
  if (p.value === null) return r
  const one = p.ids.length === 1 ? lines[p.ids[0]] : null
  const second = one ? one.reader ?? null : union?.value ?? null, sc = one ? one.readerConf ?? 0 : union?.conf ?? 0
  const agree = second !== null && second === p.value
  r.confidence = Math.round((agree ? Math.min(p.score, sc) : Math.min(p.score, 0.6) * (second === null ? 0.8 : 0.6)) * 1000) / 1000
  if (agree && !p.ambiguous && p.score >= 0.85 && sc >= 0.85) r.level = 'high'
  else if (agree || p.score >= 0.75) {
    r.level = 'medium'
    if (second !== null && !agree) { r.reasons.push('две проверки прочитали по-разному'); if (!r.alternatives.includes(second)) r.alternatives.unshift(second) }
  }
  return r
}
