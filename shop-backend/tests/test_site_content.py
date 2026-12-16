"""The public pages must stay truthful: our brand, no plans/trials, no supplier name, the disclaimer."""
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "shop-demo" / "src"
PAGES = ["index.src.html", "admin.src.html", "docs.src.html"]


@pytest.mark.parametrize("name", PAGES)
def test_no_old_brand_or_forbidden_words(name):
    t = (SRC / name).read_text(encoding="utf-8")
    low = t.lower()
    for bad in ("gemora", "официальн", "fazer", "fzr", "funpay"):
        assert bad not in low, f"{name}: «{bad}»"
    assert "DonatHub" in t


def test_landing_has_no_plans_and_no_dead_links():
    t = (SRC / "index.src.html").read_text(encoding="utf-8")
    main = t[t.index('<main id="main">'):t.index("</main>", t.index('<main id="main">'))]
    footer = t[t.index('<footer class="footer"'):t.index("</footer>", t.index('<footer class="footer"'))]
    for bad in ("Bronze", "Silver", "Gold", "пробн", "data-plan", "10 000", "99.9", "Отзыв"):
        assert bad not in main + footer, bad
    # the only placeholder on the landing is the docs button, which points to /docs on the real site
    soon = re.findall(r"<[^>]*data-soon[^>]*>", main + footer)
    assert all("data-docs" in s for s in soon), soon
    assert "не связан с правообладателями игр" in footer
    # every in-page link points to a section that exists or to a page of the app
    routes = {"login", "signup", "app", "orders", "tx", "steam", "gifts", "telegram", "keys", "manual", "cards",
              "topups", "balance", "stats", "profile", "settings", "support", "top"}
    ids = set(re.findall(r'id="([^"]+)"', t))
    for h in re.findall(r'<a [^>]*href="#([^"]+)"', main + footer):
        assert h in routes or h in ids, h


@pytest.mark.parametrize("name", PAGES)
def test_pages_are_mobile_friendly(name):
    """Without the viewport tag phones draw the page 980 px wide (the desktop layout, tiny text)."""
    head = (SRC / name).read_text(encoding="utf-8")[:600].lower()
    assert head.startswith("<!doctype html>")
    assert '<meta charset="utf-8">' in head
    assert 'name="viewport" content="width=device-width' in head
