import { beforeEach, describe, expect, it, vi } from 'vitest'

const net = vi.hoisted(() => ({ calls: [] as any[], answer: (_: any): any => ({}) }))
vi.mock('idb-keyval', () => ({ createStore: () => ({}), del: async () => {}, set: async () => {}, entries: async () => [] }))
vi.mock('../src/lib/api', () => ({ api: async (_m: string, p: string, b: any) => { net.calls.push({ p, b }); return net.answer(b) } }))
vi.stubGlobal('navigator', { onLine: true }); vi.stubGlobal('window', globalThis); vi.stubGlobal('document', { hidden: false, addEventListener() {} }); vi.stubGlobal('addEventListener', () => {})
const { Queue } = await import('../src/lib/queue')

const op = (k: string, v = '5.00') => ({ client_key: k, revision_id: 1, type: 'SCAN' as const, value: v, currency: 'KZT' as const, method: 'auto' as const })
const ok = (b: any) => ({ results: b.operations.map((o: any) => ({ client_key: o.client_key, status: 'ok', operation: { client_key: o.client_key } })) })
const fail = (status: number, offline = false) => () => { throw Object.assign(new Error('x'), { status, offline, code: 'x' }) }
beforeEach(() => { vi.useFakeTimers(); net.calls = []; net.answer = ok })

describe('очередь отправки', () => {
  for (const code of [429, 500, 502]) it(`на ответ ${code} ждёт всё дольше и ничего не теряет`, async () => {
    const q = new Queue(1); net.answer = fail(code)
    await q.add(1, op('a')); await vi.advanceTimersByTimeAsync(3000)
    expect(net.calls.length).toBeLessThanOrEqual(3)
    await q.add(1, op('b')); await vi.advanceTimersByTimeAsync(60000); expect(net.calls.length).toBeLessThan(9)
    net.answer = ok; await vi.advanceTimersByTimeAsync(31000)
    expect(q.items).toEqual([]); expect(net.calls.at(-1).b.operations.map((o: any) => o.client_key)).toEqual(['a', 'b'])
  })
  it('без связи копит, потом отправляет одним разом и с теми же ключами', async () => {
    const q = new Queue(1); net.answer = fail(0, true)
    for (const k of ['a', 'b', 'c']) await q.add(1, op(k))
    await vi.advanceTimersByTimeAsync(2000); expect(q.state.online).toBe(false); expect(q.items.length).toBe(3)
    net.answer = ok; q.kick(); await vi.advanceTimersByTimeAsync(500); expect(q.items).toEqual([]); expect(q.state.online).toBe(true)
  })
  it('устаревший вход виден и не теряет записи', async () => {
    const q = new Queue(1); net.answer = fail(401); await q.add(1, op('a')); await vi.advanceTimersByTimeAsync(500)
    expect(q.state.expired).toBe(true); expect(q.state.waiting.length).toBe(1)
  })
  it('непринятая запись видна и не держит остальные', async () => {
    const q = new Queue(1), no: string[] = []; q.onRejected = i => no.push(i.op.client_key)
    net.answer = b => ({ results: b.operations.map((o: any) => o.client_key === 'a' ? { client_key: 'a', status: 'rejected', code: 'too_big', message: 'м' } : ok({ operations: [o] }).results[0]) })
    await q.add(1, op('a')); await q.add(1, op('b')); await vi.advanceTimersByTimeAsync(500)
    expect(no).toEqual(['a']); expect(q.state.rejected.length).toBe(1); expect(q.state.waiting).toEqual([])
  })
  it('записи разных магазинов не попадают в одну отправку', async () => {
    const q = new Queue(1); await q.add(1, op('a')); await q.add(2, op('b')); await q.add(1, op('c')); await vi.advanceTimersByTimeAsync(1000)
    expect(net.calls.map(c => [c.p, c.b.operations.length])).toEqual([['/stores/1/operations', 2], ['/stores/2/operations', 1]])
  })
})
