"""Журнал операций: единственное место, где меняются суммы.

Все операции одной ревизии идут по очереди: строка ревизии блокируется на время
транзакции. Поэтому итог всегда равен сумме журнала, сколько бы людей ни
сканировало одновременно.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

import asyncpg
from pydantic import BaseModel, Field

from .errors import ApiError, conflict, forbidden, not_found

ZERO = Decimal("0.00")
SIGN = {"KZT": "₸", "RUB": "₽"}


class OperationIn(BaseModel):
    client_key: UUID
    revision_id: int
    type: Literal["SCAN", "ADD", "SUBTRACT", "CORRECTION", "VOID", "SKIP"]
    value: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    currency: Literal["KZT", "RUB"]
    target_id: int | None = None
    reason: str = Field("", max_length=300)
    method: Literal["auto", "confirmed", "edited", "manual"] = "manual"
    confidence: float | None = Field(None, ge=0, le=1)
    ai_value: Decimal | None = Field(None, max_digits=14, decimal_places=2)
    ai_text: str | None = Field(None, max_length=300)
    fingerprint: str | None = Field(None, max_length=400)
    offline: bool = False
    client_time: datetime | None = None
    photo: str | None = Field(None, max_length=200_000)      # JPEG в base64


async def apply(conn: asyncpg.Connection, store, actor, perms: set[str], op: OperationIn) -> tuple[dict, bool]:
    """Записывает операцию. Возвращает (строка журнала, новая ли она)."""
    rev = await conn.fetchrow("SELECT * FROM revisions WHERE id = $1 AND store_id = $2 FOR UPDATE", op.revision_id, store["id"])
    if not rev:
        raise not_found("Ревизия не найдена")

    # Проверка после блокировки: повтор той же отправки получает прежний ответ, а не вторую запись.
    old = await conn.fetchrow("SELECT * FROM operations WHERE store_id = $1 AND client_key = $2", store["id"], op.client_key)
    if old:
        if old["actor_id"] != actor["id"] or old["type"] != op.type:
            raise conflict("key_reused", "Этот ключ операции уже использован")
        return dict(old), False

    if op.currency != store["currency"]:
        raise conflict("currency_mismatch", f"Магазин считает в {SIGN[store['currency']]}, а операция пришла в {SIGN[op.currency]}")
    if "scan" not in perms:
        raise forbidden("У вас доступ только на просмотр")
    _check_status(rev, op)
    if not rev["everyone"] and "correct_others" not in perms:
        if not await conn.fetchval("SELECT 1 FROM revision_staff WHERE revision_id = $1 AND user_id = $2", rev["id"], actor["id"]):
            raise forbidden("Вас не назначили на эту ревизию")

    owner = actor["id"]
    item_before = item_after = None
    tags = doubtful = corrections = skips = 0
    if op.type in ("SCAN", "ADD", "SUBTRACT"):
        value = _positive(op.value)
        if op.type == "SCAN":
            if value > store["max_price"]:
                raise ApiError(422, "too_big", f"Цена больше предела магазина ({store['max_price']:,.0f})".replace(",", " "))
            tags, doubtful, corrections = 1, int(op.method != "auto"), int(op.method == "edited")
        else:
            if len(op.reason.strip()) < 2:
                raise ApiError(422, "reason_required", "Укажите причину")
            if value > Decimal("999999999"):
                raise ApiError(422, "too_big", "Слишком большая сумма")
        delta = -value if op.type == "SUBTRACT" else value
        item_after = value
    elif op.type == "SKIP":
        delta, skips, doubtful = ZERO, 1, 1
    else:
        target = await conn.fetchrow("SELECT * FROM operations WHERE id = $1 AND revision_id = $2", op.target_id, rev["id"])
        if not target or target["type"] not in ("SCAN", "ADD", "SUBTRACT"):
            raise not_found("Запись для исправления не найдена")
        if target["user_id"] != actor["id"] and "correct_others" not in perms:
            raise forbidden("Чужие записи может исправлять только руководитель")
        last = await conn.fetchrow("""SELECT type, item_after FROM operations WHERE target_id = $1 AND type IN ('CORRECTION', 'VOID')
                                      ORDER BY id DESC LIMIT 1""", target["id"])
        if last and last["type"] == "VOID":
            raise conflict("already_void", "Эта запись уже отменена")
        owner = target["user_id"]
        item_before = last["item_after"] if last else target["item_after"]
        if op.type == "VOID":
            item_after, tags = ZERO, -int(target["type"] == "SCAN")
        else:
            item_after, corrections = _positive(op.value), 1
            if target["type"] == "SCAN" and item_after > store["max_price"]:
                raise ApiError(422, "too_big", "Цена больше предела магазина")
            if item_after == item_before:
                raise conflict("same_value", "Сумма не изменилась")
        delta = item_after - item_before
        if target["type"] == "SUBTRACT":
            delta = -delta

    after = rev["total"] + delta
    if after < 0:
        raise conflict("below_zero", "Итог не может стать меньше нуля")

    row = await conn.fetchrow(
        """INSERT INTO operations (store_id, revision_id, user_id, actor_id, actor_name, client_key, type, amount, total_before, total_after,
               item_before, item_after, target_id, reason, method, confidence, ai_value, ai_text, fingerprint, offline, client_time)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21) RETURNING *""",
        store["id"], rev["id"], owner, actor["id"], actor["name"], op.client_key, op.type, delta, rev["total"], after,
        item_before, item_after, op.target_id if op.type in ("CORRECTION", "VOID") else None, op.reason.strip(),
        op.method if op.type == "SCAN" else "manual", op.confidence, op.ai_value, op.ai_text,
        op.fingerprint if op.type == "SCAN" else None, op.offline, op.client_time)
    await conn.execute(
        """UPDATE revisions SET total = $2, tags = tags + $3, doubtful = doubtful + $4, corrections = corrections + $5, skips = skips + $6
           WHERE id = $1""", rev["id"], after, tags, doubtful, corrections, skips)
    mine = await conn.fetchrow(
        """INSERT INTO revision_users AS u (revision_id, store_id, user_id, total, tags, doubtful, corrections, skips)
           VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
           ON CONFLICT (revision_id, user_id) DO UPDATE SET total = u.total + $4, tags = u.tags + $5, doubtful = u.doubtful + $6,
               corrections = u.corrections + $7, skips = u.skips + $8
           RETURNING total, tags""", rev["id"], store["id"], owner, delta, tags, doubtful, corrections, skips)
    if op.type in ("CORRECTION", "VOID"):
        await conn.execute("UPDATE operation_checks SET status = 'resolved' WHERE operation_id = $1 AND status IN ('mismatch', 'unreadable')", op.target_id)
    await notify(conn, store["id"], {
        "t": "op", "seq": row["id"], "revision_id": rev["id"], "total": str(after), "tags": rev["tags"] + tags,
        "user_id": owner, "user_total": str(mine["total"]), "user_tags": mine["tags"],
        "name": actor["name"][:60], "type": op.type, "amount": str(delta), "actor_id": actor["id"], "key": str(op.client_key)})
    return dict(row), True


def _positive(v: Decimal | None) -> Decimal:
    if v is None or not v.is_finite() or v <= 0:
        raise ApiError(422, "bad_amount", "Сумма должна быть больше нуля")
    return v.quantize(Decimal("0.01"))


def _check_status(rev, op: OperationIn) -> None:
    if rev["status"] == "active":
        return
    if rev["status"] == "paused":
        # отсканировано до паузы, но дошло позже: принимаем
        if op.offline and op.client_time and op.client_time.tzinfo and rev["started_at"] <= op.client_time <= rev["paused_at"]:
            return
        raise conflict("revision_paused", "Ревизия на паузе")
    if rev["status"] == "finished":
        raise conflict("revision_finished", "Ревизия уже завершена")
    raise conflict("revision_not_started", "Ревизия ещё не началась")


async def notify(conn: asyncpg.Connection, store_id: int, payload: dict) -> None:
    await conn.execute("SELECT pg_notify('sia_events', $1)", json.dumps({"store_id": store_id, **payload}, ensure_ascii=False))


async def journal_hash(conn: asyncpg.Connection, revision_id: int) -> tuple[str, Decimal]:
    """Отпечаток журнала и сумма, посчитанная заново по всем строкам."""
    h, total = hashlib.sha256(), ZERO
    async for r in conn.cursor("""SELECT id, user_id, actor_id, type, amount, total_after, target_id, created_at
                                  FROM operations WHERE revision_id = $1 ORDER BY id""", revision_id):
        h.update("|".join(str(x) for x in r.values()).encode() + b"\n")
        total += r["amount"]
    return h.hexdigest(), total
