#!/usr/bin/env bash
# Установка бота приёма оплаты одной командой (на сервере с Ubuntu/Debian):
#
#   bash <(curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/refs/heads/claude/determined-mccarthy-ydszft/setup_dcpay.sh)
#
# Сам скачивает бота, ставит всё нужное и спрашивает по очереди:
#   1) токен бота от @BotFather;
#   2) api_id и api_hash с my.telegram.org;
#   3) «откройте бота и нажмите Старт» — так он узнаёт владельца.
# Потом запускает бота как службу. Повторный запуск безопасен: обновляет код
# и спрашивает только то, чего не хватает.
set -euo pipefail

REPO_URL="https://github.com/alijon26062006-bit/AlijonMahmadjonov.git"
BRANCH="${DCPAY_BRANCH:-claude/determined-mccarthy-ydszft}"

BOLD=$'\033[1m'; DIM=$'\033[90m'; GREEN=$'\033[32m'; RED=$'\033[31m'; YELLOW=$'\033[33m'; OFF=$'\033[0m'
say()  { printf '%s\n' "$*"; }
ok()   { printf '  %s✓%s %s\n' "$GREEN" "$OFF" "$*"; }
bad()  { printf '  %s✗%s %s\n' "$RED" "$OFF" "$*" >&2; }
warn() { printf '  %s!%s %s\n' "$YELLOW" "$OFF" "$*"; }
hint() { printf '  %s%s%s\n' "$DIM" "$*" "$OFF"; }
step() { printf '\n%s[%s/6] %s%s\n' "$BOLD" "$1" "$2" "$OFF"; }
die()  { bad "$*"; exit 1; }

SUDO=""
need_root() {
  if [ "$(id -u)" -ne 0 ]; then
    command -v sudo >/dev/null 2>&1 || die "Нужны права root. Зайди как root или поставь sudo."
    SUDO="sudo"
  fi
}

# ── 1. Скачать бота, если скрипт запущен не из папки с ним ──────────────────
bootstrap() {
  local here
  here="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
  if [ -n "$here" ] && [ -d "$here/dcpay_server" ]; then
    ROOT="$here"
    step 1 "Код бота"
    if [ -d "$ROOT/.git" ] && git -C "$ROOT" rev-parse --abbrev-ref HEAD >/dev/null 2>&1; then
      git -C "$ROOT" pull -q --ff-only 2>/dev/null && ok "Обновлён до последней версии" || ok "Уже на месте: $ROOT"
    else
      ok "Уже на месте: $ROOT"
    fi
    return
  fi

  step 1 "Скачиваю бота"
  if ! command -v git >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || die "Нужен git. Установи его и запусти ещё раз."
    hint "Ставлю git"
    $SUDO apt-get update -qq && $SUDO apt-get install -y -qq git >/dev/null
  fi
  local dir="${DCPAY_DIR:-}"
  if [ -z "$dir" ]; then
    if [ "$(id -u)" -eq 0 ]; then dir=/opt/dcpay; else dir="$HOME/dcpay"; fi
  fi
  if [ -d "$dir/.git" ]; then
    git -C "$dir" fetch -q origin "$BRANCH"
    git -C "$dir" checkout -q "$BRANCH"
    git -C "$dir" pull -q --ff-only origin "$BRANCH"
    ok "Обновил: $dir"
  else
    git clone -q --branch "$BRANCH" "$REPO_URL" "$dir" || die "Не удалось скачать. Проверь интернет на сервере."
    ok "Скачал в $dir"
  fi
  exec bash "$dir/setup_dcpay.sh" --after-bootstrap
}

main() {
  need_root
  [ -t 0 ] || die "Запусти в обычном терминале: установка задаёт вопросы."
  command -v systemctl >/dev/null 2>&1 || die "На сервере нет systemd. Напиши мне, какая у тебя система."

  if [ "${1:-}" = "--after-bootstrap" ]; then
    ROOT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
  else
    say ""
    say "${BOLD}💳 Установка бота приёма оплаты${OFF}"
    hint "Оплата на карту «Душанбе Сити» с автоматической проверкой. Займёт 3–5 минут."
    bootstrap
  fi
  cd "$ROOT"
  ENV_FILE="$ROOT/.env.dcpay"
  VENV="$ROOT/.venv-dcpay"
  PY="$VENV/bin/python"

  env_get() { [ -f "$ENV_FILE" ] && grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- || true; }
  env_set() {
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

  # ── 2. Python и библиотеки ────────────────────────────────────────────────
  step 2 "Python и библиотеки"
  command -v python3 >/dev/null 2>&1 || { hint "Ставлю Python"; $SUDO apt-get update -qq; $SUDO apt-get install -y -qq python3 >/dev/null; }
  python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || die "Нужен Python 3.10 или новее."
  if ! python3 -c 'import venv, ensurepip' >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || die "Поставь пакет python3-venv и запусти ещё раз."
    hint "Ставлю python3-venv"
    $SUDO apt-get update -qq && $SUDO apt-get install -y -qq python3-venv >/dev/null
  fi
  [ -x "$PY" ] || python3 -m venv "$VENV" || die "Не удалось создать $VENV"
  "$PY" -m pip install --quiet --upgrade pip setuptools wheel >/dev/null 2>&1 || true
  "$PY" -m pip install --quiet -r dcpay_server/requirements.txt \
    || die "Не удалось поставить библиотеки. Проверь интернет и запусти ещё раз."
  "$PY" -c 'import dcpay_server.bot, dcpay_server.admin, dcpay_server.listener' \
    || die "Код не запускается. Пришли мне эту ошибку."
  ok "Готово"

  # Пока идёт настройка, старый бот не должен забирать сообщения.
  $SUDO systemctl stop dcpay >/dev/null 2>&1 || true

  # ── 3. Токен бота ─────────────────────────────────────────────────────────
  step 3 "Токен бота"
  local code name
  while true; do
    if [ -z "$(env_get DCPAY_BOT_TOKEN)" ]; then
      hint "В Telegram откройте @BotFather → отправьте /newbot → придумайте имя → скопируйте токен."
      hint "Токен похож на 1234567890:AAHk… При вставке символы не видны — это нормально."
      ask DCPAY_BOT_TOKEN "Вставьте токен бота" secret
    fi
    set +e; name="$("$PY" -m dcpay_server.check bot 2>/dev/null)"; code=$?; set -e
    case "$code" in
      0) ok "Бот найден: @$(printf '%s' "$name" | awk '{print $3}')"; break ;;
      4) warn "Нет связи с Telegram. Проверяю ещё раз через 5 секунд…"; sleep 5 ;;
      *) bad "Токен не подошёл. Скопируйте его у @BotFather ещё раз целиком."; env_set DCPAY_BOT_TOKEN "" ;;
    esac
  done

  # ── 4. Ключи Telegram для чтения уведомлений банка ────────────────────────
  step 4 "Ключи Telegram (api_id и api_hash)"
  if [ -z "$(env_get TG_API_ID)" ] || [ -z "$(env_get TG_API_HASH)" ]; then
    hint "Они нужны, чтобы бот мог читать уведомления @dc_next_bot у продавцов."
    hint "1. Откройте my.telegram.org и войдите по своему номеру (код придёт в Telegram)."
    hint "2. Нажмите «API development tools»."
    hint "3. App title: DCPay, Short name: dcpay → «Create application»."
    hint "4. Скопируйте App api_id (число) и App api_hash (32 символа)."
  fi
  while true; do
    [ -n "$(env_get TG_API_ID)" ]   || ask TG_API_ID "api_id"
    [ -n "$(env_get TG_API_HASH)" ] || ask TG_API_HASH "api_hash" secret
    set +e; "$PY" -m dcpay_server.check api >/dev/null 2>&1; code=$?; set -e
    case "$code" in
      0) ok "Ключи подошли"; break ;;
      4) warn "Нет связи с Telegram. Проверяю ещё раз через 5 секунд…"; sleep 5 ;;
      *) bad "api_id или api_hash не подошли. Скопируйте их с my.telegram.org ещё раз."
         env_set TG_API_ID ""; env_set TG_API_HASH "" ;;
    esac
  done

  # Ключ шифрования создаётся ОДИН раз. Если его потерять или заменить,
  # всем продавцам придётся подключать банк заново.
  if [ -z "$(env_get DCPAY_SECRET_KEY)" ]; then
    env_set DCPAY_SECRET_KEY "$("$PY" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
    ok "Создан ключ шифрования (лежит в .env.dcpay — не удаляйте этот файл)"
  fi

  # ── 5. Владелец ───────────────────────────────────────────────────────────
  step 5 "Владелец бота"
  if [ -n "$(env_get DCPAY_OWNER_ID)" ] && [ -z "${DCPAY_RESET_OWNER:-}" ]; then
    ok "Владелец уже назначен: id $(env_get DCPAY_OWNER_ID)"
    hint "Назначить заново: DCPAY_RESET_OWNER=1 bash setup_dcpay.sh"
  else
    local owner=""
    set +e; owner="$("$PY" -m dcpay_server.claim_owner)"; code=$?; set -e
    case "$code" in
      0) env_set DCPAY_OWNER_ID "$owner"; ok "Владелец: id $owner. Вам пришло сообщение в Telegram." ;;
      2) warn "Никто не нажал «Старт» за 15 минут. Бот запустится без владельца."
         hint "Назначить позже: DCPAY_RESET_OWNER=1 bash setup_dcpay.sh" ;;
      *) warn "Не удалось назначить владельца (нет связи с Telegram). Запустите установку ещё раз." ;;
    esac
  fi

  # ── 6. Служба ─────────────────────────────────────────────────────────────
  step 6 "Запуск"
  local run_user
  run_user="$(stat -c %U "$ROOT")"
  mkdir -p "$ROOT/data"
  $SUDO chown -R "$run_user" "$VENV" "$ENV_FILE" "$ROOT/data"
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
User=$run_user

[Install]
WantedBy=multi-user.target
UNIT
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable dcpay >/dev/null 2>&1
  $SUDO systemctl restart dcpay
  sleep 6
  if $SUDO systemctl is-active --quiet dcpay; then
    ok "Бот работает и сам запустится после перезагрузки сервера"
  else
    $SUDO journalctl -u dcpay -n 25 --no-pager || true
    die "Бот не запустился. Пришлите мне строки выше."
  fi

  local bot_name
  bot_name="$("$PY" -m dcpay_server.check bot 2>/dev/null | awk '{print $3}')"
  say ""
  say "${GREEN}${BOLD}✅ Готово!${OFF}"
  say ""
  say "  Откройте @${bot_name:-ваш_бот} и отправьте ${BOLD}/admin${OFF} — это ваша админ-панель."
  say "  Чтобы самому принимать оплату — в панели нажмите «🏪 Мой магазин»."
  say "  Продавцам дайте ссылку: ${BOLD}https://t.me/${bot_name:-ваш_бот}${OFF}"
  say ""
  hint "Логи:      journalctl -u dcpay -f"
  hint "Обновить:  bash $ROOT/setup_dcpay.sh   (ключи спрашивать не будет)"
  hint "Настройки: $ENV_FILE"
}

# Всё в функциях, поэтому работает и «curl … | bash»: вопросы читаем с терминала.
if [ -t 0 ]; then
  main "$@"
elif [ -r /dev/tty ]; then
  main "$@" </dev/tty
else
  main "$@"
fi
