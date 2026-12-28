import { initData } from './telegram'

export type Currency = 'KZT' | 'RUB'
export type Role = 'OWNER' | 'ADMIN' | 'SUPERVISOR' | 'EMPLOYEE' | 'VIEWER'
export type OpType = 'SCAN' | 'ADD' | 'SUBTRACT' | 'CORRECTION' | 'VOID' | 'SKIP'
export interface StoreRef { id: number; name: string; city: string; currency: Currency; archived: boolean; role: Role; status: string }
export interface Me { id: number; name: string; first_name: string; last_name: string; registered: boolean; network_owner: boolean; stores: StoreRef[] }
export interface StoreFull { id: number; name: string; city: string; currency: Currency; timezone: string; archived: boolean; admins_can_invite: boolean; admins_manage_revision: boolean; staff_see_total: boolean; max_price: string }
export interface Dash {
  store: StoreFull; role: Role; permissions: string[]; me: { id: number; name: string }
  revision: null | { id: number; title: string; year: number; status: 'active' | 'paused'; assigned: boolean; started_at: string; total: string | null; tags: number | null; doubtful: number | null; corrections: number | null; skips: number | null }
  next_revision: null | { id: number; title: string; year: number; status: string }
  mine: { total: string; tags: number; doubtful: number; corrections: number; skips: number }
  online: number; mismatches: number; seq: number; snap: boolean      // snap: на сервере есть ключ, цены читает Claude
}
export interface Op {
  id: number; client_key: string; revision_id: number; user_id: number; actor_id: number; actor_name: string; type: OpType; amount: string; total_before: string | null; total_after: string | null
  item_before: string | null; item_after: string | null; target_id: number | null; reason: string; method: string; confidence: number | null; ai_value: string | null; offline: boolean; created_at: string
  voided?: boolean; current?: string | null; check?: string | null; server_value?: string | null; server_currency?: Currency | null; has_photo?: boolean
}
export interface Revision { id: number; year: number; title: string; status: 'draft' | 'active' | 'paused' | 'finished'; annual: boolean; currency: Currency; everyone: boolean; total: string; tags: number; doubtful: number; corrections: number; skips: number; people: number; staff: number[]; started_at: string | null; finished_at: string | null; journal_hash: string | null }
export interface Staff { id: number; name: string; username: string | null; registered: boolean; role: Role; status: string; online: boolean; total: string; tags: number; doubtful: number; corrections: number; skips: number; editable: boolean }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message) }
  get offline() { return this.status === 0 }
}

export async function api<T = any>(method: string, path: string, body?: unknown, timeout = 20000): Promise<T> {
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), timeout)
  let r: Response
  try {
    const bin = body instanceof Blob
    r = await fetch('/api' + path, { method, signal: ctl.signal, body: body === undefined ? undefined : bin ? body : JSON.stringify(body),
      headers: { Authorization: 'tma ' + initData, ...(body === undefined ? {} : { 'Content-Type': bin ? 'image/jpeg' : 'application/json' }) } })
  } catch { throw new ApiError(0, 'offline', 'Нет связи с сервером') } finally { clearTimeout(timer) }
  if (r.headers.get('content-type')?.startsWith('image/')) return (await r.blob()) as T
  const d = await r.json().catch(() => null)
  if (!r.ok || d === null) {
    // 502-504 отдаёт прокси, когда сервер перезапускается: для очереди это то же, что нет связи
    if (r.status >= 502 && !d?.code) throw new ApiError(0, 'offline', 'Сервер временно недоступен')
    throw new ApiError(r.status, d?.code ?? 'server', d?.message ?? 'Ошибка сервера. Повторите ещё раз')
  }
  return d as T
}
