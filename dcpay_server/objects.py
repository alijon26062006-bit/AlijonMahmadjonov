"""Как счета, платежи и события выглядят для сайта (JSON API и вебхуки).

Один формат и в ответах API, и в уведомлениях — сайту не нужно знать два.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from dcpay.amounts import format_amount

from . import db


@dataclass(frozen=True)
class Links:
    """Откуда строить ссылки. Оплата — только на сайте или в боте продавца
    (или на нашей веб-странице оплаты); в нашем Telegram-боте покупатель не платит."""

    bot_username: str
    public_url: str = ""      # https://pay.example.tj — без него нет веб-страницы оплаты

    def page_link(self, token: str) -> str | None:
        return f"{self.public_url}/pay/{token}" if self.public_url else None


# В базе «closed» — это истёкший счёт, сумма которого уже свободна. Сайту
# разница не нужна: для него оба — «expired».
PUBLIC_STATUS = {"open": "open", "expired": "expired", "closed": "expired",
                 "paid": "paid", "cancelled": "cancelled"}


def money(dirams: int | None) -> str | None:
    return format_amount(dirams) if dirams is not None else None


def card_spaced(card: str | None) -> str | None:
    if not card:
        return None
    return " ".join(card[i:i + 4] for i in range(0, len(card), 4))


def payment_object(p: dict) -> dict[str, Any]:
    return {
        "object": "payment",
        "id": p["id"],
        "status": p["status"],                # matched | unmatched | manual
        "amount": money(p["amount"]),
        "amount_dirams": p["amount"],
        "currency": p["currency"],
        "sender": p["sender"],                # маска карты/телефона отправителя из уведомления
        "bank_code": p["bank_code"],
        "invoice_id": p["invoice_id"],
        "reason": p["reason"],
        "happened_at": p["happened_at"],
        "created_at": p["created_at"],
    }


def receipt_object(r: dict | None) -> dict[str, Any] | None:
    if r is None:
        return None
    return {"object": "receipt", "id": r["id"], "invoice_id": r["invoice_id"],
            "status": r["status"],              # pending | accepted | rejected
            "created_at": r["created_at"]}


def invoice_object(conn: sqlite3.Connection, inv: dict, links: Links,
                   merchant: dict | None = None) -> dict[str, Any]:
    merchant = merchant or db.get_merchant(conn, inv["merchant_id"]) or {}
    payment = db.get_payment(conn, inv["payment_id"]) if inv.get("payment_id") else None
    meta = inv.get("metadata")
    return {
        "object": "invoice",
        "id": inv["id"],
        "status": PUBLIC_STATUS.get(inv["status"], inv["status"]),
        "amount": money(inv["amount"]),
        "amount_dirams": inv["amount"],
        "price": money(inv["price"]),
        "price_dirams": inv["price"],
        "currency": inv["currency"],
        "description": inv.get("note") or None,
        "order_id": inv.get("order_id"),
        "metadata": json.loads(meta) if meta else None,
        "card_number": card_spaced(merchant.get("card_number")),
        "shop_name": merchant.get("shop_name"),
        "pay_url": links.page_link(inv["token"]),
        "pay_page_url": links.page_link(inv["token"]),
        "return_url": inv.get("return_url"),
        "source": inv.get("source") or "bot",
        "created_at": inv["created_at"],
        "expires_at": inv["expires_at"],
        "paid_at": inv.get("paid_at"),
        "paid_by": inv.get("paid_by"),      # auto | receipt | manual
        "payment": payment_object(payment) if payment else None,
        "receipt": receipt_object(db.last_receipt(conn, inv["id"])),
    }


def event_object(conn: sqlite3.Connection, ev: dict, links: Links) -> dict[str, Any]:
    """Тело события. Собирается один раз и потом отдаётся без изменений —
    повторная отправка приходит байт в байт такой же."""
    if ev.get("payload"):
        return json.loads(ev["payload"])
    data: dict[str, Any] = {}
    if ev.get("invoice_id"):
        inv = db.get_invoice(conn, ev["invoice_id"])
        if inv:
            data["invoice"] = invoice_object(conn, inv, links)
    body = {"object": "event", "id": ev["id"], "type": ev["type"],
            "created_at": ev["created_at"], "data": data}
    return json.loads(db.set_event_payload(conn, ev["id"], body))


def merchant_object(conn: sqlite3.Connection, m: dict, links: Links) -> dict[str, Any]:
    acc = db.get_account(conn, m["id"])
    return {
        "object": "shop",
        "id": m["id"],
        "name": m["shop_name"],
        "card_number": card_spaced(m["card_number"]),
        "invoice_lifetime_minutes": m["lifetime_min"],
        "round_amount_first": bool(m["allow_round"]),
        "bank_connected": bool(acc and acc["status"] == "active"),
        "webhook_url": m.get("webhook_url"),
        "bot_url": f"https://t.me/{links.bot_username}",
    }
