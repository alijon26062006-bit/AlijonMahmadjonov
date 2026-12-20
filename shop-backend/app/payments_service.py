"""Customer top-ups in crypto, credited automatically without receipts.

How a payment is recognised:
* every invoice gets a unique amount: the requested sum + a «tail» of 0.0001…0.0099 USDT
  (e.g. 50.0037). No other open invoice has the same exact amount — this is a DB rule;
* the same exact amount is not given out again for REUSE_COOLDOWN, so a late payment for an old
  invoice can never land on somebody else's new invoice;
* a background job reads incoming transfers (TronGrid for TRC20, Bybit read-only API for UID transfers),
  stores EVERY transfer once (unique tx id) and matches it to the invoice with exactly that amount;
* anything that does not match (wrong amount, too late, no invoice) is kept as «unmatched» and the
  admin decides — money is never lost silently and never credited twice.
"""
import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .refs import TOPUP, next_ref
from .chains import BybitUidWatcher, ChainError, TronGridWatcher
from .config import get_settings
from .ledger import credit, lock_user
from .models import IncomingTransfer, Payment, User
from .money import CENT, Q4, d, q4
from .notify import esc, notify
from .settings_store import _get, _set

log = logging.getLogger("payments")

TAIL_MIN, TAIL_MAX = 1, 99  # × 0.0001 USDT
GRACE = timedelta(minutes=15)  # a transfer sent just before expiry may confirm a bit later
EARLY = timedelta(minutes=2)  # clock difference between us and the chain/exchange
REUSE_COOLDOWN = timedelta(hours=24)
OVERLAP = timedelta(minutes=15)  # re-read this much history each time (duplicates are ignored by tx id)
FIRST_LOOKBACK = timedelta(hours=1)
MAX_LOOKBACK = timedelta(days=7)

METHOD_INFO = {
    "trc20": {"title": "USDT · TRC20", "network": "TRON (TRC20)", "asset": "USDT"},
    "bybit_uid": {"title": "Bybit · перевод по UID", "network": "Bybit UID", "asset": "USDT"},
}


class PaymentError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


# ---------------- watchers (configured from .env, replaceable in tests) ----------------

_watchers_override: dict | None = None
watch_status: dict[str, dict] = {}


def set_watchers(w: dict | None) -> None:
    global _watchers_override
    _watchers_override = w


def get_watchers() -> dict:
    if _watchers_override is not None:
        return _watchers_override
    s = get_settings()
    out = {}
    if s.trc20_address:
        out["trc20"] = TronGridWatcher(s.trongrid_url, s.trc20_address, s.usdt_trc20_contract, s.trongrid_api_key)
    if s.bybit_uid and s.bybit_api_key and s.bybit_api_secret:
        out["bybit_uid"] = BybitUidWatcher(s.bybit_api_url, s.bybit_api_key, s.bybit_api_secret)
    return out


def pay_to(method: str) -> str:
    s = get_settings()
    return {"trc20": s.trc20_address, "bybit_uid": s.bybit_uid}.get(method, "")


def available_methods() -> list[dict]:
    s = get_settings()
    return [{"method": m, **METHOD_INFO[m], "min": f"{s.topup_min_usd:.2f}", "max": f"{s.topup_max_usd:.2f}",
             "ttl_minutes": s.payment_ttl_minutes}
            for m in get_watchers() if m in METHOD_INFO]


# ---------------- invoices ----------------

def new_public_id(db: Session) -> str:
    return next_ref(db, TOPUP)  # P-01, P-02 …


def is_overdue(p: Payment) -> bool:
    return p.status == "pending" and utcnow() > aware(p.expires_at)


def create_payment(db: Session, user_id: int, method: str, amount: Decimal) -> Payment:
    s = get_settings()
    if method not in get_watchers():
        raise PaymentError("Этот способ оплаты сейчас недоступен", 400)
    amount = d(amount)
    if amount != amount.quantize(CENT):
        raise PaymentError("Сумма — не больше двух знаков после точки", 422)
    if not (s.topup_min_usd <= amount <= s.topup_max_usd):
        raise PaymentError(f"Сумма пополнения: от ${s.topup_min_usd} до ${s.topup_max_usd}", 422)
    now = utcnow()
    open_n = db.scalar(select(func.count()).select_from(Payment).where(
        Payment.user_id == user_id, Payment.status == "pending", Payment.expires_at > now))
    if open_n >= s.max_open_payments_per_user:
        raise PaymentError("У вас уже есть неоплаченные счета. Оплатите или дождитесь, пока они истекут.", 429)

    # amounts taken by open invoices or used recently (any status) for this method
    base = q4(amount)
    lo, hi = base + Q4 * TAIL_MIN, base + Q4 * TAIL_MAX
    used = set(db.scalars(select(Payment.expected_amount).where(
        Payment.method == method, Payment.expected_amount >= lo, Payment.expected_amount <= hi,
        (Payment.status == "pending") | (Payment.created_at > now - REUSE_COOLDOWN))).all())
    used = {q4(u) for u in used}
    free = [t for t in range(TAIL_MIN, TAIL_MAX + 1) if base + Q4 * t not in used]
    secrets.SystemRandom().shuffle(free)
    for tail in free[:10]:
        p = Payment(public_id=new_public_id(db), user_id=user_id, method=method, amount=base,
                    expected_amount=base + Q4 * tail, status="pending", status_open=1, pay_to=pay_to(method),
                    expires_at=now + timedelta(minutes=s.payment_ttl_minutes), created_at=now)
        db.add(p)
        try:
            db.commit()
            return p
        except IntegrityError:  # someone took the same amount a moment ago — try another tail
            db.rollback()
    raise PaymentError("Сейчас много счетов на эту сумму. Измените сумму на несколько центов.", 409)


def complete_locked(db: Session, p: Payment, amount: Decimal, tx_id: str | None, source: str,
                    note: str | None = None) -> None:
    """Caller holds the lock on `p`. Credits the customer once."""
    if p.status == "completed":
        return
    user = lock_user(db, p.user_id)
    credit(db, user, amount, "topup", ref=p.public_id, note=(note or METHOD_INFO.get(p.method, {}).get("title")))
    p.status, p.status_open, p.tx_id = "completed", None, tx_id
    p.credited, p.source, p.completed_at = q4(amount), source, utcnow()
    if note:
        p.note = note[:255]


def _lock_payment(db: Session, payment_id: int) -> Payment:
    return db.execute(select(Payment).where(Payment.id == payment_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one()


def _lock_transfer(db: Session, transfer_id: int) -> IncomingTransfer:
    return db.execute(select(IncomingTransfer).where(IncomingTransfer.id == transfer_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one()


def _find_invoice(db: Session, method: str, amount: Decimal, happened_at: datetime) -> Payment | None:
    if amount != q4(amount):  # more than 4 decimals can never be one of our amounts
        return None
    rows = db.scalars(select(Payment).where(Payment.method == method, Payment.status == "pending",
                                            Payment.expected_amount == q4(amount))).all()
    for p in rows:
        if aware(p.created_at) - EARLY <= happened_at <= aware(p.expires_at) + GRACE:
            return p
    return None


def record_transfer(db: Session, method: str, t: dict) -> IncomingTransfer | None:
    """Store one incoming transfer (once) and credit the matching invoice. Returns None if seen before."""
    if db.scalar(select(IncomingTransfer.id).where(IncomingTransfer.tx_id == t["tx_id"])) is not None:
        return None
    happened = aware(t["happened_at"])
    raw = {k: (str(v) if not isinstance(v, (str, int, float, bool, type(None), list, dict)) else v)
           for k, v in (t.get("raw") or {}).items()}
    amount = d(t["amount"])
    tr = IncomingTransfer(method=method, tx_id=t["tx_id"], amount=q4(amount),
                          from_address=(str(t.get("from_address") or "")[:128] or None),
                          happened_at=happened, status="unmatched", raw=raw)
    if amount != q4(amount):
        tr.note = f"Точная сумма: {amount}"
    db.add(tr)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return None
    inv = _find_invoice(db, method, amount, happened)
    if inv is not None:
        inv = _lock_payment(db, inv.id)
        if inv.status == "pending":
            complete_locked(db, inv, inv.expected_amount, t["tx_id"], "auto")
            tr.status, tr.payment_id = "matched", inv.id
    db.commit()
    if tr.status == "matched":
        user = db.get(User, inv.user_id)
        log.info("payment %s credited %s by %s", inv.public_id, inv.expected_amount, tr.tx_id)
        notify(f"✅ Пополнение <b>${esc(f'{inv.expected_amount:.4f}')}</b> ({esc(METHOD_INFO[method]['title'])})\n"
               f"Клиент: {esc(user.username if user else inv.user_id)} · счёт {esc(inv.public_id)}")
    else:
        log.warning("unmatched %s transfer %s amount %s", method, tr.tx_id, amount)
        notify(f"⚠️ Перевод без счёта: <b>{esc(amount)} USDT</b> ({esc(METHOD_INFO[method]['title'])})\n"
               f"От: {esc(tr.from_address or '—')}\nTx: <code>{esc(tr.tx_id)}</code>\n"
               f"Разберите в админке → Платежи → Неопознанные.")
    return tr


def _cursor_key(method: str) -> str:
    return f"chain_cursor_{method}"


def check_method(db: Session, method: str, watcher) -> int:
    """Read new transfers for one method and process them. Returns how many new transfers were seen."""
    now = utcnow()
    raw = _get(db, _cursor_key(method))
    since = datetime.fromisoformat(raw) - OVERLAP if raw else now - FIRST_LOOKBACK
    oldest_open = db.scalar(select(func.min(Payment.created_at)).where(Payment.method == method,
                                                                       Payment.status == "pending"))
    if oldest_open is not None:
        since = min(since, aware(oldest_open) - EARLY)
    since = max(since, now - MAX_LOOKBACK)
    try:
        transfers = watcher.fetch(since)
    except ChainError as e:
        watch_status[method] = {"ok": False, "error": str(e), "at": now.isoformat()}
        log.warning("%s check failed: %s", method, e)
        notify(f"❗ Не получается проверить оплаты ({esc(METHOD_INFO.get(method, {}).get('title', method))}): "
               f"{esc(e)}", dedupe_key=f"chain_err_{method}", every_seconds=3600)
        return 0
    n = 0
    for t in sorted(transfers, key=lambda x: x["happened_at"]):
        try:
            if record_transfer(db, method, t) is not None:
                n += 1
        except Exception:
            db.rollback()
            log.exception("processing transfer %s failed", t.get("tx_id"))
    _set(db, _cursor_key(method), now.isoformat())
    watch_status[method] = {"ok": True, "error": None, "at": now.isoformat(), "seen": len(transfers)}
    return n


def expire_payments(db: Session) -> int:
    """Close invoices whose time (plus grace for slow confirmations) is over."""
    cutoff = utcnow() - GRACE
    rows = db.scalars(select(Payment).where(Payment.status == "pending", Payment.expires_at < cutoff)).all()
    for p in rows:
        p.status, p.status_open = "expired", None
    db.commit()
    return len(rows)


def check_all(db: Session) -> None:
    for method, w in get_watchers().items():
        try:
            check_method(db, method, w)
        except Exception:
            db.rollback()
            log.exception("payment check %s crashed", method)
    expire_payments(db)


# ---------------- admin actions on unmatched transfers ----------------

def assign_transfer(db: Session, transfer_id: int, note: str, user_id: int | None = None,
                    payment_public_id: str | None = None) -> IncomingTransfer:
    """Credit an unmatched transfer to a customer (directly or via one of their invoices). Once only."""
    tr = _lock_transfer(db, transfer_id)
    if tr.status != "unmatched":
        db.rollback()
        raise PaymentError("Этот перевод уже обработан", 409)
    if payment_public_id:
        p = db.scalar(select(Payment).where(Payment.public_id == payment_public_id))
        if p is None:
            db.rollback()
            raise PaymentError("Счёт не найден", 404)
        p = _lock_payment(db, p.id)
        if p.status == "completed":
            db.rollback()
            raise PaymentError("Этот счёт уже оплачен", 409)
    else:
        if user_id is None or db.get(User, user_id) is None:
            db.rollback()
            raise PaymentError("Клиент не найден", 404)
        p = Payment(public_id=new_public_id(db), user_id=user_id, method=tr.method, amount=tr.amount,
                    expected_amount=tr.amount, status="pending", status_open=None, pay_to=pay_to(tr.method),
                    expires_at=utcnow(), created_at=utcnow())
        db.add(p)
        db.flush()
    complete_locked(db, p, tr.amount, tr.tx_id, "admin", note=f"Вручную: {note}")
    tr.status, tr.payment_id, tr.note = "matched", p.id, f"Вручную: {note}"[:255]
    db.commit()
    return tr


def ignore_transfer(db: Session, transfer_id: int, note: str) -> IncomingTransfer:
    tr = _lock_transfer(db, transfer_id)
    if tr.status != "unmatched":
        db.rollback()
        raise PaymentError("Этот перевод уже обработан", 409)
    tr.status, tr.note = "ignored", note[:255]
    db.commit()
    return tr


# ---------------- bank transfers (Tajik banks, USD), checked by a person ----------------
# The client picks a bank, gets the requisites and the invoice number to write in the transfer comment,
# sends a photo/screenshot of the receipt; the admin compares it with the bank statement and approves.

BANK_INFO = {"title": "Банковский перевод", "network": "Банк", "asset": "USD"}
METHOD_INFO["bank"] = BANK_INFO


def bank_methods(db: Session) -> list[dict]:
    from .models import BankAccount
    rows = db.scalars(select(BankAccount).where(BankAccount.active.is_(True))
                      .order_by(BankAccount.sort, BankAccount.id)).all()
    return [bank_public(b) for b in rows]


def bank_icon_url(name: str | None) -> str | None:
    return f"/api/files/banks/{name}" if name else None


def bank_public(b) -> dict:
    return {"id": b.id, "bank_name": b.bank_name, "icon_url": bank_icon_url(b.icon),
            "min": f"{b.min_usd:.2f}", "max": f"{b.max_usd:.2f}", "currency": b.currency or "TJS"}


def create_bank_payment(db: Session, user_id: int, bank_id: int, amount: Decimal) -> Payment:
    from .models import BankAccount
    s = get_settings()
    b = db.get(BankAccount, bank_id)
    if b is None or not b.active:
        raise PaymentError("Эти реквизиты сейчас недоступны. Выберите другой банк.", 400)
    amount = d(amount)
    if amount != amount.quantize(CENT):
        raise PaymentError("Сумма — не больше двух знаков после точки", 422)
    if not (b.min_usd <= amount <= b.max_usd):
        raise PaymentError(f"Сумма перевода в {b.bank_name}: от ${b.min_usd:.2f} до ${b.max_usd:.2f}", 422)
    rate = amount_tjs = None
    if (b.currency or "TJS") == "TJS":  # the client sends somoni: count them now and keep the rate on the invoice
        from . import fx
        q = fx.quote(db)
        if q is None:
            raise PaymentError("Курс сомони сейчас недоступен. Попробуйте через несколько минут "
                               "или выберите оплату криптовалютой.", 503)
        rate, amount_tjs = q["rate"], fx.to_tjs(amount, q["rate"])
    now = utcnow()
    open_n = db.scalar(select(func.count()).select_from(Payment).where(
        Payment.user_id == user_id, Payment.status.in_(("pending", "review")), Payment.expires_at > now))
    if open_n >= s.max_open_payments_per_user:
        raise PaymentError("У вас уже есть неоплаченные счета. Оплатите или дождитесь, пока они истекут.", 429)
    p = Payment(public_id=new_public_id(db), user_id=user_id, method="bank", amount=q4(amount),
                expected_amount=q4(amount), status="pending", status_open=None, bank_account_id=b.id,
                amount_tjs=amount_tjs, rate_tjs=rate,
                pay_to=b.number[:128], expires_at=now + timedelta(hours=s.bank_payment_ttl_hours), created_at=now)
    db.add(p)
    db.commit()
    return p


RECEIPT_SIDE, RECEIPT_MAX_BYTES = 1600, 450_000  # a receipt stays readable and opens fast in the admin and bot


def attach_receipt(db: Session, p: Payment, raw: bytes) -> Payment:
    """Store the client's receipt and put the invoice in the admin's queue."""
    from . import uploads
    p = _lock_payment(db, p.id)
    if p.method != "bank" or p.status not in ("pending", "review"):
        db.rollback()
        raise PaymentError("Чек можно приложить только к неоплаченному банковскому счёту", 409)
    if p.status == "pending" and is_overdue(p):
        db.rollback()
        raise PaymentError("Время счёта вышло. Создайте новый.", 409)
    try:
        name, digest = uploads.save_image("receipts", raw, RECEIPT_SIDE, "jpg", RECEIPT_MAX_BYTES)
    except uploads.UploadError as e:
        db.rollback()
        raise PaymentError(str(e), 422)
    old = p.receipt
    p.receipt, p.receipt_hash, p.receipt_at, p.status = name, digest, utcnow(), "review"
    db.commit()
    if old:
        uploads.remove("receipts", old)
    user = db.get(User, p.user_id)
    dup = db.scalar(select(func.count()).select_from(Payment).where(Payment.receipt_hash == digest, Payment.id != p.id))
    from .tgbot import receipt_alert
    receipt_alert(p.id, f"🧾 Чек на проверку: <b>${esc(f'{p.amount:.2f}')}</b> · счёт {esc(p.public_id)}\n"
                  f"Клиент: {esc(user.username if user else p.user_id)}"
                  + ("\n⚠️ Такой же чек уже присылали к другому счёту!" if dup else "")
                  + "\nАдминка → Платежи → На проверке.")
    return p


def approve_bank_payment(db: Session, payment_id: int, admin_id: int, amount: Decimal | None, note: str | None) -> Payment:
    p = _lock_payment(db, payment_id)
    if p.method != "bank" or p.status not in ("pending", "review", "expired"):
        db.rollback()
        raise PaymentError("Этот счёт уже обработан", 409)
    amount = q4(d(amount)) if amount is not None else p.amount
    if amount <= 0:
        db.rollback()
        raise PaymentError("Сумма должна быть больше нуля", 422)
    p.reviewed_by = admin_id
    complete_locked(db, p, amount, None, "admin", note=("Банк: " + note) if note else "Банковский перевод")
    db.commit()
    return p


def reject_bank_payment(db: Session, payment_id: int, admin_id: int, reason: str) -> Payment:
    p = _lock_payment(db, payment_id)
    if p.method != "bank" or p.status not in ("pending", "review", "expired"):
        db.rollback()
        raise PaymentError("Этот счёт уже обработан", 409)
    p.status, p.status_open, p.reviewed_by, p.review_note = "rejected", None, admin_id, reason[:255]
    db.commit()
    return p
