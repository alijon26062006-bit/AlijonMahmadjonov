"""The owner's Telegram bot: only the owner, receipts, analytics, clients."""
from decimal import Decimal

import pytest

from app import db as dbmod
from app import tgbot
from app.config import get_settings
from app.models import AuditLog, Payment, User
from tests.conftest import register
from tests.test_admin_panel import login, png, setup

OWNER = 555000111


@pytest.fixture
def bot(client, monkeypatch):
    """Telegram is replaced by a recorder; the owner is OWNER."""
    s = get_settings()
    monkeypatch.setattr(s, "tg_bot_token", "123:test")
    monkeypatch.setattr(s, "tg_admin_chat_id", str(OWNER))
    sent = []

    def transport(method, params, files):
        sent.append((method, params, files))
        return {"message_id": len(sent)}
    monkeypatch.setattr(tgbot, "transport", transport)
    tgbot.STATE.clear()
    yield sent
    tgbot.STATE.clear()


def db():
    gen = dbmod.get_db()
    s = next(gen)
    return s, gen


def send(update):
    s, gen = db()
    try:
        tgbot.handle(s, update)
    finally:
        gen.close()


def text(t, frm=OWNER, chat_type="private"):
    return {"update_id": 1, "message": {"message_id": 1, "from": {"id": frm}, "chat": {"id": frm, "type": chat_type},
                                        "text": t}}


def press(data, frm=OWNER, photo=True):
    msg = {"message_id": 7, "chat": {"id": frm, "type": "private"}, "caption": "🧾 Чек"}
    if photo:
        msg["photo"] = [{"file_id": "x"}]
    return {"update_id": 2, "callback_query": {"id": "cb", "from": {"id": frm}, "message": msg, "data": data}}


def said(sent):
    return [p.get("text") or p.get("caption") or "" for m, p, _ in sent if m in ("sendMessage", "sendPhoto",
                                                                                 "editMessageText", "editMessageCaption")]


def receipt(client, amount="50"):
    """A bank invoice from buyer_1 with a receipt attached (status «review»)."""
    b = client.post("/api/admin/banks", json={"bank_name": "Алиф", "holder": "A B", "number": "5058 0000 1111",
                                              "min_usd": "5", "max_usd": "500", "icon": png()}).json()
    login(client, "buyer@example.com")
    p = client.post("/api/payments", json={"method": "bank", "bank_id": b["id"], "amount": amount}).json()
    assert client.post(f"/api/payments/{p['id']}/receipt",
                       json={"image": png((10, 200, 10), (300, 200), "JPEG")}).json()["status"] == "review"
    return p["id"]


def balance_of(username):
    s, gen = db()
    try:
        return s.query(User).filter_by(username=username).one().balance
    finally:
        gen.close()


def test_strangers_and_groups_get_nothing(client, bot):
    setup(client)
    send(text("/start", frm=999))
    send(text("/stats", chat_type="group"))
    send(press("ok:whatever", frm=999))
    assert [m for m, _, _ in bot if m != "answerCallbackQuery"] == []


def test_without_owner_it_only_tells_your_id(client, bot, monkeypatch):
    monkeypatch.setattr(get_settings(), "tg_admin_chat_id", "-100123")  # a group: not a person
    send(text("/start", frm=42))
    assert "42" in said(bot)[-1] and "TG_ADMIN_CHAT_ID" in said(bot)[-1]
    send(text("/stats", frm=42))
    assert "Аналитика" not in said(bot)[-1]


def test_receipt_arrives_as_photo_and_is_approved_after_confirmation(client, bot):
    setup(client)
    pid = receipt(client)
    # the alert goes to notify in tests; ask the bot for the queue instead
    send(text(tgbot.B_CHECKS))
    photo = [(p, f) for m, p, f in bot if m == "sendPhoto"]
    assert photo and "50.00" in photo[0][0]["caption"] and "buyer_1" in photo[0][0]["caption"]
    assert photo[0][1]["photo"][2] == "image/jpeg"
    buttons = [b["callback_data"] for row in photo[0][0]["reply_markup"]["inline_keyboard"] for b in row]
    assert f"ok:{pid}" in buttons and f"no:{pid}" in buttons
    send(press(f"ok:{pid}"))  # first tap only asks «are you sure?»
    assert balance_of("buyer_1") == 0
    send(press(f"ok2:{pid}"))
    assert balance_of("buyer_1") == Decimal("50")
    assert "Принято" in said(bot)[-1]
    send(press(f"ok2:{pid}"))  # a second tap does nothing
    assert balance_of("buyer_1") == Decimal("50") and "Уже обработан" in said(bot)[-1]
    s, gen = db()
    try:
        a = s.query(AuditLog).filter_by(action="payment_approve").one()
        assert a.details["via"] == "telegram" and s.get(User, a.actor_id).username == "boss"
    finally:
        gen.close()


def test_receipt_rejected_with_preset_or_own_reason_and_other_amount(client, bot):
    setup(client)
    p1 = receipt(client)
    send(press(f"no:{p1}"))
    send(press(f"nr:0:{p1}"))
    s, gen = db()
    p = s.query(Payment).filter_by(public_id=p1).one()
    assert p.status == "rejected" and p.review_note == tgbot.REASONS[0]
    gen.close()
    login(client, "boss@example.com")
    p2 = receipt(client, "40")
    send(press(f"nt:{p2}"))
    send(text("Чек от другого дня"))
    s, gen = db()
    assert s.query(Payment).filter_by(public_id=p2).one().review_note == "Чек от другого дня"
    gen.close()
    login(client, "boss@example.com")
    p3 = receipt(client, "40")
    send(press(f"am:{p3}"))
    send(text("abc"))
    assert "сумму" in said(bot)[-1]
    send(text("38,5"))
    assert balance_of("buyer_1") == Decimal("38.5")


def test_analytics(client, bot):
    setup(client)
    send(text(tgbot.B_STATS))
    t = said(bot)[-1]
    assert "Аналитика за 24 часа" in t and "Прибыль" in t and "Новых клиентов: 2" in t
    send(press("st:0", photo=False))
    assert "за всё время" in said(bot)[-1]


def test_users_search_card_balance_and_block(client, bot):
    uid = setup(client)
    send(text(tgbot.B_USERS))
    assert "Клиентов: <b>2</b>" in said(bot)[-1]
    send(text("buyer@"))
    kb = [b for m, p, _ in bot if m == "sendMessage" for row in p.get("reply_markup", {}).get("inline_keyboard", [])
          for b in row]
    assert kb[-1]["callback_data"] == f"u:{uid}"
    send(text("nobody-here"))
    assert "Никого не нашёл" in said(bot)[-1]
    send(press(f"u:{uid}", photo=False))
    assert "buyer@example.com" in said(bot)[-1] and "$0.00" in said(bot)[-1]
    send(press(f"uc:{uid}", photo=False))
    send(text("10"))  # no comment: asks again
    assert "комментарий" in said(bot)[-1]
    send(text("10 бонус за отзыв"))
    assert balance_of("buyer_1") == Decimal("10")
    send(press(f"ud:{uid}", photo=False))
    send(text("25 ошибка"))
    assert balance_of("buyer_1") == Decimal("10") and "меньше" in " ".join(said(bot)[-2:])
    send(press(f"ud:{uid}", photo=False))
    send(text("4.5 ошибка"))
    assert balance_of("buyer_1") == Decimal("5.5")
    send(press(f"ub:{uid}:1", photo=False))  # asks first
    s, gen = db()
    assert s.get(User, uid).is_blocked is False
    gen.close()
    send(press(f"uy:{uid}:1", photo=False))
    s, gen = db()
    assert s.get(User, uid).is_blocked is True
    gen.close()
    login(client, "buyer@example.com")
    assert client.get("/api/auth/me").status_code in (401, 403)
    send(press(f"uy:{uid}:0", photo=False))
    send(press(f"uo:{uid}", photo=False))
    assert "заказов нет" in said(bot)[-1]
    send(press(f"ul:{uid}", photo=False))
    assert "бонус за отзыв" in said(bot)[-1]
    s, gen = db()
    admin_id = s.query(User).filter_by(username="boss").one().id
    gen.close()
    send(press(f"uy:{admin_id}:1", photo=False))
    assert "нельзя" in said(bot)[-2]


def test_alert_falls_back_to_text_without_bot(client):
    from app import notify
    setup(client)
    receipt(client)
    assert any("Чек на проверку" in m for m in notify.sent_log)


def test_menu_and_cancel(client, bot):
    register(client, email="boss@example.com", username="boss")
    send(text("/start"))
    assert "панель магазина" in said(bot)[-1]
    send(press("uc:1", photo=False))
    send(text("/cancel"))
    assert "Отменено" in said(bot)[-1] and not tgbot.STATE


def test_polling_over_http(client, monkeypatch):
    """The real HTTP path: getUpdates → handle → sendMessage; photos go as multipart."""
    import json as _json
    import threading

    import httpx
    import respx

    s = get_settings()
    monkeypatch.setattr(s, "tg_bot_token", "123:test")
    monkeypatch.setattr(s, "tg_admin_chat_id", str(OWNER))
    register(client, email="boss@example.com", username="boss")
    done = threading.Event()
    calls = []

    def tg(request):
        method = request.url.path.rsplit("/", 1)[-1]
        calls.append((method, request))
        if method == "getUpdates":
            off = _json.loads(request.content).get("offset", 0)
            if off == 0:
                return httpx.Response(200, json={"ok": True, "result": [text("/start")]})
            done.set()
            return httpx.Response(200, json={"ok": True, "result": []})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    with respx.mock(assert_all_called=False) as m:
        m.route(host="api.telegram.org").mock(side_effect=tg)
        p = tgbot.Poller()
        p.start()
        assert done.wait(5)
        p.stop.set()
        p.thread.join(5)
        sent = [_json.loads(r.content) for meth, r in calls if meth == "sendMessage"]
        assert sent and sent[0]["chat_id"] == OWNER and "панель магазина" in sent[0]["text"]
        assert [meth for meth, _ in calls][:2] == ["deleteWebhook", "setMyCommands"]
        assert all("/bot123:test/" in str(r.url) for _, r in calls)
        r = tgbot.call("sendPhoto", files={"photo": ("a.jpg", b"jpgdata", "image/jpeg")}, chat_id=OWNER,
                       caption="x", reply_markup={"inline_keyboard": []})
        assert r == {"message_id": 1}
        body = calls[-1][1].content
        assert b"jpgdata" in body and b'name="reply_markup"' in body and b'{"inline_keyboard": []}' in body


def test_new_receipt_is_pushed_to_the_owner_as_photo(client, bot, monkeypatch):
    import time as _t

    from app import notify
    setup(client)
    monkeypatch.setattr(notify, "sent_log", None)  # the real path: background job → sendPhoto
    pid = receipt(client)
    for _ in range(50):
        if any(m == "sendPhoto" for m, _, _ in bot):
            break
        _t.sleep(0.05)
    photo = [p for m, p, _ in bot if m == "sendPhoto"]
    assert photo and photo[0]["chat_id"] == OWNER and pid in photo[0]["caption"]
