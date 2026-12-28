import type { Op, OpType, Role } from './api'

export const ROLE: Record<Role, string> = { OWNER: 'Владелец', ADMIN: 'Управляющий', SUPERVISOR: 'Руководитель', EMPLOYEE: 'Сотрудник', VIEWER: 'Просмотр' }
export const ROLE_HINT: Record<Role, string> = {
  OWNER: 'Полный доступ к магазину', ADMIN: 'Сотрудники, отчёты, исправления', SUPERVISOR: 'Видит всех, исправляет чужие записи', EMPLOYEE: 'Сканирует и видит свои записи', VIEWER: 'Видит итоги, ничего не меняет' }
export const RANK: Record<Role, number> = { VIEWER: 0, EMPLOYEE: 1, SUPERVISOR: 2, ADMIN: 3, OWNER: 4 }
export const OP: Record<OpType, string> = { SCAN: 'Ценник', ADD: 'Добавлено', SUBTRACT: 'Вычтено', CORRECTION: 'Исправление', VOID: 'Отмена', SKIP: 'Пропуск' }
export const REV = { draft: 'Не началась', active: 'Идёт', paused: 'На паузе', finished: 'Завершена' } as const
export const how = (o: Op) => (o.type !== 'SCAN' ? OP[o.type] : o.method === 'auto' ? 'Сканер' : o.method === 'confirmed' ? 'Сканер, проверил человек' : o.method === 'edited' ? 'Цену ввёл человек' : 'Ценник')

export const time = (s: string) => new Date(s).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
export const day = (s: string) => new Date(s).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' })
export const dayTime = (s: string) => `${day(s)}, ${time(s)}`

const SETTING: Record<string, string> = { name: 'название', city: 'город', currency: 'валюта', timezone: 'часовой пояс', archived: 'магазин закрыт', admins_can_invite: 'управляющие приглашают', admins_manage_revision: 'управляющие ведут ревизию', staff_see_total: 'сотрудники видят итог', max_price: 'предел цены' }
const val = (v: unknown) => (v === 'True' || v === true ? 'да' : v === 'False' || v === false ? 'нет' : String(v))
/** Строка журнала действий обычными словами. */
export function deed(action: string, d: Record<string, any>): string {
  switch (action) {
    case 'store_created': return `Создан магазин «${d.name}»`
    case 'joined': return `Вошёл в магазин. Роль: ${ROLE[d.role as Role] ?? d.role}`
    case 'invite_created': return `Создано приглашение. Роль: ${ROLE[d.role as Role] ?? d.role}${d.note ? `, ${d.note}` : ''}`
    case 'invite_revoked': return 'Приглашение отозвано'
    case 'staff_added': return `Добавлен человек с Telegram ID ${d.user_id}. Роль: ${ROLE[d.role as Role] ?? d.role}`
    case 'staff_changed': return `${d.name}: ${d.now?.role ? `новая роль ${ROLE[d.now.role as Role]}` : ''}${d.now?.role && d.now?.status ? ', ' : ''}${d.now?.status ? { active: 'доступ открыт', blocked: 'доступ заблокирован', removed: 'удалён из магазина' }[d.now.status as 'active'] : ''}`
    case 'settings_changed': return 'Настройки: ' + Object.entries(d).map(([k, v]) => `${SETTING[k] ?? k}: ${val(v)}`).join(', ')
    case 'revision_created': return `Создана «${d.title}»`
    case 'revision_staff': return d.everyone ? 'На ревизию назначены все' : `На ревизию назначено человек: ${d.users?.length ?? 0}`
    case 'revision_start': return `Началась «${d.title}»`
    case 'revision_pause': return `Пауза: «${d.title}»`
    case 'revision_resume': return `Продолжена «${d.title}»`
    case 'revision_finish': return `Завершена «${d.title}»`
    case 'export': return `Выгружен отчёт ${String(d.format).toUpperCase()}`
    case 'check_accepted': return 'Проверено фото: цена верна'
    case 'annual_reminder': return `Напоминание о ревизии ${d.year}`
    default: return action
  }
}
