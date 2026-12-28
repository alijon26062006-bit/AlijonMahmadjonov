import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Op, type OpType, type Revision, type Staff } from '../lib/api'
import { digits, fmt, toMinor, toStr } from '../lib/money'
import { useStore } from '../lib/store'
import { forgetSnap } from '../scan/snap'
import { forgetTag } from '../scan/vision'
import { day, dayTime, how, OP, time } from '../lib/words'
import { Btn, Confirm, Empty, Field, inputCls, Note, Page, Sheet, useLoad } from '../ui/kit'
import { uuid } from '../vision/engine'
import { AmountPad } from './Amount'

export function History({ back, user }: { back?: () => void; user?: number }) {
  const s = useStore(), all = s.can('see_all'), sid = s.dash.store.id
  const [type, setType] = useState<OpType | ''>(''), [who, setWho] = useState<number | ''>(user ?? ''), [rev, setRev] = useState<number | ''>(s.dash.revision?.id ?? ''), [d1, setD1] = useState(''), [d2, setD2] = useState('')
  const [list, setList] = useState<Op[] | null>(null), [more, setMore] = useState(false), [err, setErr] = useState(''), [filters, setFilters] = useState(false), [open, setOpen] = useState<Op | null>(null)
  const revs = useLoad<Revision[]>(() => api('GET', `/stores/${sid}/revisions`), [sid]), staff = useLoad<Staff[]>(() => (all ? api('GET', `/stores/${sid}/staff`) : Promise.resolve([])), [sid])
  const call = useRef(0)
  const query = useCallback((before?: number) => {
    const p = new URLSearchParams({ limit: '50' })
    if (type) p.set('type', type)
    if (who) p.set('user_id', String(who))
    if (rev) p.set('revision_id', String(rev))
    if (d1) p.set('day_from', d1)
    if (d2) p.set('day_to', d2)
    if (before) p.set('before', String(before))
    return p
  }, [type, who, rev, d1, d2])
  const load = useCallback(async (before?: number) => {
    const n = ++call.current
    try { const r = await api<Op[]>('GET', `/stores/${sid}/operations?${query(before)}`); if (n !== call.current) return; setList(o => (before && o ? [...o, ...r] : r)); setMore(r.length === 50); setErr('') } catch (e) { if (n === call.current) setErr((e as Error).message) }
  }, [sid, query])
  useEffect(() => { setList(null); void load() }, [load])
  // новые записи подмешиваются сверху, уже показанное не сбрасывается
  const shown = useRef(list), due = useRef(0); shown.current = list
  useEffect(() => {
    if (!s.bump || due.current) return
    due.current = window.setTimeout(async () => {
      due.current = 0
      const n = call.current, r = await api<Op[]>('GET', `/stores/${sid}/operations?${query()}`).catch(() => null)
      if (!r || n !== call.current || !shown.current) return
      const ids = new Set(r.map(o => o.id)), edge = r.length ? r[r.length - 1].id : 0, tail = shown.current.filter(o => !ids.has(o.id) && o.id < edge)
      // если пришло больше 50 новых сразу, хвост уже не стыкуется: показываем с начала
      setList(tail.length && shown.current[0].id < edge ? r : [...r, ...tail]); if (!tail.length) setMore(r.length === 50)
    }, 2000)
  }, [s.bump, sid, query])
  useEffect(() => () => clearTimeout(due.current), [])
  const active = [type, who, d1, d2].filter(Boolean).length
  let last = ''
  return (
    <Page title="История" back={back} right={<Btn kind="quiet" className="min-h-11" onClick={() => setFilters(true)}>{active ? `Отбор: ${active}` : 'Отбор'}</Btn>}>
      {err && <Note kind="bad">{err}</Note>}
      {list?.length === 0 && <Empty title="Записей нет">{active ? 'Измените отбор, чтобы увидеть другие.' : 'Здесь появится каждая учтённая цена.'}</Empty>}
      <ul>{list?.map(o => {
        const d = day(o.created_at), head = d !== last
        last = d
        return (
          <li key={o.id}>{head && <h2 className="pt-4 pb-1.5 font-semibold">{d}</h2>}
            <button type="button" onClick={() => setOpen(o)} className="flex w-full items-center gap-3 border-b border-line py-2.5 text-left active:bg-tint">
              <span className="w-12 shrink-0 text-sm text-soft tabular-nums">{time(o.created_at)}</span>
              <span className="min-w-0 flex-1"><span className="block truncate font-medium">{all ? o.actor_name : how(o)}</span><span className="block truncate text-sm text-soft">{all ? how(o) : ''}{all && o.reason ? '. ' : ''}{o.reason}{o.check === 'mismatch' ? ' Проверить фото' : ''}</span></span>
              <span className={`price shrink-0 text-[26px] ${o.voided ? 'text-soft line-through' : toMinor(o.amount) < 0 ? 'text-bad' : ''}`}>{o.type === 'SKIP' ? '0' : (toMinor(o.amount) > 0 ? '+' : '') + digits(toMinor(o.amount))}</span>
            </button></li>)
      })}</ul>
      {more && <Btn className="mt-4 w-full" onClick={() => void load(list![list!.length - 1].id)}>Показать ещё</Btn>}
      {filters && <Sheet title="Отбор" onClose={() => setFilters(false)}><div className="space-y-4">
        <Field label="Ревизия"><select className={inputCls} value={rev} onChange={e => setRev(e.target.value ? Number(e.target.value) : '')}><option value="">Все ревизии</option>{revs.data?.map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select></Field>
        {all && <Field label="Сотрудник"><select className={inputCls} value={who} onChange={e => setWho(e.target.value ? Number(e.target.value) : '')}><option value="">Все сотрудники</option>{staff.data?.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>}
        <Field label="Что произошло"><select className={inputCls} value={type} onChange={e => setType(e.target.value as OpType)}><option value="">Всё</option>{Object.entries(OP).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
        <div className="grid grid-cols-2 gap-3"><Field label="С даты"><input type="date" className={inputCls} value={d1} max={d2 || undefined} onChange={e => setD1(e.target.value)} /></Field><Field label="По дату"><input type="date" className={inputCls} value={d2} min={d1 || undefined} onChange={e => setD2(e.target.value)} /></Field></div>
        <div className="grid grid-cols-2 gap-2"><Btn onClick={() => { setType(''); setWho(''); setD1(''); setD2('') }}>Сбросить</Btn><Btn kind="main" onClick={() => setFilters(false)}>Показать</Btn></div></div></Sheet>}
      {open && <OpSheet op={open} onClose={() => setOpen(null)} />}
    </Page>
  )
}

export function OpSheet({ op, onClose }: { op: Op; onClose: () => void }) {
  const { cur, can, me, queue, dash, say } = useStore(), [edit, setEdit] = useState(false), [reason, setReason] = useState('')
  const base = op.type === 'SCAN' || op.type === 'ADD' || op.type === 'SUBTRACT', mine = op.user_id === me.id
  const may = base && !op.voided && can('scan') && (mine || can('correct_others')) && dash.revision?.id === op.revision_id && dash.revision.status === 'active'
  const send = async (type: 'VOID' | 'CORRECTION', value?: number) => {
    await queue.add(dash.store.id, { client_key: uuid(), revision_id: op.revision_id, type, target_id: op.id, currency: cur, reason: reason.trim(), ...(value ? { value: toStr(value) } : {}) })
    if (type === 'VOID') { forgetTag(op.client_key); forgetSnap(op.client_key) }
    say(type === 'VOID' ? 'Запись отменена' : `Исправлено на ${fmt(value!, cur)}`); onClose()
  }
  if (edit) return <AmountPad title="Правильная сумма" cur={cur} initial={op.current ? toMinor(op.current) : null} action="Исправить" onClose={() => setEdit(false)} onDone={v => void send('CORRECTION', v)} />
  const rows: [string, string][] = [['Кто', op.actor_name], ['Когда', dayTime(op.created_at)]]
  if (op.reason) rows.push(['Причина', op.reason])
  if (op.item_before !== null) rows.push(['Было', fmt(op.item_before, cur)])
  if (op.type !== 'VOID' && op.item_after !== null) rows.push(['Стало', fmt(op.item_after, cur)])
  if (op.ai_value && op.ai_value !== op.item_after) rows.push(['Прочитал сканер', fmt(op.ai_value, cur)])
  if (op.current && op.current !== op.item_after && !op.voided) rows.push(['Сейчас', fmt(op.current, cur)])
  if (op.total_before !== null) rows.push(['Итог до', fmt(op.total_before, cur)], ['Итог после', fmt(op.total_after, cur)])
  if (op.offline) rows.push(['Связь', 'Записано без связи, отправлено позже'])
  return (
    <Sheet title={how(op)} onClose={onClose}>
      {op.voided && <div className="mb-3"><Note kind="warn">Эта запись отменена и в итог не входит.</Note></div>}
      <dl>{rows.map(([k, v]) => <div key={k} className="flex justify-between gap-4 border-b border-line py-2.5"><dt className="text-soft">{k}</dt><dd className="text-right font-medium">{v}</dd></div>)}</dl>
      {may && <div className="mt-4 space-y-3"><Field label="Причина исправления"><input className={inputCls} maxLength={300} value={reason} onChange={e => setReason(e.target.value)} /></Field>
        <div className="grid grid-cols-2 gap-2"><Confirm label="Отменить запись" sure="Точно отменить" onYes={() => send('VOID')} /><Btn kind="main" onClick={() => setEdit(true)}>Исправить сумму</Btn></div>
        <p className="text-sm text-soft">Запись не удалится: в истории останутся и она, и исправление.</p></div>}
    </Sheet>
  )
}
