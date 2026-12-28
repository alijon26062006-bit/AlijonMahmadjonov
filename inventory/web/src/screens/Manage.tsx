// Управление магазином: люди, приглашения, ревизии, проверка фото, отчёты, журнал, настройки.
import { type ReactNode, useEffect, useState } from 'react'
import { api, type Currency, type Op, type Revision, type Role, type Staff } from '../lib/api'
import { digits, fmt, parseInput, SIGN, tagsWord, toMinor, toStr } from '../lib/money'
import { useStore } from '../lib/store'
import { downloadFile } from '../lib/telegram'
import { dayTime, deed, day, RANK, REV, ROLE, ROLE_HINT } from '../lib/words'
import { Btn, Confirm, Empty, Field, fit, inputCls, Loaded, Note, Page, Price, Sheet, Toggle, useLoad } from '../ui/kit'
import { CurrencyPick, LinkBox } from './Entry'
import { OpSheet } from './History'

export type Section = 'staff' | 'invites' | 'revisions' | 'checks' | 'journal' | 'settings'
export function Manage({ open }: { open: (s: Section) => void }) {
  const { can, dash } = useStore()
  const items: [Section, string, string, boolean][] = [
    ['staff', 'Сотрудники', 'Кто сколько посчитал, роли и доступ', can('see_all')],
    ['checks', dash.mismatches ? `Проверка фото: ${dash.mismatches}` : 'Проверка фото', 'Ценники, где сервер увидел другую цену', can('correct_others')],
    ['revisions', 'Ревизии и отчёты', 'Начать, поставить на паузу, завершить, выгрузить', can('see_all')],
    ['invites', 'Приглашения', 'Ссылки для новых сотрудников', can('invite')],
    ['journal', 'Журнал действий', 'Кто что менял в магазине', can('journal')],
    ['settings', 'Настройки магазина', 'Валюта, предел цены, права', can('settings')]]
  return <Page title="Управление"><ul className="space-y-2">{items.filter(i => i[3]).map(([k, t, h]) => <li key={k}><button type="button" onClick={() => open(k)} className="w-full rounded-lg bg-card px-4 py-3.5 text-left active:bg-tint"><span className="block text-lg font-semibold">{t}</span><span className="block text-sm text-soft">{h}</span></button></li>)}</ul></Page>
}

/** Выполнить запрос и показать ошибку сервера, если она есть. */
function useAct() {
  const { say } = useStore(), [busy, setBusy] = useState(false)
  return { busy, act: async (f: () => Promise<unknown>, ok?: string) => { setBusy(true); try { await f(); if (ok) say(ok); return true } catch (e) { say((e as Error).message, true); return false } finally { setBusy(false) } } }
}

function Roles({ value, onChange }: { value: Role; onChange: (r: Role) => void }) {
  const { dash } = useStore(), list = (Object.keys(ROLE) as Role[]).filter(r => dash.role === 'OWNER' || RANK[r] < RANK[dash.role])
  return <fieldset><legend className="mb-1.5 text-[15px] font-medium">Роль</legend><div className="overflow-hidden rounded-lg bg-card">{list.map(r => <button key={r} type="button" role="radio" aria-checked={value === r} onClick={() => onChange(r)} className={`flex w-full items-center gap-3 border-b border-line px-3.5 py-2.5 text-left last:border-0 ${value === r ? 'bg-tint' : ''}`}><span className={`grid size-5 shrink-0 place-items-center rounded-full border-2 ${value === r ? 'border-act' : 'border-line'}`}>{value === r && <span className="size-2.5 rounded-full bg-act" />}</span><span><span className="block font-medium">{ROLE[r]}</span><span className="block text-sm text-soft">{ROLE_HINT[r]}</span></span></button>)}</div></fieldset>
}

export function StaffPage({ back, onHistory, onInvites }: { back: () => void; onHistory: (id: number) => void; onInvites: () => void }) {
  const { dash, cur, can, bump } = useStore(), s = useLoad<Staff[]>(() => api('GET', `/stores/${dash.store.id}/staff`), [bump]), [sel, setSel] = useState<Staff | null>(null)
  return (
    <Page title="Сотрудники" back={back} right={can('invite') && <Btn kind="quiet" className="min-h-11" onClick={onInvites}>Пригласить</Btn>}>
      {dash.revision && <p className="mb-3 text-soft">Итоги за «{dash.revision.title}»</p>}
      <Loaded s={s}>{d => <ul className="space-y-2">{d.map(p => (
        <li key={p.id}><button type="button" onClick={() => setSel(p)} className="w-full rounded-lg bg-card px-4 py-3 text-left active:bg-tint">
          <span className="flex items-start gap-3"><span className="min-w-0 flex-1"><span className="block truncate font-semibold">{p.name}</span><span className={`block text-sm ${p.status === 'active' ? 'text-soft' : 'text-bad'}`}>{ROLE[p.role]}{p.status === 'blocked' ? ', заблокирован' : p.status === 'removed' ? ', удалён' : !p.registered ? ', ещё не заходил' : p.online ? ', работает сейчас' : ''}</span></span><Price v={p.total} c={cur} className="text-3xl" /></span>
          {(p.tags > 0 || p.doubtful > 0) && <span className="mt-1 block text-sm">{tagsWord(p.tags)}. Сомнений {p.doubtful}, исправлений {p.corrections}, пропусков {p.skips}</span>}
        </button></li>))}</ul>}</Loaded>
      {sel && <StaffSheet p={sel} onClose={() => setSel(null)} onHistory={() => onHistory(sel.id)} reload={s.reload} />}
    </Page>
  )
}

function StaffSheet({ p, onClose, onHistory, reload }: { p: Staff; onClose: () => void; onHistory: () => void; reload: () => void }) {
  const { dash } = useStore(), { act, busy } = useAct(), [role, setRole] = useState(p.role)
  const patch = async (b: object, ok: string) => { if (await act(() => api('PATCH', `/stores/${dash.store.id}/staff/${p.id}`, b), ok)) { reload(); onClose() } }
  return (
    <Sheet title={p.name} onClose={onClose}>
      <p className="mb-4 text-soft">Telegram ID <span className="select-all">{p.id}</span>{p.username ? `, @${p.username}` : ''}</p>
      <Btn className="w-full" onClick={onHistory}>Все записи сотрудника</Btn>
      {p.editable && <div className="mt-5 space-y-4">
        {p.status === 'active' && <><Roles value={role} onChange={setRole} />{role !== p.role && <Btn kind="main" busy={busy} className="w-full" onClick={() => void patch({ role }, `Новая роль: ${ROLE[role]}`)}>Сохранить роль</Btn>}</>}
        <div className="grid grid-cols-2 gap-2">
          {p.status === 'active' ? <Confirm label="Заблокировать" sure="Точно заблокировать" onYes={() => patch({ status: 'blocked' }, 'Доступ заблокирован')} /> : <Btn kind="main" busy={busy} onClick={() => void patch({ status: 'active' }, 'Доступ открыт')}>Открыть доступ</Btn>}
          {p.status !== 'removed' && <Confirm label="Удалить" sure="Точно удалить" onYes={() => patch({ status: 'removed' }, 'Удалён из магазина')} />}
        </div><p className="text-sm text-soft">Записи и сумма сотрудника останутся в ревизии.</p></div>}
    </Sheet>
  )
}

interface Invite { id: number; role: Role; note: string; uses: number; max_uses: number; expires_at: string; created_at: string; state: 'active' | 'revoked' | 'used' | 'expired'; by: string; joined: string[]; only_user: number | null }
const STATE = { active: 'Действует', revoked: 'Отозвано', used: 'Использовано', expired: 'Срок вышел' }
export function InvitesPage({ back }: { back: () => void }) {
  const { dash, cur } = useStore(), url = `/stores/${dash.store.id}/invites`, s = useLoad<Invite[]>(() => api('GET', url), []), { act, busy } = useAct()
  const [form, setForm] = useState<'link' | 'id' | null>(null), [role, setRole] = useState<Role>('EMPLOYEE'), [uses, setUses] = useState(1), [hours, setHours] = useState(72), [note, setNote] = useState(''), [uid, setUid] = useState(''), [link, setLink] = useState('')
  const make = () => act(async () => {
    if (form === 'link') { const r = await api('POST', url, { role, max_uses: uses, hours, note }); setLink(r.link) } else { const r = await api('POST', `/stores/${dash.store.id}/staff`, { user_id: Number(uid), role }); setForm(null); setUid(''); if (!r.notified) throw new Error('Человек добавлен. Сообщение ему не пришло: пусть сам откроет бота') }
    s.reload()
  }, form === 'id' ? 'Сотрудник добавлен' : undefined)
  const close = () => { setForm(null); setLink(''); setNote('') }
  return (
    <Page title="Приглашения" back={back}>
      <div className="mb-5 grid grid-cols-2 gap-2"><Btn kind="main" onClick={() => setForm('link')}>Создать ссылку</Btn><Btn onClick={() => setForm('id')}>По Telegram ID</Btn></div>
      <Loaded s={s}>{d => d.length === 0 ? <Empty title="Приглашений ещё не было">Создайте ссылку и отправьте её сотруднику.</Empty> : <ul className="space-y-2">{d.map(i => (
        <li key={i.id} className="rounded-lg bg-card px-4 py-3"><div className="flex items-start gap-3"><div className="min-w-0 flex-1"><p className="font-semibold">{ROLE[i.role]}{i.note ? `, ${i.note}` : ''}</p><p className={`text-sm ${i.state === 'active' ? 'text-act' : 'text-soft'}`}>{STATE[i.state]}{i.state === 'active' ? ` до ${dayTime(i.expires_at)}` : ''}</p>
          <p className="text-sm text-soft">Вошли {i.uses} из {i.max_uses}{i.joined.length ? `: ${i.joined.join(', ')}` : ''}. Создано: {i.by}, {day(i.created_at)}</p></div>
          {i.state === 'active' && <Confirm label="Отозвать" sure="Точно" kind="danger" className="shrink-0" onYes={async () => { if (await act(() => api('POST', `${url}/${i.id}/revoke`), 'Приглашение отозвано')) s.reload() }} />}</div></li>))}</ul>}</Loaded>
      {form && <Sheet title={link ? 'Ссылка готова' : form === 'link' ? 'Новая ссылка' : 'Добавить по Telegram ID'} onClose={close}>{link ? <>
        <p className="mb-3">Роль: {ROLE[role]}. Магазин считает в {cur === 'KZT' ? 'тенге' : 'рублях'} ({SIGN[cur]}). Ссылка показывается один раз.</p><LinkBox link={link} text={`Приглашение в магазин «${dash.store.name}»`} /></> : <div className="space-y-4">
        {form === 'id' && <Field label="Telegram ID" hint="Человек увидит свой ID, если напишет боту /id"><input className={inputCls} inputMode="numeric" value={uid} onChange={e => setUid(e.target.value.replace(/\D/g, '').slice(0, 15))} /></Field>}
        <Roles value={role} onChange={setRole} />
        {form === 'link' && <><div className="grid grid-cols-2 gap-3"><Field label="Сколько человек"><select className={inputCls} value={uses} onChange={e => setUses(Number(e.target.value))}>{[1, 5, 10, 30].map(n => <option key={n} value={n}>{n}</option>)}</select></Field><Field label="Действует"><select className={inputCls} value={hours} onChange={e => setHours(Number(e.target.value))}><option value={24}>1 день</option><option value={72}>3 дня</option><option value={168}>Неделю</option></select></Field></div>
          <Field label="Для кого" hint="Необязательно, видно только в этом списке"><input className={inputCls} maxLength={80} value={note} onChange={e => setNote(e.target.value)} /></Field></>}
        <Btn kind="main" busy={busy} className="w-full" disabled={form === 'id' && uid.length < 5} onClick={() => void make()}>{form === 'link' ? 'Создать ссылку' : 'Добавить сотрудника'}</Btn></div>}</Sheet>}
    </Page>
  )
}

export function RevisionsPage({ back }: { back: () => void }) {
  const { dash, cur, can, bump } = useStore(), s = useLoad<Revision[]>(() => api('GET', `/stores/${dash.store.id}/revisions`), [bump]), { act, busy } = useAct()
  const [sel, setSel] = useState<number | null>(null), [form, setForm] = useState(false), [year, setYear] = useState(String(new Date().getFullYear() + (new Date().getMonth() > 9 ? 1 : 0))), [annual, setAnnual] = useState(true), [title, setTitle] = useState('')
  const cursel = s.data?.find(r => r.id === sel)
  if (cursel) return <RevisionPage r={cursel} back={() => { setSel(null); s.reload() }} reload={s.reload} />
  return (
    <Page title="Ревизии" back={back} right={can('revision') && <Btn kind="quiet" className="min-h-11" onClick={() => setForm(true)}>Создать</Btn>}>
      <Loaded s={s}>{d => d.length === 0 ? <Empty title="Ревизий ещё нет">Годовая ревизия создаётся сама к 1 января. Можно создать её и сейчас.</Empty> : <ul className="space-y-2">{d.map(r => (
        <li key={r.id}><button type="button" onClick={() => setSel(r.id)} className="flex w-full items-center gap-3 rounded-lg bg-card px-4 py-3 text-left active:bg-tint"><span className="min-w-0 flex-1"><span className="block truncate font-semibold">{r.title}</span><span className={`block text-sm ${r.status === 'active' ? 'text-act' : 'text-soft'}`}>{REV[r.status]}{r.finished_at ? ` ${day(r.finished_at)}` : ''}, {tagsWord(r.tags)}</span></span><Price v={r.total} c={cur} className="text-3xl" /></button></li>))}</ul>}</Loaded>
      {form && <Sheet title="Новая ревизия" onClose={() => setForm(false)}><div className="space-y-4"><Field label="Год"><input className={inputCls} inputMode="numeric" value={year} onChange={e => setYear(e.target.value.replace(/\D/g, '').slice(0, 4))} /></Field>
        <Toggle on={annual} set={setAnnual} hint="Одна на каждый год. Выключите для дополнительной проверки">Годовая ревизия</Toggle><Field label="Название" hint="Можно оставить пустым"><input className={inputCls} maxLength={80} value={title} onChange={e => setTitle(e.target.value)} /></Field>
        <Btn kind="main" busy={busy} disabled={!/^20\d\d$/.test(year)} className="w-full" onClick={async () => { if (await act(() => api('POST', `/stores/${dash.store.id}/revisions`, { year: Number(year), annual, title }), 'Ревизия создана')) { setForm(false); s.reload() } }}>Создать ревизию</Btn></div></Sheet>}
    </Page>
  )
}

interface Stats { days: { day: string; total: string; tags: number; people: number }[]; checks: Record<string, number>; auto: number }
function RevisionPage({ r, back, reload }: { r: Revision; back: () => void; reload: () => void }) {
  const { dash, cur, can, reload: refresh } = useStore(), url = `/stores/${dash.store.id}/revisions/${r.id}`, { act, busy } = useAct(), [assign, setAssign] = useState(false)
  const st = useLoad<Stats>(() => api('GET', `${url}/stats`), [r.total, r.tags]), staff = useLoad<Staff[]>(() => api('GET', `/stores/${dash.store.id}/staff?revision_id=${r.id}`), [r.total])
  const move = async (a: string, ok: string) => { if (await act(() => api('POST', `${url}/${a}`), ok)) { reload(); void refresh() } }
  const people = staff.data?.filter(p => p.tags > 0 || toMinor(p.total) !== 0) ?? [], checked = (st.data?.checks.match ?? 0) + (st.data?.checks.mismatch ?? 0) + (st.data?.checks.resolved ?? 0)
  return (
    <Page title={r.title} back={back}>
      <div className="rail" /><div className={`plate plate-${cur} mx-2 -mt-1 mb-4 px-4 pt-4 pb-2`}><div style={{ fontSize: fit(toMinor(r.total), 72, 7) }}><Price v={r.total} c={cur} /></div><p className="text-[15px] font-medium">{REV[r.status]}, {tagsWord(r.tags)}</p></div>
      {can('revision') && r.status !== 'finished' && <div className="mb-6 space-y-2">
        <div className="grid grid-cols-2 gap-2">
          {r.status === 'draft' && <Btn kind="main" busy={busy} className="col-span-2" onClick={() => void move('start', 'Ревизия началась')}>Начать ревизию</Btn>}
          {r.status === 'active' && <Btn busy={busy} onClick={() => void move('pause', 'Ревизия на паузе')}>Пауза</Btn>}
          {r.status === 'paused' && <Btn kind="main" busy={busy} onClick={() => void move('resume', 'Ревизия продолжается')}>Продолжить</Btn>}
          {r.status !== 'draft' && dash.role === 'OWNER' && <Confirm label="Завершить" sure="Завершить навсегда" onYes={() => move('finish', 'Ревизия завершена')} />}</div>
        <Btn className="w-full" onClick={() => setAssign(true)}>Участники: {r.everyone ? 'все сотрудники' : r.staff.length}</Btn>
        {r.status !== 'draft' && <p className="text-sm text-soft">После завершения записи закроются, итог останется в архиве.</p>}</div>}
      {can('export') && r.status !== 'draft' && <Export url={url} />}
      <h2 className="mt-6 mb-1 text-lg font-bold">Как считали</h2>
      <dl>{([['Без вопросов', String(st.data?.auto ?? '…')], ['С проверкой человеком', String(r.doubtful - r.skips)], ['Исправлений', String(r.corrections)], ['Пропущено', String(r.skips)], ...(checked ? [['Перепроверено по фото', String(checked)]] : [])] as [string, string][]).map(([k, v]) => <div key={k} className="flex justify-between border-b border-line py-2"><dt className="text-soft">{k}</dt><dd className="font-semibold">{v}</dd></div>)}</dl>
      {st.data && st.data.days.length > 0 && <Days days={st.data.days} cur={cur} />}
      {people.length > 0 && <><h2 className="mt-6 mb-1 text-lg font-bold">По сотрудникам</h2><ul>{people.map(p => <li key={p.id} className="flex items-center justify-between gap-3 border-b border-line py-2"><span className="min-w-0"><span className="block truncate font-medium">{p.name}</span><span className="text-sm text-soft">{tagsWord(p.tags)}</span></span><Price v={p.total} c={cur} className="text-[26px]" /></li>)}</ul></>}
      {r.journal_hash && <p className="mt-6 text-sm break-all text-soft">Контрольный отпечаток журнала: {r.journal_hash}</p>}
      {assign && <Assign r={r} onClose={() => setAssign(false)} reload={reload} />}
    </Page>
  )
}

function Days({ days, cur }: { days: Stats['days']; cur: Currency }) {
  const max = Math.max(...days.map(d => toMinor(d.total)), 1)
  return <><h2 className="mt-6 mb-2 text-lg font-bold">По дням</h2><ul className="space-y-2.5">{days.map(d => <li key={d.day}><div className="flex items-end justify-between gap-3 text-[15px]"><span>{day(d.day + 'T12:00')}, {tagsWord(d.tags)}</span><Price v={d.total} c={cur} className="text-2xl" /></div><div className="mt-1 h-2 rounded-sm bg-tint"><div className="h-2 rounded-sm bg-act" style={{ width: `${Math.max(0, toMinor(d.total) / max * 100)}%` }} /></div></li>)}</ul></>
}

function Export({ url }: { url: string }) {
  const { act, busy } = useAct(), [f, setF] = useState<'xlsx' | 'pdf' | 'csv'>('xlsx')
  return <section><h2 className="mb-2 text-lg font-bold">Отчёт</h2><div className="mb-2 grid grid-cols-3 gap-2">{([['xlsx', 'Excel'], ['pdf', 'PDF'], ['csv', 'CSV']] as const).map(([k, n]) => <button key={k} type="button" role="radio" aria-checked={f === k} onClick={() => setF(k)} className={`min-h-12 rounded-lg font-semibold ${f === k ? 'bg-ink text-shelf' : 'bg-card'}`}>{n}</button>)}</div>
    <div className="grid grid-cols-2 gap-2"><Btn busy={busy} onClick={() => void act(async () => { const r = await api('POST', `${url}/export`, { format: f, to: 'link' }); downloadFile(r.url, r.name) })}>Скачать</Btn><Btn kind="main" busy={busy} onClick={() => void act(() => api('POST', `${url}/export`, { format: f, to: 'chat' }, 60000), 'Отчёт отправлен в чат с ботом')}>Прислать в чат</Btn></div></section>
}

function Assign({ r, onClose, reload }: { r: Revision; onClose: () => void; reload: () => void }) {
  const { dash } = useStore(), { act, busy } = useAct(), staff = useLoad<Staff[]>(() => api('GET', `/stores/${dash.store.id}/staff`), []), [all, setAll] = useState(r.everyone), [ids, setIds] = useState(new Set(r.staff))
  return <Sheet title="Участники ревизии" onClose={onClose}><Toggle on={all} set={setAll}>Все сотрудники магазина</Toggle>
    {!all && <ul>{staff.data?.filter(p => p.status === 'active' && p.role !== 'VIEWER').map(p => <li key={p.id}><label className="flex min-h-12 items-center gap-3 border-b border-line"><input type="checkbox" className="size-5 accent-(--act)" checked={ids.has(p.id)} onChange={e => { const n = new Set(ids); if (e.target.checked) n.add(p.id); else n.delete(p.id); setIds(n) }} /><span>{p.name}</span></label></li>)}</ul>}
    <Btn kind="main" busy={busy} className="mt-4 w-full" disabled={!all && ids.size === 0} onClick={async () => { if (await act(() => api('PUT', `/stores/${dash.store.id}/revisions/${r.id}/staff`, { everyone: all, users: [...ids] }), 'Участники сохранены')) { reload(); onClose() } }}>Сохранить</Btn></Sheet>
}

export function ChecksPage({ back }: { back: () => void }) {
  const { dash, cur, reload } = useStore(), [kind, setKind] = useState<'mismatch' | 'unreadable'>('mismatch'), s = useLoad<Op[]>(() => api('GET', `/stores/${dash.store.id}/checks?status=${kind}`), [dash.mismatches, kind]), { act } = useAct(), open = dash.revision?.status === 'active', [sel, setSel] = useState<Op | null>(null)
  return (
    <Page title="Проверка фото" back={back}><div role="group" aria-label="Что показать" className="mb-3 grid grid-cols-2 gap-2">{([['mismatch', 'Другая цена'], ['unreadable', 'Не проверено']] as const).map(([k, n]) => <Btn key={k} kind={kind === k ? 'main' : 'quiet'} aria-pressed={kind === k} onClick={() => setKind(k)}>{n}</Btn>)}</div>
      <p className="mb-4 text-soft">{kind === 'mismatch' ? 'Сервер перечитал сохранённые снимки и увидел другую цену. Посмотрите на фото и решите, кто прав.' : 'Сервер не смог уверенно перечитать эти снимки, или снимка нет. Сумма учтена, проверьте на глаз.'}</p>
      {!open && <Note kind="warn">Исправлять можно, пока ревизия идёт. Сейчас она {dash.revision ? 'на паузе' : 'не идёт'}.</Note>}
      <Loaded s={s}>{d => d.length === 0 ? <Empty title="Расхождений нет" /> : <ul className="space-y-3">{d.map(o => (
        <li key={o.id} className="rounded-lg bg-card p-3"><Photo store={dash.store.id} op={o} /><div className="mt-2 grid grid-cols-2 gap-3"><p className="text-sm text-soft">Учтено<Price v={o.current!} c={cur} className="block pt-1 text-4xl text-ink" /></p><p className="text-sm text-soft">Увидел сервер{o.server_value ? <Price v={o.server_value} c={o.server_currency ?? cur} className="block pt-1 text-4xl text-warn" /> : <span className="block">не прочитал</span>}</p></div>
          <p className="mt-1 text-sm text-soft">{o.actor_name}, {dayTime(o.created_at)}</p>
          {o.server_currency && o.server_currency !== cur && <p className="mt-1 text-sm font-semibold text-warn">{o.server_currency === 'RUB' ? 'На снимке рубли, а магазин считает в тенге.' : 'На снимке тенге, а магазин считает в рублях.'}</p>}
          <div className="mt-3 grid grid-cols-2 gap-2"><Btn kind="quiet" onClick={() => void act(() => api('POST', `/stores/${dash.store.id}/checks/${o.id}/accept`)).then(() => { s.reload(); void reload() })}>Учтено верно</Btn><Btn kind="main" disabled={!open || dash.revision?.id !== o.revision_id} onClick={() => setSel(o)}>Исправить</Btn></div></li>))}</ul>}</Loaded>
      {sel && <OpSheet op={sel} onClose={() => { setSel(null); setTimeout(s.reload, 900) }} />}</Page>
  )
}

function Photo({ store, op }: { store: number; op: Op }) {
  const [url, setUrl] = useState('')
  useEffect(() => { let u = ''; if (op.has_photo) api<Blob>('GET', `/stores/${store}/operations/${op.id}/photo`).then(b => { u = URL.createObjectURL(b); setUrl(u) }, () => {}); return () => { if (u) URL.revokeObjectURL(u) } }, [store, op.id, op.has_photo])
  return url ? <img src={url} alt="Снимок ценника" className="max-h-56 w-full rounded bg-black object-contain" /> : <p className="py-6 text-center text-sm text-soft">{op.has_photo ? 'Загружаю фото…' : 'Фото уже удалено'}</p>
}

interface Deed { id: number; actor_name: string; action: string; details: Record<string, any>; created_at: string }
export function JournalPage({ back }: { back: () => void }) {
  const { dash, say } = useStore(), url = `/stores/${dash.store.id}/journal`, s = useLoad<Deed[]>(() => api('GET', url), []), [older, setOlder] = useState<Deed[]>([]), [end, setEnd] = useState(false)
  return <Page title="Журнал действий" back={back}><Loaded s={s}>{d => { const all = [...d, ...older]; return <><ul>{all.map(j => <li key={j.id} className="border-b border-line py-2.5"><p className="font-medium">{deed(j.action, j.details)}</p><p className="text-sm text-soft">{j.actor_name}, {dayTime(j.created_at)}</p></li>)}</ul>
    {d.length === 60 && !end && <Btn className="mt-4 w-full" onClick={() => api<Deed[]>('GET', `${url}?before=${all[all.length - 1].id}`).then(r => { setOlder(o => [...o, ...r]); setEnd(r.length < 60) }, e => say(e.message, true))}>Показать ещё</Btn>}</> }}</Loaded></Page>
}

const ZONES: [string, string][] = [['Asia/Almaty', 'Казахстан (Астана, Алматы)'], ['Europe/Kaliningrad', 'Калининград'], ['Europe/Moscow', 'Москва'], ['Europe/Samara', 'Самара'], ['Asia/Yekaterinburg', 'Екатеринбург'], ['Asia/Omsk', 'Омск'], ['Asia/Novosibirsk', 'Новосибирск'], ['Asia/Krasnoyarsk', 'Красноярск'], ['Asia/Irkutsk', 'Иркутск'], ['Asia/Yakutsk', 'Якутск'], ['Asia/Vladivostok', 'Владивосток'], ['Asia/Kamchatka', 'Камчатка']]
export function SettingsPage({ back, onClosed }: { back: () => void; onClosed: () => void }) {
  const { dash, me, reload } = useStore(), st = dash.store, { act, busy } = useAct(), [f, setF] = useState({ name: st.name, city: st.city, timezone: st.timezone, currency: st.currency }), [max, setMax] = useState(digits(toMinor(st.max_price)))
  const save = async (b: object, ok = 'Сохранено') => { if (await act(() => api('PATCH', `/stores/${st.id}`, b), ok)) await reload() }
  const limit = parseInput(max)
  const row = (k: 'admins_can_invite' | 'admins_manage_revision' | 'staff_see_total', t: string, h: string): ReactNode => <Toggle on={st[k]} set={v => void save({ [k]: v })} hint={h}>{t}</Toggle>
  return (
    <Page title="Настройки магазина" back={back}><div className="space-y-5">
      <Field label="Название"><input className={inputCls} maxLength={80} value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
      <Field label="Город"><input className={inputCls} maxLength={60} value={f.city} onChange={e => setF({ ...f, city: e.target.value })} /></Field>
      <Field label="Часовой пояс"><select className={inputCls} value={f.timezone} onChange={e => setF({ ...f, timezone: e.target.value })}>{!ZONES.some(z => z[0] === f.timezone) && <option>{f.timezone}</option>}{ZONES.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select></Field>
      <Field label={`Предел цены, ${SIGN[st.currency]}`} hint="Цену выше этой сканер не примет. Защищает от лишних нулей"><input className={inputCls} inputMode="decimal" value={max} onChange={e => setMax(e.target.value)} /></Field>
      {me.network_owner ? <CurrencyPick value={f.currency} onChange={c => setF({ ...f, currency: c })} /> : <Note>Магазин считает в валюте {SIGN[st.currency]}. Валюту выбирает владелец сети.</Note>}
      <Btn kind="main" busy={busy} disabled={!f.name.trim() || !limit} className="w-full" onClick={() => void save({ ...f, max_price: toStr(limit!) })}>Сохранить</Btn>
      <div className="divide-y divide-line border-y border-line">{row('admins_can_invite', 'Управляющие приглашают сотрудников', 'Иначе приглашает только владелец')}{row('admins_manage_revision', 'Управляющие ведут ревизию', 'Могут начинать и ставить на паузу')}{row('staff_see_total', 'Сотрудники видят итог магазина', 'Иначе видят только свою сумму')}</div>
      {me.network_owner && <Confirm className="w-full" label={st.archived ? 'Открыть магазин снова' : 'Закрыть магазин'} sure={st.archived ? 'Точно открыть' : 'Точно закрыть'} onYes={async () => { if (await act(() => api('PATCH', `/stores/${st.id}`, { archived: !st.archived }), st.archived ? 'Магазин открыт' : 'Магазин закрыт')) onClosed() }} />}
      {me.network_owner && !st.archived && <p className="text-sm text-soft">Закрытый магазин исчезает у сотрудников. Все записи сохраняются: {fmt(dash.revision?.total ?? null, st.currency)} по текущей ревизии.</p>}
    </div></Page>
  )
}
