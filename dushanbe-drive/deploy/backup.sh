#!/bin/sh
# Копии базы. ./backup.sh once — сейчас, loop — каждую ночь, check — развернуть последнюю копию во временную базу и сверить, restore ФАЙЛ — вернуть
set -eu
DIR=${BACKUPS:-/backups}; KEEP=${BACKUP_KEEP:-14}; mkdir -p "$DIR"
once() { f="$DIR/dd-$(date -u +%Y%m%d-%H%M%S).dump"; pg_dump -Fc -f "$f.part"; pg_restore -l "$f.part" >/dev/null; mv "$f.part" "$f"; [ -n "${NOPRUNE:-}" ] || ls -1t "$DIR"/dd-*.dump | tail -n +$((KEEP + 1)) | xargs -r rm -f --; echo "копия $f, $(wc -c <"$f") байт"; }
check() { f=$(ls -1t "$DIR"/dd-*.dump | head -1); t=dd_check; psql -qd postgres -c "drop database if exists $t" -c "create database $t"; pg_restore --no-owner --exit-on-error -d $t "$f"; n=$(psql -Atd $t -c "select (select count(*) from players)||' игроков, '||(select count(*) from ledger)||' записей о деньгах'"); psql -qd postgres -c "drop database $t"; date -u +%s >"$DIR/checked"; echo "копия $f восстанавливается: $n"; }
restore() { [ -f "$1" ] || { echo "нет файла $1"; exit 1; }; NOPRUNE=1 once; pg_restore --clean --if-exists --no-owner --single-transaction --exit-on-error -d "$PGDATABASE" "$1"; echo "восстановлено из $1"; }
case "${1:-once}" in
	once) once ;; check) check ;; restore) restore "${2:?какой файл?}" ;;
	loop) n=0; while :; do once && { [ $((n % 7)) -ne 0 ] || check; } || echo "КОПИЯ НЕ УДАЛАСЬ"; n=$((n + 1)); sleep 86400; done ;;
	*) echo "once | check | loop | restore ФАЙЛ"; exit 1 ;;
esac
