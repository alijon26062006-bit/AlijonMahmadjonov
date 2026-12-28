// Состояние магазина: данные с сервера, живые обновления, очередь, итог на экране.
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { api, ApiError, type Currency, type Dash, type Me, type Op } from './api'
import { toMinor, toStr } from './money'
import { Queue, type QueueState } from './queue'
import { initData } from './telegram'

interface Totals { store: number | null; mine: number; storeTags: number | null; myTags: number; waiting: number }
export interface StoreCtx {
  me: Me; dash: Dash; cur: Currency; can: (p: string) => boolean; queue: Queue; q: QueueState; totals: Totals; live: boolean
  reload: () => Promise<void>; say: (text: string, bad?: boolean) => void; bump: number
}
const Ctx = createContext<StoreCtx | null>(null)
export const useStore = () => useContext(Ctx)!

export function StoreProvider({ me, storeId, onLost, children, loading }: { me: Me; storeId: number; onLost: (msg: string) => void; children: ReactNode; loading: (err: string, retry: () => void) => ReactNode }) {
  const [dash, setDash] = useState<Dash | null>(null), [err, setErr] = useState(''), [live, setLive] = useState(false), [bump, setBump] = useState(0)
  const [toast, setToast] = useState<{ text: string; bad: boolean; n: number } | null>(null)
  const seq = useRef({ total: 0, mine: 0 }), acked = useRef(new Set<string>()), lost = useRef(onLost); lost.current = onLost
  const queue = useMemo(() => new Queue(me.id), [me.id])
  const q = useSyncExternalStore(useCallback(f => queue.subscribe(f), [queue]), () => queue.state)
  const cacheKey = `sia-dash-${me.id}-${storeId}`

  const say = useCallback((text: string, bad = false) => setToast({ text, bad, n: Date.now() }), [])
  useEffect(() => { if (toast) { const t = setTimeout(() => setToast(null), toast.bad ? 5000 : 2600); return () => clearTimeout(t) } }, [toast])

  const load = useCallback(async () => {
    try {
      const d = await api<Dash>('GET', `/stores/${storeId}/dashboard`)
      setDash(o => { if (o && o.revision?.id === d.revision?.id && d.seq < Math.max(seq.current.total, seq.current.mine)) return o; seq.current = { total: d.seq, mine: d.seq }; return d })
      setErr(''); setBump(b => b + 1)
      try { localStorage.setItem(cacheKey, JSON.stringify(d)) } catch { /* память телефона заполнена */ }
    } catch (e) {
      const a = e as ApiError
      if (a.status === 403 || a.status === 404) return lost.current(a.message)
      setErr(a.message)
      // без связи продолжаем с последними известными данными
      setDash(d => { if (d || !a.offline) return d; try { return JSON.parse(localStorage.getItem(cacheKey) ?? 'null') } catch { return null } })
    }
  }, [storeId, cacheKey])

  useEffect(() => { void queue.open() }, [queue])
  useEffect(() => {
    queue.onDone = (op: Op, item) => {
      if (item.store !== storeId || acked.current.has(op.client_key)) return
      acked.current.add(op.client_key)
      setDash(d => {
        if (!d?.revision || d.revision.id !== op.revision_id) return d
        const n = { ...d, revision: { ...d.revision }, mine: { ...d.mine } }
        const tags = op.type === 'SCAN' ? 1 : 0
        if (op.id > seq.current.mine && op.user_id === me.id) { n.mine.total = toStr(toMinor(d.mine.total) + toMinor(op.amount)); n.mine.tags += tags }
        if (op.id > seq.current.total && op.total_after !== null) { n.revision.total = op.total_after; n.revision.tags = (d.revision.tags ?? 0) + tags; seq.current.total = op.id }
        return n
      })
      if (op.type === 'CORRECTION' || op.type === 'VOID') void load()
      setBump(b => b + 1)
    }
    queue.onRejected = i => say(i.rejected!.message, true)
  }, [queue, storeId, me.id, say, load])

  useEffect(() => {
    let ws: WebSocket | null = null, stop = false, wait = 800, timer = 0, beat = 0
    const open = () => {
      if (stop) return
      ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/ws`)
      ws.onopen = () => ws!.send(JSON.stringify({ auth: initData, store: storeId }))
      ws.onmessage = e => {
        const m = JSON.parse(e.data)
        if (m.t === 'ready') { wait = 800; setLive(true); void load(); queue.kick(); clearInterval(beat); beat = window.setInterval(() => ws?.readyState === 1 && ws.send('1'), 30000) } else if (m.t === 'op') {
          if (m.key) acked.current.add(m.key)
          setDash(d => {
            if (!d?.revision || d.revision.id !== m.revision_id) return d
            const n = { ...d, revision: { ...d.revision }, mine: { ...d.mine } }
            if (m.total !== undefined && m.seq >= seq.current.total) { n.revision.total = m.total; n.revision.tags = m.tags; seq.current.total = m.seq }
            if (m.mine && m.seq >= seq.current.mine) { n.mine.total = m.mine.total; n.mine.tags = m.mine.tags; seq.current.mine = m.seq }
            return n
          })
          setBump(b => b + 1)
        } else if (m.t === 'access') lost.current('Ваш доступ к магазину изменился')
        else void load()
      }
      ws.onclose = e => {
        setLive(false); clearInterval(beat)
        if (e.code === 4403) return lost.current('Нет доступа к магазину')
        if (e.code === 4401) return setErr('Сессия устарела. Закройте и снова откройте приложение в Telegram')
        timer = window.setTimeout(open, wait); wait = Math.min(20000, wait * 1.8)
      }
    }
    void load(); open()
    const vis = () => { if (!document.hidden) void load() }
    document.addEventListener('visibilitychange', vis)
    return () => { stop = true; clearTimeout(timer); clearInterval(beat); document.removeEventListener('visibilitychange', vis); if (ws) { ws.onclose = null; ws.close() } }
  }, [storeId, load, queue])

  const totals = useMemo<Totals>(() => {
    let wait = 0, tags = 0
    for (const i of q.waiting) if (i.store === storeId && i.op.revision_id === dash?.revision?.id && i.op.value && !acked.current.has(i.op.client_key)) {
      const v = toMinor(i.op.value)
      if (i.op.type === 'SCAN') { wait += v; tags++ } else if (i.op.type === 'ADD') wait += v; else if (i.op.type === 'SUBTRACT') wait -= v
    }
    const r = dash?.revision
    return { store: r && r.total !== null ? toMinor(r.total) + wait : null, mine: toMinor(dash?.mine.total) + wait, storeTags: r && r.tags !== null ? r.tags + tags : null, myTags: (dash?.mine.tags ?? 0) + tags, waiting: q.waiting.length }
  }, [q, dash, storeId])

  if (!dash) return <>{loading(err, () => void load())}</>
  return (
    <Ctx.Provider value={{ me, dash, cur: dash.store.currency, can: p => dash.permissions.includes(p), queue, q, totals, live: live && q.online, reload: load, say, bump }}>
      {children}
      {toast && <div key={toast.n} role="status" className={`safe-top pointer-events-none fixed inset-x-0 top-2 z-[60] flex justify-center px-4`}><div className={`stamp max-w-md rounded-lg px-4 py-3 text-[15px] font-medium shadow-lg ${toast.bad ? 'bg-bad text-shelf' : 'bg-rail text-white'}`}>{toast.text}</div></div>}
    </Ctx.Provider>
  )
}
