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
