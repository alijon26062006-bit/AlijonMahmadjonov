"""Экран «🔑 API для сайта» в боте продавца и строка API в админке."""

from __future__ import annotations

import pytest
from aiogram.methods import SendMessage
from aiohttp import web
from aiohttp.test_utils import TestServer

from dcpay_server import db
from dcpay_server.texts import plain
from test_dcpay_bot import ADMIN, SELLER, build_env, onboard


@pytest.fixture
def env(tmp_path):
    yield from build_env(tmp_path)


@pytest.fixture
async def site():
    got = []
    state = {"status": 200}

    async def hook(request):
        got.append(await request.read())
        return web.Response(status=state["status"])

    app = web.Application()
    app.router.add_post("/hook", hook)
    server = TestServer(app)
    await server.start_server()
    yield {"url": str(server.make_url("/hook")), "got": got, "state": state}
    await server.close()


def buttons(markup):
    return [b for row in markup.inline_keyboard for b in row]


async def test_api_screen_from_settings(env):
    await onboard(env)
    await env.say(SELLER, "⚙️ Настройки")
    assert any(b.callback_data == "api:show" for b in buttons(env.rec.last_markup(SELLER)))
    await env.press(SELLER, "api:show")
    text = env.rec.last(SELLER)
    assert "Подключить сайт / бот" in text and "ещё нет" in text
    assert "https://pay.example.tj/docs" in text
    docs = [b for b in buttons(env.rec.last_markup(SELLER)) if b.url]
    assert docs and docs[0].url == "https://pay.example.tj/docs"


async def test_create_key_shown_once_with_copy_button(env):
    await onboard(env)
    await env.say(SELLER, "/api")
    await env.press(SELLER, "api:new!")
    msg = next(m for m in env.rec.of(SendMessage, SELLER) if "Ваш ключ API" in m.text)
    key = plain(msg.text).split("\n\n")[1]
    assert key.startswith("dcp_") and f"<code>{key}</code>" in msg.text      # копируется нажатием
    assert msg.reply_markup.inline_keyboard[0][0].copy_text.text == key
    assert db.key_owner(env.conn, key)["id"] == SELLER
    assert key[:8] in env.rec.last(SELLER) and key not in env.rec.last(SELLER)

    await env.press(SELLER, "api:new")                       # новый ключ — с подтверждением
    assert "перестанет работать" in env.rec.last(SELLER)
    await env.press(SELLER, "api:new!")
    assert db.key_owner(env.conn, key) is None

    await env.press(SELLER, "api:off")
    await env.press(SELLER, "api:off!")
    assert db.active_api_key(env.conn, SELLER) is None
    assert "ещё нет" in env.rec.last(SELLER)


async def test_webhook_address_test_and_secret(env, site):
    await onboard(env)
    await env.say(SELLER, "/api")
    await env.press(SELLER, "api:hook")
    await env.say(SELLER, "ftp://nope")
    assert "https://" in env.rec.last(SELLER)
    await env.say(SELLER, site["url"])
    assert site["url"] in env.rec.last(SELLER)
    assert db.get_merchant(env.conn, SELLER)["webhook_url"] == site["url"]

    await env.press(SELLER, "api:test")
    assert "Сайт принял уведомление" in "\n".join(env.rec.texts_to(SELLER))
    assert b'"type":"ping"' in site["got"][0]

    site["state"]["status"] = 500
    await env.press(SELLER, "api:test")
    assert any("не принял" in t and "HTTP 500" in t for t in env.rec.texts_to(SELLER))

    await env.press(SELLER, "api:secret")
    secret = db.get_merchant(env.conn, SELLER)["webhook_secret"]
    assert secret in env.rec.last(SELLER)

    await env.press(SELLER, "api:hook")
    await env.say(SELLER, "-")
    assert db.get_merchant(env.conn, SELLER)["webhook_url"] is None
    await env.hooks.close()


async def test_trouble_message_goes_to_seller(env):
    await onboard(env)
    await env.hooks.on_trouble(SELLER, "https://shop.tj/hook", "HTTP 500")
    assert "не принимает уведомления" in env.rec.last(SELLER)


async def test_api_screen_in_tajik(env):
    await onboard(env, lang="tg")
    await env.say(SELLER, "/api")
    assert "Пайвасти сайт / бот" in env.rec.last(SELLER)


async def test_admin_sees_api_line(env):
    await onboard(env)
    db.create_api_key(env.conn, SELLER)
    await env.press(ADMIN, f"adm:m:{SELLER}")
    assert "🔑 API: ключ dcp_" in env.rec.last(ADMIN)
    await env.press(ADMIN, "adm:sv")
    assert "https://pay.example.tj/api/v1" in env.rec.last(ADMIN)
    assert "магазинов с ключом: 1" in env.rec.last(ADMIN)
