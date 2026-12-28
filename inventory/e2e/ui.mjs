// Полный путь людей по приложению: владелец, управляющий, сотрудник, две валюты. Снимки экранов в папку из аргумента.
import assert from 'node:assert/strict'
import { api, chromium, open } from './lib.mjs'
const shots = process.argv[2], b = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] })
const snap = async (p, n) => { await p.waitForTimeout(350); if (shots) await p.screenshot({ path: `${shots}/${n}.png` }) }
const btn = (p, n, exact = true) => p.getByRole('button', { name: n, exact }).first()
const sees = (p, t) => p.getByText(t).first().waitFor({ timeout: 6000 })
const step = async (n, f) => { try { await f(); console.log('ok  ', n) } catch (e) { console.log('СБОЙ', n, '\n', e.message.split('\n').slice(0, 6).join('\n')); process.exit(1) } }
const boss = await open(b, 1000, { scale: 2 })
let link, kz
await step('владелец представляется', async () => { await sees(boss, 'Как вас зовут?'); await boss.getByLabel('Имя').fill('Алиджон'); await boss.getByLabel('Фамилия').fill('Махмаджонов'); await btn(boss, 'Продолжить').click(); await sees(boss, 'Магазинов пока нет') })
await step('магазин в тенге, без валюты создать нельзя', async () => {
  await btn(boss, 'Создать магазин').click(); await boss.getByLabel('Название').fill('Центральный'); await boss.getByLabel('Город').fill('Алматы')
  assert(await btn(boss, 'Создать магазин').isDisabled()); await snap(boss, '01-new-store')
  await boss.getByRole('radio', { name: /Тенге/ }).click(); await btn(boss, 'Создать магазин в тенге').click(); await sees(boss, 'Магазин создан'); await snap(boss, '02-link')
  link = await boss.getByText('https://t.me/testbot').first().innerText(); await btn(boss, 'Открыть магазин').click(); await sees(boss, 'Сейчас ревизия не идёт.') })
await step('ревизия создаётся и начинается', async () => { await btn(boss, 'К ревизиям').click(); await btn(boss, 'Создать').click(); await btn(boss, 'Создать ревизию').click(); await boss.getByRole('button', { name: /Ревизия 20/ }).click(); await btn(boss, 'Начать ревизию').click(); await sees(boss, 'Идёт, 0 ценников'); await snap(boss, '03-revision') })
kz = (await api(1000, 'GET', '/me')).stores[0].id
const man = await open(b, 2001, { start: link.split('startapp=')[1], scale: 2 })
await step('управляющий входит по ссылке', async () => { await sees(man, 'Вас пригласили в магазин'); await man.getByLabel('Имя').fill('Айгүл'); await man.getByLabel('Фамилия').fill('Сәрсенова'); await btn(man, 'Продолжить').click(); await sees(man, 'Центральный'); await sees(man, 'управляющий') })
await step('управляющий не видит приглашений, пока владелец не разрешил', async () => { await btn(man, 'Управление').click(); assert.equal(await man.getByText('Приглашения').count(), 0) })
await step('владелец разрешает управляющим приглашать', async () => { await btn(boss, 'Управление').click(); await boss.getByRole('button', { name: /Настройки магазина/ }).click(); await snap(boss, '04-settings'); await boss.getByRole('switch', { name: /Управляющие приглашают/ }).click(); await sees(boss, 'Сохранено'); await man.reload(); await btn(man, 'Управление').click(); await sees(man, 'Приглашения') })
let emp
await step('управляющий приглашает сотрудника', async () => { await man.getByRole('button', { name: /Приглашения/ }).click(); await btn(man, 'Создать ссылку').click(); assert.equal(await man.getByRole('radio', { name: /Управляющий/ }).count(), 0); await snap(man, '05-invite'); await man.getByRole('dialog').getByRole('button', { name: 'Создать ссылку' }).click(); await sees(man, 'Ссылка готова'); const l = await man.getByText('https://t.me/testbot').first().innerText()
  emp = await open(b, 3001, { start: l.split('startapp=')[1], scale: 2 }); await emp.getByLabel('Имя').fill('Данияр'); await emp.getByLabel('Фамилия').fill('Оспанов'); await btn(emp, 'Продолжить').click(); await sees(emp, 'Центральный') })
boss.setDefaultTimeout(6000); man.setDefaultTimeout(6000)
const enter = async (p, keys) => { for (const k of keys) await p.getByRole('dialog').getByRole('button', { name: k === ',' ? 'Запятая' : k, exact: true }).click() }
await step('сотрудник добавляет сумму, владелец видит её сразу', async () => {
  await btn(emp, 'Добавить').click(); await enter(emp, '12500'); await btn(emp, 'Товар без ценника').click(); await snap(emp, '06-add'); await emp.getByRole('button', { name: /^Добавить 12/ }).click()
  await emp.getByLabel('Итог ревизии').getByText('12 500').first().waitFor(); await btn(boss, 'Главная').click(); await boss.getByLabel('Итог ревизии').getByText('12 500').first().waitFor({ timeout: 4000 }) })
await step('вычитание больше итога не проходит, меньше проходит', async () => { await btn(emp, 'Вычесть').click(); await enter(emp, '99999'); await sees(emp, 'Столько вычесть нельзя'); for (let i = 0; i < 5; i++) await enter(emp, ['Стереть']); await enter(emp, '500,5'); await btn(emp, 'Посчитано дважды').click(); await emp.getByRole('button', { name: /^Вычесть 500/ }).click(); await emp.getByLabel('Итог ревизии').getByText('11 999,50').first().waitFor(); await boss.getByLabel('Итог ревизии').getByText('11 999,50').first().waitFor({ timeout: 5000 }) })
await step('без связи записи ждут и потом доходят один раз', async () => {
  await emp.context().setOffline(true); await btn(emp, 'Добавить').click(); await enter(emp, '1000'); await btn(emp, 'Товар на складе').click(); await emp.getByRole('button', { name: /^Добавить 1/ }).click(); await sees(emp, /Нет связи с сервером/); await sees(emp, /Ждут отправки: 1/); await snap(emp, '07-offline')
  await emp.getByLabel('Итог ревизии').getByText('12 999,50').first().waitFor()
  await emp.context().setOffline(false); await emp.getByText(/Ждут отправки/).waitFor({ state: 'detached', timeout: 25000 }); await boss.getByLabel('Итог ревизии').getByText('12 999,50').first().waitFor({ timeout: 5000 })
  assert.equal((await api(1000, 'GET', `/stores/${kz}/operations`)).length, 3) })
await step('исправление и отмена в истории', async () => { await btn(boss, 'История').click(); await snap(boss, '08-history'); await boss.getByRole('button', { name: /Товар на складе/ }).click(); await snap(boss, '09-op'); await btn(boss, 'Исправить сумму').click(); for (let i = 0; i < 4; i++) await enter(boss, ['Стереть']); await enter(boss, '2000'); await btn(boss, 'Исправить').click(); await emp.getByLabel('Итог ревизии').getByText('13 999,50').first().waitFor({ timeout: 5000 })
  await boss.getByRole('button', { name: /Товар на складе/ }).last().click(); await btn(boss, 'Отменить запись').click(); await btn(boss, 'Точно отменить').click(); await emp.getByLabel('Итог ревизии').getByText('11 999,50').first().waitFor({ timeout: 5000 }) })
await step('магазин в рублях стоит отдельно от тенге', async () => {
  const r = await api(1000, 'POST', '/stores', { name: 'Арбат', city: 'Москва', currency: 'RUB' }); const rv = await api(1000, 'POST', `/stores/${r.id}/revisions`, { year: 2027 }); await api(1000, 'POST', `/stores/${r.id}/revisions/${rv.id}/start`)
  await api(1000, 'POST', `/stores/${r.id}/operations`, { operations: [{ client_key: crypto.randomUUID(), revision_id: rv.id, type: 'ADD', value: '7300.00', currency: 'RUB', reason: 'Склад' }] })
  await btn(boss, 'Главная').click(); await btn(boss, 'Магазины').click(); await sees(boss, 'Магазины в рублях: 1'); const t = (await boss.locator('body').innerText()).replaceAll('\u00a0', ' '); assert(t.includes('11 999,50') && t.includes('7 300')); assert(!t.includes('19 299')); await snap(boss, '10-network')
  await boss.getByRole('button', { name: /Арбат/ }).click(); await boss.getByLabel('Итог ревизии').getByText('7 300').first().waitFor(); assert.equal(await boss.locator('.plate-KZT').count(), 0); await snap(boss, '11-home-rub') })
await step('сотрудник в чужой магазин не попадает', async () => { await assert.rejects(api(3001, 'GET', '/stores/2/dashboard')) })
await step('отчёт приходит в чат', async () => { await btn(man, 'Закрыть').click(); await btn(man, 'Управление').click(); await man.getByRole('button', { name: /Ревизии и отчёты/ }).click(); await man.getByRole('button', { name: /Ревизия 20/ }).click(); await btn(man, 'Прислать в чат').click(); await sees(man, 'Отчёт отправлен в чат с ботом'); await snap(man, '12-report') })
await step('блокировка выгоняет сразу', async () => { await btn(man, 'Управление').click(); await man.getByRole('button', { name: /Сотрудники/ }).click(); await snap(man, '13-staff'); await man.getByRole('button', { name: /Данияр/ }).click(); await btn(man, 'Заблокировать').click(); await btn(man, 'Точно заблокировать').click(); await sees(emp, /Нет доступа|заблокирован/) })
await step('журнал словами', async () => { await btn(man, 'Управление').click(); await man.getByRole('button', { name: /Журнал действий/ }).click(); await sees(man, /доступ заблокирован/); await snap(man, '14-journal') })
const dark = await open(b, 2001, { theme: 'dark', scale: 2 }); await step('тёмная тема', async () => { await sees(dark, 'Центральный'); await snap(dark, '15-dark') })
await step('главная сотрудника на маленьком экране', async () => { const p = await open(b, 2001, { size: { width: 320, height: 568 }, scale: 2 }); await sees(p, 'AI сканер'); assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth)); await snap(p, '16-small') })
await step('нет ошибок в консоли', async () => { const e = [boss, man, emp, dark].flatMap(p => p.errors).filter(x => !/ERR_INTERNET_DISCONNECTED|WebSocket|403/.test(x)); assert.deepEqual(e, []) })
await b.close()
