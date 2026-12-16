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
    payment_id   INTEGER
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

CREATE TABLE IF NOT EXISTS receipts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id  INTEGER NOT NULL REFERENCES invoices(id),
    buyer_id    INTEGER NOT NULL,
    file_id     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending | accepted | rejected
    created_at  TEXT NOT NULL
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


def _migrate(conn: sqlite3.Connection) -> None:
    """Добавить колонки, которых нет в базе от прошлой версии."""
    have = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    for column, ddl in (("first_name", "TEXT"), ("username", "TEXT"),
                        ("blocked_bot", "INTEGER NOT NULL DEFAULT 0"), ("last_seen", "TEXT")):
        if column not in have:
            conn.execute(f"ALTER TABLE users ADD COLUMN {column} {ddl}")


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


# ── продавцы ────────────────────────────────────────────────────────────────

def get_merchant(conn: sqlite3.Connection, merchant_id: int) -> dict | None:
    return _row(conn.execute("SELECT * FROM merchants WHERE id=?", (merchant_id,)).fetchone())


def ensure_merchant(conn: sqlite3.Connection, merchant_id: int, now: datetime | None = None) -> dict:
    conn.execute("INSERT OR IGNORE INTO merchants(id, created_at) VALUES(?,?)",
                 (merchant_id, iso(now or utcnow())))
    return get_merchant(conn, merchant_id)


_MERCHANT_FIELDS = {"shop_name", "card_number", "allow_round", "lifetime_min", "blocked"}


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
                   note: str = "", currency: str = "TJS",
                   now: datetime | None = None) -> dict:
    """Создать счёт с первой свободной суммой. Бросает NoFreeAmount."""
    now = now or utcnow()
    merchant = get_merchant(conn, merchant_id)
    if merchant is None:
        raise LookupError(merchant_id)
    lifetime = timedelta(minutes=int(merchant["lifetime_min"]))
    expires = now + lifetime
    for _ in range(5):
        conn.execute("BEGIN IMMEDIATE")
        try:
            release_amounts(conn, now)
            amount = pick_amount(price, taken_amounts(conn, merchant_id, price, currency),
                                 allow_round=bool(merchant["allow_round"]))
            cur = conn.execute(
                """INSERT INTO invoices(merchant_id, token, price, amount, currency, note,
                                        status, created_at, expires_at, free_at)
                   VALUES(?,?,?,?,?,?,'open',?,?,?)""",
                (merchant_id, secrets.token_urlsafe(9), price, amount, currency, note,
                 iso(now), iso(expires), iso(expires + FREE_AFTER)),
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


# ── чеки ────────────────────────────────────────────────────────────────────

def add_receipt(conn: sqlite3.Connection, invoice_id: int, buyer_id: int, file_id: str,
                now: datetime | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO receipts(invoice_id, buyer_id, file_id, created_at) VALUES(?,?,?,?)",
        (invoice_id, buyer_id, file_id, iso(now or utcnow())),
    )
    return cur.lastrowid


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
