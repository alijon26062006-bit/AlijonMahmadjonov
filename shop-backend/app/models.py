from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (JSON, Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

MONEY = Numeric(18, 4)


def now() -> datetime:
    return datetime.now(timezone.utc)


class Counter(Base):
    """Running number per kind: D (orders), P (top-ups), S (support), T (sandbox orders)."""

    __tablename__ = "counters"

    name: Mapped[str] = mapped_column(String(8), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="user")  # user | operator | admin
    balance: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("0"))
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    # developer API: access switched on by the admin (or for everyone, see settings)
    # None = as the shop-wide API mode says; True/False = the admin's choice for this client
    api_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=None)
    # personal markup (e.g. wholesale clients); NULL = the shop's default markup
    markup_percent: Mapped[Decimal | None] = mapped_column(Numeric(7, 3), nullable=True)
    webhook_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    webhook_secret: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # bumped on password change / «log out everywhere»: old session cookies stop working
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # two-factor login (TOTP, Google Authenticator) — required for staff
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_pending: Mapped[str | None] = mapped_column(String(64), nullable=True)  # set up but not confirmed yet
    totp_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)  # a code works only once
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    @property
    def totp_enabled(self) -> bool:
        return bool(self.totp_secret)

    @property
    def is_staff(self) -> bool:
        return self.role in ("admin", "operator")

    ledger: Mapped[list["LedgerEntry"]] = relationship(back_populates="user")


class LedgerEntry(Base):
    """Every balance change is one row. Balance = sum of the user's entries."""

    __tablename__ = "ledger"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # credit | debit
    reason: Mapped[str] = mapped_column(String(32))  # topup | order | refund | admin
    amount: Mapped[Decimal] = mapped_column(MONEY)  # always positive
    balance_after: Mapped[Decimal] = mapped_column(MONEY)
    ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    user: Mapped[User] = relationship(back_populates="ledger")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (Index("ix_orders_user_created", "user_id", "created_at"),
                      UniqueConstraint("user_id", "is_test", "client_ref", name="uq_order_client_ref"))

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    product_type: Mapped[str] = mapped_column(String(24))  # topup | telegram_stars | ...
    title: Mapped[str] = mapped_column(String(255))
    request: Mapped[dict] = mapped_column(JSON)  # what we send to the supplier (no secrets)
    cost: Mapped[Decimal] = mapped_column(MONEY)  # supplier price
    price: Mapped[Decimal] = mapped_column(MONEY)  # customer price
    status: Mapped[str] = mapped_column(String(16), default="new")  # new|processing|completed|refunded|failed
    supplier_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    supplier_response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    delivery: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # codes etc. shown to buyer
    # True when we do not know if the supplier accepted the order (timeout etc.) — must be checked
    needs_check: Mapped[bool] = mapped_column(Boolean, default=False)
    # True when a person must look at it (cannot be retried safely)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    sync_attempts: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(8), default="web", server_default="web")  # web | api
    # sandbox order from a test API key: no money moves, nothing is sent to the supplier
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # the API client's own request id (Idempotency-Key): repeating a request never creates a 2nd order
    client_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_body_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Payment(Base):
    """Customer top-up invoice (USDT TRC20 with unique tail, Bybit UID, TON...)."""

    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("method", "expected_amount", "status_open", name="uq_open_amount"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    method: Mapped[str] = mapped_column(String(16))  # trc20 | bybit_uid | bank | ...
    amount: Mapped[Decimal] = mapped_column(MONEY)  # credited to balance
    expected_amount: Mapped[Decimal] = mapped_column(MONEY)  # exact amount to send (with tail)
    # pending|completed|expired; bank transfers also: review (receipt sent) | rejected
    status: Mapped[str] = mapped_column(String(16), default="pending")
    # 1 while pending, NULL otherwise: makes "one open invoice per exact amount" a DB rule
    # (no default on purpose: a default would also replace an explicit None and clash bank invoices of one sum)
    status_open: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    pay_to: Mapped[str] = mapped_column(String(128), default="")  # address / UID shown to the payer
    credited: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    source: Mapped[str | None] = mapped_column(String(16), nullable=True)  # auto | admin
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # ---- bank transfer (manual check by the admin) ----
    bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id"), nullable=True)
    # transfer in somoni: the exact sum to send and the rate it was counted by (fixed when the invoice is made)
    amount_tjs: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    rate_tjs: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    receipt: Mapped[str | None] = mapped_column(String(64), nullable=True)  # file name in UPLOAD_DIR/receipts
    receipt_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)  # same receipt twice?
    receipt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    review_note: Mapped[str | None] = mapped_column(String(255), nullable=True)  # shown to the client if rejected
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class IncomingTransfer(Base):
    """Every incoming transfer we saw on a watched wallet / account, matched or not.

    Unmatched ones (wrong amount, late, no invoice) wait for the admin — money is never lost silently."""

    __tablename__ = "incoming_transfers"

    id: Mapped[int] = mapped_column(primary_key=True)
    method: Mapped[str] = mapped_column(String(16), index=True)
    tx_id: Mapped[str] = mapped_column(String(128), unique=True)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    from_address: Mapped[str | None] = mapped_column(String(128), nullable=True)
    happened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="unmatched", index=True)  # matched|unmatched|ignored
    payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id"), nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    raw: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ApiKey(Base):
    """Developer API key. Only a SHA-256 hash is stored; the key itself is shown once."""

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    prefix: Mapped[str] = mapped_column(String(16))  # shown in the list: sk_live_AbCd…
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    ip_allowlist: Mapped[str | None] = mapped_column(String(500), nullable=True)  # comma separated
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WebhookDelivery(Base):
    """Outbox: written in the same transaction as the order change, sent by the background job."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (UniqueConstraint("order_id", "event", name="uq_webhook_order_event"),
                      Index("ix_webhook_due", "status", "next_try_at"))

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    event: Mapped[str] = mapped_column(String(32))  # order.completed | order.refunded | ping
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | sent | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LoginEvent(Base):
    __tablename__ = "login_events"
    __table_args__ = (Index("ix_login_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    kind: Mapped[str] = mapped_column(String(16), default="login")  # login | register | password
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Ticket(Base):
    """Support request from a customer; the admin answers in the admin panel."""

    __tablename__ = "tickets"
    __table_args__ = (Index("ix_tickets_user", "user_id", "updated_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True)  # S-01, S-02 … shown to people
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    topic: Mapped[str] = mapped_column(String(120))
    order_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | answered | closed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TicketMessage(Base):
    __tablename__ = "ticket_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    author: Mapped[str] = mapped_column(String(16))  # user | support
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class BankAccount(Base):
    """Requisites for paying by bank transfer (Tajik banks). The client tops up in dollars and sends somoni
    by the day's rate, or dollars: `currency` of the card / account."""

    __tablename__ = "bank_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    bank_name: Mapped[str] = mapped_column(String(64))
    holder: Mapped[str] = mapped_column(String(120))  # recipient name
    number: Mapped[str] = mapped_column(String(64))  # card / account / phone
    details: Mapped[str | None] = mapped_column(Text, nullable=True)  # extra instructions for the payer
    currency: Mapped[str] = mapped_column(String(3), default="TJS", server_default="TJS")  # TJS | USD
    icon: Mapped[str | None] = mapped_column(String(64), nullable=True)  # file name in UPLOAD_DIR/banks
    min_usd: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("1"))
    max_usd: Mapped[Decimal] = mapped_column(MONEY, default=Decimal("5000"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditLog(Base):
    """What staff did: balance changes, blocks, settings, refunds… Written in the same transaction."""

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_target_user", "target_user_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(40), index=True)
    target_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    target: Mapped[str | None] = mapped_column(String(64), nullable=True)  # order / payment / setting id
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class UserEvent(Base):
    """Client actions that have no table of their own (API keys, webhook, failed logins, logout everywhere…)."""

    __tablename__ = "user_events"
    __table_args__ = (Index("ix_user_events_user", "user_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
