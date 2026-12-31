import { expect, it } from 'vitest'
import { digits, fmt, parseInput, tagsWord, toMinor, toStr } from '../src/lib/money'

it('деньги без потерь', () => {
  for (const s of ['0.00', '0.05', '1250.50', '999999999.99', '-12.30']) expect(toStr(toMinor(s))).toBe(s)
  expect(toMinor('1250.5')).toBe(125050); expect(toMinor('7')).toBe(700)
  expect(digits(125050)).toBe('1\u00a0250,50'); expect(digits(100000000)).toBe('1\u00a0000\u00a0000')
  expect(fmt(52000, 'KZT')).toBe('520\u00a0₸'); expect(fmt('99.90', 'RUB')).toBe('99,90\u00a0₽')
})
it('ввод суммы', () => {
  expect(parseInput('200 000 000 000')).toBe(20000000000000); expect(digits(toMinor('4000000000000.50'))).toBe('4\u00a0000\u00a0000\u00a0000\u00a0000,50')
  expect(parseInput('1 250,5')).toBe(125050); expect(parseInput('12,')).toBe(1200)
  for (const s of ['', '0', '0,00', '-5', '1e5', '12,345', 'абв']) expect(parseInput(s)).toBeNull()
})
it('склонения', () => { expect(['1', '2', '5', '11', '21', '112'].map(n => tagsWord(Number(n)))).toEqual(['1 ценник', '2 ценника', '5 ценников', '11 ценников', '21 ценник', '112 ценников']) })
