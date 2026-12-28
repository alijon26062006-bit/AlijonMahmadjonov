// Запуск распознавания: запасной способ, если первый не удался, и понятный экран, если не удался ни один.
import { api, chromium, open } from './lib.mjs'
await api(1000, 'PUT', '/me', { first_name: 'Алиджон', last_name: 'Махмаджонов' })
const st = await api(1000, 'POST', '/stores', { name: 'Запуск', currency: 'KZT' }), rv = await api(1000, 'POST', `/stores/${st.id}/revisions`, { year: 2027 })
await api(1000, 'POST', `/stores/${st.id}/revisions/${rv.id}/start`)
const b = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] })
async function run(name, breaks, check) {
  const p = await open(b, 1000); let n = 0
  await p.route(/ort-wasm.*\.wasm|text_reader\.onnx/, r => breaks(r.request().url(), n++) ? r.abort() : r.continue())
  const sent = []; p.on('request', r => r.url().endsWith('/vision-report') && sent.push(r.postDataJSON().text))
  await p.evaluate(id => localStorage.setItem('sia-store', id), String(st.id)); await p.reload()
  await p.getByRole('button', { name: 'AI сканер' }).click()
  await check(p); await p.waitForTimeout(500); console.log('ok', name, '|', sent.join(' / ')); await p.context().close()
}
const works = p => p.getByRole('button', { name: 'Пауза', exact: true }).and(p.locator(':enabled')).waitFor({ timeout: 25000 })
await run('первая попытка сорвалась', (u, n) => n === 0, works)
await run('не удалась ни одна', () => true, async p => { await p.getByText('Распознавание не запустилось').waitFor({ timeout: 25000 }); if (process.argv[2]) await p.screenshot({ path: process.argv[2] }) })
await b.close()
