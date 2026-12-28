#!/bin/sh
# Восстановление из копии: ./restore.sh backups/inventory_ДАТА.dump
# Копия сначала разворачивается рядом. Рабочая база заменяется, только если всё прошло, а прежняя остаётся под именем inventory_old.
set -eu
cd "$(dirname "$0")"
F="${1:?Укажите файл копии, например backups/inventory_20270101_000000.dump}"
[ -f "$F" ] || { echo "Нет файла $F"; exit 1; }
sql() { docker compose exec -T db psql -U postgres -v ON_ERROR_STOP=1 -q "$@" </dev/null; }      # без /dev/null команда съела бы ответ «ДА»
echo "Разворачиваю копию рядом с рабочей базой…"
sql -c 'DROP DATABASE IF EXISTS inventory_new WITH (FORCE)' -c 'CREATE DATABASE inventory_new'
if ! docker compose exec -T db pg_restore -U postgres -d inventory_new --exit-on-error < "$F"; then
  sql -c 'DROP DATABASE IF EXISTS inventory_new WITH (FORCE)'
  echo "Копия повреждена. Рабочая база не тронута."; exit 1
fi
echo "В копии операций: $(sql -d inventory_new -At -c 'SELECT count(*) FROM operations'), последняя: $(sql -d inventory_new -At -c 'SELECT max(created_at) FROM operations')"
printf 'Заменить рабочую базу этой копией? Напишите ДА: '
read -r A; [ "$A" = "ДА" ] || { sql -c 'DROP DATABASE inventory_new WITH (FORCE)'; echo "Отменено"; exit 1; }
docker compose stop api bot backup
sql -c 'DROP DATABASE IF EXISTS inventory_old WITH (FORCE)'
sql -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'inventory'" >/dev/null
sql -c 'ALTER DATABASE inventory RENAME TO inventory_old' -c 'ALTER DATABASE inventory_new RENAME TO inventory'
docker compose up -d
docker compose restart nginx 2>/dev/null || true              # на сервере со своим Caddy или Nginx этого контейнера нет
echo "Готово. Проверьте итоги в приложении. Прежняя база сохранена как inventory_old."
