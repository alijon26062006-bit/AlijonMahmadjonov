"""Настройки бота оплаты. Читаются из окружения или из файла .env.dcpay."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env.dcpay"


@dataclass(frozen=True)
class Config:
    bot_token: str
    api_id: int            # my.telegram.org → API development tools
    api_hash: str
    secret_key: str        # ключ шифрования сессий (Fernet)
    data_dir: Path
    owner_id: int | None = None   # владелец: задаётся при установке нажатием «Старт»
    admin_ids: frozenset[int] = frozenset()
    bank_bot: str = "dc_next_bot"
    max_amount: int = 50_000_00   # дирамы: 50 000 TJS
    # API для сайтов. public_url — адрес, который видят сайты (https://pay.example.tj).
    public_url: str = ""
    api_host: str = "127.0.0.1"
    api_port: int = 8080
    # Разрешить вебхуки на внутренние адреса (127.0.0.1, 10.x…). Только для проверки.
    webhook_allow_private: bool = False

    @property
    def root_admins(self) -> frozenset[int]:
        """Владелец и админы из .env — их нельзя убрать из панели."""
        return self.admin_ids | ({self.owner_id} if self.owner_id else set())

    @property
    def db_path(self) -> Path:
        return self.data_dir / "dcpay.db"


def _ids(raw: str) -> frozenset[int]:
    out = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part:
            out.add(int(part))
    return frozenset(out)


def load_config() -> Config:
    load_dotenv(ENV_FILE)
    need = ("DCPAY_BOT_TOKEN", "TG_API_ID", "TG_API_HASH", "DCPAY_SECRET_KEY")
    missing = [k for k in need if not os.getenv(k)]
    if missing:
        raise SystemExit("Не хватает настроек: " + ", ".join(missing) + ". Запусти: bash setup_dcpay.sh")
    try:
        api_id = int(os.environ["TG_API_ID"].strip())
    except ValueError:
        raise SystemExit("TG_API_ID должен быть числом (с my.telegram.org).") from None
    return Config(
        bot_token=os.environ["DCPAY_BOT_TOKEN"].strip(),
        api_id=api_id,
        api_hash=os.environ["TG_API_HASH"].strip(),
        secret_key=os.environ["DCPAY_SECRET_KEY"].strip(),
        data_dir=Path(os.getenv("DCPAY_DATA_DIR", ROOT / "data")),
        owner_id=int(os.environ["DCPAY_OWNER_ID"]) if os.getenv("DCPAY_OWNER_ID", "").strip().isdigit() else None,
        admin_ids=_ids(os.getenv("DCPAY_ADMIN_IDS", "")),
        bank_bot=os.getenv("DCPAY_BANK_BOT", "dc_next_bot").lstrip("@").strip(),
        max_amount=int(float(os.getenv("DCPAY_MAX_AMOUNT", "50000")) * 100),
        public_url=os.getenv("DCPAY_PUBLIC_URL", "").strip().rstrip("/"),
        api_host=os.getenv("DCPAY_API_HOST", "127.0.0.1").strip(),
        api_port=int(os.getenv("DCPAY_API_PORT", "8080")),
        webhook_allow_private=os.getenv("DCPAY_WEBHOOK_ALLOW_PRIVATE", "") == "1",
    )
