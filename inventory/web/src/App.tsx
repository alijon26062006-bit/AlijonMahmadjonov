import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type ApiError, type Me } from './lib/api'
import { StoreProvider, useStore } from './lib/store'
import { inTelegram, startParam, userId } from './lib/telegram'
import { Scanner } from './scan/Scanner'
import { unlock } from './scan/sound'
import { NameForm, Network, NewStore, NoStore, Welcome } from './screens/Entry'
import { History } from './screens/History'
import { Home } from './screens/Home'
import { ChecksPage, InvitesPage, JournalPage, Manage, RevisionsPage, type Section, SettingsPage, StaffPage } from './screens/Manage'
import { ROLE } from './lib/words'
import { Btn, Note, Page } from './ui/kit'

const last = { get: () => { try { return Number(localStorage.getItem('sia-store')) || 0 } catch { return 0 } }, set: (n: number) => { try { localStorage.setItem('sia-store', String(n)) } catch { /* не важно */ } } }
const CACHE = 'sia-me-' + userId                       // на одном телефоне могут входить разные люди

export function App() {
  const [me, setMe] = useState<Me | null>(null), [err, setErr] = useState(''), [store, setStore] = useState(0), [screen, setScreen] = useState<'stores' | 'new' | 'profile'>('stores'), [note, setNote] = useState('')
  const invited = useRef(startParam.startsWith('inv_'))

  const enter = useCallback(async (keep = 0) => {
    try {
      let m = await api<Me>('GET', '/me'), want = keep || last.get(), refused = false
      if (m.registered && invited.current) {
        invited.current = false
        try { const r = await api('POST', '/invites/accept', { start_param: startParam }); want = r.store_id; m = await api<Me>('GET', '/me') } catch (e) { const a = e as ApiError; if (a.offline) { invited.current = true; throw a } setNote(a.message); want = 0; refused = true }
      }
      try { localStorage.setItem(CACHE, JSON.stringify(m)) } catch { /* не важно */ }
      setMe(m); setErr('')
      const ok = m.stores.filter(s => s.status === 'active' && !s.archived)
      setStore(refused ? 0 : ok.some(s => s.id === want) ? want : !m.network_owner && ok.length === 1 ? ok[0].id : 0)
    } catch (e) {
      const a = e as ApiError
      if (a.offline && !invited.current) try { const c = JSON.parse(localStorage.getItem(CACHE) ?? 'null'); if (c?.registered && c.id === userId && last.get()) { setMe(c); setStore(last.get()); return } } catch { /* кэша нет */ }
      setErr(a.message)
    }
  }, [])
  useEffect(() => { void enter() }, [enter])

  const open = (id: number) => { last.set(id); setNote(''); setStore(id) }
  const leave = () => { last.set(0); setStore(0); setScreen('stores') }
  if (!inTelegram) return <Page title="Откройте через Telegram"><p>Это приложение работает внутри Telegram: зайдите в бота и нажмите кнопку «Открыть ревизию».</p></Page>
  if (err && !me) return <Page title="Не получилось войти"><Note kind="bad">{err}</Note><Btn kind="main" className="mt-4 w-full" onClick={() => { setErr(''); void enter() }}>Повторить</Btn></Page>
  if (!me) return <p className="grid h-full place-items-center text-soft">Загружаю…</p>
  if (!me.registered) return <Welcome me={me} invited={startParam.startsWith('inv_')} onSaved={() => enter()} />
  if (store) return (
    <StoreProvider key={store} me={me} storeId={store} onLost={m => { setNote(m); last.set(0); void enter() }} loading={(e, retry) => e ? <Page title="Магазин не открылся" back={leave}><Note kind="bad">{e}</Note><Btn kind="main" className="mt-4 w-full" onClick={retry}>Повторить</Btn></Page> : <p className="grid h-full place-items-center text-soft">Загружаю…</p>}>
      <Shell onStores={me.network_owner || me.stores.length > 1 ? leave : null} onRenamed={() => enter(store)} onClosed={() => { leave(); void enter() }} />
    </StoreProvider>)
  if (screen === 'profile') return <Page title="Профиль" back={() => setScreen('stores')}><NameForm me={me} action="Сохранить" onSaved={async () => { await enter(); setScreen('stores') }} /><p className="mt-5 text-soft">Ваш Telegram ID: <span className="select-all">{me.id}</span></p></Page>
  if (screen === 'new') return <NewStore back={() => setScreen('stores')} onDone={async id => { last.set(id); setScreen('stores'); await enter(id) }} />
  if (me.network_owner) return <>{note && <div className="mx-auto max-w-xl px-4 pt-3"><Note kind="warn">{note}</Note></div>}<Network onOpen={open} onNew={() => setScreen('new')} onProfile={() => setScreen('profile')} /></>
  const mine = me.stores.filter(s => s.status === 'active')
  if (!mine.length) return <NoStore me={me} note={note || (me.stores.length ? 'Ваш доступ к магазину заблокирован' : '')} />
  return <Page title="Выберите магазин">{note && <div className="mb-3"><Note kind="warn">{note}</Note></div>}<ul className="space-y-2">{mine.map(s => <li key={s.id}><button type="button" onClick={() => open(s.id)} className="w-full rounded-lg bg-card px-4 py-3.5 text-left active:bg-tint"><span className="block text-lg font-semibold">{s.name}</span><span className="block text-sm text-soft">{s.city ? `${s.city}. ` : ''}{ROLE[s.role]}. Счёт в {s.currency === 'KZT' ? 'тенге' : 'рублях'}</span></button></li>)}</ul></Page>
}

type Tab = 'home' | 'history' | 'manage' | 'profile'
const ICON: Record<Tab, string> = { home: 'M4 11l8-7 8 7v9h-5v-6H9v6H4z', history: 'M12 7v5l3.5 2M21 12a9 9 0 11-3-6.7M21 4v4h-4', manage: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5', profile: 'M12 12a4 4 0 100-8 4 4 0 000 8zM4 20c1-4 4-5.500 8-5.500s7 1.500 8 5.500' }

function Shell({ onStores, onRenamed, onClosed }: { onStores: (() => void) | null; onRenamed: () => Promise<void>; onClosed: () => void }) {
  const { can, me, dash } = useStore(), [tab, setTab] = useState<Tab>('home'), [sec, setSec] = useState<Section | null>(null), [who, setWho] = useState<number | undefined>(), [scan, setScan] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { box.current?.scrollTo(0, 0) }, [tab, sec, who])
  useEffect(() => { if (!dash.revision) setScan(false) }, [dash.revision])
  const go = (t: Tab, s: Section | null = null) => { setTab(t); setSec(s); setWho(undefined) }
  if (scan && dash.revision) return <Scanner onClose={() => setScan(false)} />
  const tabs: [Tab, string][] = [['home', 'Главная'], ['history', 'История'], ...(can('see_all') ? [['manage', 'Управление'] as [Tab, string]] : []), ['profile', 'Профиль']]
  const back = () => setSec(null)
  return (
    <div className="flex h-full flex-col">
      <div ref={box} className="safe-top min-h-0 flex-1 overflow-y-auto">
        {tab === 'home' && <Home onScan={() => { unlock(); setScan(true) }} onHistory={() => go('history')} onChecks={() => go('manage', 'checks')} onRevisions={() => go('manage', 'revisions')} onStores={onStores} />}
        {tab === 'history' && <History key={who} user={who} />}
        {tab === 'manage' && !sec && <Manage open={setSec} />}
        {tab === 'manage' && sec === 'staff' && <StaffPage back={back} onInvites={() => setSec('invites')} onHistory={id => { go('history'); setWho(id) }} />}
        {tab === 'manage' && sec === 'invites' && <InvitesPage back={back} />}
        {tab === 'manage' && sec === 'revisions' && <RevisionsPage back={back} />}
        {tab === 'manage' && sec === 'checks' && <ChecksPage back={back} />}
        {tab === 'manage' && sec === 'journal' && <JournalPage back={back} />}
        {tab === 'manage' && sec === 'settings' && <SettingsPage back={back} onClosed={onClosed} />}
        {tab === 'profile' && <Page title="Профиль"><NameForm me={me} action="Сохранить" onSaved={onRenamed} /><dl className="mt-6"><Row k="Магазин" v={dash.store.name} /><Row k="Роль" v={ROLE[dash.role]} /><Row k="Валюта" v={dash.store.currency === 'KZT' ? 'Тенге ₸' : 'Рубли ₽'} /><Row k="Telegram ID" v={String(me.id)} /></dl></Page>}
      </div>
      <nav className="safe-bottom shrink-0 border-t border-line bg-card" aria-label="Разделы"><ul className="mx-auto flex max-w-xl">{tabs.map(([t, n]) => <li key={t} className="flex-1"><button type="button" aria-current={tab === t ? 'page' : undefined} onClick={() => go(t)} className={`flex min-h-15 w-full flex-col items-center justify-center gap-0.5 pt-1 text-[13px] ${tab === t ? 'font-semibold text-act' : 'text-soft'}`}><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICON[t]} /></svg>{n}</button></li>)}</ul></nav>
    </div>
  )
}
function Row({ k, v }: { k: string; v: string }) { return <div className="flex justify-between gap-4 border-b border-line py-2.5"><dt className="text-soft">{k}</dt><dd className="text-right font-medium select-text">{v}</dd></div> }
