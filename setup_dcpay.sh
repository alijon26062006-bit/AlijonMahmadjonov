#!/usr/bin/env bash
# Установка бота приёма оплаты одной командой (на сервере с Ubuntu/Debian):
#
#   bash <(curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/refs/heads/claude/determined-mccarthy-ydszft/setup_dcpay.sh)
#
# Сам скачивает бота, ставит всё нужное и спрашивает по очереди:
#   1) токен бота от @BotFather;
#   2) api_id и api_hash с my.telegram.org;
#   3) «откройте бота и нажмите Старт» — так он узнаёт владельца;
#   4) адрес для API сайтов берёт сам — бесплатный, по IP сервера (свой домен:
#      DCPAY_DOMAIN=pay.mysite.tj), HTTPS ставится сам.
# Потом запускает бота как службу. Повторный запуск безопасен: обновляет код
# и спрашивает только то, чего не хватает.
set -euo pipefail

REPO_URL="https://github.com/alijon26062006-bit/AlijonMahmadjonov.git"
BRANCH="${DCPAY_BRANCH:-claude/determined-mccarthy-ydszft}"
WANT_DOMAIN="${DCPAY_DOMAIN:-}"   # свой домен; без него берём бесплатный адрес по IP

BOLD=$'\033[1m'; DIM=$'\033[90m'; GREEN=$'\033[32m'; RED=$'\033[31m'; YELLOW=$'\033[33m'; OFF=$'\033[0m'
say()  { printf '%s\n' "$*"; }
ok()   { printf '  %s✓%s %s\n' "$GREEN" "$OFF" "$*"; }
bad()  { printf '  %s✗%s %s\n' "$RED" "$OFF" "$*" >&2; }
warn() { printf '  %s!%s %s\n' "$YELLOW" "$OFF" "$*"; }
hint() { printf '  %s%s%s\n' "$DIM" "$*" "$OFF"; }
step() { printf '\n%s[%s/7] %s%s\n' "$BOLD" "$1" "$2" "$OFF"; }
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
      local before
      before="$(git -C "$ROOT" rev-parse HEAD)"
      if git -C "$ROOT" pull -q --ff-only 2>/dev/null; then
        ok "Обновлён до последней версии"
        # Скачался новый установщик — дальше работает уже он, а не старый.
        if [ "$(git -C "$ROOT" rev-parse HEAD)" != "$before" ]; then
          exec bash "$ROOT/setup_dcpay.sh" --after-bootstrap
        fi
      else
        ok "Уже на месте: $ROOT"
      fi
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

  # ── 6. Адрес API для сайтов (HTTPS) ───────────────────────────────────────
  step 6 "Адрес API для сайтов"
  setup_web

  # ── 7. Служба ─────────────────────────────────────────────────────────────
  step 7 "Запуск"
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

  check_web

  local bot_name
  bot_name="$("$PY" -m dcpay_server.check bot 2>/dev/null | awk '{print $3}')"
  say ""
  say "${GREEN}${BOLD}✅ Готово!${OFF}"
  say ""
  say "  Откройте @${bot_name:-ваш_бот} и отправьте ${BOLD}/admin${OFF} — это ваша админ-панель."
  say "  Чтобы самому принимать оплату — в панели нажмите «🏪 Мой магазин»."
  say "  Продавцам дайте ссылку: ${BOLD}https://t.me/${bot_name:-ваш_бот}${OFF}"
  if [ -n "$(env_get DCPAY_PUBLIC_URL)" ]; then
    say "  API для сайтов:        ${BOLD}$(env_get DCPAY_PUBLIC_URL)/api/v1${OFF}"
    say "  Документация:          ${BOLD}$(env_get DCPAY_PUBLIC_URL)/docs${OFF}"
  fi
  say ""
  hint "Логи:      journalctl -u dcpay -f"
  hint "Обновить:  bash $ROOT/setup_dcpay.sh   (ключи спрашивать не будет)"
  hint "Настройки: $ENV_FILE"
  hint "Свой домен: DCPAY_DOMAIN=pay.mysite.tj bash $ROOT/setup_dcpay.sh"
}

# ── HTTPS для API: Caddy сам получает и продлевает сертификат ─────────────────
public_ip() {
  curl -fsS4 --max-time 6 https://api.ipify.org 2>/dev/null \
    || curl -fsS4 --max-time 6 https://ifconfig.me 2>/dev/null \
    || hostname -I 2>/dev/null | awk '{print $1}'
}

port_free() {  # можно ли занять 127.0.0.1:порт
  python3 - "$1" <<'PY'
import socket, sys
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.bind(("127.0.0.1", int(sys.argv[1])))
except OSError:
    sys.exit(1)
PY
}

pick_port() {  # сохранённый порт, если свободен, иначе первый свободный
  local p
  for p in $1 8080 8787 18080 28080 38080; do
    if port_free "$p"; then printf '%s' "$p"; return 0; fi
  done
  return 1
}

port_listening() {  # кто-то принимает соединения на этом порту?
  python3 -c 'import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(s.connect_ex(("127.0.0.1", int(sys.argv[1]))) != 0)' "$1"
}

web_server() {  # кто слушает 80/443: nginx | caddy | apache2 | … | пусто
  local who=""
  if command -v ss >/dev/null 2>&1; then
    who="$($SUDO ss -ltnpH '( sport = :80 or sport = :443 )' 2>/dev/null \
           | grep -o 'users:(("[^"]*"' | head -1 | cut -d'"' -f2 || true)"
  fi
  if [ -z "$who" ]; then
    local svc
    for svc in nginx apache2 httpd caddy; do
      if $SUDO systemctl is-active --quiet "$svc" 2>/dev/null; then who="$svc"; break; fi
    done
  fi
  if [ -z "$who" ] && { port_listening 80 || port_listening 443; }; then
    who="другая программа"
  fi
  printf '%s' "$who"
}

nginx_owner_of() {  # какой ЧУЖОЙ файл nginx уже обслуживает этот домен
  $SUDO nginx -T 2>/dev/null | awk -v d="$1" '
    /^# configuration file /{ f=$4; sub(/:$/, "", f) }
    /^[ \t]*server_name[ \t]/{
      for (i = 2; i <= NF; i++) { n = $i; sub(/;$/, "", n)
        if (n == d && f !~ /\/dcpay(\.conf)?$/) { print f; exit } } }' || true
}

setup_nginx() {  # на сервере уже есть nginx: добавляем свой сайт и сертификат (certbot)
  local domain="$1" port="$2" conf link="" other
  if [ -d /etc/nginx/sites-available ] && [ -d /etc/nginx/sites-enabled ]; then
    conf=/etc/nginx/sites-available/dcpay; link=/etc/nginx/sites-enabled/dcpay
  else
    conf=/etc/nginx/conf.d/dcpay.conf
  fi
  ok "На сервере уже работает nginx — добавляю в него сайт $domain"
  other="$(nginx_owner_of "$domain")"
  if [ -n "$other" ]; then
    warn "Адрес $domain уже занят другим сайтом в nginx: $other"
    hint "Возьмите отдельный адрес: DCPAY_DOMAIN=pay.$domain bash $ROOT/setup_dcpay.sh"
    return 0
  fi
  # Убрать копию от ручной настройки, чтобы не было двух одинаковых сайтов.
  [ "$conf" != /etc/nginx/conf.d/dcpay.conf ] && $SUDO rm -f /etc/nginx/conf.d/dcpay.conf
  if ! { [ -f "$conf" ] && grep -q "server_name $domain;" "$conf" && grep -q "127.0.0.1:$port;" "$conf"; }; then
    $SUDO tee "$conf" >/dev/null <<NGINX
# DC Pay — создано setup_dcpay.sh
server {
    listen 80;
    server_name $domain;
    client_max_body_size 64k;
    location / {
        proxy_pass http://127.0.0.1:$port;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
NGINX
  fi
  [ -n "$link" ] && $SUDO ln -sf "$conf" "$link"
  if ! $SUDO nginx -t >/dev/null 2>&1; then
    $SUDO rm -f "$link" "$conf"
    warn "nginx не принял настройки — убрал их. Проверьте: nginx -t"
    return 0
  fi
  $SUDO systemctl reload nginx
  if ! command -v certbot >/dev/null 2>&1; then
    hint "Ставлю certbot (бесплатный сертификат HTTPS)"
    $SUDO apt-get update -qq || true
    $SUDO apt-get install -y -qq certbot python3-certbot-nginx >/dev/null 2>&1 \
      || { warn "Не удалось поставить certbot. Сайт пока работает только по http."; return 0; }
  fi
  if $SUDO certbot --nginx -d "$domain" --non-interactive --agree-tos \
       --register-unsafely-without-email --redirect --keep-until-expiring >/dev/null 2>&1; then
    ok "HTTPS настроен (nginx + certbot, продлевается сам)"
  else
    warn "certbot не смог выдать сертификат для $domain."
    hint "Проверьте, что у хостинга открыты порты 80 и 443. Подробности: sudo certbot --nginx -d $domain"
  fi
}

port_busy_by_other() {  # порт занят чем-то, кроме caddy?
  command -v ss >/dev/null 2>&1 || return 1
  local busy
  busy="$($SUDO ss -ltnpH "( sport = :$1 )" 2>/dev/null | grep -v '"caddy"' || true)"
  [ -n "$busy" ]
}

install_caddy() {
  command -v caddy >/dev/null 2>&1 && return 0
  command -v apt-get >/dev/null 2>&1 || return 1
  hint "Ставлю Caddy (веб-сервер с автоматическим HTTPS)"
  $SUDO apt-get update -qq || true
  if apt-cache show caddy >/dev/null 2>&1 && $SUDO apt-get install -y -qq caddy >/dev/null 2>&1; then
    return 0
  fi
  $SUDO apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https curl gnupg >/dev/null
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
    | $SUDO gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    | $SUDO tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  $SUDO apt-get update -qq && $SUDO apt-get install -y -qq caddy >/dev/null
}

clean_domain() {
  printf '%s' "$1" | tr -d '[:space:]' | sed -E 's#^[a-zA-Z]+://##; s#[/:].*$##' | tr 'A-Z' 'a-z'
}

is_domain() {
  grep -Eq '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$' <<<"$1"
}

# Бесплатный адрес из IP сервера: 185.22.10.5 → pay.185-22-10-5.sslip.io (или nip.io).
# Такие имена сами указывают на этот IP, покупать и настраивать ничего не надо.
# Приставка «pay.» — чтобы не столкнуться с другим сайтом на этом же сервере,
# который мог уже взять голый адрес 185-22-10-5.sslip.io.
free_domain() {
  local ip="$1" dashed name got
  dashed="$(printf '%s' "$ip" | tr . -)"
  for name in "pay.$dashed.sslip.io" "pay.$dashed.nip.io"; do
    got="$(getent ahostsv4 "$name" 2>/dev/null | awk 'NR==1{print $1}' || true)"
    if [ "$got" = "$ip" ]; then
      printf '%s' "$name"; return 0
    fi
  done
  printf '%s' "pay.$dashed.sslip.io"
}

setup_web() {
  local domain ip port wanted
  domain="$(env_get DCPAY_DOMAIN)"
  wanted="$(clean_domain "${WANT_DOMAIN:-}")"
  ip="$(public_ip || true)"

  if [ -n "$wanted" ]; then
    # Свой домен: DCPAY_DOMAIN=pay.mysite.tj bash setup_dcpay.sh
    is_domain "$wanted" || die "DCPAY_DOMAIN=$wanted — это не домен. Пример: pay.mysite.tj"
    domain="$wanted"
  elif [ -z "$domain" ] || [ -n "${DCPAY_RESET_DOMAIN:-}" ]; then
    if [ -n "$ip" ]; then
      domain="$(free_domain "$ip")"
      ok "Взял бесплатный адрес — покупать домен не нужно"
    else
      warn "Не смог узнать IP сервера, поэтому бесплатный адрес не подобрать."
      while true; do
        read -r -p "  Введите домен (например pay.mysite.tj): " domain
        domain="$(clean_domain "$domain")"
        is_domain "$domain" && break
        bad "Это не похоже на домен. Пример: pay.mysite.tj"
      done
    fi
  fi
  env_set DCPAY_DOMAIN "$domain"
  env_set DCPAY_PUBLIC_URL "https://$domain"
  ok "Адрес: https://$domain"
  case "$domain" in
    *.sslip.io|*.nip.io)
      hint "Захотите свой домен — направьте его A-запись на ${ip:-IP сервера} и запустите:"
      hint "DCPAY_DOMAIN=pay.mysite.tj bash $ROOT/setup_dcpay.sh" ;;
    *)
      if [ -n "$ip" ] && command -v getent >/dev/null 2>&1; then
        local resolved
        resolved="$(getent ahostsv4 "$domain" 2>/dev/null | awk 'NR==1{print $1}' || true)"
        if [ -z "$resolved" ]; then
          warn "Домен $domain пока не находится в DNS. Добавьте A-запись → $ip (обновляется до часа)."
        elif [ "$resolved" != "$ip" ]; then
          warn "Домен $domain указывает на $resolved, а у сервера IP $ip. Исправьте A-запись."
        fi
      fi ;;
  esac

  # Наш бот на этом шаге остановлен, значит занятый порт держит другая программа.
  port="$(pick_port "$(env_get DCPAY_API_PORT)")" || die "Не нашёл свободный порт для API."
  env_set DCPAY_API_PORT "$port"
  env_set DCPAY_API_HOST 127.0.0.1
  ok "API внутри сервера: http://127.0.0.1:$port"

  local web
  web="$(web_server)"
  case "$web" in
    nginx) setup_nginx "$domain" "$port"; return 0 ;;
    caddy|"") ;;
    *) warn "Порты 80/443 занимает $web. Настроить его сам не могу."
       hint "Добавьте в $web: https://$domain → http://127.0.0.1:$port"
       return 0 ;;
  esac
  if ! install_caddy; then
    warn "Не удалось поставить Caddy. API работает на http://127.0.0.1:$port — нужен веб-сервер с HTTPS."
    return 0
  fi

  $SUDO mkdir -p /etc/caddy
  $SUDO tee /etc/caddy/dcpay.caddy >/dev/null <<CADDY
# DC Pay — создано setup_dcpay.sh
$domain {
	encode gzip
	reverse_proxy 127.0.0.1:$port
}
CADDY
  if [ ! -f /etc/caddy/Caddyfile ] || grep -q 'usr/share/caddy' /etc/caddy/Caddyfile; then
    # Стандартная «страница-заглушка» Caddy — заменяем.
    [ -f /etc/caddy/Caddyfile ] && $SUDO cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak
    printf 'import /etc/caddy/dcpay.caddy\n' | $SUDO tee /etc/caddy/Caddyfile >/dev/null
  elif ! grep -q 'dcpay.caddy' /etc/caddy/Caddyfile; then
    printf '\nimport /etc/caddy/dcpay.caddy\n' | $SUDO tee -a /etc/caddy/Caddyfile >/dev/null
  fi
  if ! $SUDO caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
    warn "Настройки Caddy с ошибкой — проверьте /etc/caddy/Caddyfile"
    return 0
  fi
  if command -v ufw >/dev/null 2>&1 && grep -q "Status: active" <<<"$($SUDO ufw status 2>/dev/null)"; then
    $SUDO ufw allow 80/tcp >/dev/null && $SUDO ufw allow 443/tcp >/dev/null && ok "Открыл порты 80 и 443"
  fi
  $SUDO systemctl enable caddy >/dev/null 2>&1 || true
  $SUDO systemctl reload caddy >/dev/null 2>&1 || $SUDO systemctl restart caddy
  ok "HTTPS настроен (Caddy)"
}

check_web() {
  local url _
  url="$(env_get DCPAY_PUBLIC_URL)"
  [ -n "$url" ] || return 0
  local port body
  port="$(env_get DCPAY_API_PORT)"
  # Сначала внутри сервера: отвечает ли именно наш бот (а не чужая программа).
  body="$(curl -fsS --max-time 5 "http://127.0.0.1:$port/api/v1/health" 2>/dev/null || true)"
  if ! grep -q '"version"' <<<"$body"; then
    warn "На порту $port отвечает не наш бот. Смотрите: journalctl -u dcpay -n 30"
    return 0
  fi
  hint "Проверяю $url (первый раз сертификат выдаётся до минуты)…"
  for _ in $(seq 1 12); do
    body="$(curl -fsS --max-time 8 "$url/api/v1/health" 2>/dev/null || true)"
    if grep -q '"version"' <<<"$body"; then
      ok "API отвечает: $url/api/v1"
      return 0
    fi
    sleep 5
  done
  warn "По адресу $url пока отвечает не наш бот (или никто)."
  hint "Проверьте, что у хостинга открыты порты 80 и 443."
  hint "Подробности: journalctl -u caddy -n 30   или   sudo nginx -T | grep -n $(env_get DCPAY_DOMAIN)"
}

# Всё в функциях, поэтому работает и «curl … | bash»: вопросы читаем с терминала.
if [ -t 0 ]; then
  main "$@"
elif [ -r /dev/tty ]; then
  main "$@" </dev/tty
else
  main "$@"
fi
