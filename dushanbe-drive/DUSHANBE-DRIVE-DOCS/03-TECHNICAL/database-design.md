# База данных

> **Сделано (декабрь 2026):** `server/schema.sql`. Таблицы: `players`, `sessions`, `ledger` (все операции с деньгами, строки нельзя изменить или удалить), `requests` (защита от повтора), `work_log`, `orders`, `vacancies`, `staff`, `shifts_plan`, `notices`, `reports`, `alarms`, `settings`, `admin_log`, `adjustments`. Ниже — план полной базы; двойной записи со счётом «Эмиссия» пока нет, вместо неё сверка «баланс = сумма журнала».

PostgreSQL. Одна база на мир. Redis не нужен до 300–500 онлайн: очереди, сессии и блокировки PostgreSQL выдержит (обоснование — в `system-architecture.md`).

## Схемы
`auth` аккаунты · `game` мир · `org` должности и приём · `econ` деньги · `mod` жалобы · `audit` журнал

Личные данные (почта, телефон) лежат **только** в `auth`. Игровой сервер к ней доступа не имеет.

## Основные таблицы

### auth
| Таблица | Поля | Заметки |
|---|---|---|
| `accounts` | id uuid, login, password_hash (Argon2id), email_enc?, birth_year smallint?, status, created_at, delete_requested_at | почта необязательна; храним год рождения или возрастную группу, не дату |
| `sessions` | id, account_id, token_hash, device, ip_hash, expires_at, revoked_at | один игровой вход на аккаунт |
| `external_ids` | account_id, provider, provider_uid | вход через Google, Apple |
| `consents` | account_id, doc, version, accepted_at, guardian | что и когда принял |

### game
| Таблица | Поля | Заметки |
|---|---|---|
| `characters` | id, account_id, name (уникально), look jsonb, pos, health, state, version | `version` — оптимистичная блокировка |
| `items` | id uuid, type, owner_kind, owner_id, slot, props, version | один предмет = одна строка = один владелец |
| `documents` | id, character_id, type, status, issued_by, case_id, issued_at, expires_at, revoked_at, sign | |
| `vehicles` | id uuid, model, plate (уникально), owner_id, condition jsonb, mileage, location, stored | |
| `vehicle_events` | id, vehicle_id, type, at, data | история машины, только добавление |
| `properties` | id, type, zone, owner_id, status, price, door | |
| `leases` | id, property_id, tenant_id, price, deposit, from, to, status | |
| `reputation_log` | character_id, kind, delta, case_id, at | |

### org
| Таблица | Поля |
|---|---|
| `orgs` | id, code, name, budget_account, status |
| `positions` | id, org_id, title, rank, permissions text[] |
| `assignments` | id, character_id, position_id, granted_by, approved_by, from, to, revoked_at |
| `shifts` | id, assignment_id, workplace, planned_from, started_at, last_seen, ended_at |
| `tickets` | id, org_id, service, applicant_id, slot_at, status, taken_by, opened_at, closed_at, result, reason |
| `exam_attempts` | id, character_id, kind, seed, answers jsonb, server_errors jsonb, examiner_id, verdict, flags |
| `violations` | id, character_id, vehicle_id, rule_code, source (server/officer), evidence jsonb, officer_id, amount, status, paid_tx |
| `disputes` | id, subject_type, subject_id, plaintiff, defendant, status, panel uuid[], decision |

### econ
| Таблица | Поля | Заметки |
|---|---|---|
| `accounts` | id, owner_kind, owner_id, kind, balance bigint, held bigint, frozen | `CHECK (balance >= 0)` кроме системных |
| `transactions` | id, idem_key (уникален), type, ref, created_by, at | |
| `entries` | tx_id, account_id, amount bigint | сумма по `tx_id` = 0 |
| `holds` | id, account_id, amount, reason, expires_at, status | аукцион, залог |
| `price_config` | key, value, valid_from, changed_by | |

### mod, audit
`reports`, `cases`, `sanctions`, `appeals` — см. `../04-ADMIN/moderation.md`; `audit_log` — `../04-ADMIN/audit-logs.md`.

## Перевод денег: порядок
```
BEGIN
 INSERT transactions(idem_key) ON CONFLICT DO NOTHING → если 0 строк, вернуть прежний результат
 SELECT … FROM accounts WHERE id IN (a,b) ORDER BY id FOR UPDATE   -- один порядок = нет взаимной блокировки
 проверить frozen, balance − held ≥ сумма
 INSERT entries (a, −сумма), (b, +сумма)
 UPDATE accounts …
COMMIT
```
Правило: предмет и деньги меняются **в одной** транзакции. Игровой сервер не хранит «свой» баланс, только показывает.

## Сохранение
| Данные | Когда |
|---|---|
| Деньги, предметы, документы, должности | сразу, синхронно |
| Положение и состояние персонажа | каждые 60 с, при выходе и смене зоны |
| Состояние машины | каждые 60 с, при ударе и парковке |
| Траектории для ДТП | в памяти 30 с, в базу только при аварии |

Падение сервера теряет не больше 60 секунд пути и **ни одной** денежной операции.

## Объём (оценка)
На активного игрока в день: ~200 проводок по ~150 байт + события ~50 КБ. При 1000 активных в день: ~80 МБ/день, ~30 ГБ/год. Таблицы `entries`, `vehicle_events`, `audit_log` делим по месяцам.

## Резервные копии
Непрерывный архив WAL + полная копия раз в сутки в другой дата-центр. Цели: потеря ≤ 5 минут, восстановление ≤ 2 часов. **Раз в месяц — пробное восстановление**; без него копия не считается существующей.
