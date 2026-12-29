#!/usr/bin/env bash
# Database backup: sudo bash backup.sh [label]   (runs daily by itself via shop-backup.timer)
source "$(dirname "$0")/lib.sh"
need_root "$@"
label="${1:-daily}"
mkdir -p "$BACKUPS"; chmod 700 "$BACKUPS"
file="$BACKUPS/shop-$(date +%Y%m%d-%H%M%S)-$label.dump"
if ! runuser -u postgres -- pg_dump -Fc "$DB_NAME" > "$file.part"; then
  rm -f "$file.part"
  tg "❗ Резервная копия базы НЕ создана ($(hostname))"
  die "Не удалось сделать копию базы"
fi
mv "$file.part" "$file"; chmod 600 "$file"
# uploaded pictures (bank icons, receipts) — next to the database copy
if [ -d /var/lib/shop/uploads ]; then
  tar -C /var/lib/shop --exclude=uploads/covers -czf "${file%.dump}-uploads.tar.gz" uploads && chmod 600 "${file%.dump}-uploads.tar.gz"
fi
cp "$ENV_FILE" "$BACKUPS/shop.env.backup"; chmod 600 "$BACKUPS/shop.env.backup"
find "$BACKUPS" \( -name 'shop-*.dump' -o -name 'shop-*-uploads.tar.gz' \) -mtime +"$KEEP_BACKUP_DAYS" -delete
ok "Копия базы: $file ($(du -h "$file" | cut -f1))"
