// Очередь операций. Каждая запись сначала сохраняется в телефоне, потом уходит на сервер.
// Ключ операции создаётся один раз, поэтому повторная отправка не удваивает сумму.
import { createStore, del, entries, set } from 'idb-keyval'
import { api, ApiError, type Currency, type Op, type OpType } from './api'

export interface QueuedOp {
  store: number; user: number; seq: number
  op: {
    client_key: string; revision_id: number; type: OpType; value?: string; currency: Currency; target_id?: number; reason?: string
    method?: 'auto' | 'confirmed' | 'edited' | 'manual'; confidence?: number; ai_value?: string; ai_text?: string; fingerprint?: string; photo?: string; offline: boolean; client_time: string
  }
  rejected?: { code: string; message: string }
  sent?: boolean                       // уже уходила на сервер, даже если ответа не было
}
export interface QueueState { waiting: QueuedOp[]; rejected: QueuedOp[]; online: boolean; durable: boolean; expired: boolean }
type Result = { client_key: string; status: 'ok' | 'duplicate' | 'rejected'; operation?: Op; code?: string; message?: string }

const db = createStore('sia-queue', 'ops')

export class Queue {
  items: QueuedOp[] = []
  online = navigator.onLine
  durable = true                                   // false: телефон не даёт сохранять, очередь живёт до закрытия
  private subs = new Set<() => void>()
  private sending = false
  private timer = 0
  private seq = Date.now()
  private wait = 1000
  expired = false                                  // Telegram-вход устарел, нужно открыть приложение заново
  onDone: (op: Op, item: QueuedOp) => void = () => {}
  onRejected: (item: QueuedOp) => void = () => {}

  constructor(private user: number) {}

  async open() {
    try { this.items = (await entries<string, QueuedOp>(db)).map(e => e[1]).filter(i => i.user === this.user).sort((a, b) => a.seq - b.seq) } catch { this.durable = false }
    try { void navigator.storage?.persist?.() } catch { /* не везде есть */ }
    addEventListener('online', () => this.kick()); addEventListener('offline', () => { this.online = false; this.emit() })
    document.addEventListener('visibilitychange', () => { if (!document.hidden) this.kick() })
    this.kick()
  }

  subscribe(f: () => void) { this.subs.add(f); return () => { this.subs.delete(f) } }
  private snap: QueueState | null = null
  get state(): QueueState { return (this.snap ??= { waiting: this.items.filter(i => !i.rejected), rejected: this.items.filter(i => i.rejected), online: this.online, durable: this.durable, expired: this.expired }) }
  private emit() { this.snap = null; this.subs.forEach(f => f()) }

  async add(store: number, op: Omit<QueuedOp['op'], 'offline' | 'client_time'>): Promise<void> {
    const item: QueuedOp = { store, user: this.user, seq: this.seq++, op: { ...op, offline: !this.online, client_time: new Date().toISOString() } }
    this.items.push(item)
    this.emit()
    await this.save(item)
    if (this.wait <= 1000) this.kick(true)
  }

  private async save(i: QueuedOp) { try { await set(i.op.client_key, i, db); this.durable = true } catch { this.durable = false; this.emit() } }
  private async drop(i: QueuedOp) { this.items = this.items.filter(x => x !== i); try { await del(i.op.client_key, db) } catch { /* повторная отправка безопасна */ } }

  async discard(key: string) { const i = this.items.find(x => x.op.client_key === key); if (i?.rejected) { await this.drop(i); this.emit() } }
  /** Отменить то, что ещё ни разу не уходило на сервер. */
  async cancel(key: string): Promise<boolean> {
    const i = this.items.find(x => x.op.client_key === key)
    if (!i || i.sent) return false
    await this.drop(i); this.emit()
    return true
  }
  retryRejected() { for (const i of this.items) if (i.rejected) { delete i.rejected; void this.save(i) } this.emit(); this.kick() }

  kick(fresh = false) { if (!fresh) this.wait = 1000; clearTimeout(this.timer); this.timer = window.setTimeout(() => void this.flush(), fresh ? 120 : 0) }

  private async flush() {
    if (this.sending) return
    const first = this.items.find(i => !i.rejected)
    if (!first) return
    this.sending = true
    let failed = false
    // не больше ~3 МБ за раз: фото занимают место
    const batch: QueuedOp[] = []
    let size = 0
    for (const i of this.items) if (!i.rejected && i.store === first.store && batch.length < 20 && (size += (i.op.photo?.length ?? 0) + 800) < 3e6) batch.push(i)
    for (const i of batch) if (!i.sent) { i.sent = true; void this.save(i) }
    try {
      const { results } = await api<{ results: Result[] }>('POST', `/stores/${first.store}/operations`, { operations: batch.map(i => i.op) }, 40000)
      this.online = true; this.expired = false; this.wait = 1000
      for (const r of results) {
        const i = batch.find(x => x.op.client_key === r.client_key)
        if (!i) continue
        if (r.status === 'rejected') { i.rejected = { code: r.code ?? '', message: r.message ?? '' }; delete i.op.photo; await this.save(i); this.onRejected(i) } else { await this.drop(i); this.onDone(r.operation!, i) }
      }
    } catch (e) {
      const a = e as ApiError
      if (a.status === 422) {                      // один плохой элемент не должен держать всю очередь
        if (batch.length === 1) { first.rejected = { code: a.code, message: a.message }; await this.save(first); this.onRejected(first) } else { this.sending = false; await this.single(batch); this.emit(); this.kick(); return }
      } else if (a.status === 403 || a.status === 404) { for (const i of batch) { i.rejected = { code: a.code, message: a.message }; await this.save(i); this.onRejected(i) } } else {
        // нет связи, сервер занят или сессия устарела: ничего не теряем, пробуем позже
        failed = true
        this.expired = a.status === 401
        this.online = !(a.offline || a.status === 401) && this.online && a.status !== 0
        this.wait = Math.min(30000, this.wait * 1.7)
        for (const i of batch) if (!i.op.offline) { i.op.offline = true; void this.save(i) }
      }
    }
    this.sending = false
    this.emit()
    if (failed) { clearTimeout(this.timer); this.timer = window.setTimeout(() => void this.flush(), this.wait) } else if (this.online && this.items.some(i => !i.rejected)) this.kick(true)
  }

  private async single(batch: QueuedOp[]) {
    for (const i of batch) try {
      const { results: [r] } = await api<{ results: Result[] }>('POST', `/stores/${i.store}/operations`, { operations: [i.op] })
      if (r.status === 'rejected') { i.rejected = { code: r.code ?? '', message: r.message ?? '' }; await this.save(i); this.onRejected(i) } else { await this.drop(i); this.onDone(r.operation!, i) }
    } catch (e) { const a = e as ApiError; if (a.status === 422) { i.rejected = { code: a.code, message: a.message }; await this.save(i); this.onRejected(i) } else return }
  }
}
