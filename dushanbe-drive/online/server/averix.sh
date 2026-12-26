#!/bin/bash
# DUSHANBE DRIVE на сервере, где уже работает Averix: игра открывается по адресу https://averix.dev/dcdriver
#   curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/online/server/averix.sh | sudo bash
# Повторный запуск обновляет игру. Убрать: … | sudo REMOVE=1 bash     Другой путь: … | sudo GAME_PATH=game bash
# Код, база и настройки Averix не меняются. Рядом с его docker-compose.yml появляется docker-compose.override.yml:
# в нём контейнер игры (без доступа к базе и серверу Averix) и добавка к настройкам веб-сервера. Обновления Averix её сохраняют.
set -euo pipefail; export LC_ALL=C.UTF-8
main() {
AV=${AVERIX_DIR:-/opt/averix/src/deploy}; ENVF=${AVERIX_ENV:-/opt/averix/.env}; GAME_PATH=${GAME_PATH:-dcdriver}; DIR=${DIR:-/opt/dushanbe-city}
REPO=${REPO:-https://github.com/alijon26062006-bit/AlijonMahmadjonov}; BRANCH=${BRANCH:-claude/exciting-lovelace-nv3k7j}; SUB=dushanbe-drive/online; OV=$AV/docker-compose.override.yml; MARK='# dushanbe-drive: создано установщиком игры'
die() { echo; echo "ОШИБКА: $*"; exit 1; }
dc() { (cd "$AV" && docker compose --env-file "$ENVF" "$@") </dev/null; }
[ "$(id -u)" = 0 ] || die "запустите через sudo"
[[ $GAME_PATH =~ ^[a-z0-9-]{2,30}$ ]] || die "GAME_PATH: только латинские буквы, цифры и дефис"
[ -f "$AV/docker-compose.yml" ] && [ -f "$ENVF" ] || die "на этом сервере нет Averix ($AV). Запустите команду на том сервере, где работает сайт. Ничего не изменено."
command -v docker >/dev/null && docker compose version >/dev/null 2>&1 || die "не найден docker compose. Ничего не изменено."
[ ! -e "$OV" ] || head -1 "$OV" | grep -qF "$MARK" || die "файл $OV уже есть и создан не игрой. Ничего не изменено, пришлите эту строку."
HOST_=$(sed -n 's/^SITE_HOST=//p' "$ENVF" | tail -1 | tr -d "\"' \r"); [[ $HOST_ =~ ^[a-z0-9.-]+$ ]] || die "в $ENVF не найден SITE_HOST"
get() { curl -fsS --max-time 6 --resolve "$HOST_:443:127.0.0.1" "https://$HOST_$1" -o /dev/null 2>/dev/null; }
wait_() { for _ in $(seq "$2"); do get "$1" && return 0; sleep 2; done; return 1; }
off() { rm -f "$OV"; dc up -d --no-build --no-deps web; docker rm -f averix-dushanbe-1 >/dev/null 2>&1 || true; docker network rm averix_dushanbe >/dev/null 2>&1 || true; }
if [ "${REMOVE:-0}" = 1 ]; then [ -e "$OV" ] || die "игра к Averix не подключена"; off; wait_ / 20 && echo "Игра убрана, сайт Averix работает. Файлы игры и счета игроков остались в $DIR." || die "сайт не отвечает, посмотрите: cd $AV && docker compose --env-file $ENVF logs --tail=50 web"; return; fi
get / || die "сайт https://$HOST_ сейчас сам не отвечает, сначала нужно починить его. Ничего не изменено."

for c in git curl; do command -v $c >/dev/null || die "не найдена программа $c: apt-get install -y $c"; done
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; echo "Скачиваю игру (около 35 МБ)…"
git clone -q --depth 1 --filter=blob:none --sparse --branch "$BRANCH" "$REPO" "$T/r"; git -C "$T/r" sparse-checkout set "$SUB/web" "$SUB/server" >/dev/null
for f in server/server.js web/index.html web/map/city.json web/data/cars/vaz2106.glb web/data/places.json; do [ -f "$T/r/$SUB/$f" ] || die "не удалось скачать файлы игры. Ничего не изменено."; done
mkdir -p "$DIR"; rm -rf "$DIR/new"; mkdir "$DIR/new"; cp -r "$T/r/$SUB/web" "$T/r/$SUB/server" "$DIR/new/"; rm -rf "$DIR/app"; mv "$DIR/new" "$DIR/app"

cat > "$DIR/route.caddy" <<C

# игра DUSHANBE DRIVE
{\$SITE_HOST}/$GAME_PATH, {\$SITE_HOST}/$GAME_PATH/* {
	import security
	redir /$GAME_PATH /$GAME_PATH/ 308
	handle_path /$GAME_PATH/* {
		reverse_proxy dushanbe:8090
	}
}
C
chmod 755 "$DIR"; chmod -R a+rX "$DIR/app"; chmod 644 "$DIR/route.caddy"
# счета игроков (деньги, машины, логины) лежат отдельно от игры: обновление и REMOVE=1 их не трогают
OLD=/var/lib/private/dushanbe-city; mkdir -p "$DIR/data"
if [ ! -e "$DIR/data/snap.jsonl" ] && [ -e "$OLD/snap.jsonl" ]; then systemctl stop dushanbe-city 2>/dev/null || true; cp -a "$OLD/." "$DIR/data/"; echo "Счета игроков перенесены из прежнего запуска."; fi
chown -R 1000:1000 "$DIR/data"; chmod 700 "$DIR/data"
cat > "$OV" <<C
$MARK. Убрать: averix.sh с REMOVE=1
services:
  web:
    networks: [default, dushanbe]
    volumes:
      - $DIR/route.caddy:/etc/caddy/dushanbe.caddy:ro
    # к настройкам Averix добавляется путь игры; если вместе они не подходят, сайт запускается без игры
    command:
      - sh
      - -c
      - "cat /etc/caddy/Caddyfile /etc/caddy/dushanbe.caddy > /tmp/Caddyfile && caddy validate --config /tmp/Caddyfile --adapter caddyfile || cp /etc/caddy/Caddyfile /tmp/Caddyfile; exec caddy run --config /tmp/Caddyfile --adapter caddyfile"
  dushanbe:
    image: node:22-alpine
    container_name: averix-dushanbe-1
    restart: unless-stopped
    command: ["node", "/game/server/server.js", "8090"]
    user: "1000:1000"
    read_only: true
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    # при нехватке сил сервера биржа важнее игры
    cpu_shares: 256
    mem_limit: 700m
    networks: [dushanbe]
    volumes:
      - $DIR/app:/game:ro
      - $DIR/data:/data
    environment: [DATA=/data]
networks:
  dushanbe:
C
undo() { echo; echo "Последние строки журнала:"; docker logs --tail 8 averix-dushanbe-1 2>&1 || true; dc logs --tail 8 web 2>&1 || true; echo; echo "Возвращаю сайт как был…"; off; wait_ / 20 && die "$1. Сайт Averix возвращён и работает." || die "$1. Сайт пока не отвечает: cd $AV && docker compose --env-file $ENVF logs --tail=50 web"; }
dc config -q || { rm -f "$OV"; die "настройки не подошли к этой версии Docker. Ничего не изменено."; }
echo "Запускаю игру (сайт перезапустится, это несколько секунд)…"
dc up -d --no-build --no-deps --force-recreate dushanbe || undo "контейнер игры не запустился"
dc up -d --no-build --no-deps web || undo "веб-сервер не перезапустился"
wait_ / 30 || undo "после подключения игры сайт не ответил"
wait_ "/$GAME_PATH/net.json" 15 || undo "игра не ответила"
if systemctl is-active -q dushanbe-city 2>/dev/null; then systemctl disable -q --now dushanbe-city; echo "Прежний отдельный запуск игры (dushanbe-city) остановлен, чтобы все игроки были в одном городе."; fi
echo; echo "Сайт Averix работает. Игра для всех:  https://$HOST_/$GAME_PATH"; echo "Журнал игры: docker logs -f averix-dushanbe-1"; echo "Счета игроков: $DIR/data (копии за 14 дней в папке backup). Эту папку не удаляйте."
echo "Выдача машин из магазина:  https://$HOST_/$GAME_PATH/shop/"; echo "Ключ магазина показать: sudo cat $DIR/data/shop.key   (никому не отправляйте)"
}
main "$@"
