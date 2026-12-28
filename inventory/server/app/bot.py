"""Telegram-бот: вход в приложение, приглашения, магазины. Запуск: python -m app.bot"""

from __future__ import annotations

import asyncio
import html
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Message, WebAppInfo)

from .api.people import START, InviteIn, create_invite, token_hash
from .config import Settings, settings
from .db import create_pool, store_tx, system_tx
from .deps import full_name
from .errors import ApiError
from .roles import ROLE_NAMES, can_grant, permissions

log = logging.getLogger("sia.bot")
SIGN = {"KZT": "₸", "RUB": "₽"}
dp = Dispatcher()


def e(s) -> str:
    return html.escape(str(s), quote=False)


def money(v, currency: str) -> str:
    s = f"{v:,.2f}".replace(",", " ")
    return f"{s[:-3] if s.endswith('.00') else s} {SIGN[currency]}"


def open_button(cfg: Settings, text="Открыть приложение", query="") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, web_app=WebAppInfo(url=cfg.app_url + "/" + query))]])


async def person(pool, tg) -> dict:
    async with system_tx(pool) as c:
        u = await c.fetchrow("""INSERT INTO users (id, first_name, last_name, username) VALUES ($1,$2,$3,$4)
                                ON CONFLICT (id) DO UPDATE SET username = $4 RETURNING *""", tg.id, (tg.first_name or "")[:64], (tg.last_name or "")[:64], tg.username)
    return {**dict(u), "name": full_name(u)}


async def my_stores(pool, cfg, uid: int):
    async with system_tx(pool) as c:
        return await c.fetch("""SELECT s.*, COALESCE(m.role, 'OWNER') AS role, r.title, r.status, r.total, r.tags FROM stores s
                                LEFT JOIN memberships m ON m.store_id = s.id AND m.user_id = $1 AND m.status = 'active'
                                LEFT JOIN revisions r ON r.store_id = s.id AND r.status IN ('active', 'paused')
                                WHERE NOT s.archived AND (m.user_id IS NOT NULL OR $2) ORDER BY s.name""", uid, uid in cfg.owner_ids)


@dp.message(CommandStart(), F.chat.type == "private")
async def start(msg: Message, command: CommandObject, pool, cfg: Settings):
    u = await person(pool, msg.from_user)
    arg = START.match(command.args or "")
    if arg:
        async with system_tx(pool) as c:
            inv = await c.fetchrow("""SELECT i.role, s.name, s.currency FROM invites i JOIN stores s ON s.id = i.store_id
                                      WHERE token_hash = $1 AND revoked_at IS NULL AND expires_at > now() AND uses < max_uses AND NOT s.archived""", token_hash(arg[1]))
        if not inv:
            return await msg.answer("Это приглашение больше не действует. Попросите новую ссылку.")
        return await msg.answer(f"Вас приглашают в магазин <b>{e(inv['name'])}</b>.\nРоль: {ROLE_NAMES[inv['role']]}. Валюта магазина: {SIGN[inv['currency']]}",
                                parse_mode="HTML", reply_markup=open_button(cfg, "Принять приглашение", f"?invite=inv_{arg[1]}"))
    stores = await my_stores(pool, cfg, u["id"])
    if stores:
        return await msg.answer(f"{e(u['name'])}, вы в приложении для ревизии.\nВаши магазины: {', '.join(e(s['name']) for s in stores[:20])}.",
                                parse_mode="HTML", reply_markup=open_button(cfg))
    if u["id"] in cfg.owner_ids:
        return await msg.answer("Вы владелец сети. Откройте приложение и создайте первый магазин.", reply_markup=open_button(cfg))
    await msg.answer(f"У вас пока нет доступа ни к одному магазину. Попросите у руководителя ссылку-приглашение или отправьте ему ваш Telegram ID: <code>{u['id']}</code>", parse_mode="HTML")


@dp.message(Command("id"))
async def my_id(msg: Message):
    await msg.answer(f"Ваш Telegram ID: <code>{msg.from_user.id}</code>", parse_mode="HTML")


@dp.message(Command("help"), F.chat.type == "private")
async def help_(msg: Message):
    await msg.answer("/start: открыть приложение\n/itogi: сколько насчитано сейчас\n/invite: пригласить сотрудника\n/id: ваш Telegram ID\n\nСканер, история и отчёты находятся в приложении.")


@dp.message(Command("itogi"), F.chat.type == "private")
async def totals(msg: Message, pool, cfg: Settings):
    lines, sums = [], {}
    for s in await my_stores(pool, cfg, msg.from_user.id):
        if s["title"] is None:
            lines.append(f"{e(s['name'])}: ревизия не идёт")
        elif "see_total" in permissions(s["role"], s):
            lines.append(f"{e(s['name'])}: <b>{money(s['total'], s['currency'])}</b>, ценников {s['tags']}" + (" (пауза)" if s["status"] == "paused" else ""))
            sums.setdefault(s["currency"], []).append(s["total"])
        else:
            lines.append(f"{e(s['name'])}: ревизия идёт")
    if sum(map(len, sums.values())) > 1:                 # тенге и рубли не складываются
        lines.append("\n" + "\n".join(f"Всего в {SIGN[k]}: <b>{money(sum(v), k)}</b>" for k, v in sorted(sums.items())))
    await msg.answer("\n".join(lines) or "У вас нет магазинов.", parse_mode="HTML")


@dp.message(Command("invite"), F.chat.type == "private")
async def invite(msg: Message, pool, cfg: Settings):
    rows = [s for s in await my_stores(pool, cfg, msg.from_user.id) if "invite" in permissions(s["role"], s)]
    if not rows:
        return await msg.answer("Приглашать сотрудников может владелец или управляющий.")
    await msg.answer("В какой магазин?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{s['name']} ({SIGN[s['currency']]})", callback_data=f"i:{s['id']}")] for s in rows[:40]]))


async def _allowed(pool, cfg, uid: int, store_id: int):
    return next((s for s in await my_stores(pool, cfg, uid) if s["id"] == store_id and "invite" in permissions(s["role"], s)), None)


@dp.callback_query(F.data.regexp(r"^i:\d{1,18}$"))
async def invite_role(cq: CallbackQuery, pool, cfg: Settings):
    s = await _allowed(pool, cfg, cq.from_user.id, int(cq.data[2:]))
    if not s:
        return await cq.answer("Нет доступа", show_alert=True)
    roles = [r for r in ("EMPLOYEE", "SUPERVISOR", "ADMIN", "VIEWER") if can_grant(s["role"], r)]
    await cq.message.edit_text(f"Магазин «{s['name']}». Кого приглашаем?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=ROLE_NAMES[r], callback_data=f"r:{s['id']}:{r}")] for r in roles]))
    await cq.answer()


@dp.callback_query(F.data.regexp(r"^r:\d{1,18}:[A-Z]+$"))
async def invite_make(cq: CallbackQuery, pool, cfg: Settings):
    _, sid, role = cq.data.split(":")
    s = await _allowed(pool, cfg, cq.from_user.id, int(sid))
    if not s or role not in ROLE_NAMES or not can_grant(s["role"], role):
        return await cq.answer("Нет доступа", show_alert=True)
    u = await person(pool, cq.from_user)
    try:
        async with store_tx(pool, s["id"]) as c:
            inv = await create_invite(c, cfg, u, s["id"], InviteIn(role=role))
    except ApiError as err:
        return await cq.answer(err.message, show_alert=True)
    await cq.message.edit_text(f"Ссылка в магазин «{e(s['name'])}», роль: {ROLE_NAMES[role]}. Сработает один раз, действует 3 дня.\n\n{e(inv['link'])}", parse_mode="HTML")
    await cq.answer()


@dp.message(F.chat.type == "private")
async def other(msg: Message, cfg: Settings):
    await msg.answer("Сканер, история и отчёты в приложении.", reply_markup=open_button(cfg))


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    cfg = settings()
    pool = await create_pool(cfg.database_url, 4)
    bot = Bot(cfg.bot_token)
    cfg.bot_username = cfg.bot_username or (await bot.get_me()).username
    await bot.set_my_commands([BotCommand(command="start", description="Открыть приложение"), BotCommand(command="itogi", description="Сколько насчитано"),
                               BotCommand(command="invite", description="Пригласить сотрудника"), BotCommand(command="id", description="Мой Telegram ID")])
    await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Ревизия", web_app=WebAppInfo(url=cfg.app_url)))
    await bot.delete_webhook()
    log.info("бот @%s работает", cfg.bot_username)
    await dp.start_polling(bot, pool=pool, cfg=cfg)


if __name__ == "__main__":
    asyncio.run(main())
