"""База бота оплаты (SQLite).

Время везде хранится строкой ISO в UTC: «2026-12-16T10:00:00+00:00».
Суммы — целые дирамы (50.01 TJS = 5001).

Главные гарантии держит сама база, а не только код:
  * у одной карты не бывает двух живых счетов с одной суммой
    (уникальный индекс по живым счетам);
  * одно уведомление банка не засчитывается дважды
    (уникальность по номеру сообщения и по коду операции банка).
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dcpay.amounts import MAX_TAIL, NoFreeAmount, pick_amount

UTC = timezone.utc

# Сколько ещё держать сумму занятой после окончания счёта: вдруг покупатель
# заплатил в последнюю секунду и уведомление пришло позже.
FREE_AFTER = timedelta(minutes=5)

# Живые счета — их суммы заняты.
LIVE = ("open", "expired")

SCHEMA = """
-- Все, кто писал боту: продавцы и покупатели. Нужны для рассылки.
CREATE TABLE IF NOT EXISTS users (
    id           INTEGER PRIMARY KEY,          -- Telegram id
    lang         TEXT,                         -- ru | tg; пусто — язык ещё не выбран
    first_name   TEXT,
    username     TEXT,
    blocked_bot  INTEGER NOT NULL DEFAULT 0,   -- 1 — пользователь остановил бота
    last_seen    TEXT,
    created_at   TEXT NOT NULL
);

-- Админы, добавленные владельцем из панели (владелец — в .env.dcpay).
CREATE TABLE IF NOT EXISTS admins (
    id          INTEGER PRIMARY KEY,
    added_by    INTEGER,
    created_at  TEXT NOT NULL
);

-- Настройки сервиса из админ-панели.
CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS broadcasts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id    INTEGER NOT NULL,
    audience    TEXT NOT NULL,
    total       INTEGER NOT NULL,
    delivered   INTEGER NOT NULL DEFAULT 0,
    blocked     INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL,                 -- running | done | stopped
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS merchants (
    id            INTEGER PRIMARY KEY,         -- Telegram id продавца
    shop_name     TEXT,
    card_number   TEXT,                        -- куда платят покупатели
    allow_round   INTEGER NOT NULL DEFAULT 1,  -- выдавать ли ровную сумму первому
    lifetime_min  INTEGER NOT NULL DEFAULT 15, -- сколько минут ждать оплату
    blocked       INTEGER NOT NULL DEFAULT 0,
    webhook_url   TEXT,                        -- куда сообщать сайту об оплате (API)
    webhook_secret TEXT,                       -- ключ подписи этих уведомлений
    trial_until   TEXT,                        -- до какого времени без комиссии
    trial_notified INTEGER NOT NULL DEFAULT 0, -- сказали, что пробный период кончился
    low_notified  INTEGER NOT NULL DEFAULT 0,  -- сказали, что баланс почти пуст
    created_at    TEXT NOT NULL
);

-- Подключённый Telegram продавца, куда приходят уведомления банка.
CREATE TABLE IF NOT EXISTS accounts (
    merchant_id      INTEGER PRIMARY KEY REFERENCES merchants(id),
    phone            TEXT NOT NULL,
    session_enc      BLOB NOT NULL,            -- зашифрованная сессия
    bank_chat_id     INTEGER NOT NULL,         -- id бота банка
    last_message_id  INTEGER NOT NULL DEFAULT 0,
    status           TEXT NOT NULL DEFAULT 'active',  -- active | lost | no_chat
    connected_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id  INTEGER NOT NULL REFERENCES merchants(id),
    token        TEXT NOT NULL UNIQUE,         -- для ссылки t.me/bot?start=pay_<token>
    price        INTEGER NOT NULL,             -- цена товара
    amount       INTEGER NOT NULL,             -- цена + уникальные дирамы
    currency     TEXT NOT NULL DEFAULT 'TJS',
    note         TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL,                -- open | expired | closed | paid | cancelled
    buyer_id     INTEGER,                      -- кто открыл ссылку
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    free_at      TEXT NOT NULL,                -- после этого сумма снова свободна
    paid_at      TEXT,
    paid_by      TEXT,                         -- auto | receipt | manual
    payment_id   INTEGER,
    source       TEXT NOT NULL DEFAULT 'bot',  -- bot | api — кто создал
    order_id     TEXT,                         -- номер заказа на сайте (API)
    metadata     TEXT,                         -- JSON от сайта, отдаём как есть
    return_url   TEXT                          -- куда вернуть покупателя после оплаты
);
CREATE INDEX IF NOT EXISTS ix_inv_merchant ON invoices(merchant_id, id);
CREATE INDEX IF NOT EXISTS ix_inv_status ON invoices(status, expires_at);
CREATE UNIQUE INDEX IF NOT EXISTS ux_inv_live_amount
    ON invoices(merchant_id, currency, amount) WHERE status IN ('open', 'expired');

-- Зачисления из уведомлений банка. Списания и прочее не храним.
CREATE TABLE IF NOT EXISTS payments (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id    INTEGER NOT NULL REFERENCES merchants(id),
    tg_message_id  INTEGER NOT NULL,
    bank_code      TEXT,
    amount         INTEGER,
    currency       TEXT,
    sender         TEXT,
    happened_at    TEXT NOT NULL,
    status         TEXT NOT NULL,              -- matched | unmatched | manual
    reason         TEXT,
    invoice_id     INTEGER,
    created_at     TEXT NOT NULL,
    UNIQUE (merchant_id, tg_message_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_pay_code
    ON payments(merchant_id, bank_code) WHERE bank_code IS NOT NULL;

-- Ключи API. Храним только хеш: сам ключ показываем продавцу один раз.
CREATE TABLE IF NOT EXISTS api_keys (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id   INTEGER NOT NULL REFERENCES merchants(id),
    key_hash      TEXT NOT NULL UNIQUE,
    hint          TEXT NOT NULL,               -- dcp_Ab12…xY9z
    created_at    TEXT NOT NULL,
    last_used_at  TEXT,
    revoked_at    TEXT
);
CREATE INDEX IF NOT EXISTS ix_keys_merchant ON api_keys(merchant_id, revoked_at);

-- События для сайта: счёт оплачен / истёк / отменён. Их же отправляем вебхуком.
CREATE TABLE IF NOT EXISTS events (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id      INTEGER NOT NULL,
    invoice_id       INTEGER,
    type             TEXT NOT NULL,            -- invoice.paid | invoice.expired | invoice.cancelled | ping
    payload          TEXT,                     -- JSON; собирается при первой отправке или чтении
    delivery         TEXT NOT NULL,            -- pending | delivered | failed | off (вебхука нет)
    attempts         INTEGER NOT NULL DEFAULT 0,
    next_attempt_at  TEXT,
    last_error       TEXT,
    delivered_at     TEXT,
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_merchant ON events(merchant_id, id);
CREATE INDEX IF NOT EXISTS ix_events_due ON events(delivery, next_attempt_at);

-- Баланс продавца: пополнения (+) и комиссия за оплаченные счета (−).
-- Баланс = сумма amount. Строки пишет триггер при оплате счёта и админ.
CREATE TABLE IF NOT EXISTS ledger (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id  INTEGER NOT NULL,
    kind         TEXT NOT NULL,                -- fee | topup | gift
    amount       INTEGER NOT NULL,             -- дирамы со знаком
    invoice_id   INTEGER,
    note         TEXT,
    admin_id     INTEGER,
    notified     INTEGER NOT NULL DEFAULT 0,   -- продавцу уже сообщили
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ledger_merchant ON ledger(merchant_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_ledger_invoice ON ledger(kind, invoice_id) WHERE invoice_id IS NOT NULL;

-- Счета-пополнения: выставлены в магазине владельца, деньги — на баланс продавца.
CREATE TABLE IF NOT EXISTS topups (
    invoice_id   INTEGER PRIMARY KEY,
    merchant_id  INTEGER NOT NULL,
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS receipts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id  INTEGER NOT NULL REFERENCES invoices(id),
    buyer_id    INTEGER NOT NULL,
    file_id     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending | accepted | rejected
    created_at  TEXT NOT NULL
);

-- Журнал для диагностики: что сервис сделал с каждым сообщением из чата банка.
-- Номера карт и кодов хранятся только последними 4 цифрами.
CREATE TABLE IF NOT EXISTS bank_log (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id    INTEGER NOT NULL,
    tg_message_id  INTEGER NOT NULL,
    sent_at        TEXT,
    outcome        TEXT NOT NULL,   -- matched | unmatched | manual | duplicate | ignored | not_from_bank | error
    title          TEXT,            -- первая строка сообщения
    credited       INTEGER,
    fee            INTEGER,
    currency       TEXT,
    code           TEXT,
    reason         TEXT,
    invoice_id     INTEGER,
    created_at     TEXT NOT NULL,
    UNIQUE (merchant_id, tg_message_id)
);
"""


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def utcnow() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    # LIKE в SQLite не знает, что «О» и «о» — одна буква. Ищем через Python.
    conn.create_function("ufold", 1, lambda v: v.casefold() if isinstance(v, str) else v,
                         deterministic=True)
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


_NEW_COLUMNS = {
    "users": (("first_name", "TEXT"), ("username", "TEXT"),
              ("blocked_bot", "INTEGER NOT NULL DEFAULT 0"), ("last_seen", "TEXT")),
    "merchants": (("webhook_url", "TEXT"), ("webhook_secret", "TEXT"), ("trial_until", "TEXT"),
                  ("trial_notified", "INTEGER NOT NULL DEFAULT 0"),
                  ("low_notified", "INTEGER NOT NULL DEFAULT 0")),
    "invoices": (("source", "TEXT NOT NULL DEFAULT 'bot'"), ("order_id", "TEXT"),
                 ("metadata", "TEXT"), ("return_url", "TEXT")),
}

# Любая смена статуса счёта (ботом, API, по чеку, по времени) сама кладёт
# событие для сайта. Так ни одно место в коде не забудет сообщить сайту.
_AFTER_MIGRATION = """
CREATE INDEX IF NOT EXISTS ix_inv_order ON invoices(merchant_id, order_id) WHERE order_id IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS tr_invoice_event AFTER UPDATE OF status ON invoices
WHEN NEW.status <> OLD.status AND NEW.status IN ('paid', 'expired', 'cancelled')
BEGIN
    INSERT INTO events(merchant_id, invoice_id, type, delivery, next_attempt_at, created_at)
    SELECT NEW.merchant_id, NEW.id, 'invoice.' || NEW.status,
           CASE WHEN COALESCE(m.webhook_url, '') <> '' THEN 'pending' ELSE 'off' END,
           strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now'),
           strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')
    FROM merchants m WHERE m.id = NEW.merchant_id;
END;

-- Оплата сервиса. Срабатывает при любой оплате счёта (банк, чек, вручную).
CREATE TRIGGER IF NOT EXISTS tr_invoice_billing AFTER UPDATE OF status ON invoices
WHEN NEW.status = 'paid' AND OLD.status <> 'paid'
BEGIN
    -- счёт-пополнение: деньги на баланс продавца
    INSERT OR IGNORE INTO ledger(merchant_id, kind, amount, invoice_id, created_at)
    SELECT t.merchant_id, 'topup', NEW.amount, NEW.id, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')
    FROM topups t WHERE t.invoice_id = NEW.id;
    UPDATE merchants SET low_notified = 0
    WHERE id = (SELECT merchant_id FROM topups WHERE invoice_id = NEW.id);

    -- обычная оплата после пробного периода: комиссия
    INSERT OR IGNORE INTO ledger(merchant_id, kind, amount, invoice_id, notified, created_at)
    SELECT NEW.merchant_id, 'fee',
           -CAST(COALESCE((SELECT value FROM settings WHERE key = 'fee'), '10') AS INTEGER),
           NEW.id, 1, strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')
    WHERE COALESCE((SELECT value FROM settings WHERE key = 'billing'), 'on') = 'on'
      AND CAST(COALESCE((SELECT value FROM settings WHERE key = 'fee'), '10') AS INTEGER) > 0
      AND NOT EXISTS (SELECT 1 FROM topups WHERE invoice_id = NEW.id)
      AND NEW.merchant_id <> COALESCE((SELECT CAST(value AS INTEGER) FROM settings
                                       WHERE key = 'billing_shop'), 0)
      AND COALESCE((SELECT trial_until FROM merchants WHERE id = NEW.merchant_id), '')
          <= strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now');
END;
"""


def _migrate(conn: sqlite3.Connection) -> None:
    """Добавить колонки, которых нет в базе от прошлой версии."""
    for table, columns in _NEW_COLUMNS.items():
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        for column, ddl in columns:
            if column not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                if (table, column) == ("merchants", "trial_until"):
                    # Продавцы, которые были до платной версии, получают пробные дни с сегодня.
                    conn.execute("UPDATE merchants SET trial_until=?",
                                 (iso(utcnow() + timedelta(days=trial_days(conn))),))
    conn.executescript(_AFTER_MIGRATION)


def _row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r is not None else None


# ── язык ────────────────────────────────────────────────────────────────────

def get_lang(conn: sqlite3.Connection, user_id: int) -> str | None:
    r = conn.execute("SELECT lang FROM users WHERE id=?", (user_id,)).fetchone()
    return r["lang"] if r else None


def set_lang(conn: sqlite3.Connection, user_id: int, lang: str, now: datetime | None = None) -> None:
    conn.execute(
        "INSERT INTO users(id, lang, created_at) VALUES(?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET lang=excluded.lang",
        (user_id, lang, iso(now or utcnow())),
    )


def touch_user(conn: sqlite3.Connection, user_id: int, first_name: str | None,
               username: str | None, now: datetime | None = None) -> None:
    """Запомнить, что человек пишет боту (для рассылки и админки)."""
    stamp = iso(now or utcnow())
    conn.execute(
        """INSERT INTO users(id, first_name, username, last_seen, created_at) VALUES(?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET first_name=excluded.first_name,
             username=excluded.username, last_seen=excluded.last_seen, blocked_bot=0""",
        (user_id, first_name, username, stamp, stamp),
    )


def get_user(conn: sqlite3.Connection, user_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())


def mark_bot_blocked(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("UPDATE users SET blocked_bot=1 WHERE id=?", (user_id,))


# ── админы и настройки ──────────────────────────────────────────────────────

def list_admins(conn: sqlite3.Connection) -> list[int]:
    return [r["id"] for r in conn.execute("SELECT id FROM admins ORDER BY created_at")]


def add_admin(conn: sqlite3.Connection, user_id: int, added_by: int,
              now: datetime | None = None) -> None:
    conn.execute("INSERT OR IGNORE INTO admins(id, added_by, created_at) VALUES(?,?,?)",
                 (user_id, added_by, iso(now or utcnow())))


def remove_admin(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("DELETE FROM admins WHERE id=?", (user_id,))


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    r = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO settings(key, value) VALUES(?,?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def registration_open(conn: sqlite3.Connection) -> bool:
    return get_setting(conn, "registration", "open") == "open"


# ── оплата сервиса ──────────────────────────────────────────────────────────

DEFAULT_FEE = 10          # дирамов за оплаченный счёт (0.10 TJS)
DEFAULT_TRIAL_DAYS = 3


def billing_on(conn: sqlite3.Connection) -> bool:
    return get_setting(conn, "billing", "on") == "on"


def fee(conn: sqlite3.Connection) -> int:
    raw = get_setting(conn, "fee", str(DEFAULT_FEE))
    return int(raw) if raw.isdigit() else DEFAULT_FEE


def trial_days(conn: sqlite3.Connection) -> int:
    raw = get_setting(conn, "trial_days", str(DEFAULT_TRIAL_DAYS))
    return int(raw) if raw.isdigit() else DEFAULT_TRIAL_DAYS


def billing_shop(conn: sqlite3.Connection) -> int | None:
    raw = get_setting(conn, "billing_shop")
    return int(raw) if raw.isdigit() else None


def balance(conn: sqlite3.Connection, merchant_id: int) -> int:
    return conn.execute("SELECT COALESCE(SUM(amount), 0) FROM ledger WHERE merchant_id=?",
                        (merchant_id,)).fetchone()[0]


def add_ledger(conn: sqlite3.Connection, merchant_id: int, kind: str, amount: int, *,
               note: str | None = None, admin_id: int | None = None,
               invoice_id: int | None = None, notified: bool = False,
               now: datetime | None = None) -> int:
    cur = conn.execute(
        """INSERT INTO ledger(merchant_id, kind, amount, invoice_id, note, admin_id, notified, created_at)
           VALUES(?,?,?,?,?,?,?,?)""",
        (merchant_id, kind, amount, invoice_id, note, admin_id, int(notified), iso(now or utcnow())))
    if amount > 0:
        conn.execute("UPDATE merchants SET low_notified=0 WHERE id=?", (merchant_id,))
    return cur.lastrowid


def ledger_page(conn: sqlite3.Connection, merchant_id: int, limit: int = 10) -> list[dict]:
    rows = conn.execute("SELECT * FROM ledger WHERE merchant_id=? ORDER BY id DESC LIMIT ?",
                        (merchant_id, limit)).fetchall()
    return [dict(r) for r in rows]


def extend_trial(conn: sqlite3.Connection, merchant_id: int, days: int,
                 now: datetime | None = None) -> str:
    """Продлить бесплатный период на days дней (от сегодня, если он уже кончился)."""
    now = now or utcnow()
    m = get_merchant(conn, merchant_id)
    start = max(now, datetime.fromisoformat(m["trial_until"])) if m.get("trial_until") else now
    until = iso(start + timedelta(days=days))
    conn.execute("UPDATE merchants SET trial_until=?, trial_notified=0 WHERE id=?", (until, merchant_id))
    return until


def create_topup(conn: sqlite3.Connection, merchant_id: int, price: int,
                 now: datetime | None = None) -> dict:
    """Счёт на пополнение баланса — в магазине владельца сервиса."""
    shop = billing_shop(conn)
    if shop is None:
        raise LookupError("billing_shop")
    merchant = get_merchant(conn, merchant_id) or {}
    inv = create_invoice(conn, shop, price, source="topup",
                         note=f"Пополнение баланса · {merchant.get('shop_name') or merchant_id}"[:100],
                         now=now)
    conn.execute("INSERT INTO topups(invoice_id, merchant_id, created_at) VALUES(?,?,?)",
                 (inv["id"], merchant_id, iso(now or utcnow())))
    return inv


def unnotified_credits(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM ledger WHERE notified=0 ORDER BY id LIMIT 50").fetchall()
    return [dict(r) for r in rows]


def mark_ledger_notified(conn: sqlite3.Connection, ledger_id: int) -> None:
    conn.execute("UPDATE ledger SET notified=1 WHERE id=?", (ledger_id,))


def billing_stats(conn: sqlite3.Connection, since: datetime) -> dict[str, int]:
    r = conn.execute(
        """SELECT COALESCE(-SUM(CASE WHEN kind='fee' THEN amount END), 0) AS fees,
                  COALESCE(SUM(CASE WHEN kind='topup' THEN amount END), 0) AS topups,
                  COUNT(CASE WHEN kind='fee' THEN 1 END) AS fee_count
           FROM ledger WHERE created_at>=?""", (iso(since),)).fetchone()
    return {"fees": r["fees"], "topups": r["topups"], "fee_count": r["fee_count"]}


# ── продавцы ────────────────────────────────────────────────────────────────

def get_merchant(conn: sqlite3.Connection, merchant_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM merchants WHERE id=?", (merchant_id,)).fetchone())


def ensure_merchant(conn: sqlite3.Connection, merchant_id: int, now: datetime | None = None) -> dict:
    now = now or utcnow()
    conn.execute("INSERT OR IGNORE INTO merchants(id, created_at, trial_until) VALUES(?,?,?)",
                 (merchant_id, iso(now), iso(now + timedelta(days=trial_days(conn)))))
    return get_merchant(conn, merchant_id)


_MERCHANT_FIELDS = {"shop_name", "card_number", "allow_round", "lifetime_min", "blocked",
                    "webhook_url", "webhook_secret"}


def update_merchant(conn: sqlite3.Connection, merchant_id: int, **fields: Any) -> None:
    bad = set(fields) - _MERCHANT_FIELDS
    if bad:
        raise ValueError(f"неизвестные поля: {bad}")
    if not fields:
        return
    sets = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE merchants SET {sets} WHERE id=?", (*fields.values(), merchant_id))


def is_ready(merchant: dict | None) -> bool:
    """Продавец заполнил название и карту — может создавать счета."""
    return bool(merchant and merchant.get("shop_name") and merchant.get("card_number"))


# ── подключённые аккаунты ───────────────────────────────────────────────────

def save_account(conn: sqlite3.Connection, merchant_id: int, *, phone: str, session_enc: bytes,
                 bank_chat_id: int, last_message_id: int, status: str = "active",
                 now: datetime | None = None) -> None:
    """Сохранить вошедший аккаунт. status='no_chat' — вошли, но бота банка в нём ещё нет."""
    conn.execute(
        """INSERT INTO accounts(merchant_id, phone, session_enc, bank_chat_id,
                                last_message_id, status, connected_at)
           VALUES(?,?,?,?,?,?,?)
           ON CONFLICT(merchant_id) DO UPDATE SET
             phone=excluded.phone, session_enc=excluded.session_enc,
             bank_chat_id=excluded.bank_chat_id, last_message_id=excluded.last_message_id,
             status=excluded.status, connected_at=excluded.connected_at""",
        (merchant_id, phone, session_enc, bank_chat_id, last_message_id, status,
         iso(now or utcnow())),
    )


def set_account_bank(conn: sqlite3.Connection, merchant_id: int, bank_chat_id: int,
                     last_message_id: int) -> None:
    """Чат с ботом банка нашёлся — аккаунт начинает работать."""
    conn.execute(
        """UPDATE accounts SET bank_chat_id=?, last_message_id=?, status='active'
           WHERE merchant_id=?""",
        (bank_chat_id, last_message_id, merchant_id),
    )


def get_account(conn: sqlite3.Connection, merchant_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM accounts WHERE merchant_id=?", (merchant_id,)).fetchone())


def active_accounts(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT a.* FROM accounts a JOIN merchants m ON m.id = a.merchant_id
           WHERE a.status='active' AND m.blocked=0"""
    ).fetchall()
    return [dict(r) for r in rows]


def set_account_status(conn: sqlite3.Connection, merchant_id: int, status: str) -> None:
    conn.execute("UPDATE accounts SET status=? WHERE merchant_id=?", (status, merchant_id))


def advance_last_message(conn: sqlite3.Connection, merchant_id: int, message_id: int) -> None:
    conn.execute(
        "UPDATE accounts SET last_message_id=MAX(last_message_id, ?) WHERE merchant_id=?",
        (message_id, merchant_id),
    )


def delete_account(conn: sqlite3.Connection, merchant_id: int) -> None:
    conn.execute("DELETE FROM accounts WHERE merchant_id=?", (merchant_id,))


# ── счета ───────────────────────────────────────────────────────────────────

def release_amounts(conn: sqlite3.Connection, now: datetime) -> None:
    """Истёкшие счета, у которых прошёл запас, отпускают свою сумму."""
    conn.execute("UPDATE invoices SET status='closed' WHERE status='expired' AND free_at<=?",
                 (iso(now),))


def taken_amounts(conn: sqlite3.Connection, merchant_id: int, price: int,
                  currency: str = "TJS") -> set[int]:
    rows = conn.execute(
        """SELECT amount FROM invoices
           WHERE merchant_id=? AND currency=? AND status IN ('open','expired')
             AND amount BETWEEN ? AND ?""",
        (merchant_id, currency, price, price + MAX_TAIL),
    ).fetchall()
    return {r["amount"] for r in rows}


def create_invoice(conn: sqlite3.Connection, merchant_id: int, price: int, *,
                   note: str = "", currency: str = "TJS", source: str = "bot",
                   order_id: str | None = None, metadata: Any = None,
                   return_url: str | None = None, lifetime_min: int | None = None,
                   now: datetime | None = None) -> dict:
    """Создать счёт с первой свободной суммой. Бросает NoFreeAmount."""
    now = now or utcnow()
    merchant = get_merchant(conn, merchant_id)
    if merchant is None:
        raise LookupError(merchant_id)
    lifetime = timedelta(minutes=int(lifetime_min or merchant["lifetime_min"]))
    meta = json.dumps(metadata, ensure_ascii=False, separators=(",", ":")) if metadata is not None else None
    expires = now + lifetime
    for _ in range(5):
        conn.execute("BEGIN IMMEDIATE")
        try:
            release_amounts(conn, now)
            amount = pick_amount(price, taken_amounts(conn, merchant_id, price, currency),
                                 allow_round=bool(merchant["allow_round"]))
            cur = conn.execute(
                """INSERT INTO invoices(merchant_id, token, price, amount, currency, note,
                                        status, created_at, expires_at, free_at,
                                        source, order_id, metadata, return_url)
                   VALUES(?,?,?,?,?,?,'open',?,?,?,?,?,?,?)""",
                (merchant_id, secrets.token_urlsafe(9), price, amount, currency, note,
                 iso(now), iso(expires), iso(expires + FREE_AFTER), source, order_id, meta,
                 return_url),
            )
            conn.execute("COMMIT")
            return get_invoice(conn, cur.lastrowid)
        except NoFreeAmount:
            conn.execute("ROLLBACK")
            raise
        except sqlite3.IntegrityError:
            conn.execute("ROLLBACK")   # сумму или токен успел занять другой — пробуем ещё
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    raise NoFreeAmount(price)


def get_invoice(conn: sqlite3.Connection, invoice_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM invoices WHERE id=?", (invoice_id,)).fetchone())


def get_invoice_by_token(conn: sqlite3.Connection, token: str) -> dict | None:
    return _row(conn.execute("SELECT * FROM invoices WHERE token=?", (token,)).fetchone())


def list_invoices(conn: sqlite3.Connection, merchant_id: int, limit: int = 10) -> list[dict]:
    rows = conn.execute("SELECT * FROM invoices WHERE merchant_id=? ORDER BY id DESC LIMIT ?",
                        (merchant_id, limit)).fetchall()
    return [dict(r) for r in rows]


def set_buyer(conn: sqlite3.Connection, invoice_id: int, buyer_id: int) -> None:
    conn.execute("UPDATE invoices SET buyer_id=? WHERE id=?", (buyer_id, invoice_id))


def live_candidates(conn: sqlite3.Connection, merchant_id: int, amount: int,
                    currency: str = "TJS") -> list[dict]:
    rows = conn.execute(
        """SELECT * FROM invoices WHERE merchant_id=? AND amount=? AND currency=?
             AND status IN ('open','expired') ORDER BY id""",
        (merchant_id, amount, currency),
    ).fetchall()
    return [dict(r) for r in rows]


def mark_paid(conn: sqlite3.Connection, invoice_id: int, *, by: str,
              payment_id: int | None = None, now: datetime | None = None) -> bool:
    """Отметить счёт оплаченным. False, если он уже оплачен или отменён."""
    cur = conn.execute(
        """UPDATE invoices SET status='paid', paid_at=?, paid_by=?, payment_id=?
           WHERE id=? AND status IN ('open','expired','closed')""",
        (iso(now or utcnow()), by, payment_id, invoice_id),
    )
    return cur.rowcount == 1


def cancel_invoice(conn: sqlite3.Connection, invoice_id: int) -> bool:
    cur = conn.execute(
        "UPDATE invoices SET status='cancelled' WHERE id=? AND status IN ('open','expired','closed')",
        (invoice_id,),
    )
    return cur.rowcount == 1


def expire_due(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    """Открытые счета, у которых вышло время: перевести в expired и вернуть их."""
    rows = conn.execute("SELECT * FROM invoices WHERE status='open' AND expires_at<=?",
                        (iso(now),)).fetchall()
    out = []
    for r in rows:
        cur = conn.execute("UPDATE invoices SET status='expired' WHERE id=? AND status='open'",
                           (r["id"],))
        if cur.rowcount:
            inv = dict(r)
            inv["status"] = "expired"
            out.append(inv)
    release_amounts(conn, now)
    return out


def invoice_by_order(conn: sqlite3.Connection, merchant_id: int, order_id: str) -> dict | None:
    """Последний счёт с этим номером заказа."""
    return _row(conn.execute(
        "SELECT * FROM invoices WHERE merchant_id=? AND order_id=? ORDER BY id DESC LIMIT 1",
        (merchant_id, order_id)).fetchone())


def page_invoices(conn: sqlite3.Connection, merchant_id: int, *, limit: int = 20,
                  before_id: int | None = None, status: str | None = None,
                  order_id: str | None = None) -> list[dict]:
    """Счета для API: новые сверху, листаем по before_id."""
    where, args = ["merchant_id=?"], [merchant_id]
    if before_id:
        where.append("id<?")
        args.append(before_id)
    if status == "expired":
        where.append("status IN ('expired','closed')")
    elif status:
        where.append("status=?")
        args.append(status)
    if order_id:
        where.append("order_id=?")
        args.append(order_id)
    rows = conn.execute(f"SELECT * FROM invoices WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?",
                        (*args, limit)).fetchall()
    return [dict(r) for r in rows]


# ── платежи ─────────────────────────────────────────────────────────────────

def add_payment(conn: sqlite3.Connection, merchant_id: int, *, tg_message_id: int,
                bank_code: str | None, amount: int | None, currency: str | None,
                sender: str | None, happened_at: datetime, status: str,
                reason: str | None = None, now: datetime | None = None) -> int | None:
    """Записать зачисление. None — это уведомление уже было учтено."""
    try:
        cur = conn.execute(
            """INSERT INTO payments(merchant_id, tg_message_id, bank_code, amount, currency,
                                    sender, happened_at, status, reason, created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (merchant_id, tg_message_id, bank_code, amount, currency, sender,
             iso(happened_at), status, reason, iso(now or utcnow())),
        )
    except sqlite3.IntegrityError:
        return None
    return cur.lastrowid


def link_payment(conn: sqlite3.Connection, payment_id: int, invoice_id: int) -> None:
    conn.execute("UPDATE payments SET status='matched', invoice_id=? WHERE id=?",
                 (invoice_id, payment_id))


def get_payment(conn: sqlite3.Connection, payment_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone())


def page_payments(conn: sqlite3.Connection, merchant_id: int, *, limit: int = 20,
                  before_id: int | None = None) -> list[dict]:
    where, args = "merchant_id=?", [merchant_id]
    if before_id:
        where += " AND id<?"
        args.append(before_id)
    rows = conn.execute(f"SELECT * FROM payments WHERE {where} ORDER BY id DESC LIMIT ?",
                        (*args, limit)).fetchall()
    return [dict(r) for r in rows]


# ── ключи API ───────────────────────────────────────────────────────────────

API_KEY_PREFIX = "dcp_"


def hash_key(plain: str) -> str:
    return hashlib.sha256(plain.encode()).hexdigest()


def create_api_key(conn: sqlite3.Connection, merchant_id: int,
                   now: datetime | None = None) -> str:
    """Новый ключ продавца; старый сразу перестаёт работать. Возвращает сам ключ —
    в базе остаётся только его хеш."""
    plain = API_KEY_PREFIX + secrets.token_urlsafe(30)
    stamp = iso(now or utcnow())
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("UPDATE api_keys SET revoked_at=? WHERE merchant_id=? AND revoked_at IS NULL",
                     (stamp, merchant_id))
        conn.execute("INSERT INTO api_keys(merchant_id, key_hash, hint, created_at) VALUES(?,?,?,?)",
                     (merchant_id, hash_key(plain), f"{plain[:8]}…{plain[-4:]}", stamp))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return plain


def revoke_api_keys(conn: sqlite3.Connection, merchant_id: int, now: datetime | None = None) -> int:
    cur = conn.execute("UPDATE api_keys SET revoked_at=? WHERE merchant_id=? AND revoked_at IS NULL",
                       (iso(now or utcnow()), merchant_id))
    return cur.rowcount


def active_api_key(conn: sqlite3.Connection, merchant_id: int) -> dict | None:
    return _row(conn.execute(
        "SELECT * FROM api_keys WHERE merchant_id=? AND revoked_at IS NULL ORDER BY id DESC LIMIT 1",
        (merchant_id,)).fetchone())


def key_owner(conn: sqlite3.Connection, plain: str, now: datetime | None = None) -> dict | None:
    """Продавец по ключу API (или None). Заодно отмечает, когда ключом пользовались."""
    if not plain.startswith(API_KEY_PREFIX) or len(plain) > 100:
        return None
    key = _row(conn.execute("SELECT * FROM api_keys WHERE key_hash=? AND revoked_at IS NULL",
                            (hash_key(plain),)).fetchone())
    if key is None:
        return None
    now = now or utcnow()
    conn.execute("UPDATE api_keys SET last_used_at=? WHERE id=? AND "
                 "(last_used_at IS NULL OR last_used_at<?)",
                 (iso(now), key["id"], iso(now - timedelta(minutes=1))))
    return get_merchant(conn, key["merchant_id"])


def new_webhook_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(24)


def set_webhook(conn: sqlite3.Connection, merchant_id: int, url: str | None) -> dict:
    """Задать или убрать адрес уведомлений. Ключ подписи создаётся один раз."""
    merchant = get_merchant(conn, merchant_id)
    secret = merchant.get("webhook_secret") or new_webhook_secret()
    update_merchant(conn, merchant_id, webhook_url=url or None, webhook_secret=secret)
    return get_merchant(conn, merchant_id)


# ── события для сайта ───────────────────────────────────────────────────────

# Через сколько повторять, если сайт не ответил 2xx. Потом — failed.
RETRY_DELAYS = (timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=10),
                timedelta(minutes=30), timedelta(hours=1), timedelta(hours=3),
                timedelta(hours=6), timedelta(hours=12))


def add_event(conn: sqlite3.Connection, merchant_id: int, type_: str, *,
              invoice_id: int | None = None, payload: dict | None = None,
              delivery: str | None = None, now: datetime | None = None) -> int:
    if delivery is None:
        merchant = get_merchant(conn, merchant_id)
        delivery = "pending" if merchant and merchant.get("webhook_url") else "off"
    stamp = iso(now or utcnow())
    cur = conn.execute(
        """INSERT INTO events(merchant_id, invoice_id, type, payload, delivery,
                              next_attempt_at, created_at) VALUES(?,?,?,?,?,?,?)""",
        (merchant_id, invoice_id, type_,
         json.dumps(payload, ensure_ascii=False) if payload is not None else None,
         delivery, stamp, stamp))
    return cur.lastrowid


def get_event(conn: sqlite3.Connection, event_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone())


def page_events(conn: sqlite3.Connection, merchant_id: int, *, after_id: int = 0,
                limit: int = 50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM events WHERE merchant_id=? AND id>? AND type<>'ping' ORDER BY id LIMIT ?",
        (merchant_id, after_id, limit)).fetchall()
    return [dict(r) for r in rows]


def set_event_payload(conn: sqlite3.Connection, event_id: int, payload: dict) -> str:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    conn.execute("UPDATE events SET payload=? WHERE id=? AND payload IS NULL", (body, event_id))
    return conn.execute("SELECT payload FROM events WHERE id=?", (event_id,)).fetchone()[0]


def due_events(conn: sqlite3.Connection, now: datetime, limit: int = 20) -> list[dict]:
    rows = conn.execute(
        """SELECT e.*, m.webhook_url, m.webhook_secret FROM events e
           JOIN merchants m ON m.id=e.merchant_id
           WHERE e.delivery='pending' AND e.next_attempt_at<=? ORDER BY e.id LIMIT ?""",
        (iso(now), limit)).fetchall()
    return [dict(r) for r in rows]


def event_delivered(conn: sqlite3.Connection, event_id: int, now: datetime | None = None) -> None:
    conn.execute("""UPDATE events SET delivery='delivered', attempts=attempts+1, last_error=NULL,
                    delivered_at=? WHERE id=?""", (iso(now or utcnow()), event_id))


def event_failed(conn: sqlite3.Connection, event_id: int, error: str,
                 now: datetime | None = None) -> str:
    """Попытка не удалась. Возвращает новый статус: pending (повторим) или failed."""
    now = now or utcnow()
    ev = get_event(conn, event_id)
    attempts = ev["attempts"] + 1
    if attempts > len(RETRY_DELAYS):
        status, nxt = "failed", None
    else:
        status, nxt = "pending", iso(now + RETRY_DELAYS[attempts - 1])
    conn.execute("UPDATE events SET delivery=?, attempts=?, next_attempt_at=?, last_error=? WHERE id=?",
                 (status, attempts, nxt, error[:300], event_id))
    return status


def retry_event(conn: sqlite3.Connection, event_id: int, now: datetime | None = None) -> None:
    conn.execute("UPDATE events SET delivery='pending', next_attempt_at=? WHERE id=?",
                 (iso(now or utcnow()), event_id))


def webhook_health(conn: sqlite3.Connection, merchant_id: int) -> dict[str, Any]:
    """Для экрана API в боте: сколько уведомлений дошло, сколько застряло."""
    r = conn.execute(
        """SELECT SUM(delivery='delivered') AS ok, SUM(delivery='pending') AS waiting,
                  SUM(delivery='failed') AS failed FROM events WHERE merchant_id=? AND type<>'ping'""",
        (merchant_id,)).fetchone()
    last = _row(conn.execute(
        """SELECT last_error, attempts FROM events WHERE merchant_id=? AND last_error IS NOT NULL
           AND delivery IN ('pending','failed') ORDER BY id DESC LIMIT 1""", (merchant_id,)).fetchone())
    return {"ok": r["ok"] or 0, "waiting": r["waiting"] or 0, "failed": r["failed"] or 0,
            "last_error": last["last_error"] if last else None}


# ── чеки ────────────────────────────────────────────────────────────────────

def add_receipt(conn: sqlite3.Connection, invoice_id: int, buyer_id: int, file_id: str,
                now: datetime | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO receipts(invoice_id, buyer_id, file_id, created_at) VALUES(?,?,?,?)",
        (invoice_id, buyer_id, file_id, iso(now or utcnow())),
    )
    return cur.lastrowid


def set_receipt_file(conn: sqlite3.Connection, receipt_id: int, file_id: str) -> None:
    conn.execute("UPDATE receipts SET file_id=? WHERE id=?", (file_id, receipt_id))


def delete_receipt(conn: sqlite3.Connection, receipt_id: int) -> None:
    conn.execute("DELETE FROM receipts WHERE id=?", (receipt_id,))


def last_receipt(conn: sqlite3.Connection, invoice_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM receipts WHERE invoice_id=? ORDER BY id DESC LIMIT 1",
                             (invoice_id,)).fetchone())


def pending_receipts(conn: sqlite3.Connection, invoice_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM receipts WHERE invoice_id=? AND status='pending'",
                        (invoice_id,)).fetchone()[0]


def get_receipt(conn: sqlite3.Connection, receipt_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM receipts WHERE id=?", (receipt_id,)).fetchone())


def decide_receipt(conn: sqlite3.Connection, receipt_id: int, status: str) -> bool:
    cur = conn.execute("UPDATE receipts SET status=? WHERE id=? AND status='pending'",
                       (status, receipt_id))
    return cur.rowcount == 1


# ── для админа ──────────────────────────────────────────────────────────────

def stats(conn: sqlite3.Connection, since: datetime) -> dict[str, int]:
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    s = iso(since)
    return {
        "merchants": one("SELECT COUNT(*) FROM merchants WHERE shop_name IS NOT NULL"),
        "connected": one("SELECT COUNT(*) FROM accounts WHERE status='active'"),
        "lost": one("SELECT COUNT(*) FROM accounts WHERE status='lost'"),
        "invoices": one("SELECT COUNT(*) FROM invoices WHERE created_at>=?", s),
        "paid": one("SELECT COUNT(*) FROM invoices WHERE paid_at>=?", s),
        "paid_sum": one("SELECT COALESCE(SUM(amount),0) FROM invoices WHERE paid_at>=?", s),
        "auto": one("SELECT COUNT(*) FROM invoices WHERE paid_at>=? AND paid_by='auto'", s),
    }


# ── админ-панель ────────────────────────────────────────────────────────────

AUDIENCES = ("all", "merchants", "connected", "buyers")

_AUDIENCE_SQL = {
    "all": "SELECT id FROM users WHERE blocked_bot=0",
    "merchants": """SELECT m.id FROM merchants m LEFT JOIN users u ON u.id=m.id
                    WHERE m.shop_name IS NOT NULL AND m.blocked=0 AND COALESCE(u.blocked_bot,0)=0""",
    "connected": """SELECT m.id FROM merchants m JOIN accounts a ON a.merchant_id=m.id
                    LEFT JOIN users u ON u.id=m.id
                    WHERE a.status='active' AND m.blocked=0 AND COALESCE(u.blocked_bot,0)=0""",
    "buyers": """SELECT u.id FROM users u WHERE u.blocked_bot=0 AND u.id NOT IN
                 (SELECT id FROM merchants WHERE shop_name IS NOT NULL)""",
}


def audience_ids(conn: sqlite3.Connection, audience: str) -> list[int]:
    return [r[0] for r in conn.execute(_AUDIENCE_SQL[audience] + " ORDER BY 1")]


def count_users(conn: sqlite3.Connection) -> dict[str, int]:
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "users": one("SELECT COUNT(*) FROM users"),
        "blocked_bot": one("SELECT COUNT(*) FROM users WHERE blocked_bot=1"),
        **{a: len(audience_ids(conn, a)) for a in AUDIENCES},
    }


def list_merchants(conn: sqlite3.Connection, *, offset: int = 0, limit: int = 10,
                   query: str | None = None) -> tuple[list[dict], int]:
    """Продавцы для админки: (страница, всего). Поиск по id, названию, имени, @нику."""
    where = "m.shop_name IS NOT NULL"
    args: list[Any] = []
    if query:
        q = query.strip().lstrip("@")
        if q.isdigit():
            where += " AND m.id=?"
            args.append(int(q))
        else:
            where += (" AND (ufold(m.shop_name) LIKE ? OR ufold(u.first_name) LIKE ?"
                      " OR ufold(u.username) LIKE ?)")
            args += [f"%{q.casefold()}%"] * 3
    base = f"""FROM merchants m LEFT JOIN users u ON u.id=m.id
               LEFT JOIN accounts a ON a.merchant_id=m.id WHERE {where}"""
    total = conn.execute(f"SELECT COUNT(*) {base}", args).fetchone()[0]
    rows = conn.execute(
        f"""SELECT m.*, u.first_name, u.username, u.blocked_bot, a.status AS bank_status,
                   a.phone AS bank_phone {base} ORDER BY m.created_at DESC, m.id DESC LIMIT ? OFFSET ?""",
        (*args, limit, offset),
    ).fetchall()
    return [dict(r) for r in rows], total


def merchant_summary(conn: sqlite3.Connection, merchant_id: int) -> dict[str, int]:
    r = conn.execute(
        """SELECT COUNT(*) AS invoices,
                  SUM(status='paid') AS paid,
                  COALESCE(SUM(CASE WHEN status='paid' THEN amount END), 0) AS paid_sum
           FROM invoices WHERE merchant_id=?""", (merchant_id,)).fetchone()
    return {"invoices": r["invoices"] or 0, "paid": r["paid"] or 0, "paid_sum": r["paid_sum"] or 0}


def recent_invoices(conn: sqlite3.Connection, limit: int = 15,
                    merchant_id: int | None = None) -> list[dict]:
    where, args = ("WHERE i.merchant_id=?", [merchant_id]) if merchant_id else ("", [])
    rows = conn.execute(
        f"""SELECT i.*, m.shop_name FROM invoices i JOIN merchants m ON m.id=i.merchant_id
            {where} ORDER BY i.id DESC LIMIT ?""", (*args, limit)).fetchall()
    return [dict(r) for r in rows]


def recent_payments(conn: sqlite3.Connection, limit: int = 15) -> list[dict]:
    rows = conn.execute(
        """SELECT p.*, m.shop_name FROM payments p JOIN merchants m ON m.id=p.merchant_id
           ORDER BY p.id DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ── журнал сообщений банка (диагностика) ────────────────────────────────────

BANK_LOG_KEEP = 300   # сообщений на продавца


def mask_digits(text: str | None, keep: int = 4) -> str | None:
    """Длинные числа (карта, код, телефон) — только последние цифры: «…8620»."""
    if text is None:
        return None
    return re.sub(r"\d[\d*]{6,}\d", lambda m: "…" + m.group(0)[-keep:], text)


def log_bank_message(conn: sqlite3.Connection, merchant_id: int, tg_message_id: int, *,
                     outcome: str, sent_at: datetime | None = None, title: str | None = None,
                     credited: int | None = None, fee: int | None = None,
                     currency: str | None = None, code: str | None = None,
                     reason: str | None = None, invoice_id: int | None = None,
                     now: datetime | None = None) -> None:
    conn.execute(
        """INSERT INTO bank_log(merchant_id, tg_message_id, sent_at, outcome, title, credited, fee,
                                currency, code, reason, invoice_id, created_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(merchant_id, tg_message_id) DO UPDATE SET
             outcome=excluded.outcome, title=excluded.title, credited=excluded.credited,
             fee=excluded.fee, currency=excluded.currency, code=excluded.code,
             reason=excluded.reason, invoice_id=excluded.invoice_id, created_at=excluded.created_at""",
        (merchant_id, tg_message_id, iso(sent_at) if sent_at else None, outcome,
         mask_digits((title or "")[:60]) or None, credited, fee, currency, mask_digits(code),
         mask_digits((reason or "")[:200]) or None, invoice_id, iso(now or utcnow())),
    )
    conn.execute(
        """DELETE FROM bank_log WHERE merchant_id=? AND id NOT IN
             (SELECT id FROM bank_log WHERE merchant_id=? ORDER BY id DESC LIMIT ?)""",
        (merchant_id, merchant_id, BANK_LOG_KEEP))


def recent_bank_log(conn: sqlite3.Connection, merchant_id: int, limit: int = 10) -> list[dict]:
    rows = conn.execute("SELECT * FROM bank_log WHERE merchant_id=? ORDER BY tg_message_id DESC LIMIT ?",
                        (merchant_id, limit)).fetchall()
    return [dict(r) for r in rows]


def payment_by_code(conn: sqlite3.Connection, merchant_id: int, code: str) -> dict | None:
    return _row(conn.execute("SELECT * FROM payments WHERE merchant_id=? AND bank_code=?",
                             (merchant_id, code)).fetchone())


def payment_by_message(conn: sqlite3.Connection, merchant_id: int, tg_message_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM payments WHERE merchant_id=? AND tg_message_id=?",
                             (merchant_id, tg_message_id)).fetchone())


def merchant_payments(conn: sqlite3.Connection, merchant_id: int, limit: int = 10) -> list[dict]:
    rows = conn.execute("SELECT * FROM payments WHERE merchant_id=? ORDER BY id DESC LIMIT ?",
                        (merchant_id, limit)).fetchall()
    return [dict(r) for r in rows]


def merchant_invoices_since(conn: sqlite3.Connection, merchant_id: int, since: datetime) -> list[dict]:
    rows = conn.execute("SELECT * FROM invoices WHERE merchant_id=? AND created_at>=? ORDER BY id DESC",
                        (merchant_id, iso(since))).fetchall()
    return [dict(r) for r in rows]


def start_broadcast(conn: sqlite3.Connection, admin_id: int, audience: str, total: int,
                    now: datetime | None = None) -> int:
    cur = conn.execute(
        """INSERT INTO broadcasts(admin_id, audience, total, status, created_at)
           VALUES(?,?,?,'running',?)""", (admin_id, audience, total, iso(now or utcnow())))
    return cur.lastrowid


def finish_broadcast(conn: sqlite3.Connection, broadcast_id: int, *, delivered: int,
                     blocked: int, failed: int, status: str) -> None:
    conn.execute(
        "UPDATE broadcasts SET delivered=?, blocked=?, failed=?, status=? WHERE id=?",
        (delivered, blocked, failed, status, broadcast_id))


def backup(conn: sqlite3.Connection, dest: str | Path) -> Path:
    """Целая копия базы в один файл (без остановки бота)."""
    dest = Path(dest)
    dest.unlink(missing_ok=True)
    target = sqlite3.connect(str(dest))
    try:
        conn.backup(target)
    finally:
        target.close()
    return dest
