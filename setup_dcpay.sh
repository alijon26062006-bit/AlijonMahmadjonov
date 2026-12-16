#!/usr/bin/env bash
# Установка бота приёма оплаты на свой сервер одной командой:
#
#   bash setup_dcpay.sh
#
# Ставит всё нужное, спрашивает токен бота и ключи Telegram (api_id, api_hash),
# сам создаёт ключ шифрования и запускает бота как службу. Повторный запуск
# безопасен: ключи спросит заново, только если их нет или они не подошли.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

ROOT="$PWD"
ENV_FILE="$ROOT/.env.dcpay"
VENV="$ROOT/.venv-dcpay"

BOLD=$'\033[1m'; DIM=$'\033[90m'; GREEN=$'\033[32m'; RED=$'\033[31m'; OFF=$'\033[0m'
say()  { printf '%s\n' "$*"; }
ok()   { printf '  %s✓%s %s\n' "$GREEN" "$OFF" "$*"; }
bad()  { printf '  %s✗%s %s\n' "$RED" "$OFF" "$*" >&2; }
hint() { printf '  %s%s%s\n' "$DIM" "$*" "$OFF"; }
step() { printf '\n%s[%s/4] %s%s\n' "$BOLD" "$1" "$2" "$OFF"; }
die()  { bad "$*"; exit 1; }

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
  command -v sudo >/dev/null 2>&1 || die "Нужны права root. Запусти от root или поставь sudo."
  SUDO="sudo"
fi
[ -t 0 ] || die "Запусти в обычном терминале: скрипт спрашивает ключи."
command -v systemctl >/dev/null 2>&1 || die "На сервере нет systemd. Напиши мне, какая у тебя система."

env_get() { [ -f "$ENV_FILE" ] && grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- || true; }
env_set() {  # ключ значение
  touch "$ENV_FILE"; chmod 600 "$ENV_FILE"
  grep -vE "^$1=" "$ENV_FILE" > "$ENV_FILE.tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$ENV_FILE.tmp"
  mv "$ENV_FILE.tmp" "$ENV_FILE"; chmod 600 "$ENV_FILE"
}
ask() {  # ключ вопрос [secret]
  local value=""
  while [ -z "$value" ]; do
    if [ "${3:-}" = "secret" ]; then read -r -s -p "  $2: " value; printf '\n'
    else read -r -p "  $2: " value; fi
    value="$(printf '%s' "$value" | tr -d '[:space:]')"
  done
  env_set "$1" "$value"
}

say ""
say "${BOLD}Установка бота приёма оплаты${OFF}"
hint "Оплата на карту «Душанбе Сити» с автоматической проверкой. Это займёт несколько минут."

# ── 1. Python и библиотеки ─────────────────────────────────────────────────
step 1 "Python и библиотеки"
command -v python3 >/dev/null 2>&1 || die "Не найден python3. Установи: apt install python3"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || die "Нужен Python 3.10 или новее."
if ! python3 -c 'import venv, ensurepip' >/dev/null 2>&1; then
  command -v apt-get >/dev/null 2>&1 || die "Поставь пакет python3-venv и запусти ещё раз."
  hint "Доставляю python3-venv"
  $SUDO apt-get update -qq && $SUDO apt-get install -y -qq python3-venv >/dev/null
fi
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV" || die "Не удалось создать $VENV"
"$VENV/bin/python" -m pip install --quiet --upgrade pip setuptools wheel >/dev/null 2>&1 || true
"$VENV/bin/python" -m pip install --quiet -r dcpay_server/requirements.txt \
  || die "Не удалось поставить библиотеки. Проверь интернет и запусти ещё раз."
"$VENV/bin/python" -c 'import dcpay_server.bot, dcpay_server.listener' \
  || die "Код не запускается. Пришли мне эту ошибку."
ok "Готово"

# ── 2. Ключи ───────────────────────────────────────────────────────────────
step 2 "Ключи"
hint "Токен бота: в Telegram открой @BotFather, отправь /newbot и скопируй токен."
hint "api_id и api_hash: зайди на my.telegram.org → API development tools → создай приложение."
hint "При вводе секретов символы не видны, это нормально."
[ -n "$(env_get DCPAY_BOT_TOKEN)" ] || ask DCPAY_BOT_TOKEN "Токен бота" secret
[ -n "$(env_get TG_API_ID)" ]       || ask TG_API_ID "api_id (число)"
[ -n "$(env_get TG_API_HASH)" ]     || ask TG_API_HASH "api_hash" secret

# Ключ шифрования сессий создаётся ОДИН раз. Если его потерять или заменить,
# все продавцы должны будут подключить банк заново.
if [ -z "$(env_get DCPAY_SECRET_KEY)" ]; then
  env_set DCPAY_SECRET_KEY "$("$VENV/bin/python" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
  ok "Создан ключ шифрования (хранится в .env.dcpay — не удаляй этот файл)"
fi

if [ -z "$(env_get DCPAY_ADMIN_IDS)" ]; then
  hint "Твой Telegram id даёт доступ к /admin (статистика). Узнать: @userinfobot. Enter — пропустить."
  read -r -p "  Твой Telegram id: " ADMIN_ID
  ADMIN_ID="$(printf '%s' "$ADMIN_ID" | tr -cd '0-9,')"
  [ -n "$ADMIN_ID" ] && env_set DCPAY_ADMIN_IDS "$ADMIN_ID"
fi

BOT_NAME=""
while true; do
  set +e; CHECK="$("$VENV/bin/python" -m dcpay_server.check 2>&1)"; CODE=$?; set -e
  BOT_NAME="$(printf '%s\n' "$CHECK" | awk '$1=="BOT" && $2=="ok" {print $3}')"
  case "$CODE" in
    0) ok "Бот @$BOT_NAME и ключи Telegram работают"; break ;;
    1) bad "Токен бота не подошёл."; ask DCPAY_BOT_TOKEN "Токен бота" secret ;;
    2) bad "api_id или api_hash не подошли."
       ask TG_API_ID "api_id (число)"; ask TG_API_HASH "api_hash" secret ;;
    3) bad "Не подошли ни токен, ни api_id/api_hash."
       ask DCPAY_BOT_TOKEN "Токен бота" secret
       ask TG_API_ID "api_id (число)"; ask TG_API_HASH "api_hash" secret ;;
    *) bad "Не удалось проверить ключи: нет связи с Telegram."
       printf '%s\n' "$CHECK" | sed 's/^/    /'
       hint "Ключи сохранены. Продолжаю, но если бот не заработает, причина здесь."
       break ;;
  esac
done

# ── 3. Служба ──────────────────────────────────────────────────────────────
step 3 "Служба (бот работает постоянно и сам поднимается после перезагрузки)"
RUN_USER="$(stat -c %U "$ROOT")"
mkdir -p "$ROOT/data"
$SUDO chown -R "$RUN_USER" "$VENV" "$ENV_FILE" "$ROOT/data"
$SUDO tee /etc/systemd/system/dcpay.service >/dev/null <<UNIT
[Unit]
Description=DC Pay: приём оплаты на карту Душанбе Сити (Telegram-бот)
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=$ROOT
ExecStart=$VENV/bin/python -m dcpay_server
Restart=always
RestartSec=5
User=$RUN_USER

[Install]
WantedBy=multi-user.target
UNIT
$SUDO systemctl daemon-reload
$SUDO systemctl enable dcpay >/dev/null 2>&1
$SUDO systemctl restart dcpay
ok "Служба dcpay создана"

# ── 4. Проверка ────────────────────────────────────────────────────────────
step 4 "Проверка"
sleep 6
if $SUDO systemctl is-active --quiet dcpay; then
  ok "Бот работает"
else
  $SUDO journalctl -u dcpay -n 25 --no-pager || true
  die "Бот не запустился. Пришли мне строки выше."
fi

say ""
say "${GREEN}${BOLD}Готово.${OFF}"
say "  1. Открой в Telegram бота ${BOLD}@${BOT_NAME:-своего_бота}${OFF} и нажми /start."
say "  2. Выбери язык, впиши название магазина и номер карты."
say "  3. Подключи Telegram, куда приходят уведомления от @dc_next_bot."
say "  4. Нажми «🧾 Новый счёт» и отправь ссылку покупателю."
say ""
hint "Логи: journalctl -u dcpay -f     Обновить: git pull && sudo systemctl restart dcpay"
hint "Статистика в боте: /admin (если указал свой id)"
