"""Server commands (run on the server):

    sudo -u shop env SHOP_ENV_FILE=/etc/shop/shop.env /opt/shop/venv/bin/python -m app.cli reset-2fa you@example.com

reset-2fa — the admin lost the phone with the authenticator app: switch off two-factor login for that
account (it is set up again at the next login) and log it out everywhere."""
import sys

from sqlalchemy import func, select

from . import db as dbmod
from .config import get_settings
from .models import AuditLog, User


def reset_2fa(email: str) -> int:
    dbmod.init_engine(get_settings().database_url)
    gen = dbmod.get_db()
    db = next(gen)
    try:
        u = db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
        if u is None:
            print("Нет пользователя с такой почтой")
            return 1
        u.totp_secret = u.totp_pending = None
        u.totp_last_step = None
        u.session_version = (u.session_version or 0) + 1
        db.add(AuditLog(actor_id=u.id, action="user_2fa_reset", target_user_id=u.id, details={"via": "server"}))
        db.commit()
        print(f"Готово: двухфакторный вход для {u.username} выключен. Войдите и настройте его заново.")
        return 0
    finally:
        gen.close()


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "reset-2fa":
        return reset_2fa(argv[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
