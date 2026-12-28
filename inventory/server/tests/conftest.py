"""Тесты идут на настоящем PostgreSQL: SIA_TEST_ADMIN_URL указывает на роль, которая может создавать базы."""
import asyncio
import base64
import json
import os
import sys
import time
import uuid
from pathlib import Path

import asyncpg
import httpx
import pytest
import pytest_asyncio

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.telegram_auth import sign  # noqa: E402

ADMIN = os.environ.get("SIA_TEST_ADMIN_URL", "postgresql://postgres@127.0.0.1:55432/postgres")
TOKEN = "123456:TEST-token"
BOSS = 1000


def jpeg(w=64, h=48):
    import cv2
    import numpy as np
    return cv2.imencode(".jpg", np.full((h, w, 3), 200, np.uint8))[1].tobytes()


PHOTO = base64.b64encode(jpeg()).decode()


class FakeBot:
    def __init__(self):
        self.messages, self.files = [], []

        class S:
            async def close(self): ...
        self.session = S()

    async def send_message(self, uid, text, **k):
        self.messages.append((uid, text))

    async def send_document(self, uid, doc, **k):
        self.files.append((uid, doc.filename, doc.data))


def init_data(uid, first="Имя", start=None, age=0, token=TOKEN):
    f = {"user": json.dumps({"id": uid, "first_name": first}), "auth_date": str(int(time.time()) - age), "query_id": "q"}
    if start:
        f["start_param"] = start
    return sign(f, token)


class Api:
    """Клиент от имени одного человека."""
    def __init__(self, http, uid):
        self.http, self.uid, self.h = http, uid, {"Authorization": "tma " + init_data(uid)}

    async def __call__(self, method, path, code=200, **k):
        r = await self.http.request(method, "/api" + path, headers=self.h, **k)
        assert r.status_code == code, f"{method} {path}: {r.status_code} {r.text}"
        return r.json() if r.headers["content-type"].startswith("application/json") else r


class World:
    def __init__(self, app, http, bot):
        self.app, self.http, self.bot = app, http, bot

    async def person(self, uid, first="Иван", last="Иванов"):
        a = Api(self.http, uid)
        await a("PUT", "/me", json={"first_name": first, "last_name": last})
        return a

    async def store(self, currency="KZT", name="Центральный"):
        boss = await self.person(BOSS, "Алиджон", "Махмаджонов")
        s = await boss("POST", "/stores", json={"name": name, "currency": currency})
        return boss, s["id"]

    async def join(self, boss, sid, uid, role="EMPLOYEE", first="Али", last="Валиев"):
        link = (await boss("POST", f"/stores/{sid}/invites", json={"role": role}))["link"]
        a = await self.person(uid, first, last)
        await a("POST", "/invites/accept", json={"start_param": link.split("startapp=")[1]})
        return a

    async def revision(self, boss, sid, year=2027):
        rid = (await boss("POST", f"/stores/{sid}/revisions", json={"year": year}))["id"]
        await boss("POST", f"/stores/{sid}/revisions/{rid}/start")
        return rid


def op(rid, type="SCAN", value=None, currency="KZT", **k):
    d = {"client_key": str(uuid.uuid4()), "revision_id": rid, "type": type, "currency": currency, **k}
    if value is not None:
        d["value"] = str(value)
    if type == "SCAN":
        d.setdefault("method", "auto")
        d.setdefault("photo", PHOTO)
    return d


async def send(a, sid, *ops):
    return (await a("POST", f"/stores/{sid}/operations", json={"operations": list(ops)}))["results"]


@pytest_asyncio.fixture
async def world(tmp_path, request):
    name = "sia_" + uuid.uuid4().hex[:12]
    c = await asyncpg.connect(ADMIN)
    if not await c.fetchval("SELECT 1 FROM pg_roles WHERE rolname = 'sia_app'"):
        await c.execute("CREATE ROLE sia_app LOGIN PASSWORD 'app'")
    await c.execute(f"CREATE DATABASE {name}")
    host = ADMIN.split("@")[1].rsplit("/", 1)[0]
    cfg = Settings(_env_file=None, bot_token=TOKEN, bot_username="testbot", app_url="https://app.test", owner_ids=str(BOSS), database_url=f"postgresql://sia_app:app@{host}/{name}",
                   admin_database_url=ADMIN.rsplit("/", 1)[0] + "/" + name, photos_dir=tmp_path / "photos", models_dir=tmp_path / "none", web_dir=tmp_path / "web",
                   server_vision=False, run_jobs=False)
    bot = FakeBot()
    app = create_app(cfg, bot=bot)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as http:
            yield World(app, http, bot)
    await c.execute(f"DROP DATABASE {name} WITH (FORCE)")
    await c.close()
