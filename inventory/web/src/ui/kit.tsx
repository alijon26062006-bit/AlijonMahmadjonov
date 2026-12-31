import { type ButtonHTMLAttributes, type ReactNode, useEffect, useRef, useState } from 'react'
import type { Currency } from '../lib/api'
import { digits, SIGN, toMinor } from '../lib/money'
import { backButton } from '../lib/telegram'

export function Price({ v, c, className = '' }: { v: number | string | null; c: Currency; className?: string }) {
  if (v === null) return <span className={'price ' + className}>скрыто</span>
  return <span className={'price whitespace-nowrap ' + className}>{digits(typeof v === 'number' ? v : toMinor(v))}<span className="sign">{SIGN[c]}</span></span>
}

/** Длинные суммы занимают меньше места, а не вылезают за край. */
export function fit(v: number, big: number, room = 8): number {
  const n = digits(v).length
  big *= Math.min(1, innerWidth / 390)
  return n <= room ? big : Math.max(big * room / n, big * 0.4)
}

type Kind = 'main' | 'plain' | 'danger' | 'quiet'
const KIND: Record<Kind, string> = { main: 'bg-act text-on-act', plain: 'bg-card text-ink', danger: 'bg-card text-bad', quiet: 'text-ink bg-tint' }
export function Btn({ kind = 'plain', busy, className = '', children, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: Kind; busy?: boolean }) {
  return <button type="button" {...p} disabled={p.disabled || busy} className={`min-h-12 rounded-lg px-4 py-2.5 font-semibold transition-opacity active:opacity-70 disabled:opacity-45 ${KIND[kind]} ${className}`}>{busy ? 'Подождите…' : children}</button>
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="block"><span className="mb-1.5 block text-[15px] font-medium">{label}</span>{children}{hint && <span className="mt-1 block text-sm text-soft">{hint}</span>}</label>
}
export const inputCls = 'w-full min-h-12 rounded-lg border border-line bg-card px-3.5 py-2.5 text-ink placeholder:text-soft'

let sheets = 0
export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const close = useRef(onClose); close.current = onClose
  useEffect(() => {
    sheets++
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') close.current() }
    addEventListener('keydown', key)
    return () => { sheets--; removeEventListener('keydown', key) }
  }, [])
  return (
    <div className="fixed inset-0 z-50 flex flex-col justify-end bg-black/50" onClick={e => { if (e.target === e.currentTarget) onClose() }}>
      <div role="dialog" aria-modal="true" aria-label={title} className="sheet safe-bottom max-h-[92%] overflow-y-auto rounded-t-2xl bg-shelf text-ink">
        <div className="flex items-center justify-between px-4 pt-4 pb-3">
          <h2 className="text-xl font-bold">{title}</h2>
          <button type="button" aria-label="Закрыть" onClick={onClose} className="-mr-2 grid size-11 place-items-center rounded-full text-2xl text-soft active:bg-tint">×</button>
        </div>
        <div className="px-4 pb-5">{children}</div>
      </div>
    </div>
  )
}

/** Цифровая клавиатура: крупные кнопки, удобно большим пальцем. */
export function Keypad({ value, onChange, kopecks }: { value: string; onChange: (s: string) => void; kopecks: boolean }) {
  const press = (k: string) => {
    if (k === '⌫') return onChange(value.slice(0, -1))
    if (k === ',') return onChange(value.includes(',') ? value : (value || '0') + ',')
    const n = value === '0' ? k : value + k
    if (/^\d{1,12}(,\d{0,2})?$/.test(n)) onChange(n)
  }
  return (
    <div className="grid grid-cols-3 gap-2">
      {['1', '2', '3', '4', '5', '6', '7', '8', '9', kopecks ? ',' : '00', '0', '⌫'].map(k => (
        <button key={k} type="button" aria-label={k === '⌫' ? 'Стереть' : k === ',' ? 'Запятая' : k} onClick={() => press(k)} className="price h-14 rounded-lg bg-card text-3xl active:bg-tint">{k}</button>
      ))}
    </div>
  )
}

export const spaced = (s: string) => s.replace(/^\d+/, d => d.replace(/\B(?=(\d{3})+$)/g, '\u00a0'))

export function Note({ kind = 'info', children }: { kind?: 'info' | 'warn' | 'bad'; children: ReactNode }) {
  return <div role={kind === 'bad' ? 'alert' : undefined} className={`rounded-lg border-l-4 bg-card px-3.5 py-3 text-[15px] ${kind === 'bad' ? 'border-bad' : kind === 'warn' ? 'border-warn' : 'border-line'}`}>{children}</div>
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="px-2 py-10 text-center"><p className="text-lg font-semibold">{title}</p>{children && <div className="mt-1.5 text-soft">{children}</div>}</div>
}

export function Page({ title, back, right, children }: { title: string; back?: () => void; right?: ReactNode; children: ReactNode }) {
  const b = useRef(back); b.current = back
  const has = !!back
  useEffect(() => { if (has) { backButton(() => b.current?.()); return () => backButton(null) } }, [has])
  return (
    <div className="mx-auto max-w-xl px-4 pt-3 pb-8">
      <header className="mb-4 flex min-h-11 items-center gap-1">
        {back && <button type="button" aria-label="Назад" onClick={back} className="-ml-2 grid size-11 shrink-0 place-items-center rounded-full active:bg-tint"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M15 5l-7 7 7 7" /></svg></button>}
        <h1 className="min-w-0 flex-1 truncate text-2xl font-bold">{title}</h1>{right}
      </header>
      {children}
    </div>
  )
}

export function Toggle({ on, set, children, hint }: { on: boolean; set: (v: boolean) => void; children: ReactNode; hint?: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} onClick={() => set(!on)} className="flex w-full items-center gap-3 py-3 text-left">
      <span className="flex-1"><span className="block font-medium">{children}</span>{hint && <span className="block text-sm text-soft">{hint}</span>}</span>
      <span className={`relative h-8 w-13 shrink-0 rounded-full transition-colors ${on ? 'bg-act' : 'bg-line'}`}><span className={`absolute top-1 size-6 rounded-full bg-white shadow transition-[left] ${on ? 'left-6' : 'left-1'}`} /></span>
    </button>
  )
}

/** Загрузка с сервера: данные, ошибка и повтор. */
export function useLoad<T>(f: () => Promise<T>, deps: unknown[]): { data: T | null; error: string; reload: () => void } {
  const [s, set] = useState<{ data: T | null; error: string }>({ data: null, error: '' }), [n, setN] = useState(0)
  useEffect(() => {
    let live = true
    f().then(data => live && set({ data, error: '' }), e => live && set(o => ({ ...o, error: e.message })))
    return () => { live = false }
  }, [...deps, n])
  return { ...s, reload: () => setN(x => x + 1) }
}

export function Loaded<T>({ s, children }: { s: { data: T | null; error: string; reload: () => void }; children: (d: T) => ReactNode }) {
  return <>{s.error && <div className="mb-3"><Note kind="bad">{s.error}. <button type="button" className="font-semibold underline" onClick={s.reload}>Повторить</button></Note></div>}{s.data !== null ? children(s.data) : !s.error && <p className="py-8 text-center text-soft">Загружаю…</p>}</>
}

/** Опасные действия требуют второго нажатия. */
export function Confirm({ label, sure, onYes, kind = 'danger', className }: { label: string; sure: string; onYes: () => Promise<void> | void; kind?: Kind; className?: string }) {
  const [armed, arm] = useState(false), [busy, setBusy] = useState(false)
  useEffect(() => { if (armed) { const t = setTimeout(() => arm(false), 5000); return () => clearTimeout(t) } }, [armed])
  return <Btn kind={armed ? 'main' : kind} busy={busy} className={className} onClick={async () => { if (!armed) return arm(true); setBusy(true); try { await onYes() } finally { setBusy(false); arm(false) } }}>{armed ? sure : label}</Btn>
}
