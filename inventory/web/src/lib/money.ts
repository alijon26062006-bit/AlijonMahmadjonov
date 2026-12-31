// Деньги в приложении: целые копейки. С сервером общаемся строками «1250.50».
import type { Currency } from './api'

export const SIGN: Record<Currency, string> = { KZT: '₸', RUB: '₽' }
export const CURRENCY_NAME: Record<Currency, string> = { KZT: 'Тенге', RUB: 'Рубли' }

export function toMinor(s: string | null | undefined): number {
  if (!s) return 0
  const m = /^(-?)(\d+)(?:\.(\d{1,2}))?\d*$/.exec(s)
  if (!m) return 0
  const v = Number(m[2]) * 100 + Number(((m[3] ?? '') + '00').slice(0, 2))
  return m[1] ? -v : v
}
export const toStr = (v: number) => `${v < 0 ? '-' : ''}${Math.floor(Math.abs(v) / 100)}.${String(Math.abs(v) % 100).padStart(2, '0')}`

export function digits(v: number): string {
  const a = Math.abs(v), k = a % 100
  return (v < 0 ? '−' : '') + String(Math.floor(a / 100)).replace(/\B(?=(\d{3})+$)/g, '\u00a0') + (k ? ',' + String(k).padStart(2, '0') : '')
}
export const fmt = (v: number | string | null | undefined, c: Currency) => `${digits(typeof v === 'number' ? v : toMinor(v))}\u00a0${SIGN[c]}`

export function parseInput(s: string): number | null {
  const t = s.replace(/[\s\u00a0]/g, '').replace(',', '.')
  if (!/^\d{1,12}(\.\d{0,2})?$/.test(t)) return null
  const v = toMinor(t.replace(/\.$/, ''))
  return v > 0 ? v : null
}

export function plural(n: number, one: string, few: string, many: string): string {
  const a = Math.abs(n) % 100, b = a % 10
  return `${String(n).replace(/\B(?=(\d{3})+$)/g, '\u00a0')} ${a > 10 && a < 20 ? many : b === 1 ? one : b > 1 && b < 5 ? few : many}`
}
export const tagsWord = (n: number) => plural(n, 'ценник', 'ценника', 'ценников')
