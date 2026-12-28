#!/bin/sh
# Восстановление из копии: ./restore.sh backups/inventory_ДАТА.dump
# Текущая база сначала сохраняется в отдельную копию.
set -eu
cd "$(dirname "$0")"
F="${1:?Укажите файл копии, например backups/inventory_20270101_000000.dump}"
[ -f "$F" ] || { echo "Нет файла $F"; exit 1; }
printf 'База будет заменена данными из %s. Напишите ДА, чтобы продолжить: ' "$F"
read -r A; [ "$A" = "ДА" ] || { echo "Отменено"; exit 1; }
docker compose exec -T backup sh /backup.sh
docker compose stop api bot
docker compose exec -T db psql -U postgres -v ON_ERROR_STOP=1 -c 'DROP DATABASE inventory WITH (FORCE)' -c 'CREATE DATABASE inventory'
docker compose exec -T db pg_restore -U postgres -d inventory --exit-on-error < "$F"
docker compose up -d
echo "Готово. Проверьте итоги в приложении."
