import { useState } from 'react'
import type { Currency } from '../lib/api'
import { fmt, parseInput, SIGN, toMinor, toStr } from '../lib/money'
import { useStore } from '../lib/store'
import { haptic } from '../lib/telegram'
import { Btn, Field, fit, inputCls, Keypad, Note, Sheet, spaced } from '../ui/kit'
import { uuid } from '../vision/engine'

const start = (v: number | null) => (v === null ? '' : toStr(v).replace(/\.00$/, '').replace('.', ','))
function Screen({ value, cur }: { value: string; cur: Currency }) {
  return <div className={`plate plate-${cur} mb-3 flex min-h-20 items-center justify-end px-4 pt-2 pb-1`}><output aria-label="Введённая сумма" className="price whitespace-nowrap" style={{ fontSize: fit((parseInput(value) ?? 0), 56) }}>{spaced(value) || '0'}<span className="sign">{SIGN[cur]}</span></output></div>
}

export function AmountPad({ title, cur, initial, action, onDone, onClose }: { title: string; cur: Currency; initial: number | null; action: string; onDone: (v: number) => void; onClose: () => void }) {
  const [v, set] = useState(start(initial)), n = parseInput(v)
  return <Sheet title={title} onClose={onClose}><Screen value={v} cur={cur} /><Keypad value={v} onChange={set} kopecks /><Btn kind="main" disabled={!n} className="mt-3 w-full" onClick={() => n && onDone(n)}>{action}</Btn></Sheet>
}

const REASONS = { ADD: ['Товар без ценника', 'Товар на складе', 'Пропущенный ценник'], SUBTRACT: ['Посчитано дважды', 'Брак или порча', 'Товар не наш'] }
export function AmountSheet({ type, onClose }: { type: 'ADD' | 'SUBTRACT'; onClose: () => void }) {
  const { cur, queue, dash, totals, say } = useStore(), [v, set] = useState(''), [reason, setReason] = useState(''), n = parseInput(v)
  const [key] = useState(uuid)                         // один ключ на окно: двойное нажатие не удвоит сумму
  const [sent, setSent] = useState(false)
  const total = totals.store ?? totals.mine, add = type === 'ADD', low = !add && n !== null && totals.store !== null && n > totals.store
  const go = async () => {
    if (!n || sent || reason.trim().length < 2) return
    setSent(true)
    await queue.add(dash.store.id, { client_key: key, revision_id: dash.revision!.id, type, value: toStr(n), currency: cur, reason: reason.trim(), method: 'manual' })
    haptic('success'); say(`${add ? 'Добавлено' : 'Вычтено'}: ${fmt(n, cur)}`); onClose()
  }
  return (
    <Sheet title={add ? 'Добавить сумму' : 'Вычесть сумму'} onClose={onClose}>
      <Screen value={v} cur={cur} />
      <Keypad value={v} onChange={set} kopecks />
      <div className="mt-4"><Field label="Причина"><input className={inputCls} value={reason} maxLength={300} onChange={e => setReason(e.target.value)} placeholder="Напишите или выберите ниже" /></Field></div>
      <div className="mt-2 flex flex-wrap gap-2">{REASONS[type].map(r => <button key={r} type="button" aria-pressed={reason === r} onClick={() => setReason(r)} className={`min-h-11 rounded-lg px-3 text-[15px] ${reason === r ? 'bg-ink text-shelf' : 'bg-card'}`}>{r}</button>)}</div>
      {low && <div className="mt-3"><Note kind="warn">Столько вычесть нельзя: итог магазина {fmt(total, cur)}</Note></div>}
      <Btn kind="main" className="mt-4 w-full" busy={sent} disabled={!n || reason.trim().length < 2 || low} onClick={() => void go()}>{n ? `${add ? 'Добавить' : 'Вычесть'} ${fmt(n, cur)}` : add ? 'Добавить' : 'Вычесть'}</Btn>
    </Sheet>
  )
}
