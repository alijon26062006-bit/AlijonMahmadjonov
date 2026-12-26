import asyncio
import logging
from datetime import datetime, timezone
from decimal import Decimal
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware

from .config import get_settings
from . import db as dbmod
from . import fx, tgbot
from .notify import esc, notify
from .orders_service import sync_pending
from .payments_service import check_all
from .api_v2 import create_v2_app
from .dev_api import create_dev_app
from .routers import account, account_api, admin, admin_panel, auth, catalog, orders, payments, support
from .webhooks import send_due
from .supplier import SupplierError, get_supplier

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs every request URL at INFO, and Telegram puts the bot token in the URL: keep it out of the logs
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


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
    if s.fx_auto_refresh:  # somoni rate of the National Bank, for bank transfers
        tasks.append(asyncio.create_task(_loop("fx rate", s.fx_refresh_seconds, lambda: _with_db(fx.refresh))))
    if s.tg_bot_token:
        tgbot.start()  # the owner's admin bot (receipts, analytics, clients)
    yield
    tgbot.stop()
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
    app.include_router(account.router)
    app.include_router(support.router)
    app.include_router(support.admin_router)
    app.include_router(admin.staff)
    app.include_router(admin.router)
    app.include_router(admin_panel.me_router)
    app.include_router(admin_panel.staff)
    app.include_router(admin_panel.router)
    app.include_router(admin_panel.public)

    app.mount("/api/v1", create_dev_app())
    app.mount("/api/v2", create_v2_app())

    @app.get("/api/health")
    def health():
        """For the server's health check: also confirms the database answers."""
        gen = dbmod.get_db()
        db = next(gen)
        try:
            db.execute(text("SELECT 1"))
        finally:
            gen.close()
        return {"ok": True}

    @app.middleware("http")
    async def security_headers(request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        path = request.url.path
        if path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        elif path == "/" or path.endswith(".html"):
            resp.headers.setdefault("Cache-Control", "no-cache")
        elif path.startswith("/img/"):
            resp.headers.setdefault("Cache-Control", "public, max-age=604800")
        return resp

    front = Path(s.frontend_dir) if s.frontend_dir else None

    @app.get("/admin", include_in_schema=False)
    def admin_page():
        """The admin panel (one page). Data is only given to staff by /api/admin/*."""
        page = front / "admin.html" if front else None
        if page is None or not page.is_file():
            raise HTTPException(404, "Админ-панель не установлена")
        return FileResponse(page, headers={"Cache-Control": "no-cache", "X-Robots-Tag": "noindex, nofollow"})

    @app.get("/docs", include_in_schema=False)
    def docs_page():
        """Developer documentation (one static page; the API itself is at /api/v2)."""
        page = front / "docs.html" if front else None
        if page is None or not page.is_file():
            raise HTTPException(404, "Документация не установлена")
        return FileResponse(page, headers={"Cache-Control": "no-cache"})

    # ---- for search engines and phones: robots, sitemap, app manifest, favicon ----
    base = s.public_base_url.rstrip("/")

    @app.api_route("/robots.txt", methods=["GET", "HEAD"], include_in_schema=False)
    def robots():
        """Search engines may index the shop and the docs, but not the admin panel or the API."""
        return PlainTextResponse(
            "User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /api/\n\n"
            f"Sitemap: {base}/sitemap.xml\n",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.api_route("/sitemap.xml", methods=["GET", "HEAD"], include_in_schema=False)
    def sitemap():
        """List of public pages, with the date the page file last changed."""
        urls = []
        for path, name, prio in (("/", "index.html", "1.0"), ("/docs", "docs.html", "0.5")):
            page = front / name if front else None
            if page is None or not page.is_file():
                continue
            mod = datetime.fromtimestamp(page.stat().st_mtime, timezone.utc).date().isoformat()
            urls.append(f"  <url><loc>{base}{path}</loc><lastmod>{mod}</lastmod><priority>{prio}</priority></url>")
        xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n")
        return Response(xml, media_type="application/xml", headers={"Cache-Control": "public, max-age=3600"})

    @app.api_route("/site.webmanifest", methods=["GET", "HEAD"], include_in_schema=False)
    def manifest():
        """Lets phones add the site to the home screen with our icon and colours."""
        return JSONResponse({
            "name": s.brand_name, "short_name": s.brand_name, "lang": "ru", "start_url": "/",
            "display": "standalone", "background_color": "#fafbfc", "theme_color": "#7e5bff",
            "icons": [{"src": "/img/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/img/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
        }, media_type="application/manifest+json", headers={"Cache-Control": "public, max-age=86400"})

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
    def favicon():
        page = front / "img" / "favicon.ico" if front else None
        if page is None or not page.is_file():
            raise HTTPException(404)
        return FileResponse(page, media_type="image/x-icon", headers={"Cache-Control": "public, max-age=604800"})

    if front and (front / "index.html").is_file():
        app.mount("/", StaticFiles(directory=front, html=True), name="web")

    return SmartGZip(app)


# pictures are already compressed: squeezing them again only costs CPU
_NO_GZIP = ("/img/", "/api/catalog/img/", "/api/files/", "/api/admin/payments/")


class SmartGZip:
    """Pages, scripts and JSON go out gzip-compressed (the home page shrinks ~5 times); pictures as they are."""

    def __init__(self, app: FastAPI):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1024, compresslevel=6)

    def __getattr__(self, name):  # tests and tools reach FastAPI attributes (routes, state…)
        return getattr(self.app, name)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope["path"].startswith(_NO_GZIP):
            return await self.gzip(scope, receive, send)
        return await self.app(scope, receive, send)


app = create_app()
