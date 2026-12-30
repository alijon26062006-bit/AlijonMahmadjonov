"""Сервер мини-аппа: API, события, страница приложения."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from aiogram import Bot
from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import jobs
from .api import operations, people, revisions, stores
from .config import Settings, settings
from .db import create_pool, migrate, system_tx
from .deps import Limiter
from .errors import ApiError
from .hub import Hub
from .notifier import Notifier

logging.basicConfig(format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("sia")
log.setLevel(logging.INFO)
FIELD_TEXT = {"first_name": "Имя: только буквы", "last_name": "Фамилия: только буквы", "value": "Неверная сумма", "name": "Укажите название", "currency": "Выберите валюту"}


async def _guard_role(pool) -> None:
    """Под суперпользователем или владельцем таблиц разделение магазинов в базе не работает. Не запускаемся."""
    async with pool.acquire() as c:
        bad = await c.fetchval("""SELECT (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user)
                                  OR EXISTS (SELECT 1 FROM pg_tables WHERE tablename = 'operations' AND tableowner = current_user)""")
    if bad:
        raise SystemExit("SIA_DATABASE_URL должен вести под ролью sia_app, а не под администратором базы")


def create_app(cfg: Settings | None = None, *, bot=None, vision=None, cloud=None, snap=None) -> FastAPI:
    cfg = cfg or settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        st = app.state
        if cfg.admin_database_url:
            for m in await migrate(cfg.admin_database_url):
                log.info("применена миграция %s", m)
        st.pool = await create_pool(cfg.database_url, cfg.db_pool)
        await _guard_role(st.pool)
        # бывший владелец сети (убрали из SIA_OWNER_IDS) не остаётся владельцем в магазинах, куда входил
        async with system_tx(st.pool) as c:
            await c.execute("UPDATE memberships SET status = 'removed', changed_at = now() WHERE role = 'OWNER' AND invited_by IS NULL AND status = 'active' AND NOT user_id = ANY($1::bigint[])", list(cfg.owner_ids))
        st.bot = bot or Bot(cfg.bot_token)
        st.notifier = Notifier(st.bot, cfg.app_url)
        st.limiter, st.cloud_used = Limiter(), {}
        st.vision, st.cloud = vision, cloud
        # с ключом цены читает Claude: свои модели не загружаются и сервер не нагружают
        if st.vision is None and cfg.server_vision and not cfg.anthropic_api_key:
            if (cfg.models_dir / "server_rec.onnx").exists():
                from .vision.reader import ServerVision
                st.vision = await asyncio.to_thread(ServerVision, cfg.models_dir, cfg.vision_threads)
            else:
                log.error("нет моделей в %s: запустите models/fetch.sh. Проверка на сервере выключена", cfg.models_dir)
        st.snap, st.snap_used = snap, {}
        if st.snap is None and cfg.anthropic_api_key:
            from .vision.snap import SnapReader
            st.snap = SnapReader(cfg.anthropic_api_key, cfg.snap_model, second=cfg.snap_second_model)
            st.warm = asyncio.create_task(st.snap.warm())
        if st.cloud is None and cfg.anthropic_api_key:
            from .vision.cloud import CloudReader
            st.cloud = CloudReader(cfg.anthropic_api_key, cfg.vision_model)
        if not cfg.bot_username:
            try:
                cfg.bot_username = (await st.bot.get_me()).username
            except Exception as e:
                log.warning("не удалось узнать имя бота: %s", type(e).__name__)
        st.hub, st.checker = Hub(st), jobs.Checker(st)
        st.hub.start()
        tasks = [asyncio.create_task(st.checker.run()), asyncio.create_task(jobs.hourly(st))] if cfg.run_jobs else []
        yield
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await st.hub.stop()
        await st.pool.close()
        await st.bot.session.close()

    app = FastAPI(title="Smart Inventory AI", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg = cfg

    @app.exception_handler(ApiError)
    async def on_api_error(_: Request, e: ApiError):
        return JSONResponse({"code": e.code, "message": e.message}, e.status)

    @app.exception_handler(RequestValidationError)
    async def on_bad_input(_: Request, e: RequestValidationError):
        names = [str(x["loc"][-1]) for x in e.errors()]
        return JSONResponse({"code": "bad_input", "message": next((FIELD_TEXT[n] for n in names if n in FIELD_TEXT), "Проверьте введённые данные"), "fields": names}, 422)

    @app.exception_handler(Exception)
    async def on_crash(_: Request, e: Exception):
        log.exception("ошибка сервера", exc_info=e)
        return JSONResponse({"code": "server", "message": "Ошибка сервера. Повторите ещё раз"}, 500)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        size = request.headers.get("content-length", "0")
        if not size.isdigit() or int(size) > 11_000_000:
            return JSONResponse({"code": "too_big", "message": "Слишком большой запрос"}, 413)
        r = await call_next(request)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            r.headers.setdefault("Cache-Control", "no-store")
        else:
            r.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' 'wasm-unsafe-eval' blob:; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' blob: data:; object-src 'none'; base-uri 'none'; "
                "frame-ancestors https://web.telegram.org https://*.telegram.org")
            r.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
            # с этими заголовками браузер разрешает распознавание в несколько потоков
            r.headers["Cross-Origin-Opener-Policy"] = "same-origin"
            r.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
            r.headers["Cross-Origin-Resource-Policy"] = "same-origin"
            p = request.url.path
            r.headers["Cache-Control"] = "public, max-age=31536000, immutable" if p.startswith("/assets/") else "public, max-age=86400" if p.startswith("/models/") else "no-cache"
        return r

    for mod in (people, stores, operations, revisions):
        app.include_router(mod.router, prefix="/api")

    @app.get("/api/health")
    async def health(request: Request):
        async with request.app.state.pool.acquire() as c:
            await c.fetchval("SELECT 1")
        return {"ok": True, "vision": bool(request.app.state.vision), "cloud": bool(request.app.state.snap)}

    @app.websocket("/api/ws")
    async def ws(sock: WebSocket):
        await sock.app.state.hub.serve(sock)

    if (cfg.models_dir / "client").exists():
        app.mount("/models", StaticFiles(directory=cfg.models_dir / "client"), name="models")
    if (cfg.web_dir / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=cfg.web_dir / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def page(path: str):
            if path.startswith("api/"):
                return JSONResponse({"code": "not_found", "message": "Не найдено"}, 404)
            return FileResponse(cfg.web_dir / "index.html")
    return app
