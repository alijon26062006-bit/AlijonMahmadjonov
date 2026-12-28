// Цены от руки на листках в клетку: поиск надписи и сверка трёх мнений.
import { describe, expect, it } from 'vitest'
import type { Img, Quad } from '../src/vision/image'
import { agree, bleach, covered, digits, findNotes } from '../src/vision/notes'

const W = 288, H = 480
/** Лист в клетку: бумага 230, линии 175, чернила 40. */
function sheet(ink: [number, number, number, number][] = [], paper = 230): Img {
  const d = new Uint8ClampedArray(W * H * 4)
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) d.fill(ink.some(([a, b, w, h]) => x >= a && x < a + w && y >= b && y < b + h) ? 40 : x % 24 < 2 || y % 24 < 2 ? paper - 55 : paper, (y * W + x) * 4, (y * W + x) * 4 + 4)
  return { data: d, w: W, h: H }
}
const q = (x: number, y: number, w: number, h: number): Quad => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
const v = (text: string, conf = 0.95) => ({ text, conf })

describe('поиск надписи', () => {
  it('цифры, найденные по одной, это одна цена', () => {
    const n = findNotes([q(60, 200, 20, 36), q(90, 198, 24, 38), q(122, 202, 24, 34)], sheet()).notes
    expect(n).toHaveLength(1); expect(n[0].x).toBeLessThan(60); expect(n[0].x + n[0].w).toBeGreaterThan(146)
  })
  it('запас не упирается в край кадра, а обрезанная надпись упирается', () => {
    const [a] = findNotes([q(190, 200, 85, 36)], sheet()).notes, [b] = findNotes([q(200, 200, 88, 36)], sheet()).notes
    expect(a.x + a.w).toBeLessThan(W * 0.99); expect(b.x + b.w).toBe(W)
  })
  it('надпись среди другого текста это упаковка или обычный ценник', () => expect(findNotes([q(60, 200, 90, 36), q(60, 250, 120, 20)], sheet()).notes).toEqual([]))
  it('на тёмном фоне листка нет', () => expect(findNotes([q(60, 200, 90, 36)], sheet([], 70)).notes).toEqual([]))
})

it('клетка отбеливается, чернила остаются', () => {
  const im = bleach(sheet([[100, 200, 12, 40], [130, 200, 90, 40]])), at = (x: number, y: number) => im.data[(y * W + x) * 4]
  expect(at(24, 100)).toBeGreaterThan(200); expect(at(105, 220)).toBeLessThan(60)
})

it('сразу за цифрами кончается бумага: цифру могло закрыть', () => {
  const im = sheet([[100, 200, 80, 40]]), hand = sheet([[100, 200, 80, 40], [190, 150, 90, 200]])
  expect(covered(im, q(100, 200, 80, 40))).toBe(false); expect(covered(hand, q(100, 200, 80, 40))).toBe(true)
})

describe('сверка', () => {
  it('почерк и ещё одна модель согласны: уверенно', () => expect(agree(v('100'), v('100'), v('1оо'), false)).toMatchObject({ value: 10000, level: 'high' }))
  it('буквы вместо цифр у общей модели', () => { expect(digits('б6О', true)).toBe(66000); expect(digits('Сахар', true)).toBeNull(); expect(digits('00087')).toBeNull() })
  it('кто-то твёрдо спорит: спросить', () => expect(agree(v('100'), v('700'), v('100'), false)).toMatchObject({ value: 10000, level: 'medium', alternatives: [70000] }))
  it('общая модель спорит с двумя другими: спросить', () => expect(agree(v('820', 0.8), v('820', 0.8), v('920', 0.8), false).level).toBe('medium'))
  it('одной модели мало', () => expect(agree(v('100'), v('~', 0.9), v('Сахар'), false).level).not.toBe('high'))
  it('модель почерка сомневается, две другие твёрдо согласны', () => {
    expect(agree(v('160', 0.5), v('100', 0.7), v('100', 0.99), false)).toMatchObject({ value: 10000, level: 'high' })
    expect(agree(v('160', 0.9), v('100', 0.7), v('100', 0.99), false).level).toBe('medium'); expect(agree(v('160', 0.5), v('100', 0.7), v('100', 0.8), false).level).toBe('medium')
  })
  it('у края снимка могли остаться цифры', () => expect(agree(v('100'), v('100'), v('100'), true).level).toBe('medium'))
  it('тенге и рубли различаются', () => { expect(agree(v('100₸'), v('100₸'), v('100 тг'), false).currency).toBe('KZT'); expect(agree(v('100'), v('100₽'), v('100 руб'), false).currency).toBe('RUB') })
})
