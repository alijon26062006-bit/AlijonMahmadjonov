#!/usr/bin/env bash
# The owner's Telegram bot: notifications + panel (receipts, analytics, clients).
# Asks for the bot token from @BotFather (input is hidden) and your Telegram ID, saves them to shop.env,
# restarts the site and sends you a test message. The token never appears on the screen or in logs.
#   sudo bash shop-backend/deploy/telegram.sh               — set up or change
#   sudo bash shop-backend/deploy/telegram.sh --if-missing  — (update.sh) asks only when not set up yet
source "$(dirname "$0")/lib.sh"
need_root "$@"
[ -f "$ENV_FILE" ] || die "Сайт ещё не установлен. Сначала: sudo bash install.sh"
mode="${1:-}"

TG_API="${TG_API:-https://api.telegram.org}"
tg_api() {  # tg_api TOKEN METHOD [name=value ...] → JSON on stdout. The URL with the token goes through
  local token="$1" method="$2"; shift 2  # stdin, so it never shows up in the process list
  local args=()
  for a in "$@"; do args+=(--data-urlencode "$a"); done
  printf 'url = "%s/bot%s/%s"\n' "$TG_API" "$token" "$method" | curl -s -m 20 -K - "${args[@]}" || true
}
json_get() { python3 -c 'import json,sys
try:
    d=json.load(sys.stdin)
except Exception:
    sys.exit(1)
for k in sys.argv[1].split("."):
    d=d.get(k) if isinstance(d,dict) else None
print("" if d is None else d)' "$1"; }

bot_name() { tg_api "$1" getMe | json_get result.username 2>/dev/null || true; }

owner_var() {  # which setting holds the owner's ID: TG_ADMIN_CHAT_ID, or TG_OWNER_ID when that chat is a group
  local chat; chat="$(env_get TG_ADMIN_CHAT_ID)"
  if [[ "$chat" == -* ]]; then echo TG_OWNER_ID; else echo TG_ADMIN_CHAT_ID; fi
}

token="$(env_get TG_BOT_TOKEN)"
ovar="$(owner_var)"
owner="$(env_get "$ovar")"

if [ "$mode" = "--if-missing" ] && [ -n "$token" ] && [[ "$owner" =~ ^[0-9]{3,20}$ ]]; then
  name="$(bot_name "$token")"
  if [ -n "$name" ]; then ok "Telegram-бот работает: @$name (чеки, аналитика, пользователи)"; exit 0; fi
  warn "Telegram не принимает токен бота (или нет связи с api.telegram.org). Настроить заново: sudo bash $DEPLOY_DIR/telegram.sh"
  exit 1
fi
if [ ! -t 0 ]; then
  warn "Telegram-бот не настроен. Чтобы настроить: sudo bash $DEPLOY_DIR/telegram.sh"
  exit 0
fi

say "Telegram-бот для управления магазином"
if [ -z "$token" ] || [ "$mode" != "--if-missing" ]; then
  printf 'Создайте бота у @BotFather (команда /newbot) и вставьте его токен сюда.\n'
  printf 'Символы при вставке не видны — так и задумано. Пустой Enter — пропустить: '
  IFS= read -rs new || true; echo
  new="${new//$'\r'/}"; new="${new//[[:space:]]/}"; new="${new#TG_BOT_TOKEN=}"
  new="${new#\"}"; new="${new%\"}"; new="${new#\'}"; new="${new%\'}"
  if [ -z "$new" ]; then
    [ -n "$token" ] || { warn "Пропущено. Настроить позже: sudo bash $DEPLOY_DIR/telegram.sh"; exit 0; }
  else
    [[ "$new" =~ ^[0-9]{5,15}:[A-Za-z0-9_-]{30,60}$ ]] || die "Это не похоже на токен бота (вида 123456789:AA...). Ничего не сохранено."
    name="$(bot_name "$new")"
    [ -n "$name" ] || die "Telegram не принял этот токен (или нет связи с api.telegram.org). Ничего не сохранено."
    token="$new"
    env_set TG_BOT_TOKEN "$token"
    ok "Токен сохранён: бот @$name"
    systemctl restart shop; wait_healthy || warn "Сайт не отвечает после перезапуска: journalctl -u shop -n 50"
  fi
fi
name="$(bot_name "$token")"
[ -n "$name" ] || die "Telegram не принимает сохранённый токен. Запустите ещё раз и вставьте новый токен."

if ! [[ "$owner" =~ ^[0-9]{3,20}$ ]] || [ "$mode" != "--if-missing" ]; then
  printf '\nОткройте в Telegram бота @%s и нажмите «Start» (или напишите /start).\n' "$name"
  printf 'Бот пришлёт ваш Telegram ID (только цифры). Вставьте его сюда'
  [ -n "$owner" ] && printf ' (Enter — оставить %s)' "$owner"
  printf ': '
  IFS= read -r id || true
  id="${id//[[:space:]]/}"
  if [ -n "$id" ]; then
    [[ "$id" =~ ^[0-9]{3,20}$ ]] || die "ID — это только цифры. Ничего не сохранено."
    owner="$id"
    env_set "$ovar" "$owner"
    ok "Ваш ID сохранён ($ovar). Бот будет слушаться только вас."
    systemctl restart shop; wait_healthy || warn "Сайт не отвечает после перезапуска: journalctl -u shop -n 50"
  fi
fi
[[ "$owner" =~ ^[0-9]{3,20}$ ]] || { warn "ID не указан — бот пока никого не слушается. Запустите ещё раз."; exit 1; }

res="$(tg_api "$token" sendMessage "chat_id=$owner" "text=✅ Бот подключён к магазину. Нажмите /start — откроется меню: чеки, аналитика, пользователи.")"
if [ "$(printf '%s' "$res" | json_get ok 2>/dev/null)" = "True" ]; then
  ok "Готово! Бот @$name прислал вам сообщение — откройте Telegram и нажмите /start."
else
  warn "Не получилось написать вам. Откройте @$name, нажмите Start и запустите ещё раз: sudo bash $DEPLOY_DIR/telegram.sh"
  exit 1
fi
