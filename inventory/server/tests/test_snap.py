import io
from decimal import Decimal
from types import SimpleNamespace as N

import anthropic
import httpx2 as httpx_sdk
import pytest
from conftest import op, send
from PIL import Image

from app.vision.snap import SnapError, SnapReader, parse


def shot(size=(600, 400)):
    b = io.BytesIO()
    Image.effect_noise(size, 60).convert("RGB").save(b, "JPEG")
    return b.getvalue()


class Claude:
    """Вместо сети: отвечает заданным текстом или ошибкой и запоминает запрос."""

    def __init__(self, *say, stop="end_turn"):
        self.say, self.stop, self.asked, self.messages = list(say), stop, [], self

    async def create(self, **k):
        self.asked.append(k)
        x = self.say.pop(0)
        if isinstance(x, Exception):
            raise x
        return N(stop_reason=self.stop, content=[N(type="text", text=x)])


def test_parse():
    for text, want in {"3000": (Decimal(3000), None, True, "", False), "3 000 KZT": (Decimal(3000), "KZT", True, "", False), "199.90 RUB": (Decimal("199.90"), "RUB", True, "", False), "3000?": (Decimal(3000), None, False, "", False),
                       "450 KZT?": (Decimal(450), "KZT", False, "", False), "?": (None, None, False, "", True), "-": (None, None, False, "", False), "": (None, None, False, "", False), "Цена 300": (None, None, False, "", False), "300 и 400": (None, None, False, "", False), "300 KZT | Соль  мелкая": (Decimal(300), "KZT", True, "Соль мелкая", False), "0": (None, None, False, "", False), "-300": (None, None, False, "", False)}.items():
        assert parse(text) == want, text


def failure(cls, status):
    r = httpx_sdk.Response(status, request=httpx_sdk.Request("POST", "http://x"))
    return cls("нет", response=r, body=None)


async def test_errors():
    for e, code in ((failure(anthropic.AuthenticationError, 401), "key"), (failure(anthropic.BadRequestError, 400), "key"), (failure(anthropic.RateLimitError, 429), "busy"),
                    (failure(anthropic.InternalServerError, 529), "busy"), (anthropic.APIConnectionError(request=httpx_sdk.Request("POST", "http://x")), "offline")):
        with pytest.raises(SnapError) as got:
            await SnapReader("k", "m", Claude(e)).read(b"x")
        assert got.value.code == code
    assert await SnapReader("k", "m", Claude("300", stop="refusal")).read(b"x") == (None, None, False, "", False)


async def test_snap(world):
    boss, sid = await world.store()
    rid = await world.revision(boss, sid)
    ali, other = await world.join(boss, sid, 3001), await world.person(4001)
    key = "7a1f6b52-6f0e-4b53-9a43-0a3f1d1f0001"
    url = f"/stores/{sid}/snap?key={key}"
    await ali("POST", url, code=503, content=shot())                       # ключа нет
    assert (await boss("GET", f"/stores/{sid}/dashboard"))["snap"] is False
    claude = Claude("300 KZT | Соль", "500?", failure(anthropic.AuthenticationError, 401))
    world.app.state.snap = SnapReader("k", "m", claude)
    assert (await boss("GET", f"/stores/{sid}/dashboard"))["snap"] is True
    await other("POST", url, code=404, content=shot())                     # чужой магазин
    await ali("POST", url, code=422, content=b"text" * 400)
    assert await ali("POST", url, content=shot()) == {"value": "300.00", "currency": "KZT", "sure": True, "name": "Соль", "torn": False}
    assert claude.asked[0]["messages"][0]["content"][0]["type"] == "image"
    assert not [p for p in world.app.state.cfg.photos_dir.rglob("*") if p.is_file()]          # снимок не сохранён

    async def unread():
        return {x["item_after"] for x in await boss("GET", f"/stores/{sid}/checks?status=unreadable")}
    r = await send(ali, sid, {**op(rid, value=300, client_key=key), "photo": None})
    assert r[0]["status"] == "ok" and await unread() == set()              # сервер сам прочитал эту цену
    await send(ali, sid, {**op(rid, value=999), "photo": None})            # а эту нет: её увидит руководитель
    assert await unread() == {"999.00"}
    assert (await ali("POST", url, content=shot()))["sure"] is False
    assert (await ali("POST", url, code=503, content=shot()))["code"] == "snap_key"


async def test_second_model():
    async def go(*say):
        c = Claude(*say)
        return (await SnapReader("k", "fast", c, second="strong").read(b"x"))[:3], [a["model"] for a in c.asked]
    assert await go("300") == ((Decimal(300), None, True), ["fast"])
    assert await go("-") == ((None, None, False), ["fast"])
    assert await go("300?", "800") == ((Decimal(800), None, True), ["fast", "strong"])
    assert await go("?", "450 KZT") == ((Decimal(450), "KZT", True), ["fast", "strong"])
    assert await go("300?", failure(anthropic.RateLimitError, 429)) == ((Decimal(300), None, False), ["fast", "strong"])
