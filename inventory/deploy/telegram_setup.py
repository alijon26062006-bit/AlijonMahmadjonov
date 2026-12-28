"""Разговор с Telegram во время установки. Только стандартная библиотека.

check         проверить токен, напечатать имя бота
claim         дождаться «Старт» от владельца, напечатать его Telegram ID
done <адрес>  прислать владельцу кнопку приложения
Токен приходит в переменной BOT_TOKEN. Ответ печатается в stdout, всё для человека в stderr.
"""
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.request

API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
TOKEN = os.environ["BOT_TOKEN"]


class Refused(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def call(method, _wait=20, **params):
    rq = urllib.request.Request(f"{API}/bot{TOKEN}/{method}", json.dumps(params).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(rq, timeout=_wait) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        raise Refused(e.code, e.read().decode(errors="replace")[:200]) from None


def say(*a):
    print(*a, file=sys.stderr, flush=True)


def ask(question):
    with open("/dev/tty", "r+b", buffering=0) as t:
        t.write(question.encode())
        return t.readline().decode(errors="replace").strip().lower()


def check():
    try:
        me = call("getMe")
    except Refused as e:
        if e.code in (401, 404):
            say("  Telegram не принял этот токен. Скопируйте его в @BotFather целиком.")
            sys.exit(2)
        raise
    hook = call("getWebhookInfo").get("url")
    if hook:
        say(f"  Внимание: бот @{me['username']} сейчас подключён к другой программе.")
        if ask("  Забрать его для ревизии? Там он перестанет отвечать. Напишите да или нет: ") not in ("да", "д", "yes", "y"):
            say("  Хорошо. Создайте в @BotFather нового бота и вставьте его токен.")
            sys.exit(2)
    print(me["username"])


def claim():
    name = call("getMe")["username"]
    call("deleteWebhook")
    old = call("getUpdates", offset=-1, timeout=0)                    # прежние сообщения не в счёт
    offset = old[-1]["update_id"] + 1 if old else 0
    code = "own_" + secrets.token_hex(6)
    say(f"\n  Откройте эту ссылку на своём телефоне и нажмите «Старт»:\n\n      https://t.me/{name}?start={code}\n\n  Жду. Кто нажмёт, тот станет владельцем всех магазинов, поэтому ссылку никому не давайте.")
    refused, clash, told = set(), 0, time.time()
    while True:
        try:
            ups = updates(offset)
            clash = 0
        except Refused as e:
            if e.code == 409:                                         # этого бота прямо сейчас опрашивает другая программа
                clash += 1
                if clash > 3:
                    say("\n  Этот бот уже работает в другой программе. Остановите её или создайте в @BotFather нового бота.")
                    sys.exit(3)
            time.sleep(3)
            continue
        except OSError:
            time.sleep(3)
            continue
        for u in ups:
            offset = u["update_id"] + 1
            m = u.get("message") or {}
            who, text = m.get("from") or {}, m.get("text") or ""
            if (m.get("chat") or {}).get("type") != "private" or who.get("is_bot") or not re.match(r"/start\b", text) or who["id"] in refused:
                continue
            label = " ".join(x for x in (who.get("first_name"), who.get("last_name")) if x) + (f" (@{who['username']})" if who.get("username") else "")
            label = "".join(c for c in label if c.isprintable())
            if text.split()[1:] != [code]:                            # «Старт» нажали не по ссылке: это мог быть кто угодно
                if ask(f"\n  «Старт» нажал человек: {label}, ID {who['id']}. Это вы? Напишите да или нет: ") not in ("да", "д", "yes", "y"):
                    refused.add(who["id"])
                    say("  Хорошо, жду дальше.")
                    continue
            updates(offset, 0)                                   # это сообщение уже обработано
            try:
                call("sendMessage", chat_id=who["id"], text="Готово, вы владелец. Программа ставится на сервер, это займёт 5–15 минут. Когда всё будет готово, я пришлю кнопку.")
            except (Refused, OSError):
                pass
            say(f"  Владелец: {label}, ID {who['id']}")
            print(who["id"])
            return
        if time.time() - told > 90:
            told = time.time()
            say("  Всё ещё жду «Старт» по ссылке выше…")


def updates(offset, wait=25):
    return call("getUpdates", wait + 15, offset=offset, timeout=wait, allowed_updates=["message"])


def done(url):
    for uid in os.environ["OWNERS"].split(","):
        try:
            call("sendMessage", chat_id=int(uid), text="Ревизия установлена. Откройте приложение и создайте первый магазин.",
                 reply_markup={"inline_keyboard": [[{"text": "Открыть приложение", "web_app": {"url": url}}]]})
        except (Refused, OSError):
            say("  Не смог написать вам в Telegram. Откройте бота и нажмите «Старт».")


if __name__ == "__main__":
    try:
        {"check": check, "claim": claim, "done": done}[sys.argv[1]](*sys.argv[2:])
    except (OSError, Refused) as e:
        if isinstance(e, Refused) and e.code == 409:
            say("  Этот бот уже работает в другой программе. Остановите её или создайте в @BotFather нового бота.")
            sys.exit(3)
        say("  Нет связи с Telegram:", type(e).__name__, "" if isinstance(e, Refused) else str(e)[:120])
        sys.exit(4)
