#!/usr/bin/env python3
"""
Сохтани PDF аз сарчашмаҳои HTML.

    pip install weasyprint
    python3 build.py

Натиҷа: Claude_Code_AI_Programming_Guide_TJ.pdf (дар ҳамин папка).

Сохтор:
  src/guide.html        — қолаби асосӣ (муқова, мундариҷа, <!-- include: ... -->)
  src/chapters/*.html   — бобҳо (матнро ҳамин ҷо таҳрир кунед)
  src/style.css         — тарҳ ва типографика
  fonts/                — шрифтҳо бо дастгирии пурраи кириллицаи тоҷикӣ
Мундариҷа худкор аз <h1 id> ва <h2 id> сохта мешавад.
"""
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
OUT_HTML = ROOT / "build" / "guide.full.html"
OUT_PDF = ROOT / "Claude_Code_AI_Programming_Guide_TJ.pdf"


def assemble() -> str:
    master = (SRC / "guide.html").read_text(encoding="utf-8")

    def inc(m):
        return (SRC / m.group(1).strip()).read_text(encoding="utf-8")

    body = re.sub(r"<!--\s*include:\s*(.+?)\s*-->", inc, master)
    return body.replace("<!-- TOC -->", build_toc(body))


def strip_tags(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def build_toc(doc: str) -> str:
    items = []
    for m in re.finditer(r'<h([12])([^>]*)\bid="([^"]+)"([^>]*)>(.*?)</h\1>', doc, re.S):
        level, attrs, hid, attrs2, inner = m.groups()
        if "data-notoc" in attrs + attrs2:
            continue
        label = re.search(r'data-toc="([^"]+)"', attrs + attrs2)
        text = label.group(1) if label else strip_tags(inner)
        num = re.search(r'data-n="([^"]+)"', attrs + attrs2)
        items.append((int(level), hid, text, num.group(1) if num else ""))

    out, open_sub = ['<ol>'], False
    for level, hid, text, num in items:
        if level == 1:
            if open_sub:
                out.append("</ol></li>")
                open_sub = False
            elif len(out) > 1:
                out.append("</li>")
            n = f'<span class="n">{num}</span>' if num else '<span class="n">·</span>'
            out.append(f'<li class="part"><a href="#{hid}">{n}<span class="t">{text}</span></a>')
        else:
            if not open_sub:
                out.append('<ol class="sub">')
                open_sub = True
            out.append(f'<li class="sub"><a href="#{hid}"><span class="t">{text}</span></a></li>')
    out.append("</ol></li>" if open_sub else "</li>")
    out.append("</ol>")
    return "\n".join(out)


def main() -> int:
    from weasyprint import HTML

    doc = assemble()
    OUT_HTML.parent.mkdir(exist_ok=True)
    OUT_HTML.write_text(doc, encoding="utf-8")
    HTML(string=doc, base_url=str(SRC) + "/").write_pdf(OUT_PDF)
    print(f"OK: {OUT_PDF}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
