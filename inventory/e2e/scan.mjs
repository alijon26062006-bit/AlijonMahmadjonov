// Настоящий сканер на видео полки: камера браузера получает ролик, дальше всё как в телефоне.
// node scan.mjs <ролик.mjpeg> [снимок.png]   Печатает, что добавлено само, о чём спросили, что пропущено.
import { readFileSync } from 'node:fs'
import { api, chromium, open } from './lib.mjs'
const [file, shot] = process.argv.slice(2), truth = JSON.parse(readFileSync(file + '.json')), cur = process.env.CUR ?? 'KZT'
await api(1000, 'PUT', '/me', { first_name: 'Алиджон', last_name: 'Махмаджонов' })
const st = await api(1000, 'POST', '/stores', { name: 'Проба ' + file.split('/').pop(), currency: cur }), rv = await api(1000, 'POST', `/stores/${st.id}/revisions`, { year: 2027 })
await api(1000, 'POST', `/stores/${st.id}/revisions/${rv.id}/start`)
const b = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', `--use-file-for-fake-video-capture=${file}`] })
const p = await open(b, 1000, { query: '?debug=1', scale: shot ? 2 : 1 })
await p.evaluate(id => localStorage.setItem('sia-store', id), String(st.id)); await p.reload()
await p.getByRole('button', { name: 'AI сканер' }).click()
await p.getByRole('button', { name: 'Пауза', exact: true }).and(p.locator(':enabled')).waitFor({ timeout: 40000 })
const t0 = Date.now(), asks = [], perf = []
const end = truth.seconds * 1000 * Number(process.env.PASSES ?? 1) + 800
let took = false
while (Date.now() - t0 < end) {
  await p.waitForTimeout(300)
  if (!took && shot && Date.now() - t0 > truth.seconds * 400) { took = true; await p.screenshot({ path: shot }) }
  const m = /поиск (\d+) чтение (\d+) всего (\d+)/.exec(await p.locator('body').innerText().catch(() => '')); if (m) perf.push(m.slice(1).map(Number))
}
await p.getByRole('button', { name: 'Пауза', exact: true }).click()
await p.getByRole('button', { name: 'Продолжить' }).waitFor(); await p.waitForTimeout(6000)
for (let i = 0; i < 60; i++) {                       // человек здесь не отвечает: каждый вопрос записываем и пропускаем
  const s = p.getByRole('button', { name: 'Пропустить' })
  if (!(await s.count())) break
  const t = (await p.locator('.sheet').first().innerText()).replaceAll('\u00a0', '').split('\n'); asks.push([/Проверьте/.test(t[0]) ? Number(t[1].replace(',', '.').replace(/[^\d.]/g, '')) : null, t.find(x => /[а-я]{4}/.test(x) && !/Проверьте/.test(x))]); if (shot && i === 0) await p.screenshot({ path: shot.replace('.png', '-ask.png') }); await s.click(); await p.waitForTimeout(60)
}
await p.waitForTimeout(1500)
const ops = (await api(1000, 'GET', `/stores/${st.id}/operations?limit=100`)).filter(o => o.type === 'SCAN').map(o => Number(o.amount)).reverse()
const left = [...truth.prices], wrong = []
for (const v of ops) { const i = left.indexOf(v); if (i >= 0) left.splice(i, 1); else wrong.push(v) }
const again = wrong.filter(v => truth.prices.includes(v))
const mean = k => Math.round(perf.reduce((s, x) => s + x[k], 0) / Math.max(1, perf.length))
console.log(JSON.stringify({ ролик: file.split('/').pop(), всего: truth.prices.length, само_верно: ops.length - wrong.length, само_неверно: wrong.filter(v => !truth.prices.includes(v)), дважды: again, вопросы: asks, не_учтено: left, мс: { поиск: mean(0), чтение: mean(1), всего: mean(2) }, ошибки: p.errors.slice(0, 3) }))
await b.close()
