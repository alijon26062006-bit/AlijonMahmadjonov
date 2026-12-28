import { describe, expect, it } from 'vitest'
import type { Img } from '../src/vision/image'
import { compare, lookOf, Memory, pack, unpack, wordsOf } from '../src/vision/memory'
import { Motion, Tracker } from '../src/vision/tracker'

function noise(w: number, h: number, seed: number, cell = 8): Img {
  const d = new Uint8ClampedArray(w * h * 4), rnd = (x: number, y: number) => { const v = Math.sin(x * 127.1 + y * 311.7 + seed * 74.7) * 43758.5453; return v - Math.floor(v) }
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const v = 255 * rnd(Math.floor(x / cell), Math.floor(y / cell)), i = (y * w + x) * 4; d[i] = v; d[i + 1] = v * 0.8; d[i + 2] = 255 - v; d[i + 3] = 255 }
  return { data: d, w, h }
}
const cut = (s: Img, x0: number, y0: number, w: number, h: number, gain = 1, shake = 0): Img => {
  const d = new Uint8ClampedArray(w * h * 4)
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) for (let c = 0; c < 4; c++) d[(y * w + x) * 4 + c] = s.data[((y + y0) * s.w + x + x0) * 4 + c] * (c < 3 ? gain : 1) + (c < 3 ? Math.sin(x * 7 + y * 13) * shake : 0)
  return { data: d, w, h }
}
const det = (x: number, y: number, w = 100, h = 50) => ({ x, y, w, h, score: 0.9 })
const look = (seed: number, words: string[], gain = 1) => lookOf(cut(noise(300, 200, seed), 40, 40, 160, 96, gain, 6), cut(noise(300, 200, seed + 50), 20, 20, 240, 160, gain, 6), words)

describe('движение камеры', () => {
  it('находит сдвиг кадра', () => {
    const big = noise(400, 300, 3), m = new Motion()
    m.update(cut(big, 60, 60, 160, 120))
    const r = m.update(cut(big, 60 + 14, 60 - 6, 160, 120))
    expect(r.ok).toBe(true)
    // крупные клетки при шаге в 2 точки неразличимы в пределах одной точки
    expect(Math.abs(r.dx * 160 + 14)).toBeLessThan(1.5)
    expect(Math.abs(r.dy * 120 - 6)).toBeLessThan(1.5)
  })
})

describe('слежение', () => {
  it('держит номера, когда ценники едут вместе с камерой', () => {
    const t = new Tracker(() => ({}))
    t.update([det(100, 100), det(260, 100), det(420, 100)], 0, 1000, 600)
    const ids = t.tracks.map(x => x.id)
    for (let k = 1; k <= 8; k++) { t.shift(-0.03, 0, 1000, 600); t.update([det(100 - 30 * k, 100), det(260 - 30 * k, 100), det(420 - 30 * k, 100)], k * 100, 1000, 600) }
    expect(t.tracks.map(x => x.id)).toEqual(ids)
  })
  it('узнаёт ценник после короткого перекрытия рукой', () => {
    const t = new Tracker(() => ({}))
    t.update([det(300, 200)], 0, 1000, 600); t.update([det(300, 200)], 100, 1000, 600)
    const id = t.tracks[0].id
    for (let k = 2; k < 12; k++) t.update([], k * 100, 1000, 600)
    t.update([det(305, 203)], 1200, 1000, 600)
    expect(t.tracks[0].id).toBe(id)
  })
  it('даёт новый номер другому ценнику', () => {
    const t = new Tracker(() => ({}))
    t.update([det(100, 100)], 0, 1000, 600); t.update([det(100, 100), det(700, 400)], 100, 1000, 600)
    expect(new Set(t.tracks.map(x => x.id)).size).toBe(2)
  })
})

describe('память об учтённых', () => {
  const milk = wordsOf(['Молоко Пастеризованное', 'Амиран 3.2%', '4870001234567'], '520'), bread = wordsOf(['Хлеб Бородинский', '4870009876543'], '520')
  it('облик переживает запись в строку', () => { const l = look(1, milk); expect(unpack(pack(l))).toEqual(l); expect(pack(l).length).toBeLessThan(400) })
  it('узнаёт тот же ценник при другом свете', () => {
    const m = new Memory(); m.add({ key: 'a', value: 52000, look: look(1, milk) })
    expect(m.check(52000, look(1, milk, 0.7), new Set()).verdict).toBe('same')
  })
  it('рукописную бирку без слов узнаёт по окружению', () => {
    const m = new Memory(); m.add({ key: 'a', value: 52000, look: look(1, []) })
    expect(m.check(52000, look(1, [], 0.75), new Set()).verdict).toBe('same')
    expect(m.check(52000, look(9, []), new Set()).verdict).toBe('new')
  })
  it('одинаковая цена у разных товаров считается отдельно', () => {
    const m = new Memory(); m.add({ key: 'a', value: 52000, look: look(1, milk) })
    expect(m.check(52000, look(1, bread), new Set()).verdict).toBe('new')
  })
  it('два ценника, видимые одновременно, не повтор', () => {
    const m = new Memory(); m.add({ key: 'a', value: 52000, look: look(1, milk) })
    expect(m.check(52000, look(1, milk), new Set(['a'])).verdict).toBe('new')
  })
  it('другая цена на том же товаре: вопрос человеку', () => {
    const m = new Memory(); m.add({ key: 'a', value: 52000, look: look(1, milk) })
    expect(m.check(92000, look(1, milk), new Set()).verdict).toBe('maybe')
  })
  it('отменённый ценник можно учесть снова', () => {
    const m = new Memory(); m.add({ key: 'a', value: 52000, look: look(1, milk) }); m.forget('a')
    expect(m.check(52000, look(1, milk), new Set()).verdict).toBe('new')
  })
  it('сравнение симметрично', () => { const a = look(1, milk), b = look(4, bread); expect(compare(a, b)).toEqual(compare(b, a)) })
})
