from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


def test_serves_website_with_headers(engine, tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<!doctype html><title>shop</title>", encoding="utf-8")
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "a.webp").write_bytes(b"RIFF")
    monkeypatch.setattr(get_settings(), "frontend_dir", str(tmp_path))
    with TestClient(create_app()) as c:
        r = c.get("/")
        assert r.status_code == 200 and "shop" in r.text
        assert r.headers["cache-control"] == "no-cache" and r.headers["x-frame-options"] == "DENY"
        assert c.get("/img/a.webp").headers["cache-control"].startswith("public")
        h = c.get("/api/health")
        assert h.json() == {"ok": True} and h.headers["cache-control"] == "no-store"
        assert c.get("/api/nope").status_code == 404  # API 404s are not swallowed by the website
        assert c.get("/docs").status_code == 404  # docs page not installed in this folder
    (tmp_path / "docs.html").write_text("<!doctype html><title>docs</title>", encoding="utf-8")
    with TestClient(create_app()) as c:
        r = c.get("/docs")
        assert r.status_code == 200 and "docs" in r.text and r.headers["cache-control"] == "no-cache"


def test_no_website_folder_means_api_only(engine, monkeypatch):
    monkeypatch.setattr(get_settings(), "frontend_dir", "")
    with TestClient(create_app()) as c:
        assert c.get("/").status_code == 404
        assert c.get("/api/health").status_code == 200


def test_pages_are_compressed_and_revalidated_pictures_are_not(engine, tmp_path, monkeypatch):
    page = "<!doctype html><title>shop</title>" + "<p>DonatHub</p>" * 2000
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "a.webp").write_bytes(b"RIFF" + b"\0" * 5000)
    monkeypatch.setattr(get_settings(), "frontend_dir", str(tmp_path))
    with TestClient(create_app()) as c:
        r = c.get("/", headers={"Accept-Encoding": "gzip"})
        assert r.headers["content-encoding"] == "gzip" and r.text == page
        assert r.num_bytes_downloaded < len(page) // 5
        again = c.get("/", headers={"Accept-Encoding": "gzip", "If-None-Match": r.headers["etag"]})
        assert again.status_code == 304  # the browser keeps its copy until the page changes
        img = c.get("/img/a.webp", headers={"Accept-Encoding": "gzip"})
        assert "content-encoding" not in img.headers and img.headers["cache-control"].startswith("public")
        assert c.get("/", headers={"Accept-Encoding": "identity"}).headers.get("content-encoding") is None
