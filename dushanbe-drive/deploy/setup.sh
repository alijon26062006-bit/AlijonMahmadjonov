#!/bin/sh
# Первый запуск на своём сервере (Ubuntu 22.04/24.04, есть Docker): ./setup.sh домен внешний_адрес
set -eu; cd "$(dirname "$0")"
[ $# -eq 2 ] || { echo "./setup.sh game.вашдомен.tj 203.0.113.10"; exit 1; }
rnd() { openssl rand -hex "$1"; }
if [ -f .env ]; then echo ".env уже есть, не трогаю"; else
	umask 077; A=$(rnd 16); B=$(rnd 16)
	sed -e "s|^DOMAIN=[^ ]*|DOMAIN=$1|" -e "s|^SERVER_IP=[^ ]*|SERVER_IP=$2|" -e "s|^DB_PASSWORD=|DB_PASSWORD=$(rnd 20)|" -e "s|^TURN_SECRET=|TURN_SECRET=$(rnd 20)|" -e "s|^METRICS_TOKEN=|METRICS_TOKEN=$(rnd 16)|" -e "s|^ADMIN_TOKENS=|ADMIN_TOKENS=first:$A,second:$B|" .env.example | sed 's/[[:space:]]*#.*$//' >.env
	echo "Создал .env. Ключи админов (сохраните): first — $A, second — $B"
fi
mkdir -p backups ../cdn; docker compose up -d --build
echo "Откройте в брандмауэре: 80/tcp, 443/tcp+udp, 3478/tcp+udp, 49160-49960/udp. Проверка: https://$1/api/health"
