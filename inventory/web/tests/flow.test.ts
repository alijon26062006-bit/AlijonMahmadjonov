// Судьба ценника в движке: ничего не пропадает молча и ничего не считается дважды.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Engine, type Frame } from '../src/vision/engine'
import { type Img, resample } from '../src/vision/image'
import { compare, lookOf, Memory, wordsOf } from '../src/vision/memory'
import type { Reading } from '../src/vision/judge'

const W = 640, H = 360
function picture(seed: number): Img {
  const d = new Uint8ClampedArray(W * H * 4)
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const v = Math.sin((x >> 4) * 127.1 + (y >> 4) * 311.7 + seed * 74.7) * 43758.5453, i = (y * W + x) * 4; d[i] = d[i + 1] = d[i + 2] = 255 * (v - Math.floor(v)); d[i + 3] = 255 }
  return { data: d, w: W, h: H }
}
const read = (value: number | null, level: Reading['level'] = 'high', words = ['Молоко Амиран', '4870001234567']): Reading & { words: string[] } =>
  ({ value, level, confidence: 0.95, currency: null, alternatives: [], reasons: [], text: value === null ? 'иии 7' : String(value / 100), words })

/** Настоящий движок, настоящие слежение и память. Подменены только сами нейросети. */
function stand(says: () => ReturnType<typeof read>, opt = {}) {
  const e: any = new Engine(async () => { throw new Error('сеть не нужна') }, [], { currency: 'KZT', maxPrice: 1e9, rescan: false, strict: false, ...opt })
  let boxes: any[] = [], now = 0
  e.findTags = async () => boxes.map(b => ({ score: 0.9, w: 200, h: 110, ...b }))
  e.findNotes = async (_f: Frame, _now: number, tags: any[]) => tags
  e.readImage = async function* () { yield; const r = says(); return { reading: { ...r }, lineH: 40, lines: r.words } }
  const im = picture(1), f: Frame = { w: W, h: H, part: (b, w, h) => resample(im, b, w, h) }
  const go = async (n: number, b: any[]) => { boxes = b; const ev: any[] = []; for (let i = 0; i < n; i++) { now += 150; vi.setSystemTime(now); const r = await e.step(f, now, 1); for (const x of r.events) { e.rememberAsked(x); ev.push(x) } } return ev }
  const idle = async () => { const r = await e.idle(now); for (const x of r.events) e.rememberAsked(x); return r.events as any[] }
  return { e, go, idle, id: () => e.tracker.tracks[0]?.id }
}
vi.setConfig({ testTimeout: 20_000 })           // сотни кадров на загруженной машине
beforeEach(() => { vi.useFakeTimers({ toFake: ['Date', 'performance'] }) })
const A = [{ x: 200, y: 120 }]

describe('листок от руки', () => {
  const paper = (says: () => ReturnType<typeof read>) => { const s = stand(says); s.e.notes = true; s.e.findNotes = async (_f: Frame, _n: number, t: any[]) => t.map(d => ({ ...d, note: true })); s.e.readNote = s.e.readImage; return s }
  it('один листок считается один раз, сколько ни держи', async () => {
    const s = paper(() => read(10000)); expect((await s.go(60, A)).map(x => x.kind)).toEqual(['add'])
  })
  it('на его место положили другой: считается и он', async () => {
    let v = 10000; const s = paper(() => read(v, 'high', [])); const a = await s.go(12, A); v = 33000; const b = await s.go(30, A)
    expect([...a, ...b].map(x => x.value)).toEqual([10000, 33000])
  })
  it('одно случайное чтение учтённый листок не меняет', async () => {
    let n = 0; const s = paper(() => read(++n === 4 ? 70000 : 10000)); expect((await s.go(60, A)).map(x => x.kind)).toEqual(['add'])
  })
})

describe('путь ценника', () => {
  it('сама добавляет один раз, сколько ни стой над ним', async () => {
    const s = stand(() => read(52000)), ev = await s.go(40, A)
    expect(ev.map(x => [x.kind, x.value])).toEqual([['add', 52000]])
  })
  it('ушёл и вернулся: узнаёт и не добавляет', async () => {
    const s = stand(() => read(52000)); await s.go(12, A); await s.go(25, [])
    expect((await s.go(20, A)).map(x => x.kind)).toEqual(['known'])
  })
  it('в режиме повтора после возврата добавляет снова', async () => {
    const s = stand(() => read(52000), { rescan: true }); await s.go(12, A); await s.go(25, [])
    expect((await s.go(20, A)).map(x => x.kind)).toEqual(['add'])
  })
  it('два одинаковых ценника рядом это два товара', async () => {
    const s = stand(() => read(52000)), ev = await s.go(40, [{ x: 60, y: 120 }, { x: 360, y: 120 }])
    expect(ev.map(x => x.kind)).toEqual(['add', 'add'])
  })
  it('цена, прочитанная по-разному, сама не добавляется', async () => {
    let n = 0; const s = stand(() => read(++n % 2 ? 52000 : 58000)), ev = await s.go(40, A)
    expect(ev.map(x => x.kind)).toEqual(['help'])
  })
  it('четыре согласных кадра без полной уверенности достаточно, трёх нет', async () => {
    let n = 0; const s = stand(() => { n++; return { ...read(52000, 'medium'), confidence: 0.6 } }), ev = await s.go(40, A)
    expect(ev.map(x => x.kind)).toEqual(['add']); expect(n).toBe(4)
  })
  it('одно сомнение перекрывают три чистых кадра, два сомнения уже нет', async () => {
    const run = async (bad: number) => { let n = 0; const s = stand(() => ++n <= bad ? { ...read(52000, 'medium'), reasons: ['рядом с ценой есть ещё цифры'] } : read(52000)); return (await s.go(40, A)).map(x => x.kind) }
    expect(await run(1)).toEqual(['add']); expect(await run(2)).toEqual(['help'])
  })
  it('в строгом режиме нужны три уверенных кадра', async () => {
    let n = 0; const s = stand(() => { n++; return read(52000) }, { strict: true }), ev = await s.go(40, A)
    expect(ev.map(x => x.kind)).toEqual(['add']); expect(n).toBe(3)
  })
  it('наполовину обрезанный краем кадра не читает', async () => {
    const s = stand(() => read(52000)); expect(await s.go(30, [{ x: 0, y: 120 }])).toEqual([])
  })
  it('рубли в магазине с тенге всегда спрашивает', async () => {
    const s = stand(() => ({ ...read(52000), currency: 'RUB' as const })), ev = await s.go(40, A)
    expect(ev.map(x => x.kind)).toEqual(['help']); expect(ev[0].reasons[0]).toContain('На ценнике рубли')
  })
  it('рядом с рублёвым ценник без знака валюты спрашивает, а после тенге снова прибавляет', async () => {
    let c: 'RUB' | 'KZT' | null = 'RUB', v = 52000, w = ['Сыр Голландский']; const s = stand(() => ({ ...read(v, 'high', w), currency: c }))
    await s.go(20, A); await s.go(25, [])
    c = null; v = 31000; w = ['Чай Пиала']; expect((await s.go(20, A)).map(x => x.kind)).toEqual(['help']); await s.go(25, [])
    c = 'KZT'; v = 77000; w = ['Рис Кызылорда']; expect((await s.go(20, A)).map(x => x.kind)).toEqual(['add'])
  })
  it('пока ждём ответа, тот же ценник второй раз не спрашивает', async () => {
    const s = stand(() => ({ ...read(52000, 'medium'), confidence: 0.4 })); expect((await s.go(40, A)).map(x => x.kind)).toEqual(['help'])
    await s.go(25, []); expect(await s.go(40, A)).toEqual([])
  })
  it('нечитаемый, который ушёл из кадра, превращается в вопрос', async () => {
    const s = stand(() => read(null, 'low')), [h] = await s.go(40, A)
    expect(h.kind).toBe('help'); await s.go(25, [])
    const a = s.e.decide(h.key, null, 'retry'); expect(a.kind).toBe('ask')
  })
  it('нечитаемый, оставленный на паузе, тоже', async () => {
    const s = stand(() => read(null, 'low')), [h] = await s.go(40, A)
    expect(s.e.decide(h.key, null, 'retry')).toBeNull()
    expect((await s.idle()).map((x: any) => x.kind)).toEqual(['ask'])
  })
  it('пока цену вводят руками, сама не добавляет, а потом узнаёт этот ценник', async () => {
    const s = stand(() => read(52000)); await s.go(2, A); const id = s.id()
    s.e.hold(id); expect(await s.go(20, A)).toEqual([]); await s.go(25, [])                    // ценник успел уйти из кадра
    const m = s.e.manual(id, 52000); expect([m.kind, m.value, m.look !== '']).toEqual(['manual', 52000, true])
    expect((await s.go(20, A)).map(x => x.kind)).toEqual(['known'])
  })
  it('отменённый ценник можно посчитать снова', async () => {
    const s = stand(() => read(52000)), [a] = await s.go(12, A); s.e.forget(a.key)
    expect((await s.go(20, A)).map(x => x.kind)).toEqual(['add'])
  })
  it('ответ сервера про ценник, который уже учтён, не добавляет его второй раз', async () => {
    let lv: Reading['level'] = 'high'; const s = stand(() => ({ ...read(52000, lv), confidence: lv === 'high' ? 0.95 : 0.4 })); await s.go(12, A)
    lv = 'medium'; s.e.memory; await s.go(25, []); const [h] = await s.go(40, A)
    expect(h.kind).toBe('help'); expect(s.e.resolve(h.key, 52000, 0.99).kind).toBe('known')
  })
  it('цена от одной проверки сама не добавляется, сколько бы кадров ни было', async () => {
    const s = stand(() => ({ ...read(75000, 'medium'), confidence: 0.8, reasons: ['цифры увидела только одна проверка'] }))
    expect((await s.go(40, A)).map(x => x.kind)).toEqual(['help'])
  })
  it('знак рубля, увиденный хоть раз, не забывается', async () => {
    let n = 0; const s = stand(() => ({ ...read(52000), currency: ++n === 1 ? 'RUB' as const : null })), ev = await s.go(40, A)
    expect(ev.map(x => x.kind)).toEqual(['help'])
  })
  it('пока карточка с вопросом открыта, тот же ценник сам не добавляется', async () => {
    let lv: Reading['level'] = 'medium'; const s = stand(() => ({ ...read(52000, lv), confidence: lv === 'high' ? 0.95 : 0.4 }))
    const [h] = await s.go(40, A); expect(h.kind).toBe('help'); await s.go(25, []); lv = 'high'
    expect(await s.go(30, A)).toEqual([])
    expect(s.e.decide(h.key, 52000, 'counted')).toBeNull(); expect(s.e.memory.size).toBe(1)
  })
  it('пропущенный человеком ценник потом сам не добавляется', async () => {
    let lv: Reading['level'] = 'medium'; const s = stand(() => ({ ...read(52000, lv), confidence: lv === 'high' ? 0.95 : 0.4 }))
    const [h] = await s.go(40, A); s.e.decide(h.key, 52000, 'skipped'); await s.go(25, []); lv = 'high'
    expect(await s.go(30, A)).toEqual([])
  })
  it('сбой чтения не теряет уже принятую цену', async () => {
    let n = 0; const s = stand(() => { if (++n === 3) throw new Error('сбой'); return read(52000) })
    vi.spyOn(console, 'error').mockImplementation(() => {})
    expect((await s.go(40, [{ x: 60, y: 120 }, { x: 360, y: 120 }])).map(x => x.kind)).toEqual(['add', 'add'])
  })
  it('прочитанный один раз и ушедший ценник превращается в вопрос', async () => {
    const s = stand(() => read(52000)); await s.go(6, A); const t = s.e.tracker.tracks[0]
    Object.assign(t.data, { state: 'reading', reads: [read(52000)], shots: [], look: lookOf(picture(5), picture(5), []), best: { img: picture(5) } }); s.e.job = null; s.e.late = []; s.e.gone = []
    expect((await s.go(25, [])).map(x => x.kind)).toEqual(['help'])
  })
  it('поворот телефона не теряет непрочитанный ценник', async () => {
    const s = stand(() => read(null, 'low')), [h] = await s.go(40, A); s.e.decide(h.key, null, 'retry')
    s.e.frame = { w: 1, h: 1 }; expect((await s.go(1, [])).map(x => x.kind)).toEqual(['ask'])
  })
  it('ряд одинаковых ценников не считается молча за один', () => {
    const m = new Memory(), l = lookOf(picture(5), picture(5), wordsOf(['Молоко Амиран'], '520'))
    for (const key of ['1', '2', '3']) m.add({ key, value: 52000, look: l })
    expect(m.check(52000, l, new Set(['3'])).verdict).toBe('maybe'); expect(m.check(52000, l, new Set()).verdict).toBe('same')
  })
})

describe('соседние вкусы по одной цене', () => {
  const im = picture(5), L = (w: string[]) => lookOf(im, im, wordsOf(w, '520'))
  it('разные штрихкоды это разные товары', () => expect(compare(L(['Молоко Амиран Шымкент', '4870001234560']), L(['Молоко Амиран Шымкент', '4870001234577'])).verdict).toBe('new'))
  it('ошибка чтения в одной цифре штрихкода не делает ценник новым', () => expect(compare(L(['Молоко Амиран', '4870001234560']), L(['Молоко Амиран', '4870001234580'])).verdict).toBe('same'))
  it('«тёмный» и «белый» без штрихкода спрашивает', () => expect(compare(L(['Шоколад Рахат сливочный тёмный']), L(['Шоколад Рахат сливочный белый'])).verdict).toBe('maybe'))
})
