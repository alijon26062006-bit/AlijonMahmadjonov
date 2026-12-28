#!/bin/sh
# Установка на чистый VPS (Ubuntu 22.04+ или Debian 12+). Запуск от root: sh install.sh
# Повторный запуск безопасен: обновит программу и сохранит данные и настройки.
set -eu
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "Запустите от root: sudo sh install.sh"; exit 1; }
command -v docker >/dev/null || { echo "Ставлю Docker"; curl -fsSL https://get.docker.com | sh; }
command -v openssl >/dev/null || { apt-get update -qq; apt-get install -y -qq openssl; }

if [ ! -f .env ]; then
  printf 'Домен (например revizia.example.kz): '; read -r DOMAIN
  printf 'Почта для сертификата: '; read -r EMAIL
  printf 'Токен бота от @BotFather: '; stty -echo 2>/dev/null || true; read -r TOKEN; stty echo 2>/dev/null || true; echo
  printf 'Ваш Telegram ID, владелец всех магазинов: '; read -r OWNER
  echo "$DOMAIN" | grep -Eq '^[a-z0-9.-]+\.[a-z]{2,}$' || { echo "Неверный домен"; exit 1; }
  echo "$TOKEN" | grep -Eq '^[0-9]+:[A-Za-z0-9_-]{30,}$' || { echo "Неверный токен"; exit 1; }
  echo "$OWNER" | grep -Eq '^[0-9]+(,[0-9]+)*$' || { echo "Telegram ID состоит из цифр"; exit 1; }
  NAME=$(curl -fsS "https://api.telegram.org/bot$TOKEN/getMe" | sed -n 's/.*"username":"\([^"]*\)".*/\1/p') || true
  [ -n "${NAME:-}" ] || { echo "Telegram не принял токен"; exit 1; }
  (umask 077; cat > .env <<EOF
DOMAIN=$DOMAIN
CERT_EMAIL=$EMAIL
SIA_BOT_TOKEN=$TOKEN
SIA_BOT_USERNAME=$NAME
SIA_OWNER_IDS=$OWNER
ADMIN_DB_PASSWORD=$(openssl rand -hex 24)
APP_DB_PASSWORD=$(openssl rand -hex 24)
BACKUP_KEEP_DAYS=30
# Необязательно: ключ Claude для самых трудных ценников, https://platform.claude.com
SIA_ANTHROPIC_API_KEY=
EOF
  )
  echo "Бот: @$NAME. Настройки записаны в deploy/.env"
fi
DOMAIN=$(sed -n 's/^DOMAIN=//p' .env); EMAIL=$(sed -n 's/^CERT_EMAIL=//p' .env)
mkdir -p certs backups; chmod 700 backups

sh ../models/fetch.sh
chmod -R a+rX ../models
docker compose build
if [ ! -f "certs/live/$DOMAIN/fullchain.pem" ]; then
  echo "Получаю сертификат для $DOMAIN (порт 80 должен быть свободен, а домен указывать на этот сервер)"
  docker compose stop nginx 2>/dev/null || true
  docker compose run --rm -p 80:80 --entrypoint certbot certbot certonly --standalone -d "$DOMAIN" -m "$EMAIL" --agree-tos --non-interactive
fi
docker compose up -d --remove-orphans
docker compose restart nginx              # адрес api мог смениться
echo "Жду запуска…"
for i in $(seq 40); do curl -fsS "https://$DOMAIN/api/health" 2>/dev/null && echo && echo "Работает: https://$DOMAIN" && exit 0; sleep 3; done
echo "Сервер не ответил за 2 минуты. Посмотрите: docker compose logs api nginx"; exit 1
