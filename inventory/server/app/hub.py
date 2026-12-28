"""Обновления в реальном времени.

События приходят из PostgreSQL (NOTIFY уходит вместе с записью операции), поэтому
всё работает и при нескольких процессах сервера, и отдельный Redis не нужен.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field

import asyncpg
from fastapi import WebSocket, WebSocketDisconnect

from .deps import Ctx, authenticate, full_name, load_ctx
from .errors import ApiError

log = logging.getLogger("sia.hub")


@dataclass(eq=False)
class Client:
    ws: WebSocket
    ctx: Ctx
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(200))


def view(ev: dict, ctx: Ctx) -> dict | None:
    """Что из события можно видеть этому человеку."""
    if ev["t"] != "op":
        return {k: v for k, v in ev.items() if k != "store_id"}
    out = {"t": "op", "seq": ev["seq"], "revision_id": ev["revision_id"]}
    if "see_total" in ctx.perms:
        out |= {"total": ev["total"], "tags": ev["tags"]}
    if ev["user_id"] == ctx.user["id"]:
        out |= {"mine": {"total": ev["user_total"], "tags": ev["user_tags"]}}
    if ev["actor_id"] == ctx.user["id"]:
        out["key"] = ev["key"]                             # телефон узнаёт свою операцию и снимает её с ожидания
    if "see_all" in ctx.perms:
        out |= {k: ev[k] for k in ("user_id", "user_total", "user_tags", "name", "type", "amount")}
    return out if len(out) > 3 else None


class Hub:
    def __init__(self, app_state):
        self.st = app_state
        self.rooms: dict[int, set[Client]] = defaultdict(set)
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        self.task = asyncio.create_task(self._listen())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def _listen(self) -> None:
        while True:
            conn = None
            try:
                conn = await asyncpg.connect(self.st.cfg.database_url)
                await conn.add_listener("sia_events", lambda *a: self._push(json.loads(a[3])))
                self._everyone({"t": "resync"})            # пока связи не было, что-то могло пройти мимо
                while True:
                    await asyncio.sleep(20)
                    await conn.execute("SELECT 1")
            except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
                log.warning("нет связи с базой для событий: %s", e)
                await asyncio.sleep(2)
            finally:
                if conn:
                    conn.terminate()

    def _put(self, cl: Client, msg: dict) -> None:
        try:
            cl.queue.put_nowait(msg)
        except asyncio.QueueFull:                          # медленный телефон: пусть перечитает всё разом
            while not cl.queue.empty():
                cl.queue.get_nowait()
            cl.queue.put_nowait({"t": "resync"})

    def _push(self, ev: dict) -> None:
        if ev["t"] == "access":                            # права изменились: соединение закрывается, при входе они проверятся заново
            for cl in list(self.rooms.get(ev["store_id"], ())):
                if ev["user_id"] in (0, cl.ctx.user["id"]):
                    self._put(cl, {"t": "access"})
            return
        for cl in list(self.rooms.get(ev["store_id"], ())):
            if (m := view(ev, cl.ctx)):
                self._put(cl, m)

    def _everyone(self, msg: dict) -> None:
        for room in self.rooms.values():
            for cl in list(room):
                self._put(cl, msg)

    async def serve(self, ws: WebSocket) -> None:
        await ws.accept()
        cl = None
        try:
            hello = await asyncio.wait_for(ws.receive_json(), 10)
            tg = authenticate(self.st.cfg, str(hello.get("auth", "")))
            self.st.limiter.check(("ws", tg.id), 60)
            async with self.st.pool.acquire() as c:
                u = await c.fetchrow("SELECT * FROM users WHERE id = $1", tg.id)
            if not u or not u["registered"]:
                raise ApiError(403, "not_registered", "")
            ctx = await load_ctx(self.st.pool, {**dict(u), "name": full_name(u), "network": tg.id in self.st.cfg.owner_ids}, int(hello.get("store", 0)))
            cl = Client(ws, ctx)
            self.rooms[ctx.store["id"]].add(cl)
            await ws.send_json({"t": "ready"})
            await self._pump(cl)
        except ApiError as e:
            await self._close(ws, {401: 4401, 403: 4403, 404: 4403}.get(e.status, 4429), e.code)
        except (WebSocketDisconnect, asyncio.TimeoutError, ValueError, TypeError, AttributeError, RuntimeError):
            await self._close(ws, 4400, "")
        finally:
            if cl:
                self.rooms[cl.ctx.store["id"]].discard(cl)

    async def _pump(self, cl: Client) -> None:
        async def reader():
            while True:                                    # телефон раз в полминуты шлёт «я здесь»
                await asyncio.wait_for(cl.ws.receive_text(), 90)
                async with self.st.pool.acquire() as c, c.transaction():
                    await c.execute("SELECT set_config('app.store', $1, true)", str(cl.ctx.store["id"]))
                    ok = await c.fetchval("UPDATE memberships SET last_active = now() WHERE user_id = $1 AND status = 'active' RETURNING 1", cl.ctx.user["id"])
                if not ok:
                    self._put(cl, {"t": "access"})

        async def writer():
            while True:
                msg = await cl.queue.get()
                await cl.ws.send_json(msg)
                if msg["t"] == "access":
                    return
        tasks = [asyncio.create_task(reader()), asyncio.create_task(writer())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                t.result()
            await self._close(cl.ws, 4403, "access")
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    @staticmethod
    async def _close(ws: WebSocket, code: int, reason: str) -> None:
        try:
            await ws.close(code, reason)
        except RuntimeError:
            pass
