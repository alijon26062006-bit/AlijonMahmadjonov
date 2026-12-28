// Быстрый сканер: одна бумажка считается один раз, непрочитанное не пропадает молча.
import { describe, expect, it, vi } from 'vitest'
vi.mock('../src/lib/telegram', () => ({ initData: '' }))
import { ApiError } from '../src/lib/api'
import { type Answer, SnapLogic, type View } from '../src/scan/snap'
import { lookOf } from '../src/vision/memory'
import type { StepResult, TagEvent } from '../src/vision/types'

const px = (seed: number, i: number) => { const v = Math.sin(i * 127.1 + seed * 74.7) * 43758.5453; return 255 * (v - Math.floor(v)) }
const view = (seed: number, shake = 0): View => ({ grey: Float32Array.from({ length: 576 }, (_, i) => seed ? px(seed, i) + shake : 128), mean: 128, spread: seed ? 60 : 0, box: { x: 0, y: 0, w: 1, h: 1 } })
const img = (seed: number) => ({ w: 48, h: 32, data: Uint8ClampedArray.from({ length: 48 * 32 * 4 }, (_, i) => px(seed, i)) })
const ok = (rub: number, sure = true, currency: Answer['currency'] = null): Answer => ({ value: rub * 100, sure, currency })
const none: Answer = { value: null, sure: false, currency: null }

function stand(answer: (n: number, seed: number) => Answer | Error, opt = {}) {
  let now = 0, seed = 0, n = 0
  const zooms: number[] = [], all: TagEvent[] = []
  const l = new SnapLogic({ currency: 'KZT', maxPrice: 1e8, rescan: false, strict: false, ...opt },
    async () => ({ jpeg: { seed } as unknown as Blob, crop: null, look: lookOf(img(seed), img(seed + 500), []) }),
    async j => { const r = answer(++n, (j as any).seed); if (r instanceof Error) throw r; return r }, () => now)
  const go = async (sec: number, s: number, shake = false) => {
    seed = s; let r: StepResult | undefined
    const ev: TagEvent[] = []
    for (let i = 0; i < sec * 12; i++) { now += 83; r = l.step(view(s, shake ? (i % 2) * 12 : 0), 1, true); zooms.push(r.zoom); ev.push(...r.events); for (let k = 0; k < 6; k++) await Promise.resolve() }
    all.push(...ev); return ev.map(e => [e.kind, e.value === null ? null : e.value / 100])
  }
  return { l, go, all, zooms, shots: () => n }
}

describe('быстрый сканер', () => {
  it('десять бумажек по секунде: каждая по одному разу', async () => {
    const s = stand((_, seed) => ok(seed * 100)), got = []
    for (let i = 1; i <= 10; i++) got.push(...await s.go(1, i))
    expect(got).toEqual(Array.from({ length: 10 }, (_, i) => ['add', (i + 1) * 100])); expect(s.shots()).toBeLessThanOrEqual(11)
  })
  it('бумажку держат долго: считается один раз, лишних снимков нет', async () => {
    const s = stand(() => ok(300)); expect(await s.go(30, 1)).toEqual([['add', 300]]); expect(s.shots()).toBe(1)
  })
  it('рука дрожит: снимок всё равно через секунду', async () => { expect(await stand(() => ok(300)).go(1.6, 1, true)).toEqual([['add', 300]]) })
  it('пустая полка: ничего не снимаем', async () => { const s = stand(() => ok(1)); await s.go(5, 0); expect(s.shots()).toBe(0) })
  it('не прочиталось: приближает и читает ещё раз', async () => {
    const s = stand(n => n < 3 ? none : ok(300)); expect(await s.go(3, 1)).toEqual([['add', 300]]); expect(Math.max(...s.zooms)).toBeGreaterThan(2)
  })
  it('сомневается: берёт только подтверждённую цену, иначе спрашивает', async () => {
    expect(await stand(n => n === 1 ? ok(300, false) : ok(300)).go(3, 1)).toEqual([['add', 300]])
    expect(await stand(() => ok(300, false)).go(3, 1)).toEqual([['ask', 300]])
    expect(await stand(n => ok(n % 2 ? 300 : 800, n % 2 === 0)).go(4, 1)).toEqual([['ask', 300]])                     // то одно, то другое: решает человек
  })
  it('другая валюта и цена выше предела: вопрос', async () => {
    const s = stand(() => ok(300, true, 'RUB')); expect(await s.go(2, 1)).toEqual([['ask', 300]]); expect(s.all[0].reasons[0]).toContain('На ценнике рубли')
    expect(await stand(() => ok(300), { maxPrice: 10000 }).go(2, 1)).toEqual([['ask', 300]])
  })
  it('та же бумажка вернулась: сама второй раз не считается', async () => {
    const s = stand((_, seed) => ok(seed * 100)); await s.go(1, 1); await s.go(4, 2); expect(await s.go(2, 1)).toEqual([['ask', 100]])
    s.l.tell({ t: 'forget', key: s.all[0].key }); await s.go(1, 3); expect(await s.go(2, 1)).toEqual([['add', 100]])
  })
  it('одна цена у разных товаров: оба сразу, без вопроса; тот же товар: вопрос', async () => {
    const s = stand((_, seed) => ({ ...ok(300), name: seed === 2 ? 'Соль мелкая' : 'Сахар белый' })); await s.go(1, 1)
    expect(await s.go(1, 2)).toEqual([['add', 300]]); expect(await s.go(1, 3)).toEqual([['known', 300]])
    await s.go(5, 4); expect((await s.go(1, 5)).map(x => x[0])).toEqual(['known'])
  })
  it('вкусы одной марки по одной цене: второй не теряется молча', async () => {
    const s = stand((_, seed) => ({ ...ok(300), name: seed === 2 ? 'Сок Добрый вишня' : 'Сок Добрый яблоко' })); await s.go(1, 1); expect(await s.go(1, 2)).toEqual([['ask', 300]])
  })
  it('рука съехала и вернулась: без второго счёта и без вопросов', async () => {
    const s = stand(() => ok(300)); const got = []
    for (const v of [1, 2, 3, 1, 2]) got.push(...await s.go(0.9, v))
    expect(got.filter(x => x[0] !== 'known')).toEqual([['add', 300]])
  })
  it('дрожит рука: цена меньше чем за секунду, потом тишина', async () => { const s = stand(() => ok(300)); expect(await s.go(0.9, 1, true)).toEqual([['add', 300]]); expect(await s.go(10, 1, true)).toEqual([]) })
  it('нет связи: ждёт и дочитывает; убрали раньше: спрашивает', async () => {
    const off = new ApiError(0, 'offline', 'нет'), a = stand(n => n < 3 ? off : ok(300)); expect(await a.go(6, 1)).toEqual([['add', 300]])
    const b = stand((_, seed) => seed === 1 ? off : ok(200)); expect([...await b.go(1, 1), ...await b.go(4, 2)]).toEqual([['ask', null], ['add', 200]])
  })
  it('строгая проверка: читает дважды', async () => { const s = stand(() => ok(300), { strict: true }); expect(await s.go(3, 1)).toEqual([['add', 300]]); expect(s.shots()).toBe(2) })
})
