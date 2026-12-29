import os
from functools import lru_cache
from decimal import Decimal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All settings come from environment / .env. Secrets never live in code."""

    # on the server the file is /etc/shop/shop.env (SHOP_ENV_FILE), locally ./.env
    model_config = SettingsConfigDict(env_file=os.environ.get("SHOP_ENV_FILE", ".env"), env_file_encoding="utf-8",
                                      extra="ignore")

    database_url: str = "postgresql+psycopg://shop:shop_dev_pw@localhost:5432/shop"
    secret_key: str = Field(default="", min_length=0)
    session_days: int = 14

    supplier_api_url: str = "https://api.fzr.cards"
    supplier_api_key: str = ""
    supplier_timeout_seconds: float = 20.0
    catalog_cache_seconds: int = 600

    default_markup_percent: Decimal = Decimal("10")
    # safety limits (can be changed in the admin panel)
    default_max_order_usd: Decimal = Decimal("200")
    default_daily_user_usd: Decimal = Decimal("1000")
    order_sync_enabled: bool = True
    order_sync_interval_seconds: int = 20
    # ---- customer top-ups (crypto) ----
    payment_ttl_minutes: int = 30
    topup_min_usd: Decimal = Decimal("1")
    topup_max_usd: Decimal = Decimal("30000")
    max_open_payments_per_user: int = 3
    payment_check_enabled: bool = True
    payment_check_interval_seconds: int = 20
    # somoni rate for bank transfers: the National Bank of Tajikistan publishes it daily (public, no key)
    fx_auto_refresh: bool = True
    fx_refresh_seconds: int = 3600
    nbt_rates_url: str = "https://nbt.tj/ru/kurs/export_xml.php"
    # USDT TRC20 to your own wallet (address only — no private keys here, ever)
    trc20_address: str = ""
    trongrid_url: str = "https://api.trongrid.io"
    trongrid_api_key: str = ""
    usdt_trc20_contract: str = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
    # Bybit internal transfer by UID (read-only API key of a dedicated sub-account)
    bybit_uid: str = ""
    bybit_api_url: str = "https://api.bybit.com"
    bybit_api_key: str = ""
    bybit_api_secret: str = ""

    # ---- admin notifications in Telegram (optional) ----
    tg_bot_token: str = ""
    tg_admin_chat_id: str = ""
    tg_owner_id: str = ""  # who may use the admin bot; empty = TG_ADMIN_CHAT_ID (when it is a person)
    supplier_low_balance_usd: Decimal = Decimal("50")

    # ---- developer API ----
    api_rate_per_minute: int = 60
    max_api_keys_per_user: int = 10
    public_base_url: str = "http://localhost:8000"  # used in docs / emails

    # ---- website ----
    brand_name: str = "DonatHub"
    support_telegram: str = ""  # e.g. @your_support (shown on the site)
    support_email: str = ""
    max_open_tickets_per_user: int = 5

    # ---- bank transfers (requisites are added in the admin panel) ----
    bank_payment_ttl_hours: int = 24  # how long the client has to send the receipt
    receipt_max_mb: int = 8
    # uploaded pictures (bank icons, receipts). On the server: /var/lib/shop/uploads
    upload_dir: str = "./uploads"

    # ---- staff ----
    staff_2fa_required: bool = True  # admins/operators must turn on two-factor login before using the panel

    # folder with the website (index.html, img/); empty = API only
    frontend_dir: str = ""

    admin_emails: str = ""
    cors_origins: str = "http://localhost:5173"
    cookie_secure: bool = False

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if len(s.secret_key) < 32:
        raise RuntimeError("SECRET_KEY в .env должен быть не короче 32 символов")
    return s
