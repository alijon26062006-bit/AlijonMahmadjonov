#!/usr/bin/env bash
# Установка и обновление на своём сервере (Ubuntu 22.04+, Debian 12+). Обычно запускается через start.sh.
# Спрашивает токен бота и ключ Anthropic, ждёт «Старт» от владельца. Повторный запуск сохраняет данные и настройки.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
[ "$(id -u)" = 0 ] || { echo "Запустите от root: sudo bash install.sh"; exit 1; }
[ -r /dev/tty ] || { echo "Запустите в обычном терминале: установщик задаст вопрос."; exit 1; }
export PYTHONUTF8=1 DEBIAN_FRONTEND=noninteractive
B=$'\033[1m'; G=$'\033[32m'; R=$'\033[31m'; O=$'\033[0m'
step() { printf '\n%s%s%s\n' "$B" "$*" "$O"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$O" "$*"; }
die()  { printf '  %s✗ %s%s\n' "$R" "$*" "$O" >&2; exit 1; }
get()  { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1 || true; }
put()  { (umask 077; touch .env; grep -v "^$1=" .env > .env.tmp || true; printf '%s=%s\n' "$1" "$2" >> .env.tmp; mv .env.tmp .env); }
tg()   { BOT_TOKEN="$TOKEN" python3 telegram_setup.py "$@"; }

NEED=(); for p in curl openssl python3; do command -v $p >/dev/null || NEED+=($p); done; command -v ss >/dev/null || NEED+=(iproute2)
[ ${#NEED[@]} = 0 ] || { apt-get update -qq; apt-get install -y -qq "${NEED[@]}" ca-certificates >/dev/null; }

# ── 1. Бот и владелец ──────────────────────────────────────────────────────
step "1. Бот и владелец"
TOKEN=$(get SIA_BOT_TOKEN); NAME=$(get SIA_BOT_USERNAME); OWNER=$(get SIA_OWNER_IDS)
while [ -z "$TOKEN" ] || [ -z "$NAME" ]; do
  printf '  Вставьте токен бота от @BotFather и нажмите Enter (на экране он не появится): '
  read -r -s TOKEN < /dev/tty; echo
  TOKEN=$(printf '%s' "$TOKEN" | tr -d '[:space:]')
  [[ "$TOKEN" =~ ^[0-9]+:[A-Za-z0-9_-]{30,}$ ]] || { echo "  Это не похоже на токен. Он выглядит так: 123456789:AAH…"; TOKEN=""; continue; }
  RC=0; NAME=$(tg check) || RC=$?
  if [ "$RC" = 2 ]; then TOKEN=""; NAME=""; continue; fi
  [ "$RC" = 0 ] || die "Сервер не может связаться с Telegram. Проверьте интернет на сервере и запустите ещё раз."
  put SIA_BOT_TOKEN "$TOKEN"; put SIA_BOT_USERNAME "$NAME"
done
ok "Бот @$NAME"
if [ -z "$OWNER" ]; then
  RC=0; OWNER=$(tg claim) || RC=$?
  if [ "$RC" = 3 ]; then put SIA_BOT_TOKEN ""; die "Запустите команду ещё раз, когда бот освободится."; fi
  [ "$RC" = 0 ] && [[ "$OWNER" =~ ^[0-9]+$ ]] || die "Владелец не определён. Запустите команду ещё раз."
  put SIA_OWNER_IDS "$OWNER"
fi
ok "Владелец: ID $OWNER"
[ -n "$(get ADMIN_DB_PASSWORD)" ] || put ADMIN_DB_PASSWORD "$(openssl rand -hex 24)"
[ -n "$(get APP_DB_PASSWORD)" ] || put APP_DB_PASSWORD "$(openssl rand -hex 24)"
[ -n "$(get BACKUP_KEEP_DAYS)" ] || put BACKUP_KEEP_DAYS 30

# Ключ Anthropic: с ним цены читает Claude, а процессор сервера свободен. Без ключа телефон читает сам, как раньше.
claude() {  # пробный запрос на одно слово: сразу видно и плохой ключ, и пустой счёт. Ключ не попадает в список процессов
  printf 'header = "x-api-key: %s"\n' "$1" | curl -sS -m 25 -K - https://api.anthropic.com/v1/messages -H 'anthropic-version: 2023-06-01' -H 'content-type: application/json' \
    -d '{"model":"claude-haiku-5-5","max_tokens":1,"thinking":{"type":"disabled"},"messages":[{"role":"user","content":"1"}]}' 2>/dev/null || true
}
KEY=$(get SIA_ANTHROPIC_API_KEY)
[ -n "$KEY" ] && ok "Ключ Anthropic уже есть"
while [ -z "$KEY" ]; do
  echo "  Ключ Anthropic: с ним Claude читает цены со снимков быстро и сервер не нагружается."
  echo "  Взять ключ: platform.claude.com, раздел API Keys. На счёте там должны быть деньги."
  printf '  Вставьте ключ и нажмите Enter (на экране он не появится). Без ключа просто Enter: '
  read -r -s KEY < /dev/tty; echo
  KEY=$(printf '%s' "$KEY" | tr -d '[:space:]')
  [ -n "$KEY" ] || { echo "  Пока без ключа. Чтобы добавить, запустите эту команду ещё раз."; break; }
  [[ "$KEY" =~ ^sk-ant-[A-Za-z0-9_-]{20,}$ ]] || { echo "  Это не похоже на ключ. Он начинается с sk-ant-"; KEY=""; continue; }
  SAID=$(claude "$KEY")
  case "$SAID" in
    *'"type":"message"'*) ok "Ключ работает" ;;
    *credit*balance*) ok "Ключ верный"; echo "  Но на счёте Anthropic нет денег. Пополните: platform.claude.com, раздел Billing. Потом всё заработает само." ;;
    *authentication_error*|*permission_error*) echo "  Anthropic не принял этот ключ. Скопируйте его целиком и попробуйте ещё раз."; KEY=""; continue ;;
    *) echo "  Проверить ключ сейчас не вышло. Сохраняю, сервер попробует сам." ;;
  esac
done
put SIA_ANTHROPIC_API_KEY "$KEY"
echo "  Дальше всё само, телефон и терминал больше не понадобятся. Окно не закрывайте."

# ── 2. Сервер ──────────────────────────────────────────────────────────────
step "2. Готовлю сервер"
FREE=$(df -Pm . | awk 'NR==2{print $4}')
[ "$FREE" -gt 8000 ] || docker image inspect inventory-app >/dev/null 2>&1 || die "Мало места на диске: свободно $((FREE / 1024)) ГБ, нужно хотя бы 8."
MEM=$(awk '/^(MemTotal|SwapTotal):/{s+=$2} END{print int(s/1024)}' /proc/meminfo)
if [ "$MEM" -lt 5500 ] && [ ! -e /swapfile-revizia ]; then
  # на маленьком сервере сборке и моделям не хватит памяти: добавляем файл подкачки
  if fallocate -l 4G /swapfile-revizia && chmod 600 /swapfile-revizia && mkswap /swapfile-revizia >/dev/null && swapon /swapfile-revizia; then
    echo '/swapfile-revizia none swap sw 0 0' >> /etc/fstab; ok "Памяти мало, добавил 4 ГБ подкачки"
  else rm -f /swapfile-revizia; echo "  Памяти мало, а подкачку сервер не разрешил. Пробую так."; fi
fi
if ! command -v docker >/dev/null; then echo "  Ставлю Docker"; curl -fsSL https://get.docker.com | sh >/dev/null 2>&1 || die "Docker не поставился. Попробуйте вручную: curl -fsSL https://get.docker.com | sh"; fi
systemctl enable --now docker >/dev/null 2>&1 || true
docker compose version >/dev/null 2>&1 || { apt-get update -qq; apt-get install -y -qq docker-compose-plugin >/dev/null 2>&1 || apt-get install -y -qq docker-compose-v2 >/dev/null 2>&1 || die "Не нашёл docker compose. Обновите Docker: curl -fsSL https://get.docker.com | sh"; }
ok "Docker готов"

# Кто держит порты 80 и 443: никто или мы сами, Caddy, Nginx
WEB=$(get WEB_MODE)
if [ -z "$WEB" ]; then
  BUSY=$(ss -ltnpH '( sport = :80 or sport = :443 )' 2>/dev/null || true)
  if [ -z "$BUSY" ] || [ -n "$(docker compose ps -q nginx 2>/dev/null)" ]; then WEB=own
  elif ! grep -v '"caddy"' <<< "$BUSY" | grep -q . && [ -f /etc/caddy/Caddyfile ]; then WEB=caddy
  elif ! grep -v '"nginx"' <<< "$BUSY" | grep -q . && [ -d /etc/nginx/conf.d ]; then WEB=nginx
  else echo "$BUSY" | sed 's/^/    /'; die "Порты 80 и 443 заняты другой программой. Пришлите мне строки выше, подстрою установку."; fi
  if [ "$WEB" != own ]; then
    PORT=8791; while ss -ltnH "sport = :$PORT" | grep -q .; do PORT=$((PORT + 1)); done
    put HOST_PORT "$PORT"; put COMPOSE_FILE docker-compose.yml:docker-compose.host.yml
    ok "На сервере уже работает $WEB. Его сайты не трогаю, добавляю свой рядом"
  fi
  put WEB_MODE "$WEB"
fi
PORT=$(get HOST_PORT)
if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q 'Status: active'; then ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ok "Открыл порты 80 и 443"; fi

# ── 3. Программа ───────────────────────────────────────────────────────────
step "3. Скачиваю модели и собираю программу (5–15 минут)"
mkdir -p certs backups; chmod 700 backups
sh ../models/fetch.sh || die "Модели не скачались. Запустите команду ещё раз."
chmod -R a+rX ../models
DOMAIN=$(get DOMAIN); [ -n "$DOMAIN" ] || put DOMAIN localhost              # настоящий адрес будет на следующем шаге
pull() { # Docker Hub на многих серверах медленный или обрывается, поэтому сначала зеркало Google. Скачанные части не теряются
  local full=$1 src n
  docker image inspect "$1" >/dev/null 2>&1 && return 0
  [[ "$1" == */* ]] || full="library/$1"
  for n in 1 2 3 4; do
    for src in "mirror.gcr.io/$full" "docker.io/$full"; do
      echo "  качаю $1 (${src%%/*}, попытка $n)"
      if timeout 900 docker pull -q "$src" >> build.log 2>&1; then
        [ "${src%%/*}" = docker.io ] || { docker tag "$src" "$1"; docker rmi "$src" >/dev/null 2>&1 || true; }
        return 0
      fi
      docker info >/dev/null 2>&1 || { systemctl restart docker >/dev/null 2>&1 || true; }       # Docker мог упасть во время загрузки
      sleep 5
    done
  done
  return 1
}
trouble() { # что могло помешать сборке
  tail -15 build.log | cut -c1-300
  echo "  Свободно: память $(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo) МБ, диск $(df -Pm . | awk 'NR==2{print $4}') МБ"
  journalctl -u docker -u containerd -k --since '40 min ago' --no-pager 2>/dev/null | grep -iE 'out of memory|oom-kill|killed process|panic|no space|main process exited' | tail -5 | cut -c1-250 || true
}
: > build.log
for I in node:22-slim python:3.12-slim postgres:17 nginx:1.28 certbot/certbot:v5.1.0; do
  if [ "$WEB" != own ] && [ "$I" = nginx:1.28 ]; then continue; fi
  pull "$I" || { trouble; die "Не скачался $I. Запустите команду ещё раз: уже скачанное сохранится."; }
done
ok "Образы на месте"
BUILT=""
for N in 1 2 3; do
  echo "  собираю (попытка $N)"
  if docker compose build api >> build.log 2>&1; then BUILT=1; break; fi          # образ один на все службы
  sleep 5
done
[ -n "$BUILT" ] || { trouble; die "Программа не собралась. Пришлите мне строки выше."; }
ok "Программа собрана"

# ── 4. Адрес ───────────────────────────────────────────────────────────────
step "4. Бесплатный адрес с HTTPS"
nginx_site() { # http | https : сайт для Nginx, который уже стоит на сервере
  sed -e "s/\${DOMAIN}/$1/g" -e "s#http://api:8080#http://127.0.0.1:$PORT#g" -e "s#/etc/letsencrypt#$PWD/certs#g" -e 's#/var/www/acme#/var/www/inventory-acme#' \
      -e 's/zone=api/zone=inv_api/g' -e 's/zone=conn/zone=inv_conn/' -e 's/limit_conn conn /limit_conn inv_conn /' -e 's/log_format safe/log_format inv_safe/' -e 's/access.log safe/access.log inv_safe/' \
      -e 's/shared:ssl:/shared:inv_ssl:/' -e '/^server_tokens/d' -e '/^ *http2 on;/d' -e 's/listen 443 ssl;/listen 443 ssl http2;/' nginx.conf.template > "$TMPF"
  if [ "$2" = http ]; then awk '/^server \{/{n++} n<2' "$TMPF" > "$TMPF.1"; mv "$TMPF.1" "$TMPF"; fi       # сертификата ещё нет: только порт 80
  cp "$TMPF" /etc/nginx/conf.d/inventory.conf; rm -f "$TMPF"
  if ! nginx -t >/dev/null 2>&1; then nginx -t || true; rm -f /etc/nginx/conf.d/inventory.conf; die "Nginx не принял настройки, убрал их. Пришлите мне строки выше."; fi
  nginx -s reload 2>/dev/null
}
cert() { # получить сертификат для адреса
  [ -f "certs/live/$1/fullchain.pem" ] && return 0
  local how=(--standalone) port=(-p 80:80)
  [ "$WEB" = nginx ] && { how=(--webroot -w /var/www/acme); port=(); mkdir -p /var/www/inventory-acme; TMPF=$(mktemp); nginx_site "$1" http; }
  [ "$WEB" = own ] && docker compose stop nginx >/dev/null 2>&1 || true
  docker compose run --rm "${port[@]}" --entrypoint certbot certbot certonly "${how[@]}" -d "$1" --register-unsafely-without-email --agree-tos --non-interactive > cert.log 2>&1
}
caddy_site() {
  printf '%s {\n\tencode gzip\n\theader Strict-Transport-Security "max-age=31536000"\n\treverse_proxy 127.0.0.1:%s\n}\n' "$1" "$PORT" > /etc/caddy/inventory.caddy
  cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.before-revizia
  grep -qF 'import /etc/caddy/inventory.caddy' /etc/caddy/Caddyfile || printf '\nimport /etc/caddy/inventory.caddy\n' >> /etc/caddy/Caddyfile
  if ! caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1; then mv /etc/caddy/Caddyfile.before-revizia /etc/caddy/Caddyfile; die "Caddy не принял настройки, вернул как было. Проверьте: caddy validate --config /etc/caddy/Caddyfile"; fi
  systemctl reload caddy || systemctl restart caddy
}
alive() { curl -fsS --max-time 6 --resolve "$1:443:127.0.0.1" "https://$1/api/health" >/dev/null 2>&1; }
wait_for() { for _ in $(seq "$2"); do alive "$1" && return 0; sleep 3; done; return 1; }

if [ -n "$DOMAIN" ] && [ "$DOMAIN" != localhost ]; then LIST=("$DOMAIN"); else
  IP=""
  for u in https://api.ipify.org https://ifconfig.me/ip https://icanhazip.com; do IP=$(curl -4fsS --max-time 8 "$u" 2>/dev/null | tr -d '[:space:]') || true; [[ "$IP" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] && break; IP=""; done
  [ -n "$IP" ] || die "Не смог узнать адрес сервера в интернете. Запустите команду ещё раз."
  LIST=("revizia-${IP//./-}.sslip.io" "revizia-${IP//./-}.nip.io")          # эти адреса сами указывают на IP, регистрация не нужна
fi
FOUND=""
for D in "${LIST[@]}"; do
  echo "  Пробую https://$D"
  if [ "$WEB" != caddy ] && ! cert "$D"; then continue; fi
  put DOMAIN "$D"
  docker compose up -d --remove-orphans > up.log 2>&1 || { tail -15 up.log; docker compose logs --tail 25 setup api 2>/dev/null || true; die "Программа не запустилась. Пришлите мне строки выше."; }
  case "$WEB" in
    own) docker compose restart nginx >/dev/null 2>&1 ;;                      # адрес api мог смениться
    nginx) TMPF=$(mktemp); nginx_site "$D" https
      echo '17 4 * * * root nginx -t -q && nginx -s reload' > /etc/cron.d/inventory-nginx ;;      # подхватить продлённый сертификат
    caddy) caddy_site "$D" ;;
  esac
  if wait_for "$D" 40; then FOUND=$D; break; fi
done
if [ -z "$FOUND" ]; then
  [ -n "$DOMAIN" ] && [ "$DOMAIN" != localhost ] || put DOMAIN localhost
  [ ! -f cert.log ] || grep -iE 'detail|error|timeout|too many' cert.log | head -5 | sed 's/^/    /' || true
  die "Адрес с HTTPS не заработал. Чаще всего закрыты порты 80 и 443: откройте их в панели хостинга (Firewall) и запустите команду ещё раз."
fi
ok "https://$FOUND"

# ── 5. Готово ──────────────────────────────────────────────────────────────
OWNERS=$(get SIA_OWNER_IDS) tg done "https://$FOUND/" || true
printf '\n%sГотово.%s Откройте в Telegram @%s: там кнопка «Открыть приложение».\n' "$G$B" "$O" "$NAME"
echo "  Обновить программу: та же команда ещё раз"
echo "  Логи:               cd $PWD && docker compose logs --tail 100 api bot"
echo "  Копии базы:         $PWD/backups (каждый день, забирайте их к себе)"
