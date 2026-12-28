"""Фоновые задачи: сверка фото, годовая ревизия, удаление старых фото."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from . import ledger
from .db import store_tx, system_tx

log = logging.getLogger("sia.jobs")


class Checker:
    """Перечитывает фото принятых ценников. Расхождение увидит руководитель."""

    def __init__(self, st):
        self.st, self.event = st, asyncio.Event()

    def wake(self) -> None:
        self.event.set()

    async def run(self) -> None:
        while True:
            try:
                while await self.step():
                    pass
            except Exception:
                log.exception("сверка фото")
            self.event.clear()
            try:
                await asyncio.wait_for(self.event.wait(), 60)
            except asyncio.TimeoutError:
                pass

    async def step(self) -> bool:
        async with system_tx(self.st.pool) as c:
            job = await c.fetchrow("""SELECT k.operation_id, k.store_id, k.photo, o.item_after, o.revision_id, v.currency FROM operation_checks k
                                      JOIN operations o ON o.id = k.operation_id JOIN revisions v ON v.id = o.revision_id
                                      WHERE k.status = 'pending' ORDER BY k.operation_id LIMIT 1""")
        if not job:
            return False
        path = self.st.cfg.photos_dir / job["photo"]
        reading = None
        if self.st.vision and path.exists():
            try:
                reading = await asyncio.to_thread(self.st.vision.read, path.read_bytes())
            except Exception:                              # одно плохое фото не должно держать очередь всех магазинов
                log.exception("фото операции %s не прочиталось", job["operation_id"])
        status, keep = verdict(reading, job["item_after"], job["currency"])
        async with store_tx(self.st.pool, job["store_id"]) as c:
            done = await c.fetchval("""UPDATE operation_checks SET status = $2, server_value = $3, server_currency = $5, checked_at = now(), photo = CASE WHEN $4 THEN photo END
                                       WHERE operation_id = $1 AND status = 'pending' RETURNING 1""",
                                    job["operation_id"], status, reading.value if reading else None, keep, reading.currency if reading else None)
            if done and status == "mismatch":
                await ledger.notify(c, job["store_id"], {"t": "mismatch", "revision_id": job["revision_id"]})
        if not keep:
            path.unlink(missing_ok=True)
        return True


def verdict(reading, value, currency=None) -> tuple[str, bool]:
    """Итог сверки и нужно ли хранить фото. Совпало: фото сразу удаляется."""
    if reading is None or reading.value is None:
        return "unreadable", True
    if currency and reading.currency and reading.currency != currency:
        return "mismatch", True                            # число то же, но на ценнике другая валюта
    if reading.value == value:
        return "match", False
    return ("mismatch" if reading.level == "high" else "unreadable"), True


async def annual_revisions(st) -> int:
    """1 января по часам магазина появляется ревизия нового года. Заранее, с 1 декабря, видна как будущая."""
    made = 0
    async with system_tx(st.pool) as c:
        for s in await c.fetch("SELECT * FROM stores WHERE NOT archived"):
            now = datetime.now(ZoneInfo(s["timezone"]))
            year = now.year + 1 if now.month == 12 else now.year
            if now.month not in (1, 12):
                continue
            rid = await c.fetchval("""INSERT INTO revisions (store_id, currency, year, title, annual) VALUES ($1,$2,$3,$4,true)
                                      ON CONFLICT (store_id, year) WHERE annual DO NOTHING RETURNING id""", s["id"], s["currency"], year, f"Ревизия {year}")
            made += bool(rid)
            if now.month == 1 and now.day == 1:
                due = await c.fetchval("SELECT id FROM revisions WHERE store_id = $1 AND year = $2 AND annual AND status = 'draft'", s["id"], year)
                told = await c.fetchval("SELECT 1 FROM audit_log WHERE store_id = $1 AND action = 'annual_reminder' AND details->>'year' = $2", s["id"], str(year))
                if due and not told:
                    await c.execute("INSERT INTO audit_log (store_id, actor_id, actor_name, action, details) VALUES ($1,0,'Система','annual_reminder',$2)", s["id"], {"year": str(year)})
                    for m in await c.fetch("SELECT user_id FROM memberships WHERE store_id = $1 AND role = 'OWNER' AND status = 'active'", s["id"]):
                        st.notifier.later(m["user_id"], f"📅 1 января: пора начинать ревизию {year}, магазин «{s['name']}». Она уже создана, осталось нажать «Начать».", open_app=True)
    return made


async def purge_photos(st) -> int:
    """Фото старше срока хранения удаляются, запись о сверке остаётся."""
    async with system_tx(st.pool) as c:
        rows = await c.fetch("UPDATE operation_checks SET photo = NULL WHERE photo IS NOT NULL AND status <> 'pending' AND created_at < now() - make_interval(days => $1) RETURNING operation_id", st.cfg.photo_days)
        live = {r["photo"] for r in await c.fetch("SELECT photo FROM operation_checks WHERE photo IS NOT NULL")}
    import time
    n, root = len(rows), st.cfg.photos_dir
    if root.exists():
        for f in root.glob("*/*.jpg"):
            if str(f.relative_to(root)) not in live and time.time() - f.stat().st_mtime > 3600:
                f.unlink(missing_ok=True)
    return n


async def hourly(st) -> None:
    while True:
        for job in (annual_revisions, purge_photos):
            try:
                await job(st)
            except Exception:
                log.exception("фоновая задача %s", job.__name__)
        await asyncio.sleep(600)
