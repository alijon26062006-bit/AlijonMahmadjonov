import { useState } from 'react'
import { tagsWord } from '../lib/money'
import { useStore } from '../lib/store'
import { fmt } from '../lib/money'
import { ROLE } from '../lib/words'
import { Btn, fit, Note, Price, Sheet } from '../ui/kit'
import { AmountSheet } from './Amount'
import { OP } from '../lib/words'

export function Home({ onScan, onHistory, onChecks, onRevisions, onStores }: { onScan: () => void; onHistory: () => void; onChecks: () => void; onRevisions: () => void; onStores: (() => void) | null }) {
  const { dash, cur, can, totals, live, q } = useStore(), [sheet, setSheet] = useState<'ADD' | 'SUBTRACT' | 'queue' | null>(null)
  const r = dash.revision, open = r?.status === 'active' && r.assigned && can('scan'), main = totals.store ?? totals.mine
  return (
    <div className="mx-auto flex min-h-full max-w-xl flex-col px-4 pt-3 pb-4">
      <header className="mb-4 flex items-start gap-3">
        <div className="min-w-0 flex-1"><h1 className="truncate text-2xl font-bold">{dash.store.name}</h1><p className="truncate text-soft">{dash.me.name}, {ROLE[dash.role].toLowerCase()}</p></div>
        {onStores && <Btn kind="quiet" className="min-h-11 shrink-0" onClick={onStores}>Магазины</Btn>}
      </header>

      {(!live || totals.waiting > 0 || q.rejected.length > 0) && <button type="button" onClick={() => setSheet('queue')} className="mb-4 w-full rounded-lg border-l-4 border-warn bg-card px-3.5 py-3 text-left text-[15px]">
        {!q.online || !live ? 'Нет связи с сервером. ' : ''}{totals.waiting > 0 ? `Ждут отправки: ${totals.waiting}. Они сохранены в телефоне.` : ''}{q.rejected.length > 0 ? ` Не приняты сервером: ${q.rejected.length}. Нажмите, чтобы посмотреть.` : ''}</button>}

      {r ? (
        <section aria-label="Итог ревизии">
          <div className="rail" />
          <div className={`plate plate-${cur} mx-2 -mt-1 px-4 pt-4 pb-3`}>
            <p className="text-[15px] font-medium">{totals.store !== null ? 'Весь магазин' : 'Моя сумма'}</p>
            <div className="mt-2" style={{ fontSize: fit(main, 88, 7) }}><Price v={main} c={cur} /></div>
            <p className="mt-1 text-[15px]">{r.title}{r.status === 'paused' ? ', пауза' : ''}</p>
          </div>
          <dl className="mt-4 grid grid-cols-3 gap-2 px-2">
            {totals.store !== null && <Fact label="Моя сумма"><span className="flex h-[28px] items-end" style={{ fontSize: fit(totals.mine, 28, 8) }}><Price v={totals.mine} c={cur} /></span></Fact>}
            <Fact label={totals.storeTags !== null ? 'Ценников' : 'Моих ценников'}><span className="price text-[28px]">{totals.storeTags ?? totals.myTags}</span></Fact>
            <Fact label="Сейчас работают"><span className="price text-[28px]">{dash.online}</span></Fact>
          </dl>
        </section>
      ) : (
        <Note>{dash.next_revision ? `«${dash.next_revision.title}» создана, но ещё не началась.` : 'Сейчас ревизия не идёт.'} {can('revision') ? 'Начните её, и сотрудники смогут сканировать.' : 'Начать её может владелец.'}{can('revision') && <div className="mt-3"><Btn kind="main" onClick={onRevisions}>К ревизиям</Btn></div>}</Note>
      )}

      {dash.mismatches > 0 && <button type="button" onClick={onChecks} className="mt-4 w-full rounded-lg border-l-4 border-warn bg-card px-3.5 py-3 text-left"><span className="font-semibold">Проверить фото: {dash.mismatches}</span><span className="block text-sm text-soft">Сервер перечитал ценники и увидел другую цену</span></button>}

      <div className="flex-1" />
      {r && can('scan') && <div className="sticky bottom-0 -mx-4 mt-4 bg-shelf px-4 pt-2 pb-1">
        {!r.assigned && <div className="mb-3"><Note kind="warn">Вас не назначили на эту ревизию. Попросите руководителя добавить вас.</Note></div>}
        {r.status === 'paused' && <div className="mb-3"><Note kind="warn">Ревизия на паузе. Сканер откроется, когда её продолжат.</Note></div>}
        <div className="grid grid-cols-3 gap-2"><Btn disabled={!open} className="min-h-14 px-1!" onClick={() => setSheet('ADD')}>Добавить</Btn><Btn disabled={!open} className="min-h-14 px-1!" onClick={() => setSheet('SUBTRACT')}>Вычесть</Btn><Btn className="min-h-14 px-1!" onClick={onHistory}>История</Btn></div>
        <button type="button" disabled={!open} onClick={onScan} className="mt-2 flex min-h-24 w-full items-center justify-center gap-4 rounded-xl bg-act text-on-act active:opacity-80 disabled:opacity-45">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 8V4h4M17 4h4v4M21 16v4h-4M7 20H3v-4M7 9h10v6H7z" /></svg><span className="text-2xl font-bold">AI сканер</span></button>
      </div>}
      {(sheet === 'ADD' || sheet === 'SUBTRACT') && <AmountSheet type={sheet} onClose={() => setSheet(null)} />}
      {sheet === 'queue' && <QueueSheet onClose={() => setSheet(null)} />}
    </div>
  )
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) { return <div className="flex min-w-0 flex-col-reverse justify-end"><dt className="text-sm text-soft">{label}</dt><dd className="overflow-hidden pt-1">{children}</dd></div> }

function QueueSheet({ onClose }: { onClose: () => void }) {
  const { q, queue, dash } = useStore()
  return (
    <Sheet title="Отправка на сервер" onClose={onClose}>
      {q.waiting.length === 0 && q.rejected.length === 0 && <p>Все записи на сервере.</p>}
      {q.waiting.length > 0 && <p className="mb-3">Ждут отправки: {tagsWord(q.waiting.filter(i => i.op.type === 'SCAN').length)}, других записей {q.waiting.filter(i => i.op.type !== 'SCAN').length}. Отправятся сами, когда появится связь. Повторно они не посчитаются.</p>}
      {q.rejected.length > 0 && <><h3 className="mb-2 font-semibold">Сервер не принял</h3><ul className="space-y-2">{q.rejected.map(i => <li key={i.op.client_key} className="rounded-lg bg-card p-3"><p className="font-medium">{OP[i.op.type]}: {i.op.value ? fmt(i.op.value, i.op.currency) : 'без суммы'}{i.store !== dash.store.id ? ' (другой магазин)' : ''}</p><p className="text-sm text-bad">{i.rejected!.message}</p><button type="button" className="mt-1 min-h-11 text-sm font-semibold underline" onClick={() => void queue.discard(i.op.client_key)}>Убрать из списка</button></li>)}</ul></>}
      <Btn kind="main" className="mt-4 w-full" onClick={() => { queue.retryRejected(); onClose() }}>Отправить сейчас</Btn>
    </Sheet>
  )
}
