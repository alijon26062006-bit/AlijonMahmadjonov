import { describe, expect, it } from 'vitest'
import cases from '../../shared/price_cases.json'
import { applyReader, judge, type ReadLine, readerValue } from '../src/vision/judge'
import { parseNumber, parsePrice } from '../src/vision/priceParser'

const fmt = (v: number | null) => (v === null ? null : (v / 100).toFixed(2))
const L = (text: string, x = 0, y = 0, w = 60, h = 30): ReadLine => ({ text, score: 0.97, x, y, w, h })

describe('общие примеры с сервером', () => {
  for (const c of cases as any[]) it(c.name, () => {
    const r = parsePrice(c.lines.map((l: any) => L(...(l as [string, number, number, number, number]))))
    if ('value' in c) expect(fmt(r.value)).toBe(c.value)
    if ('ambiguous' in c) expect(r.ambiguous).toBe(c.ambiguous)
    if ('currency' in c) expect(r.currency).toBe(c.currency)
  })
})

describe('числа', () => {
  for (const [raw, want] of [['1 250', '1250.00'], ['12 50', null], ['007', null], ['1,250', '1250.00'], ['1,25', '1.25'], ['12345678901', null], ['0', null], ['99.9', '99.90'], ['0,50', '0.50']] as const)
    it(raw, () => expect(fmt(parseNumber(raw))).toBe(want))
})

describe('две модели', () => {
  it('мелкие копейки восстанавливаются', () => {
    const l = L('12990'); applyReader(l, '129.90₽', 0.97)
    const r = judge(parsePrice([l]), [l], null)
    expect([r.value, r.level, r.currency]).toEqual([12990, 'high', 'RUB'])
  })
  it('несогласие никогда не принимается само', () => {
    const l = L('1250'); applyReader(l, '1280', 0.98)
    const r = judge(parsePrice([l]), [l], null)
    expect(r.level).toBe('medium'); expect(r.alternatives).toContain(128000)
  })
  it('значение модели цен', () => { expect(readerValue('~1250₸')).toBe(125000); expect(readerValue('12~50')).toBeNull() })
})

describe('сверка двух моделей', () => {
  const ln = (text: string, x: number, w: number, h: number, y = 0, reader: number | null = null, readerConf = 0.99) => ({ text, score: 0.98, x, y, w, h, reader, readerConf })
  it('обе прочитали одинаково: добавляем сами', () => { const l = [ln('1 250 ₸', 0, 200, 60, 0, 125000)]; expect(judge(parsePrice(l), l, null).level).toBe('high') })
  it('прочитали по-разному: спрашиваем и предлагаем вторую', () => { const l = [ln('1250', 0, 200, 60, 0, 725000)], r = judge(parsePrice(l), l, null); expect(r.level).toBe('medium'); expect(r.alternatives).toContain(725000) })
  it('«12» и «990» порознь не превращаются в 990', () => { const l = [ln('12', 0, 70, 60, 0, 1200), ln('990', 84, 110, 60, 0, 99000)]; expect(judge(parsePrice(l), l, null).level).not.toBe('high') })
  it('потерянная крупная цифра рядом не даёт добавить остаток', () => { const l = [{ ...ln('', 0, 50, 120), readerConf: 0.3 }, ln('18', 55, 70, 60, 5, 1800)]; expect(judge(parsePrice(l), l, null).level).not.toBe('high') })
  it('знак ₸, который OCR не знает, не мешает', () => { const l = [ln('5200', 0, 200, 80, 0, 520000), ln('', 210, 40, 40, 0, null, 0.99)]; applyReader(l[1], '₸', 0.99); const p = parsePrice(l), r = judge(p, l, null); expect(r.level).toBe('high'); expect(r.currency).toBe('KZT') })
  it('цифра, которую видит только одна модель, сама не добавляется', () => { const l = [ln('', 0, 50, 120)]; applyReader(l[0], '7', 0.99); expect(judge(parsePrice(l), l, null).level).not.toBe('high') })
})
