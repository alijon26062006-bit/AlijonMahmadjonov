#!/usr/bin/env bash
# Restore the database from a backup: sudo bash restore.sh /var/backups/shop/shop-....dump
source "$(dirname "$0")/lib.sh"
need_root "$@"
dump="${1:-}"
[ -f "$dump" ] || { find "$BACKUPS" -name 'shop-*.dump' | sort -r | head -10; die "Укажите файл копии, например: sudo bash restore.sh $BACKUPS/shop-....dump"; }
warn "База будет заменена данными из: $dump"
warn "Перед этим будет сделана копия текущего состояния."
read -r -p "Напишите ДА, чтобы продолжить: " answer
[ "$answer" = "ДА" ] || die "Отменено"
bash "$DEPLOY_DIR/backup.sh" before-restore
systemctl stop shop
# the file is readable only by root, so root opens it and passes it to PostgreSQL
if ! runuser -u postgres -- pg_restore --clean --if-exists --no-owner --role="$APP_USER" -d "$DB_NAME" < "$dump"; then
  systemctl start shop
  die "Восстановление не удалось. Сайт снова запущен. Копия перед восстановлением лежит в $BACKUPS"
fi
up="${dump%.dump}-uploads.tar.gz"
if [ -f "$up" ]; then
  mkdir -p /var/lib/shop && rm -rf /var/lib/shop/uploads && tar -C /var/lib/shop -xzf "$up"
  chown -R "$APP_USER":"$APP_USER" /var/lib/shop/uploads
  ok "Картинки (иконки банков, чеки) восстановлены"
fi
systemctl start shop
if wait_healthy; then ok "Восстановлено, сайт работает"; else die "Сайт не отвечает — смотрите: journalctl -u shop -n 100"; fi
