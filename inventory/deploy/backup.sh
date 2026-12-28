#!/bin/sh
# Ежедневная копия базы. Каждая копия сразу проверяется: список её содержимого должен читаться.
set -u
umask 077
one() {
  f="/backups/inventory_$(date -u +%Y%m%d_%H%M%S).dump"
  if pg_dump -Fc -f "$f.part" && pg_restore -l "$f.part" | grep -q 'TABLE DATA public operations'; then
    mv "$f.part" "$f"
    echo "$(date -u) копия готова: $f"
    find /backups -name 'inventory_*.dump' -mtime +"${KEEP_DAYS:-30}" -delete
    return 0
  fi
  rm -f "$f.part"
  echo "$(date -u) ОШИБКА: копия не создана" >&2
  return 1
}
[ "${1:-}" = loop ] || { one; exit $?; }
while :; do
  if one; then sleep 86400; else sleep 600; fi
done
