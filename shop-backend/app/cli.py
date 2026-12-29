"""Server commands (run on the server):

    sudo -u shop env SHOP_ENV_FILE=/etc/shop/shop.env /opt/shop/venv/bin/python -m app.cli reset-2fa you@example.com

reset-2fa — the admin lost the phone with the authenticator app: switch off two-factor login for that
account (it is set up again at the next login) and log it out everywhere.

supplier-check — is the supplier connected: key present and accepted, subscription active, catalog loads.
Exit codes: 0 ok, 3 no key, 4 key rejected or malformed, 5 supplier unreachable, 6 subscription inactive,
7 other supplier error. The key itself is never printed."""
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


def _mask(key: str) -> str:
    return f"{key[:3]}…{key[-2:]} ({len(key)} симв.)" if len(key) > 6 else f"({len(key)} симв.)"


def supplier_check(transport=None) -> int:
    """Human-readable report about the supplier connection (Russian, for the server console)."""
    from .supplier import SupplierClient, SupplierError

    import logging
    logging.getLogger("supplier").setLevel(logging.ERROR)  # the report below says it in plain words
    s = get_settings()
    key = s.supplier_api_key or ""
    print(f"Адрес поставщика: {s.supplier_api_url}")
    if not key.strip():
        print("✘ Ключ поставщика не задан: строка SUPPLIER_API_KEY= в /etc/shop/shop.env пустая.")
        return 3
    if key != key.strip() or any(c in key for c in " \t\"'<>"):
        print(f"✘ В ключе лишние символы (пробелы, кавычки или < >): {_mask(key)}. Вставьте ключ заново, без кавычек.")
        return 4
    print(f"Ключ: {_mask(key)}")
    c = SupplierClient(s.supplier_api_url, key, timeout=20, transport=transport)
    try:
        def why(e: SupplierError) -> int:
            if e.code == "unreachable":
                print("✘ Сервер не может связаться с поставщиком (сеть, DNS или блокировка). Ключ тут ни при чём.")
                return 5
            if e.status == 401:
                print(f"✘ Поставщик не принял ключ: «{e}». Ключ неверный или его пересоздали — "
                      "скопируйте актуальный ключ из профиля у поставщика.")
                return 4
            if e.code == "subscription_inactive" or (e.status == 403 and "subscri" in str(e).lower()):
                print("✘ У вас у поставщика не активна подписка — без неё API не работает. "
                      "Продлите подписку в кабинете поставщика, ключ менять не нужно.")
                return 6
            if e.status == 404:
                print("✘ По адресу SUPPLIER_API_URL нет API поставщика (HTTP 404). Проверьте адрес в /etc/shop/shop.env — "
                      "он должен быть таким же, как в .env.example.")
                return 7
            if e.code == "bad_json":
                print(f"✘ Вместо ответа API пришла страница защиты (HTTP {e.status}). Похоже, защита поставщика "
                      "не пропускает IP этого сервера — напишите поставщику IP сервера.")
                return 7
            print(f"✘ Поставщик ответил ошибкой (HTTP {e.status}, {e.code or '—'}): {e}")
            return 7

        try:
            me = c.me()
        except SupplierError as e:
            return why(e)
        active = me.get("subscriptionActive")
        print(f"✔ Ключ принят. Подписка: {me.get('plan') or '—'}, активна: {'да' if active else 'нет'}"
              + (f", до {me.get('planExpiresAt')}" if me.get("planExpiresAt") else ""))
        try:
            bal = c.balance()
            print(f"✔ Баланс у поставщика: {bal.get('balance')} {bal.get('currency') or ''}".rstrip())
            n = len(c._req("GET", "/topups", params={"limit": "5"}).get("items", []))
        except SupplierError as e:
            return why(e)
        if active is False:
            print("✘ Подписка у поставщика не активна — заказы работать не будут. Продлите её в кабинете поставщика.")
            return 6
        print(f"✔ Каталог загружается ({n} игр на первой странице). Поставщик подключён.")
        return 0
    finally:
        c.close()


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "reset-2fa":
        return reset_2fa(argv[1])
    if argv == ["supplier-check"]:
        return supplier_check()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
