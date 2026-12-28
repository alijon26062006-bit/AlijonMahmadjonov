// Telegram WebApp SDK. Собран внутрь приложения: на telegram.org в пути ничего не загружается.
import * as sdk from '@twa-dev/sdk'

// пакет в старом формате: объект лежит на разной глубине у разных сборщиков
const box = sdk as any
export const tg = box.default?.default ?? box.default ?? box.WebApp
const params = new URLSearchParams(location.search)

export const initData: string = tg.initData || ''
export const platform: string = tg.platform || 'unknown'
export const inTelegram = !!initData
export const userId: number = tg.initDataUnsafe?.user?.id ?? 0
/** Приглашение: из подписанных данных запуска или из кнопки бота. */
export const startParam: string = tg.initDataUnsafe?.start_param || params.get('invite') || ''

const safe = (f: () => void) => { try { f() } catch { /* старый клиент Telegram этого не умеет */ } }

export function setup() {
  safe(() => tg.ready())
  safe(() => tg.expand())
  safe(() => tg.isVersionAtLeast('7.7') && tg.disableVerticalSwipes())      // чтобы сканер не закрывался от движения пальца
  const theme = () => {
    document.documentElement.dataset.theme = tg.colorScheme === 'dark' ? 'dark' : 'light'
    const bg = getComputedStyle(document.documentElement).getPropertyValue('--shelf').trim()
    safe(() => { tg.setHeaderColor(bg); tg.setBackgroundColor(bg); tg.isVersionAtLeast('7.10') && tg.setBottomBarColor(bg) })
  }
  theme()
  safe(() => tg.onEvent('themeChanged', theme))
}

export const haptic = (k: 'success' | 'warning' | 'error' | 'light') => safe(() => (k === 'light' ? tg.HapticFeedback.impactOccurred('light') : tg.HapticFeedback.notificationOccurred(k)))
export const keepOpen = (on: boolean) => safe(() => (on ? tg.enableClosingConfirmation() : tg.disableClosingConfirmation()))

let back: (() => void) | null = null
safe(() => tg.BackButton.onClick(() => back?.()))
export function backButton(f: (() => void) | null) { back = f; safe(() => (f ? tg.BackButton.show() : tg.BackButton.hide())) }

export function shareLink(link: string, text: string) { safe(() => tg.openTelegramLink('https://t.me/share/url?url=' + encodeURIComponent(link) + '&text=' + encodeURIComponent(text))) }
export function downloadFile(url: string, name: string) {
  if (inTelegram && tg.isVersionAtLeast?.('8.0')) safe(() => tg.downloadFile({ url, file_name: name }))
  else if (inTelegram) safe(() => tg.openLink(url))
  else window.open(url, '_blank')
}
