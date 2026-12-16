"""Описание API в формате OpenAPI 3.1 — для Postman, Insomnia, генераторов кода."""

from __future__ import annotations

from typing import Any

from .api import API_VERSION, LIFETIME_RANGE, MAX_METADATA


def _ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/components/schemas/{name}"}


def _json(schema: dict[str, Any], description: str) -> dict[str, Any]:
    return {"description": description, "content": {"application/json": {"schema": schema}}}


ERR = {
    "400": {"$ref": "#/components/responses/BadRequest"},
    "401": {"$ref": "#/components/responses/Unauthorized"},
    "403": {"$ref": "#/components/responses/Forbidden"},
    "429": {"$ref": "#/components/responses/RateLimited"},
}


def _list(item: str, cursor: str) -> dict[str, Any]:
    return {"type": "object", "properties": {
        "object": {"const": "list"},
        "data": {"type": "array", "items": _ref(item)},
        "has_more": {"type": "boolean"},
        cursor: {"type": ["integer", "null"]},
    }}


def spec(base: str) -> dict[str, Any]:
    money = {"type": "string", "pattern": r"^\d+\.\d{2}$", "examples": ["50.03"]}
    when = {"type": "string", "format": "date-time", "examples": ["2026-12-16T10:00:00+00:00"]}
    id_param = {"name": "invoice_id", "in": "path", "required": True, "schema": {"type": "integer"}}
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "DC Pay API",
            "version": API_VERSION,
            "description": "Приём оплаты на карту «Душанбе Сити»: счета с уникальной суммой, "
                           "автоматическая проверка по уведомлениям банка, вебхуки. "
                           f"Документация: {base}/docs",
        },
        "servers": [{"url": base}],
        "security": [{"bearer": []}],
        "paths": {
            "/api/v1/health": {"get": {
                "summary": "Сервис работает?", "security": [],
                "responses": {"200": _json({"type": "object"}, "Работает")}}},
            "/api/v1/me": {"get": {
                "summary": "Ваш магазин", "responses": {"200": _json(_ref("Shop"), "Магазин"), **ERR}}},
            "/api/v1/invoices": {
                "post": {
                    "summary": "Создать счёт",
                    "description": "Покупателю показывайте поле amount — оно может отличаться от цены "
                                   "на несколько дирамов. Повтор с тем же order_id возвращает тот же счёт (200).",
                    "requestBody": {"required": True, "content": {
                        "application/json": {"schema": _ref("InvoiceCreate")},
                        "application/x-www-form-urlencoded": {"schema": _ref("InvoiceCreate")}}},
                    "responses": {"201": _json(_ref("Invoice"), "Создан"),
                                  "200": _json(_ref("Invoice"), "Уже есть счёт с этим order_id"),
                                  "402": {"$ref": "#/components/responses/BalanceLow"},
                                  "409": {"$ref": "#/components/responses/Conflict"}, **ERR}},
                "get": {
                    "summary": "Список счетов",
                    "parameters": [
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1,
                                                                     "maximum": 100, "default": 20}},
                        {"name": "before", "in": "query", "schema": {"type": "integer"},
                         "description": "Показать счета старше этого id (листание)"},
                        {"name": "status", "in": "query",
                         "schema": {"enum": ["open", "paid", "expired", "cancelled"]}},
                        {"name": "order_id", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {"200": _json(_list("Invoice", "next_before"), "Счета"), **ERR}},
            },
            "/api/v1/invoices/{invoice_id}": {"get": {
                "summary": "Счёт по id", "parameters": [id_param],
                "responses": {"200": _json(_ref("Invoice"), "Счёт"),
                              "404": {"$ref": "#/components/responses/NotFound"}, **ERR}}},
            "/api/v1/invoices/{invoice_id}/cancel": {"post": {
                "summary": "Отменить счёт", "parameters": [id_param],
                "responses": {"200": _json(_ref("Invoice"), "Отменён"),
                              "404": {"$ref": "#/components/responses/NotFound"},
                              "409": {"$ref": "#/components/responses/Conflict"}, **ERR}}},
            "/api/v1/invoices/{invoice_id}/receipt": {"post": {
                "summary": "Передать чек покупателя продавцу на проверку",
                "description": "Фото (JPG, PNG, WEBP) или PDF до 5 МБ: multipart/form-data с полем file "
                               "или сам файл в теле. Продавец принимает или отклоняет чек в боте.",
                "parameters": [{"name": "invoice_id", "in": "path", "required": True,
                                "schema": {"type": "integer"}}],
                "requestBody": {"required": True, "content": {
                    "multipart/form-data": {"schema": {"type": "object", "properties": {
                        "file": {"type": "string", "format": "binary"}}, "required": ["file"]}},
                    "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
                    "application/pdf": {"schema": {"type": "string", "format": "binary"}}}},
                "responses": {"201": _json(_ref("Receipt"), "Чек отправлен продавцу"),
                              "404": {"$ref": "#/components/responses/NotFound"},
                              "409": {"$ref": "#/components/responses/Conflict"}, **ERR}}},
            "/api/v1/payments": {"get": {
                "summary": "Поступления на карту (из уведомлений банка)",
                "parameters": [{"name": "limit", "in": "query", "schema": {"type": "integer"}},
                               {"name": "before", "in": "query", "schema": {"type": "integer"}}],
                "responses": {"200": _json(_list("Payment", "next_before"), "Поступления"), **ERR}}},
            "/api/v1/events": {"get": {
                "summary": "События по порядку (вместо вебхука или в дополнение)",
                "parameters": [{"name": "after", "in": "query", "schema": {"type": "integer", "default": 0}},
                               {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}}],
                "responses": {"200": _json(_list("Event", "next_after"), "События"), **ERR}}},
            "/api/v1/events/{event_id}/resend": {"post": {
                "summary": "Отправить событие на вебхук ещё раз",
                "parameters": [{"name": "event_id", "in": "path", "required": True,
                                "schema": {"type": "integer"}}],
                "responses": {"200": _json({"type": "object"}, "Поставлено в очередь"), **ERR}}},
            "/api/v1/webhook": {
                "get": {"summary": "Адрес уведомлений и ключ подписи",
                        "responses": {"200": _json(_ref("Webhook"), "Вебхук"), **ERR}},
                "put": {"summary": "Задать адрес уведомлений",
                        "requestBody": {"required": True, "content": {"application/json": {"schema": {
                            "type": "object", "required": ["url"], "properties": {
                                "url": {"type": "string", "format": "uri"},
                                "rotate_secret": {"type": "boolean",
                                                  "description": "Выдать новый ключ подписи"}}}}}},
                        "responses": {"200": _json(_ref("Webhook"), "Сохранено"), **ERR}},
                "delete": {"summary": "Выключить уведомления",
                           "responses": {"200": _json(_ref("Webhook"), "Выключено"), **ERR}},
            },
            "/api/v1/webhook/test": {"post": {
                "summary": "Отправить тестовое событие ping",
                "responses": {"200": _json({"type": "object", "properties": {
                    "delivered": {"type": "boolean"}, "response": {"type": "string"}}}, "Результат"),
                    **ERR}}},
        },
        "webhooks": {
            "invoice.paid": {"post": {
                "summary": "Счёт оплачен",
                "parameters": [{"name": "X-DCPay-Signature", "in": "header", "required": True,
                                "schema": {"type": "string"},
                                "description": "t=<unix>,v1=<hex HMAC-SHA256(secret, t + '.' + тело)>"}],
                "requestBody": {"content": {"application/json": {"schema": _ref("Event")}}},
                "responses": {"200": {"description": "Ответьте любым 2xx"}}}},
            "invoice.expired": {"post": {
                "summary": "Время счёта вышло",
                "requestBody": {"content": {"application/json": {"schema": _ref("Event")}}},
                "responses": {"200": {"description": "Ответьте любым 2xx"}}}},
            "invoice.cancelled": {"post": {
                "summary": "Счёт отменён",
                "requestBody": {"content": {"application/json": {"schema": _ref("Event")}}},
                "responses": {"200": {"description": "Ответьте любым 2xx"}}}},
        },
        "components": {
            "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer",
                                           "description": "Ключ dcp_… из бота: ⚙️ Настройки → 🔑 API"}},
            "responses": {
                name: _json(_ref("Error"), text) for name, text in (
                    ("BadRequest", "Неверные данные"), ("Unauthorized", "Нет ключа или ключ неверный"),
                    ("Forbidden", "Магазин заблокирован"), ("NotFound", "Не найдено"),
                    ("Conflict", "Конфликт: нет свободной суммы, другой order_id…"),
                    ("BalanceLow", "balance_low: на балансе сервиса не хватает на комиссию"),
                    ("RateLimited", "Слишком много запросов"))
            },
            "schemas": {
                "Error": {"type": "object", "properties": {"error": {"type": "object", "properties": {
                    "code": {"type": "string"}, "message": {"type": "string"},
                    "param": {"type": "string"}}}}},
                "InvoiceCreate": {"type": "object", "properties": {
                    "amount": {"type": ["string", "number"], "examples": ["50", "49.90"],
                               "description": "Цена в сомони. Или amount_dirams."},
                    "amount_dirams": {"type": "integer", "examples": [5000]},
                    "order_id": {"type": "string", "maxLength": 64},
                    "description": {"type": "string", "maxLength": 200},
                    "metadata": {"type": "object", "description": f"До {MAX_METADATA} байт, вернём как есть"},
                    "lifetime_minutes": {"type": "integer", "minimum": LIFETIME_RANGE[0],
                                         "maximum": LIFETIME_RANGE[1]},
                    "return_url": {"type": "string", "format": "uri"},
                }},
                "Invoice": {"type": "object", "properties": {
                    "object": {"const": "invoice"}, "id": {"type": "integer"},
                    "status": {"enum": ["open", "paid", "expired", "cancelled"]},
                    "amount": money, "amount_dirams": {"type": "integer"},
                    "price": money, "price_dirams": {"type": "integer"},
                    "currency": {"const": "TJS"},
                    "description": {"type": ["string", "null"]}, "order_id": {"type": ["string", "null"]},
                    "metadata": {"type": ["object", "null"]},
                    "card_number": {"type": "string", "examples": ["4444 5555 6666 7777"]},
                    "shop_name": {"type": "string"},
                    "pay_url": {"type": ["string", "null"], "format": "uri",
                                "description": "Страница оплаты (то же, что pay_page_url)"},
                    "pay_page_url": {"type": ["string", "null"], "format": "uri"},
                    "return_url": {"type": ["string", "null"]},
                    "source": {"enum": ["api", "bot"]},
                    "created_at": when, "expires_at": when, "paid_at": {**when, "type": ["string", "null"]},
                    "paid_by": {"enum": ["auto", "receipt", "manual", None]},
                    "payment": {"anyOf": [_ref("Payment"), {"type": "null"}]},
                    "receipt": {"anyOf": [_ref("Receipt"), {"type": "null"}]},
                }},
                "Payment": {"type": "object", "properties": {
                    "object": {"const": "payment"}, "id": {"type": "integer"},
                    "status": {"enum": ["matched", "unmatched", "manual"]},
                    "amount": money, "amount_dirams": {"type": "integer"},
                    "currency": {"type": "string"}, "sender": {"type": ["string", "null"]},
                    "bank_code": {"type": ["string", "null"]}, "invoice_id": {"type": ["integer", "null"]},
                    "reason": {"type": ["string", "null"]}, "happened_at": when, "created_at": when,
                }},
                "Event": {"type": "object", "properties": {
                    "object": {"const": "event"}, "id": {"type": "integer"},
                    "type": {"enum": ["invoice.paid", "invoice.expired", "invoice.cancelled", "ping"]},
                    "created_at": when,
                    "data": {"type": "object", "properties": {"invoice": _ref("Invoice")}},
                }},
                "Shop": {"type": "object", "properties": {
                    "object": {"const": "shop"}, "id": {"type": "integer"}, "name": {"type": "string"},
                    "card_number": {"type": "string"}, "invoice_lifetime_minutes": {"type": "integer"},
                    "round_amount_first": {"type": "boolean"}, "bank_connected": {"type": "boolean"},
                    "webhook_url": {"type": ["string", "null"]}, "bot_url": {"type": "string"},
                    "billing": _ref("Billing"),
                }},
                "Receipt": {"type": "object", "properties": {
                    "object": {"const": "receipt"}, "id": {"type": "integer"},
                    "invoice_id": {"type": "integer"},
                    "status": {"enum": ["pending", "accepted", "rejected"]},
                    "created_at": {"type": "string", "format": "date-time"},
                }},
                "Billing": {"type": "object", "properties": {
                    "balance": {"type": "string"}, "balance_dirams": {"type": "integer"},
                    "fee": {"type": "string"}, "fee_dirams": {"type": "integer"},
                    "exempt": {"type": "boolean"}, "trial": {"type": "boolean"},
                    "trial_until": {"type": ["string", "null"], "format": "date-time"},
                    "payments_left": {"type": ["integer", "null"]},
                    "can_create_invoices": {"type": "boolean"},
                }},
                "Webhook": {"type": "object", "properties": {
                    "object": {"const": "webhook"}, "url": {"type": ["string", "null"]},
                    "secret": {"type": ["string", "null"]},
                    "events": {"type": "array", "items": {"type": "string"}},
                }},
            },
        },
    }
