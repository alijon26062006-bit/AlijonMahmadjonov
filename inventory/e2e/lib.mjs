import { createRequire } from 'node:module'
export const { chromium } = createRequire(import.meta.url)('playwright')
export const BASE = process.env.BASE ?? 'http://localhost:8099'
export async function init(uid, start = '') { return (await (await fetch(`${BASE}/test/init/${uid}?start=${start}`)).json()).init }
export async function api(uid, method, path, body, start = '') {
  const r = await fetch(`${BASE}/api${path}`, { method, headers: { Authorization: 'tma ' + (await init(uid, start)), 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) })
  const d = await r.json()
  if (!r.ok) throw new Error(`${method} ${path}: ${JSON.stringify(d)}`)
  return d
}
/** Открыть приложение так, как это делает Telegram: данные запуска в адресе после #. */
export async function open(browser, uid, { start = '', theme = 'light', query = '', size = { width: 390, height: 844 }, scale = 1 } = {}) {
  const ctx = await browser.newContext({ viewport: size, deviceScaleFactor: scale, permissions: ['camera'], hasTouch: true, isMobile: true })
  const page = await ctx.newPage()
  page.errors = []
  page.on('pageerror', e => page.errors.push('ошибка: ' + e.message))
  page.on('console', m => { if (m.type() === 'error') page.errors.push('консоль: ' + m.text()) })
  const dark = { bg_color: '#17212b', text_color: '#f5f5f5' }, tp = theme === 'dark' ? dark : { bg_color: '#ffffff', text_color: '#000000' }
  await page.goto(`${BASE}/${query}#tgWebAppData=${encodeURIComponent(await init(uid, start))}&tgWebAppVersion=8.0&tgWebAppPlatform=ios&tgWebAppThemeParams=${encodeURIComponent(JSON.stringify(tp))}`)
  return page
}
