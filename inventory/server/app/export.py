"""Отчёты по ревизии: Excel, PDF, CSV."""

from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import io
import json
import re
import time
from pathlib import Path
from zoneinfo import ZoneInfo

from .deps import full_name
from .ledger import CONTROL

FONT_DIRS = [Path(__file__).parent / "fonts", Path("/usr/share/fonts/truetype/dejavu")]
MIME = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf", "csv": "text/csv; charset=utf-8"}
CURRENCY = {"KZT": ("₸", "тенге"), "RUB": ("₽", "рубли")}
TYPES = {"SCAN": "Скан", "ADD": "Добавлено вручную", "SUBTRACT": "Вычтено вручную", "CORRECTION": "Исправление", "VOID": "Отмена", "SKIP": "Пропуск"}
STATUS = {"draft": "Не началась", "active": "Идёт", "paused": "На паузе", "finished": "Завершена"}


async def collect(c, store, rid: int) -> dict | None:
    rev = await c.fetchrow("SELECT * FROM revisions WHERE id = $1", rid)
    if not rev:
        return None
    users = await c.fetch("""SELECT r.*, u.first_name, u.last_name, u.username, u.id FROM revision_users r JOIN users u ON u.id = r.user_id
                             WHERE revision_id = $1 ORDER BY total DESC""", rid)
    ops = await c.fetch("""SELECT o.*, u.first_name, u.last_name, u.username, u.id AS uid FROM operations o JOIN users u ON u.id = o.user_id
                           WHERE revision_id = $1 ORDER BY o.id""", rid)
    return {"store": dict(store), "rev": dict(rev), "users": [{**dict(u), "name": full_name(u)} for u in users],
            "ops": [{**dict(o), "owner": full_name({**dict(o), "id": o["uid"]})} for o in ops], "tz": ZoneInfo(store["timezone"])}


def file_name(d: dict, fmt: str) -> str:
    store = re.sub(r"[^\w\- ]+", "", d["store"]["name"]).strip() or "магазин"
    return f"Ревизия {d['rev']['year']} {store}.{fmt}"


def _t(d, v) -> str:
    return v.astimezone(d["tz"]).strftime("%d.%m.%Y %H:%M") if v else "нет"


def _money(v) -> str:
    s = f"{v:,.2f}".replace(",", " ")
    return s[:-3] if s.endswith(".00") else s


def _safe(v):
    """Имя вида «=1+1» не должно стать формулой в Excel."""
    if not isinstance(v, str):
        return v
    v = CONTROL.sub(" ", v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def summary(d: dict) -> list[tuple[str, object]]:
    r, s = d["rev"], d["store"]
    sign, word = CURRENCY[r["currency"]]
    return [("Магазин", s["name"] + (f", {s['city']}" if s["city"] else "")), ("Ревизия", f"{r['title']} ({r['year']})"), ("Состояние", STATUS[r["status"]]),
            ("Валюта", f"{word} ({sign})"), ("Начало", _t(d, r["started_at"])), ("Завершение", _t(d, r["finished_at"])),
            ("Итоговая сумма", f"{_money(r['total'])} {sign}"), ("Ценников", r["tags"]), ("Сомнительных распознаваний", r["doubtful"]),
            ("Исправлений", r["corrections"]), ("Пропусков", r["skips"]), ("Отпечаток журнала", r["journal_hash"] or "появится после завершения")]


def fixes(d: dict) -> list[dict]:
    return [o for o in d["ops"] if o["type"] in ("ADD", "SUBTRACT", "CORRECTION", "VOID")]


OP_HEAD = ["№", "Дата и время", "Операция", "Сумма", "Было", "Стало", "Итог до", "Итог после", "На счёт", "Кто сделал", "Telegram ID", "Причина", "Запись №", "Как принято", "Уверенность AI"]
METHOD = {"auto": "автоматически", "confirmed": "подтвердил сотрудник", "edited": "исправил сотрудник", "manual": "вручную"}


def op_row(d, o) -> list:
    return [o["id"], _t(d, o["created_at"]), TYPES[o["type"]], o["amount"], o["item_before"], o["item_after"], o["total_before"], o["total_after"],
            _safe(o["owner"]), _safe(o["actor_name"]), str(o["actor_id"]), _safe(o["reason"]), o["target_id"],
            METHOD[o["method"]] if o["type"] == "SCAN" else "", round(o["confidence"], 2) if o["confidence"] is not None else None]


def xlsx(d: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    fmt = "#,##0.00"
    wb = Workbook()

    def table(ws, head, rows, widths, money_cols=()):
        ws.append(head)
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1B3A5C")
            c.alignment = Alignment(wrap_text=True, vertical="center")
        for n, r in enumerate(rows, 2):                    # ws.max_row на каждой строке делал выгрузку квадратичной
            ws.append(r)
            for i in money_cols:
                ws.cell(n, i).number_format = fmt
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
    ws = wb.active
    ws.title = "Итог"
    for k, v in summary(d):
        ws.append([k, _safe(v)])
        ws.cell(ws.max_row, 1).font = Font(bold=True)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 30, 60
    ws = wb.create_sheet("Сотрудники")
    table(ws, ["Сотрудник", "Telegram ID", "Сумма", "Ценников", "Сомнительных", "Исправлений", "Пропусков"],
          [[_safe(u["name"]), str(u["user_id"]), u["total"], u["tags"], u["doubtful"], u["corrections"], u["skips"]] for u in d["users"]], [30, 16, 18, 12, 15, 14, 12], (3,))
    ws.append(["Всего", "", d["rev"]["total"], d["rev"]["tags"], d["rev"]["doubtful"], d["rev"]["corrections"], d["rev"]["skips"]])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    ws.cell(ws.max_row, 3).number_format = fmt
    w = [9, 17, 20, 15, 15, 15, 17, 17, 24, 24, 15, 36, 10, 22, 12]
    for title, rows in (("Корректировки", fixes(d)), ("Журнал", d["ops"])):
        ws = wb.create_sheet(title)
        table(ws, OP_HEAD, [op_row(d, o) for o in rows], w, (4, 5, 6, 7, 8))
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def csv_file(d: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    for k, v in summary(d):
        w.writerow([k, _safe(v)])
    w.writerow([])
    w.writerow(["Сотрудник", "Telegram ID", "Сумма", "Ценников", "Сомнительных", "Исправлений", "Пропусков"])
    for u in d["users"]:
        w.writerow([_safe(u["name"]), u["user_id"], u["total"], u["tags"], u["doubtful"], u["corrections"], u["skips"]])
    w.writerow([])
    w.writerow(OP_HEAD)
    for o in d["ops"]:
        w.writerow(["" if x is None else x for x in op_row(d, o)])
    return b"\xef\xbb\xbf" + buf.getvalue().encode()          # метка UTF-8, иначе Excel покажет кракозябры


def pdf(d: dict) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    for name, f in (("DV", "DejaVuSans.ttf"), ("DVB", "DejaVuSans-Bold.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, next(p / f for p in FONT_DIRS if (p / f).exists())))
    base = ParagraphStyle("b", fontName="DV", fontSize=8, leading=10.5)
    p = lambda s, **k: Paragraph(escape(str(s)), ParagraphStyle("x", parent=base, **k))
    sign = CURRENCY[d["rev"]["currency"]][0]
    ink = colors.HexColor("#1B3A5C")

    def table(head, rows, widths):
        t = Table([[p(h, fontName="DVB", textColor=colors.white) for h in head]] + [[p(x) for x in r] for r in rows], colWidths=[w * mm for w in widths], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), ink), ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#C9D3DE")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t
    h = lambda s: p(s, fontName="DVB", fontSize=11, leading=15, textColor=ink, spaceBefore=10, spaceAfter=5)
    info = Table([[p(k, fontName="DVB"), p(v)] for k, v in summary(d)], colWidths=[62 * mm, 118 * mm])
    el = [p(d["rev"]["title"], fontName="DVB", fontSize=17, leading=22, textColor=ink), Spacer(1, 6), info, h("Сотрудники"),
          table(["Сотрудник", f"Сумма, {sign}", "Ценников", "Сомнит.", "Исправл.", "Пропуски"],
                [[u["name"], _money(u["total"]), u["tags"], u["doubtful"], u["corrections"], u["skips"]] for u in d["users"]], [62, 38, 20, 20, 20, 20]), h("История корректировок")]
    fx = fixes(d)
    cut = fx[-1500:]
    if len(cut) < len(fx):
        el.append(p(f"Показаны последние {len(cut)} из {len(fx)}. Полный журнал в Excel."))
    el.append(table(["№", "Когда", "Операция", f"Сумма, {sign}", "Было → стало", "Кто", "Причина"],
                    [[o["id"], _t(d, o["created_at"]), TYPES[o["type"]], _money(o["amount"]),
                      f"{_money(o['item_before'])} → {_money(o['item_after'])}" if o["item_before"] is not None else "", o["actor_name"], o["reason"]] for o in cut],
                    [13, 25, 27, 26, 32, 28, 29]) if fx else p("Корректировок не было."))
    buf = io.BytesIO()

    def foot(cv, doc):
        cv.setFont("DV", 7); cv.setFillColor(colors.grey)
        cv.drawString(15 * mm, 8 * mm, d["store"]["name"][:70]); cv.drawRightString(195 * mm, 8 * mm, f"стр. {doc.page}")
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
                      title=d["rev"]["title"]).build(el, onFirstPage=foot, onLaterPages=foot)
    return buf.getvalue()


RENDER = {"xlsx": xlsx, "pdf": pdf, "csv": csv_file}


# ── короткие ссылки на скачивание ──────────────────────────────────────────

def _sig(secret: str, body: str) -> str:
    return hmac.new(hashlib.sha256(b"export:" + secret.encode()).digest(), body.encode(), hashlib.sha256).hexdigest()[:40]


def make_token(secret: str, store: int, rev: int, fmt: str, user: int, ttl: int = 300) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"s": store, "r": rev, "f": fmt, "u": user, "e": int(time.time()) + ttl}).encode()).decode().rstrip("=")
    return f"{body}.{_sig(secret, body)}"


def read_token(secret: str, token: str) -> dict | None:
    body, _, sig = token.partition(".")
    if not hmac.compare_digest(_sig(secret, body).encode(), sig.encode()):
        return None
    d = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    return d if d["e"] > time.time() else None
