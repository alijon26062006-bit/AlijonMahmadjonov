"""Настоящий сервер с чистой базой для проверки в браузере. Вместо Telegram: бот, который складывает сообщения в список.

python serve.py <порт>   (нужен PostgreSQL, адрес в SIA_TEST_ADMIN_URL)
"""
import asyncio
import re
import sys
import uuid
from pathlib import Path

import asyncpg
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "server/tests")]
from conftest import ADMIN, TOKEN, FakeBot, init_data  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


async def main(port: int):
    name = "sia_e2e_" + uuid.uuid4().hex[:8]
    c = await asyncpg.connect(ADMIN)
    await c.execute(f"CREATE DATABASE {name}")
    host, tmp = ADMIN.split("@")[1].rsplit("/", 1)[0], Path(sys.argv[2])
    cfg = Settings(_env_file=None, bot_token=TOKEN, bot_username="testbot", app_url=f"http://localhost:{port}", owner_ids="1000",
                   database_url=f"postgresql://sia_app:app@{host}/{name}", admin_database_url=ADMIN.rsplit("/", 1)[0] + "/" + name,
                   photos_dir=tmp / "photos", server_vision="novision" not in sys.argv)
    bot = FakeBot()
    app = create_app(cfg, bot=bot)

    if "snap" in sys.argv:                           # вместо Claude читает своя модель сервера: в сеть стенд не ходит
        from app.vision.reader import ServerVision
        from app.vision.snap import SnapReader
        eyes = ServerVision(cfg.models_dir, 2)

        class Snap(SnapReader):
            async def warm(self): ...
            async def read(self, jpeg):
                r = await asyncio.to_thread(eyes.read, jpeg)
                name = " ".join([w for w in re.findall(r"[А-Яа-яё]{4,}", r.text) if w.lower() not in ("цена", "тенге")][:3])
                print("snap", len(jpeg), r.value, r.level, name, flush=True)
                return r.value, r.currency, r.level != "low", name, False
        app = create_app(cfg, bot=bot, snap=Snap("x", "test", client=object()))

    @app.get("/test/init/{uid}")                     # только в этом стенде: в самом сервере такого адреса нет
    async def init(uid: int, start: str = ""):
        return {"init": init_data(uid, "Тест", start or None)}

    @app.get("/test/bot")
    async def told():
        return {"messages": bot.messages, "files": [f[1] for f in bot.files]}
    app.router.routes.insert(0, app.router.routes.pop())
    app.router.routes.insert(0, app.router.routes.pop())
    try:
        await uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")).serve()
    finally:
        await c.execute(f"DROP DATABASE {name} WITH (FORCE)")
        await c.close()


asyncio.run(main(int(sys.argv[1])))
