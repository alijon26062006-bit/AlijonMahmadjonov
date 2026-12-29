#!/usr/bin/env bash
# First install on a clean Ubuntu 24.04 server:
#   sudo bash install.sh --domain shop.example.com --admin-email you@example.com [--www] [--behind-docker]
# --behind-docker: ports 80/443 already belong to a web server in Docker (another site on this machine).
#   Then our Caddy is not installed; the app listens on the Docker bridge and that web server forwards the domain to it.
# Safe to run again: existing passwords and settings are kept.
source "$(dirname "$0")/lib.sh"
need_root "$@"

DOMAIN=""; ADMIN_EMAIL=""; WITH_WWW=0; BEHIND_DOCKER=0
while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN="${2:-}"; shift 2 ;;
    --admin-email) ADMIN_EMAIL="${2:-}"; shift 2 ;;
    --www) WITH_WWW=1; shift ;;
    --behind-docker) BEHIND_DOCKER=1; shift ;;
    *) die "Неизвестный параметр: $1" ;;
  esac
done
[[ "$DOMAIN" =~ ^[a-z0-9.-]+\.[a-z]{2,}$ ]] || die "Укажите домен: --domain shop.example.com"
[[ "$ADMIN_EMAIL" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || die "Укажите почту администратора: --admin-email you@example.com"
grep -q 'VERSION_ID="24.04"' /etc/os-release || warn "Скрипт проверен на Ubuntu 24.04 — на другой версии возможны отличия"

say "1/9 Системные пакеты"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
if [ "$BEHIND_DOCKER" = 1 ]; then
  DOCKER_IP="$(ip -4 -o addr show docker0 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1)"
  [ -n "$DOCKER_IP" ] || die "Docker не найден (нет сети docker0). Режим --behind-docker нужен, только если 80/443 занимает сайт в Docker."
  apt-get install -y -q python3 python3-venv python3-pip postgresql curl ufw ca-certificates tar
  # a Caddy left from an earlier run must not fight the Docker web server for ports 80/443
  if systemctl list-unit-files caddy.service >/dev/null 2>&1; then systemctl disable --now caddy >/dev/null 2>&1 || true; fi
else
  apt-get install -y -q python3 python3-venv python3-pip postgresql caddy curl ufw ca-certificates tar
fi
ok "Пакеты установлены"

say "2/9 Пользователь и папки"
id "$APP_USER" >/dev/null 2>&1 || useradd --system --home "$BASE" --shell /usr/sbin/nologin "$APP_USER"
mkdir -p "$RELEASES" /etc/shop "$BACKUPS"
chmod 750 /etc/shop; chown root:"$APP_USER" /etc/shop; chmod 700 "$BACKUPS"
ok "Пользователь $APP_USER, код в $BASE, настройки в $ENV_FILE"

say "3/9 База данных PostgreSQL"
systemctl enable --now postgresql
if [ -f "$ENV_FILE" ] && grep -q '^DATABASE_URL=' "$ENV_FILE"; then
  ok "База уже настроена — пароль не меняю"
else
  DB_PASS="$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')"
  if grep -q 1 <<<"$(runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$APP_USER'")"; then
    runuser -u postgres -- psql -q -c "ALTER ROLE $APP_USER WITH LOGIN PASSWORD '$DB_PASS'"
  else
    runuser -u postgres -- psql -q -c "CREATE ROLE $APP_USER WITH LOGIN PASSWORD '$DB_PASS'"
  fi
  grep -q 1 <<<"$(runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'")" \
    || runuser -u postgres -- createdb -O "$APP_USER" "$DB_NAME"
fi

say "4/9 Файл настроек $ENV_FILE"
if [ ! -f "$ENV_FILE" ]; then
  SECRET="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
  umask 027
  {
    echo "# Настройки магазина. Ключи и пароли — ТОЛЬКО здесь. После изменений: sudo systemctl restart shop"
    echo "DATABASE_URL=postgresql+psycopg://$APP_USER:$DB_PASS@localhost:5432/$DB_NAME"
    echo "SECRET_KEY=$SECRET"
    echo "COOKIE_SECURE=true"
    echo "CORS_ORIGINS=https://$DOMAIN"
    echo "PUBLIC_BASE_URL=https://$DOMAIN"
    echo "ADMIN_EMAILS=$ADMIN_EMAIL"
    echo
    sed -n '/^# API поставщика/,$p' "$BACKEND_SRC/.env.example" \
      | grep -vE '^(DATABASE_URL|SECRET_KEY|COOKIE_SECURE|CORS_ORIGINS|PUBLIC_BASE_URL|ADMIN_EMAILS)='
  } > "$ENV_FILE"
  umask 022
  ok "Создан. Ключи поставщика, кошелёк и Bybit впишете в него позже."
else
  ok "Уже есть — не трогаю"
fi
chown root:"$APP_USER" "$ENV_FILE"; chmod 640 "$ENV_FILE"

say "5/9 Код сайта и зависимости Python"
rel="$(make_release)"
install_requirements "$rel"
ok "$rel"

say "6/9 Таблицы базы"
migrate "$rel"
switch_to "$rel"
ok "Готово"

say "7/9 Автозапуск, ежедневные копии базы, проверка работы"
install -m 644 "$rel/backend/deploy/systemd/"*.service "$rel/backend/deploy/systemd/"*.timer /etc/systemd/system/
if [ "$BEHIND_DOCKER" = 1 ]; then
  # listen only on the Docker bridge address: reachable from containers on this server, not from the internet
  printf 'SHOP_HOST=%s\nSHOP_TRUSTED=172.16.0.0/12\n' "$DOCKER_IP" > "$LISTEN_FILE"
  chmod 644 "$LISTEN_FILE"
else
  rm -f "$LISTEN_FILE"
fi
systemctl daemon-reload
systemctl enable shop.service shop-backup.timer shop-health.timer >/dev/null 2>&1
systemctl restart shop.service; systemctl start shop-backup.timer shop-health.timer
if wait_healthy; then ok "Приложение работает"; else die "Приложение не запустилось: journalctl -u shop -n 100"; fi

if [ "$BEHIND_DOCKER" = 1 ]; then
say "8/9 HTTPS: делает веб-сервер в Docker"
snippet=/etc/shop/caddy-snippet.txt
{
  echo "$DOMAIN {"
  echo "    encode zstd gzip"
  echo "    request_body {"
  echo "        max_size 2MB"
  echo "    }"
  echo "    header Strict-Transport-Security \"max-age=31536000\""
  echo "    reverse_proxy $DOCKER_IP:$PORT"
  echo "}"
  if [ "$WITH_WWW" = 1 ]; then
    echo
    echo "www.$DOMAIN {"
    echo "    redir https://$DOMAIN{uri} permanent"
    echo "}"
  fi
} > "$snippet"
ok "Сайт слушает $DOCKER_IP:$PORT (только для контейнеров на этом сервере)"
warn "Добавьте в Caddyfile вашего Docker-сайта этот блок (он же лежит в $snippet):"
cat "$snippet"
else
say "8/9 HTTPS (Caddy, сертификат Let's Encrypt выпускается сам)"
# Ports 80/443 must be free for Caddy: hosting images often come with apache2 or nginx already running.
busy="$(ss -tlnpH '( sport = :80 or sport = :443 )' 2>/dev/null | grep -v '"caddy"' || true)"
if [ -n "$busy" ]; then
  progs="$(echo "$busy" | grep -o '(("[^"]*"' | tr -d '("' | sort -u | tr '\n' ' ')"
  case "$progs" in
    *docker*) die "Порт 80 или 443 занят Docker-контейнером. Посмотрите, что это: docker ps
   Если контейнер не нужен — остановите его (docker stop ИМЯ; docker update --restart=no ИМЯ) и запустите install.sh ещё раз.
   Если на нём работает другой сайт — не останавливайте его, а запустите install.sh с --behind-docker." ;;
    *) die "Порт 80 или 443 занят программой: ${progs:-неизвестно}. Если это apache2 или nginx от хостинга и других сайтов на сервере нет:
   systemctl disable --now apache2 nginx 2>/dev/null; затем запустите install.sh ещё раз." ;;
  esac
fi
{
  echo "{"
  echo "    email $ADMIN_EMAIL"
  echo "}"
  echo
  sed "s/{\$DOMAIN}/$DOMAIN/g" "$rel/backend/deploy/Caddyfile"
  if [ "$WITH_WWW" = 1 ]; then
    echo
    echo "www.$DOMAIN {"
    echo "    redir https://$DOMAIN{uri} permanent"
    echo "}"
  fi
} > /etc/caddy/Caddyfile
mkdir -p /var/log/caddy; chown caddy:caddy /var/log/caddy
caddy fmt --overwrite /etc/caddy/Caddyfile >/dev/null 2>&1 || true
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null
systemctl enable caddy >/dev/null 2>&1
if ! systemctl restart caddy; then
  journalctl -u caddy -n 15 --no-pager -o cat 2>/dev/null | tail -15
  die "Caddy не запустился. Пришлите строки выше (или: journalctl -u caddy -n 30 --no-pager)"
fi
ok "https://$DOMAIN"
fi

say "9/9 Файрвол: открыты только SSH, 80 и 443"
ssh_port="$(echo "${SSH_CONNECTION:-}" | awk '{print $4}')"; ssh_port="${ssh_port:-22}"
if [ "$BEHIND_DOCKER" = 1 ] && ! grep -q '^Status: active' <<<"$(ufw status 2>/dev/null)"; then
  # turning a firewall on under a running Docker site can break it — leave that to the owner
  warn "Файрвол выключен — не включаю его, чтобы не задеть сайт в Docker. Наш сайт и так не виден из интернета."
else
  ufw allow "$ssh_port"/tcp >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null
  if [ "$BEHIND_DOCKER" = 1 ]; then
    ufw allow proto tcp from 172.16.0.0/12 to "$DOCKER_IP" port "$PORT" >/dev/null
  fi
  ufw --force enable >/dev/null
  ok "SSH порт $ssh_port оставлен открытым"
fi

if bash "$DEPLOY_DIR/backup.sh" after-install >/dev/null; then ok "Первая копия базы сделана"; fi

# supplier key: asked here (hidden input), so it never has to be typed into a file by hand
bash "$DEPLOY_DIR/supplier.sh" || warn "Поставщика можно подключить позже: sudo bash $DEPLOY_DIR/supplier.sh"
bash "$DEPLOY_DIR/telegram.sh" --if-missing || warn "Telegram-бота можно подключить позже: sudo bash $DEPLOY_DIR/telegram.sh"

cat <<MSG

==================== ГОТОВО ====================
Сайт:            https://$DOMAIN   (если DNS домена уже указывает на этот сервер)
Документация API:  https://$DOMAIN/docs   (Swagger: https://$DOMAIN/api/v2/docs)
Админ-панель:      https://$DOMAIN/admin

Дальше:
 1) Зарегистрируйтесь на сайте с почтой $ADMIN_EMAIL — она сразу получит права администратора.
 2) Впишите остальные настройки в $ENV_FILE:  sudo nano $ENV_FILE
    (адрес кошелька TRC20, Bybit, поддержка в Telegram, Telegram-бот), затем: sudo systemctl restart shop
    Ключ поставщика проверить или заменить:  sudo bash shop-backend/deploy/supplier.sh
    Telegram-бот (чеки, аналитика, клиенты): sudo bash shop-backend/deploy/telegram.sh
 3) Обновление сайта:  git pull && sudo bash shop-backend/deploy/update.sh
 Копии базы: $BACKUPS (каждый день, хранятся $KEEP_BACKUP_DAYS дней). Журнал: journalctl -u shop -f
================================================
MSG
