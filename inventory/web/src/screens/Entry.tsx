// Вход: имя, приглашение, список магазинов сети, новый магазин.
import { useState } from 'react'
import { api, type Currency, type Me } from '../lib/api'
import { CURRENCY_NAME, SIGN, tagsWord, toMinor } from '../lib/money'
import { shareLink } from '../lib/telegram'
import { REV } from '../lib/words'
import { Btn, Empty, Field, fit, inputCls, Loaded, Note, Page, Price, useLoad } from '../ui/kit'

export function NameForm({ me, onSaved, action }: { me: Me; onSaved: () => Promise<void> | void; action: string }) {
  const [f, setF] = useState(me.first_name), [l, setL] = useState(me.last_name), [busy, setBusy] = useState(false), [err, setErr] = useState('')
  const save = async () => { setBusy(true); setErr(''); try { await api('PUT', '/me', { first_name: f.trim(), last_name: l.trim() }); await onSaved() } catch (e) { setErr((e as Error).message) } setBusy(false) }
  return (
    <form className="space-y-4" onSubmit={e => { e.preventDefault(); void save() }}>
      <Field label="Имя"><input className={inputCls} autoComplete="given-name" maxLength={40} value={f} onChange={e => setF(e.target.value)} /></Field>
      <Field label="Фамилия"><input className={inputCls} autoComplete="family-name" maxLength={40} value={l} onChange={e => setL(e.target.value)} /></Field>
      {err && <Note kind="bad">{err}</Note>}
      <Btn type="submit" kind="main" busy={busy} disabled={!f.trim() || !l.trim()} className="w-full">{action}</Btn>
    </form>
  )
}

export function Welcome({ me, invited, onSaved }: { me: Me; invited: boolean; onSaved: () => Promise<void> }) {
  return <Page title="Как вас зовут?"><p className="mb-5 text-soft">{invited ? 'Вас пригласили в магазин. ' : ''}Имя увидят владелец и руководитель рядом с вашими записями.</p><NameForm me={me} onSaved={onSaved} action="Продолжить" /></Page>
}

export function NoStore({ me, note }: { me: Me; note: string }) {
  return <Page title="Нет доступа к магазину">{note && <div className="mb-4"><Note kind="warn">{note}</Note></div>}<p>Попросите у владельца или управляющего личную ссылку. Или передайте им свой Telegram ID, чтобы вас добавили:</p>
    <p className="price mt-4 text-5xl select-all">{me.id}</p></Page>
}

interface NetStore { id: number; name: string; city: string; currency: Currency; archived: boolean; revision_id: number | null; title: string | null; status: keyof typeof REV | null; total: string; tags: number; staff: number; online: number; mismatches: number }
interface Net { stores: NetStore[]; totals: { currency: Currency; total: string; tags: number; stores: number }[] }

/** Все магазины владельца. Тенге и рубли стоят отдельно и нигде не складываются. */
export function Network({ onOpen, onNew, onProfile }: { onOpen: (id: number) => void; onNew: () => void; onProfile: () => void }) {
  const s = useLoad<Net>(() => api('GET', '/network'), [])
  return (
    <Page title="Мои магазины" right={<Btn kind="quiet" className="min-h-11" onClick={onProfile}>Профиль</Btn>}>
      <Loaded s={s}>{d => d.stores.length === 0 ? (
        <Empty title="Магазинов пока нет"><p className="mb-5">Создайте первый: укажите валюту и отправьте ссылку управляющему.</p><Btn kind="main" onClick={onNew}>Создать магазин</Btn></Empty>
      ) : (
        <div className="space-y-7">
          {d.totals.map(t => (
            <section key={t.currency} aria-label={CURRENCY_NAME[t.currency]}>
              <div className="mb-3">
                <div className="rail" />
                <div className={`plate plate-${t.currency} mx-2 -mt-1 px-4 pt-3 pb-2`}><div style={{ fontSize: fit(toMinor(t.total), 60) }}><Price v={t.total} c={t.currency} /></div><p className="text-[15px] font-medium">{t.currency === 'KZT' ? 'Магазины в тенге' : 'Магазины в рублях'}: {t.stores}, {tagsWord(t.tags)}</p></div>
              </div>
              <ul className="space-y-2">{d.stores.filter(x => !x.archived && x.currency === t.currency).map(x => <StoreRow key={x.id} s={x} onOpen={onOpen} />)}</ul>
            </section>
          ))}
          {d.stores.some(x => x.archived) && <section><h2 className="mb-2 font-semibold text-soft">Закрытые</h2><ul className="space-y-2">{d.stores.filter(x => x.archived).map(x => <StoreRow key={x.id} s={x} onOpen={onOpen} />)}</ul></section>}
          <Btn kind="main" className="w-full" onClick={onNew}>Создать магазин</Btn>
        </div>
      )}</Loaded>
    </Page>
  )
}

function StoreRow({ s, onOpen }: { s: NetStore; onOpen: (id: number) => void }) {
  return (
    <li><button type="button" onClick={() => onOpen(s.id)} className="flex w-full items-center gap-3 rounded-lg bg-card px-4 py-3 text-left active:bg-tint">
      <span className="min-w-0 flex-1"><span className="block truncate font-semibold">{s.name}{s.city ? `, ${s.city}` : ''}</span>
        <span className="block text-sm text-soft">{s.status ? `${s.title}: ${REV[s.status].toLowerCase()}` : 'Ревизии ещё не было'}{s.online ? `, сейчас работают: ${s.online}` : ''}</span>
        {s.mismatches > 0 && <span className="block text-sm font-medium text-warn">Проверить фото: {s.mismatches}</span>}</span>
      <span className="shrink-0 text-right"><Price v={s.total} c={s.currency} className="text-3xl" /></span>
    </button></li>
  )
}

export function NewStore({ onDone, back }: { onDone: (id: number) => void; back: () => void }) {
  const [name, setName] = useState(''), [city, setCity] = useState(''), [cur, setCur] = useState<Currency | null>(null), [mid, setMid] = useState(''), [busy, setBusy] = useState(false), [err, setErr] = useState('')
  const [made, setMade] = useState<{ id: number; link: string | null } | null>(null)
  const create = async () => {
    setBusy(true); setErr('')
    try { const r = await api('POST', '/stores', { name: name.trim(), city: city.trim(), currency: cur, manager_id: mid ? Number(mid) : null }); setMade({ id: r.id, link: r.invite?.link ?? null }) } catch (e) { setErr((e as Error).message) }
    setBusy(false)
  }
  if (made && cur) return (
    <Page title="Магазин создан">
      <p className="mb-4">«{name.trim()}» считает в валюте {SIGN[cur]}. Отправьте управляющему ссылку: по ней он войдёт сразу в этот магазин.</p>
      {made.link ? <LinkBox link={made.link} text={`Доступ к магазину «${name.trim()}». Счёт в ${cur === 'KZT' ? 'тенге' : 'рублях'} (${SIGN[cur]})`} /> : <Note kind="warn">Бот ещё не запущен, поэтому ссылки нет. Создайте её позже: Управление, Приглашения.</Note>}
      <Btn className="mt-3 w-full" onClick={() => onDone(made.id)}>Открыть магазин</Btn>
    </Page>
  )
  return (
    <Page title="Новый магазин" back={back}>
      <div className="space-y-5">
        <Field label="Название"><input className={inputCls} maxLength={80} value={name} onChange={e => setName(e.target.value)} /></Field>
        <Field label="Город"><input className={inputCls} maxLength={60} value={city} onChange={e => setCity(e.target.value)} /></Field>
        <CurrencyPick value={cur} onChange={setCur} />
        <Field label="Telegram ID управляющего" hint="Необязательно. Если указать, ссылка сработает только у этого человека"><input className={inputCls} inputMode="numeric" value={mid} onChange={e => setMid(e.target.value.replace(/\D/g, '').slice(0, 15))} /></Field>
        {err && <Note kind="bad">{err}</Note>}
        <Btn kind="main" busy={busy} disabled={!name.trim() || !cur} className="w-full" onClick={() => void create()}>{cur ? `Создать магазин в ${cur === 'KZT' ? 'тенге' : 'рублях'}` : 'Создать магазин'}</Btn>
      </div>
    </Page>
  )
}

export function CurrencyPick({ value, onChange }: { value: Currency | null; onChange: (c: Currency) => void }) {
  return (
    <fieldset><legend className="mb-1.5 text-[15px] font-medium">В какой валюте считать</legend>
      <div className="grid grid-cols-2 gap-3">{(['KZT', 'RUB'] as const).map(c => (
        <button key={c} type="button" role="radio" aria-checked={value === c} onClick={() => onChange(c)} className={`plate plate-${c} px-3 pt-3 pb-2 text-left ${value === c ? 'outline-4 outline-offset-2 outline-act' : value ? 'opacity-55' : ''}`}>
          <span className="block text-5xl leading-none font-bold">{SIGN[c]}</span><span className="mt-1.5 block font-semibold">{CURRENCY_NAME[c]}</span><span className="block text-sm">{c === 'KZT' ? 'Казахстан' : 'Россия'}</span></button>))}</div>
      <p className="mt-2 text-sm text-soft">Валюта закрепляется за магазином. После первой записи поменять её нельзя.</p></fieldset>
  )
}

export function LinkBox({ link, text }: { link: string; text: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => { try { await navigator.clipboard.writeText(link); setCopied(true) } catch { setCopied(false) } }
  return <div><p className="rounded-lg border border-line bg-card px-3 py-3 text-[15px] break-all select-all">{link}</p><div className="mt-3 grid grid-cols-2 gap-2"><Btn onClick={() => void copy()}>{copied ? 'Скопировано' : 'Скопировать'}</Btn><Btn kind="main" onClick={() => shareLink(link, text)}>Отправить</Btn></div></div>
}
