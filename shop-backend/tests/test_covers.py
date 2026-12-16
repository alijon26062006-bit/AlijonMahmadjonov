"""Product covers: taken from the supplier's catalogue, shrunk and served from our own address."""
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image

from app.config import get_settings
from app.supplier import SupplierClient, SupplierError
from tests.conftest import API_KEY, SUPPLIER


def png(w=900, h=900) -> bytes:
    out = BytesIO()
    Image.new("RGBA", (w, h), (120, 80, 255, 255)).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def covers_dir():
    d = Path(get_settings().upload_dir) / "covers"
    for f in d.glob("*"):
        f.unlink()
    yield d
    for f in d.glob("*"):
        f.unlink()


def topups(mock, url):
    mock.get("/topups").respond(json={"ok": True, "kind": "topup", "items": [
        {"category_id": "pubg auto", "name": "PUBG", "imageurl": url},
        {"category_id": "noimg", "name": "No image"}], "meta": {"has_more": False}})


def test_cover_is_shrunk_cached_and_served_from_our_address(client, mock, covers_dir):
    # the supplier gives an absolute URL on another host of theirs: we always fetch the same path from the API host
    topups(mock, "https://reseller.example/api/v2/media/game-key-covers/abc.png")
    media = mock.get("/media/game-key-covers/abc.png").respond(200, content=png(), headers={"content-type": "image/png"})
    lst = client.get("/api/catalog/topups").json()["items"]
    assert lst[0]["image"] == "/api/catalog/img/topup/pubg%20auto" and lst[1]["image"] is None
    r = client.get(lst[0]["image"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert "max-age" in r.headers["cache-control"]
    with Image.open(BytesIO(r.content)) as im:
        assert im.format == "WEBP" and max(im.size) <= 480
    assert media.calls.last.request.url.host == "supplier.test"
    assert client.get(lst[0]["image"]).status_code == 200
    assert media.call_count == 1  # second time from the disk cache
    assert len(list(covers_dir.glob("*.webp"))) == 1


def test_cover_404s(client, mock, covers_dir):
    topups(mock, "https://reseller.example/api/v2/media/x.png")
    mock.get("/media/x.png").respond(200, content=b"<html>not a picture</html>", headers={"content-type": "image/png"})
    assert client.get("/api/catalog/img/topup/noimg").status_code == 404  # item without a cover
    assert client.get("/api/catalog/img/topup/missing").status_code == 404  # not in the catalogue
    assert client.get("/api/catalog/img/other/pubg%20auto").status_code == 404  # unknown kind
    assert client.get("/api/catalog/img/topup/pubg%20auto").status_code == 404  # broken file
    assert not list(covers_dir.glob("*"))


def test_cover_only_from_media_path(client, mock, covers_dir):
    topups(mock, "https://evil.example/steal?x=1")
    assert client.get("/api/catalog/img/topup/pubg%20auto").status_code == 404


def media_client(handler):
    c = SupplierClient(SUPPLIER, API_KEY)
    c._client = httpx.Client(base_url=SUPPLIER + "/api/v2", transport=httpx.MockTransport(handler),
                             headers={"X-API-Key": API_KEY})
    return c


def test_fetch_media_rules():
    seen = []

    def handler(req):
        seen.append(str(req.url))
        if req.url.path.endswith("svg.png"):
            return httpx.Response(200, content=b"<svg/>", headers={"content-type": "image/svg+xml"})
        if req.url.path.endswith("big.png"):
            return httpx.Response(200, content=b"x" * 5000, headers={"content-type": "image/png"})
        if req.url.path.endswith("html.png"):
            return httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"})
        return httpx.Response(200, content=b"img", headers={"content-type": "image/png"})

    c = media_client(handler)
    assert c.fetch_media("https://other.host/api/v2/media/a.png?t=1") == (b"img", "image/png")
    assert seen[-1] == SUPPLIER + "/api/v2/media/a.png"  # same path, our supplier host, no query
    assert c.fetch_media("/api/v2/media/b.png")[0] == b"img"
    for bad in ("https://x/api/v2/orders", "https://x/api/v2/media/../balance", "file:///etc/passwd",
                "/api/v2/media/svg.png", "/api/v2/media/html.png"):
        with pytest.raises(SupplierError):
            c.fetch_media(bad)
    with pytest.raises(SupplierError):
        c.fetch_media("/api/v2/media/big.png", max_bytes=1000)
