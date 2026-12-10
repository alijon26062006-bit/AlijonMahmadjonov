import asyncio
import logging
from decimal import Decimal
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from . import db as dbmod
from .notify import esc, notify
from .orders_service import sync_pending
from .payments_service import check_all
from .dev_api import create_dev_app
from .routers import account_api, admin, auth, catalog, orders, payments
from .webhooks import send_due
from .supplier import SupplierError, get_supplier

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


log = logging.getLogger("worker")


def _with_db(fn) -> None:
    gen = dbmod.get_db()
    db = next(gen)
    try:
        fn(db)
    finally:
        gen.close()


def _check_supplier_balance() -> None:
    s = get_settings()
    if not s.supplier_api_key:
        return
    try:
        bal = Decimal(str(get_supplier().balance().get("balance")))
    except (SupplierError, ArithmeticError, ValueError, TypeError):
        return
    if bal < s.supplier_low_balance_usd:
        notify(f"💸 Баланс у поставщика низкий: <b>${esc(bal)}</b>. Пополните, чтобы заказы не возвращались.",
               dedupe_key="supplier_low", every_seconds=6 * 3600)


async def _loop(name: str, interval: int, job) -> None:
    """Runs `job` (blocking) in a thread every `interval` seconds; one failure never stops the loop."""
    while True:
        try:
            await asyncio.to_thread(job)
        except Exception:
            log.exception("%s failed", name)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    tasks = []
    if s.order_sync_enabled:
        tasks.append(asyncio.create_task(_loop("order sync", s.order_sync_interval_seconds,
                                               lambda: _with_db(sync_pending))))
        tasks.append(asyncio.create_task(_loop("supplier balance", 900, _check_supplier_balance)))
    if s.order_sync_enabled:
        tasks.append(asyncio.create_task(_loop("webhooks", 10, lambda: _with_db(send_due))))
    if s.payment_check_enabled:
        tasks.append(asyncio.create_task(_loop("payment check", s.payment_check_interval_seconds,
                                               lambda: _with_db(check_all))))
    yield
    for t in tasks:
        t.cancel()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Shop API", version="0.2.0", docs_url="/api/docs", openapi_url="/api/openapi.json",
                  lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type"])
    app.include_router(auth.router)
    app.include_router(catalog.router)
    app.include_router(orders.router)
    app.include_router(payments.router)
    app.include_router(account_api.router)
    app.include_router(admin.router)

    app.mount("/api/v1", create_dev_app())

    @app.get("/api/health")
    def health():
        return {"ok": True}

    return app


app = create_app()
