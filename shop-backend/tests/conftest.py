import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789-abcdefghijklmnop")
os.environ.setdefault("ADMIN_EMAILS", "boss@example.com")
os.environ.setdefault("DEFAULT_MARKUP_PERCENT", "10")
os.environ["ORDER_SYNC_ENABLED"] = "false"
os.environ["PAYMENT_CHECK_ENABLED"] = "false"
os.environ["FX_AUTO_REFRESH"] = "false"  # tests set the somoni rate themselves
os.environ["NBT_RATES_URL"] = "https://nbt.test/kurs"
os.environ["STAFF_2FA_REQUIRED"] = "false"  # tests of 2FA switch it on themselves
os.environ.setdefault("UPLOAD_DIR", os.path.join(os.path.dirname(__file__), "..", ".test_uploads"))
os.environ["TG_BOT_TOKEN"] = ""
os.environ["TRC20_ADDRESS"] = "TShopTestAddress1111111111111111111"
os.environ["BYBIT_UID"] = "123456789"
TEST_DB = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test.db")
os.environ["DATABASE_URL"] = TEST_DB

import pytest  # noqa: E402
import respx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db as dbmod  # noqa: E402
from app.db import Base  # noqa: E402
from app.main import create_app  # noqa: E402
from app.routers import auth as auth_router  # noqa: E402
from app.supplier import SupplierClient, set_supplier  # noqa: E402
from app import apikeys, notify as notify_mod, payments_service  # noqa: E402

SUPPLIER = "https://supplier.test"
API_KEY = "fc_test_secret_key_value"


@pytest.fixture
def engine():
    eng = dbmod.init_engine(TEST_DB)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def mock():
    with respx.mock(base_url=SUPPLIER + "/api/v2", assert_all_called=False) as m:
        yield m


NBT_RATE = "9.2683"  # official dollar in somoni the tests run with (nbt.tj is never called from tests)


@pytest.fixture(autouse=True)
def fx_rate(monkeypatch):
    from decimal import Decimal
    from app import fx
    monkeypatch.setattr(fx, "fetch_nbt", lambda day=None: (Decimal(NBT_RATE), "2026-12-20"))
    monkeypatch.setattr(fx, "_last_try", 0.0)


@pytest.fixture
def client(engine, mock):
    set_supplier(SupplierClient(SUPPLIER, API_KEY))
    payments_service.set_watchers({})  # no real blockchain / exchange calls in tests
    payments_service.watch_status.clear()
    notify_mod.sent_log = []  # capture admin notifications instead of sending
    notify_mod._last_sent.clear()
    apikeys.reset_rate_limits()
    auth_router._FAILS.clear()
    with TestClient(create_app()) as c:
        yield c
    set_supplier(None)
    payments_service.set_watchers(None)
    notify_mod.sent_log = None


def register(c, email="user@example.com", username="user1", password="password123"):
    return c.post("/api/auth/register", json={"email": email, "username": username, "password": password})
