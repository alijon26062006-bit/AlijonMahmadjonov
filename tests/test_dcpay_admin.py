"""Админ-панель бота оплаты: сквозные сценарии через настоящий Dispatcher."""

from aiogram.methods import CopyMessage, EditMessageText, SendDocument, SendMessage
from aiogram.types import PhotoSize, VideoNote
import pytest

from dcpay_server import broadcast, db
from dcpay_server.broadcast import ButtonsError, parse_buttons
from test_dcpay_bot import ADMIN, BUYER, GONE, SELLER, build_env, make_invoice, onboard


@pytest.fixture
def env(tmp_path):
    yield from build_env(tmp_path)

PHOTO = [PhotoSize(file_id="ph", file_unique_id="u1", width=10, height=10)]


@pytest.fixture(autouse=True)
def fast_broadcast(monkeypatch):
    monkeypatch.setattr(broadcast, "SEND_DELAY", 0)


def buttons_of(markup):
    return [b for row in markup.inline_keyboard for b in row]


async def finish(env):
    await env.broadcaster._task


# ── вход в панель ────────────────────────────────────────────────────────────

async def test_owner_start_opens_panel_not_seller_setup(env):
    await env.say(ADMIN, "/start")
    assert env.rec.last(ADMIN).startswith("🛠 Админ-панель")
    data = [b.callback_data for b in buttons_of(env.rec.last_markup(ADMIN))]
    for key in ("adm:st", "adm:ml:0", "adm:bc", "adm:dm", "adm:inv", "adm:pay", "adm:ad", "adm:sv", "adm:bk"):
        assert key in data


async def test_owner_can_also_become_seller_and_sees_admin_button(env):
    await env.say(ADMIN, "/start")
    await env.press(ADMIN, "adm:shop")
    await env.say(ADMIN, "Мой магазин")
    await env.say(ADMIN, "4444555566667777")
    await env.say(ADMIN, "↩️ Отмена")              # банк — потом
    menu = env.rec.last_markup(ADMIN)
    assert any(b.text == "🛠 Админ-панель" for row in menu.keyboard for b in row)
    await env.say(ADMIN, "🛠 Админ-панель")
    assert env.rec.last(ADMIN).startswith("🛠 Админ-панель")


async def test_strangers_admin_commands_go_to_normal_bot(env):
    await env.say(BUYER, "/admin")
    assert "Админ-панель" not in (env.rec.last(BUYER) or "")
    await env.press(BUYER, "adm:bk")
    assert not env.rec.of(SendDocument)


# ── статистика, продавцы ─────────────────────────────────────────────────────

async def test_stats_screen(env):
    await onboard(env)
    await make_invoice(env, "50")
    await env.press(ADMIN, "adm:st")
    text = env.rec.last(ADMIN)
    assert "📊 Статистика" in text and "Сутки: счетов 1" in text and "Продавцов: 1" in text


async def test_new_seller_and_bank_connection_are_reported_to_owner(env):
    await onboard(env)
    texts = env.rec.texts_to(ADMIN)
    assert any("🆕 Новый продавец: «Обувь Алиджон»" in t for t in texts)
    assert any("подключил уведомления банка" in t for t in texts)


async def test_merchant_list_card_block_and_unblock(env):
    await onboard(env)
    await env.press(ADMIN, "adm:ml:0")
    assert "Продавцы: 1" in env.rec.last(ADMIN)
    assert any(b.callback_data == f"adm:m:{SELLER}" for b in buttons_of(env.rec.last_markup(ADMIN)))

    await env.press(ADMIN, f"adm:m:{SELLER}")
    card = env.rec.last(ADMIN)
    assert "Обувь Алиджон" in card and "4444 •••• •••• 7777" in card and "✅ подключён" in card

    await env.press(ADMIN, f"adm:mb:{SELLER}")
    assert db.get_merchant(env.conn, SELLER)["blocked"] == 1
    assert env.listener.connected == 0              # заблокированного не слушаем
    await env.say(SELLER, "/start")
    assert "Доступ закрыт" in env.rec.last(SELLER)

    await env.press(ADMIN, f"adm:mb:{SELLER}")
    assert db.get_merchant(env.conn, SELLER)["blocked"] == 0
    assert env.listener.connected == 1


async def test_search_merchant(env):
    await onboard(env)
    await env.press(ADMIN, "adm:ms")
    await env.say(ADMIN, "обувь")                      # маленькими буквами
    assert "найдено 1" in env.rec.last(ADMIN)
    await env.press(ADMIN, "adm:ms")
    await env.say(ADMIN, str(SELLER))
    assert "найдено 1" in env.rec.last(ADMIN)
    await env.press(ADMIN, "adm:ms")
    await env.say(ADMIN, "нет такого")
    assert "найдено 0" in env.rec.last(ADMIN)


async def test_admin_disconnects_sellers_bank(env):
    await onboard(env)
    client = env.tg["client"]
    await env.press(ADMIN, f"adm:md:{SELLER}")
    await env.press(ADMIN, f"adm:md!:{SELLER}")
    assert client.logged_out and db.get_account(env.conn, SELLER) is None


async def test_invoices_and_payments_screens(env):
    await onboard(env)
    await make_invoice(env, "50")
    await env.press(ADMIN, "adm:inv")
    assert "№1 · 50.00 TJS · Обувь Алиджон" in env.rec.last(ADMIN)
    await env.press(ADMIN, "adm:pay")
    assert "Последние зачисления" in env.rec.last(ADMIN)


# ── рассылка ─────────────────────────────────────────────────────────────────

async def test_broadcast_photo_with_link_buttons_to_everyone(env):
    await onboard(env)
    await env.say(BUYER, "привет")
    db.touch_user(env.conn, GONE, "Ушедший", None)      # писал раньше, потом остановил бота
    await env.press(ADMIN, "adm:bc")
    assert "Кому отправить?" in env.rec.last(ADMIN)
    await env.press(ADMIN, "adm:bca:all")
    await env.say(ADMIN, caption="Скидки!", photo=PHOTO, message_id=900)
    assert "Добавить к сообщению кнопки" in env.rec.last(ADMIN)

    await env.press(ADMIN, "adm:bcb:add")
    await env.say(ADMIN, "Сайт example")
    assert "нужно «Текст - ссылка»" in env.rec.last(ADMIN)
    await env.say(ADMIN, "Сайт - https://example.com | Канал - t.me/my_channel\nЧат - @my_chat")
    preview = env.rec.of(CopyMessage, ADMIN)[-1]
    assert preview.message_id == 900
    assert [b.url for b in buttons_of(preview.reply_markup)] == [
        "https://example.com", "https://t.me/my_channel", "https://t.me/my_chat"]
    assert "Отправляем?" in env.rec.last(ADMIN)

    await env.press(ADMIN, "adm:bcgo")
    await finish(env)
    got = {m.chat_id for m in env.rec.of(CopyMessage) if m.chat_id != ADMIN}
    assert got == {SELLER, BUYER}
    assert all(m.reply_markup is not None for m in env.rec.of(CopyMessage))
    assert db.get_user(env.conn, GONE)["blocked_bot"] == 1
    final = [m.text for m in env.rec.of(EditMessageText, ADMIN)][-1]
    assert "✅ Рассылка закончена" in final and "Доставлено: 3" in final and "Остановили бота: 1" in final


async def test_broadcast_video_note_to_sellers_only_without_buttons(env):
    await onboard(env)
    await env.say(BUYER, "привет")
    await env.press(ADMIN, "adm:bc")
    await env.press(ADMIN, "adm:bca:merchants")
    await env.say(ADMIN, video_note=VideoNote(file_id="vn", file_unique_id="v", length=240, duration=5),
                  message_id=901)
    await env.press(ADMIN, "adm:bcb:none")
    await env.press(ADMIN, "adm:bcgo")
    await finish(env)
    sent = [m for m in env.rec.of(CopyMessage) if m.chat_id != ADMIN]
    assert [m.chat_id for m in sent] == [SELLER]
    assert sent[0].message_id == 901 and sent[0].reply_markup is None


async def test_broadcast_can_be_stopped(env, monkeypatch):
    monkeypatch.setattr(broadcast, "SEND_DELAY", 0.05)
    for uid in range(8000, 8040):
        db.touch_user(env.conn, uid, "u", None)
    await env.press(ADMIN, "adm:bc")
    await env.press(ADMIN, "adm:bca:all")
    await env.say(ADMIN, "текст", message_id=902)
    await env.press(ADMIN, "adm:bcb:none")
    await env.press(ADMIN, "adm:bcgo")
    await env.press(ADMIN, "adm:bcstop")
    await finish(env)
    final = [m.text for m in env.rec.of(EditMessageText, ADMIN)][-1]
    assert "⏹ Рассылка остановлена" in final
    assert len([m for m in env.rec.of(CopyMessage) if m.chat_id != ADMIN]) < 40


async def test_blocked_user_comes_back_and_gets_broadcasts_again(env):
    db.touch_user(env.conn, GONE, "u", None)
    db.mark_bot_blocked(env.conn, GONE)
    assert GONE not in db.audience_ids(env.conn, "all")
    env.rec.forbidden.clear()
    await env.say(GONE, "я вернулся")
    assert GONE in db.audience_ids(env.conn, "all")


@pytest.mark.parametrize("text, error", [
    ("", "ни одной"),
    ("Сайт", "Текст - ссылка"),
    ("Сайт - example", "не ссылка"),
    ("A - https://a.com | B - https://b.com | C - https://c.com | D - https://d.com | E - https://e.com",
     "больше 4"),
])
def test_bad_buttons_are_explained(text, error):
    with pytest.raises(ButtonsError, match=error):
        parse_buttons(text)


def test_button_dashes_and_short_links():
    markup = parse_buttons("Сайт — www.example.com\nКанал – t.me/x")
    assert [b.url for b in buttons_of(markup)] == ["https://www.example.com", "https://t.me/x"]


# ── личное сообщение, админы, сервис, копия ──────────────────────────────────

async def test_direct_message_any_content(env):
    await onboard(env)
    await env.press(ADMIN, "adm:dm")
    await env.say(ADMIN, "не число")
    assert "Не вижу id" in env.rec.last(ADMIN)
    await env.say(ADMIN, str(SELLER))
    await env.say(ADMIN, caption="Привет", photo=PHOTO, message_id=903)
    sent = env.rec.of(CopyMessage, SELLER)[-1]
    assert sent.message_id == 903
    assert any(f"✅ Доставлено {SELLER}" in t for t in env.rec.texts_to(ADMIN))


async def test_direct_message_to_someone_who_left(env):
    await env.press(ADMIN, "adm:dm")
    await env.say(ADMIN, str(GONE))
    await env.say(ADMIN, "привет", message_id=904)
    assert any("Не доставлено" in t for t in env.rec.texts_to(ADMIN))


async def test_owner_adds_and_removes_admin(env):
    await env.say(BUYER, "привет")
    await env.press(ADMIN, "adm:adadd")
    await env.say(ADMIN, str(BUYER))
    assert BUYER in db.list_admins(env.conn)
    assert "Вас сделали админом" in env.rec.last(BUYER)
    await env.say(BUYER, "/admin")
    assert env.rec.last(BUYER).startswith("🛠 Админ-панель")

    # обычный админ не может добавлять админов и скачивать базу
    await env.press(BUYER, "adm:adadd")
    assert "только владелец" in env.rec.last(BUYER)
    await env.press(BUYER, "adm:bk")
    assert not env.rec.of(SendDocument)

    await env.press(ADMIN, f"adm:adrm:{BUYER}")
    assert BUYER not in db.list_admins(env.conn)


async def test_registration_can_be_closed_sellers_still_work(env):
    await onboard(env)
    _, token = await make_invoice(env, "30")
    await env.press(ADMIN, "adm:svreg")
    await env.press(ADMIN, "adm:svsup")
    await env.say(ADMIN, "@help_dcpay")
    assert "@help_dcpay" in env.rec.last(ADMIN)

    newbie = 7100
    await env.say(newbie, "/start")
    await env.press(newbie, "lang:ru")
    assert "Регистрация новых продавцов сейчас закрыта" in env.rec.last(newbie)
    assert "@help_dcpay" in env.rec.last(newbie)
    assert db.get_merchant(env.conn, newbie) is None

    await env.say(BUYER, f"/start pay_{token}")              # платят на странице магазина
    assert "оплачивается на странице магазина" in env.rec.last(BUYER)
    await make_invoice(env, "40")                            # и сайт продавца создаёт новые счета
    await env.say(SELLER, "❓ Помощь")
    assert "💬 Поддержка: @help_dcpay" in env.rec.last(SELLER)


async def test_database_backup_is_sent_to_owner(env):
    await onboard(env)
    await env.press(ADMIN, "adm:bk")
    doc = env.rec.of(SendDocument, ADMIN)[-1]
    assert "Копия базы" in doc.caption
    assert not list(env.config.data_dir.glob("dcpay-backup-*.db"))   # временный файл удалён


async def test_admin_cancel_returns_to_panel(env):
    await env.press(ADMIN, "adm:dm")
    await env.say(ADMIN, "↩️ Отмена")
    assert env.rec.last(ADMIN).startswith("🛠 Админ-панель")
    await env.press(ADMIN, "adm:bc")
    await env.press(ADMIN, "adm:bca:all")
    await env.press(ADMIN, "adm:x")
    await env.say(ADMIN, "просто текст")
    assert not env.rec.of(CopyMessage)
    assert isinstance(env.rec.sent[-1], (SendMessage, EditMessageText))
