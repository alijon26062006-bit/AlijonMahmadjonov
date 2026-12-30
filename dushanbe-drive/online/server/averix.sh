#!/bin/bash
# DUSHANBE DRIVE на сервере, где уже работает Averix: игра открывается по адресу https://averix.dev/dcdriver
# Другие сайты в том же веб-сервере (Донат Хаб) сохраняются; за всеми следит хранитель sites.py, раз в полминуты.
# Только посмотреть: … | sudo LOOK=1 bash
#   curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/online/server/averix.sh | sudo bash
# Повторный запуск обновляет игру. Убрать: … | sudo REMOVE=1 bash     Другой путь: … | sudo GAME_PATH=game bash
# Обновить и включить вход через Google: … | sudo GOOGLE=<Client ID> bash
# Код, база и настройки Averix не меняются. Рядом с его docker-compose.yml появляется docker-compose.override.yml:
# в нём контейнер игры (без доступа к базе и серверу Averix) и добавка к настройкам веб-сервера. Обновления Averix её сохраняют.
set -euo pipefail; export LC_ALL=C.UTF-8
main() {
WEB=averix-web-1; lab() { docker inspect -f "{{index .Config.Labels \"com.docker.compose.project.$1\"}}" $WEB 2>/dev/null || true; }
# Averix могли восстановить в другую папку: берём ту, из которой запущен сайт
AV=${AVERIX_DIR:-$(lab working_dir)}; [ -f "$AV/docker-compose.yml" ] || AV=/opt/averix/src/deploy; ENVF=${AVERIX_ENV:-/opt/averix/.env}; GAME_PATH=${GAME_PATH:-dcdriver}; DIR=${DIR:-/opt/dushanbe-city}; export SITES=${SITES:-/opt/averix-sites}
REPO=${REPO:-https://github.com/alijon26062006-bit/AlijonMahmadjonov}; BRANCH=${BRANCH:-claude/exciting-lovelace-nv3k7j}; SUB=dushanbe-drive/online; OV=$AV/docker-compose.override.yml; MARK='# dushanbe-drive: создано установщиком игры'
hosts() { docker exec $WEB wget -qO- http://127.0.0.1:2019/config/ 2>/dev/null | grep -o '"host":\[[^]]*\]' | grep -o '[a-z0-9.*-]*\.[a-z0-9-]*' | sort -u || true; }
nets() { docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{println $k}}{{end}}' $WEB 2>/dev/null | grep . | sort || true; }
up() { docker ps --format '{{.Names}}' | grep -v '^averix-dushanbe-1$' | sort || true; }
# только чтение, без паролей и ключей
look() { ( set +e +o pipefail; exec 2>/dev/null
  echo "===== СОСТОЯНИЕ СЕРВЕРА ($(date '+%F %T')) ====="
  echo "-- кто занимает порты сайтов"; ss -ltnpH '( sport = :80 or sport = :443 or sport = :8090 )' | awk '{print $4,$6}' | sort -u
  echo "-- контейнеры"; docker ps -a --format '{{.Names}} | {{.Status}} | {{.Ports}} | {{.Label "com.docker.compose.project.working_dir"}}'
  echo "-- веб-сервер Averix"; docker inspect -f 'создан {{.Created}}, перезапусков {{.RestartCount}}, {{.State.Status}} {{.State.Error}}' $WEB; echo "папка: $AV"; echo "сети:" $(nets); echo "сайты внутри:" $(hosts)
  docker logs --tail 300 $WEB 2>&1 | grep -iE 'address already in use|adapting config|Error:' | tail -3 | cut -c1-300
  echo "-- остановленные контейнеры"; for c in $(docker ps -aq -f status=exited -f status=created -f status=restarting); do docker inspect -f '{{.Name}} | {{.State.Status}} | код {{.State.ExitCode}} | остановлен {{.State.FinishedAt}} | {{.State.Error}}' $c | cut -c1-300; done
  echo "-- споры за порты за 30 дней"; journalctl --since -30d --no-pager -o short-iso -u docker -u nginx -u caddy -u apache2 | grep -iE 'already (allocated|in use)|failed to bind|could not bind' | cut -c1-260 | tail -6
  echo "-- когда обновляли Averix"; git -c safe.directory='*' -C "$AV" reflog --date=iso -n 5 --format='%gd %gs' | cut -c1-140; git -c safe.directory='*' -C "$AV" status --short | head -8
  echo "-- добавка игры"; if [ -e "$OV" ]; then ls -l --time-style=long-iso "$OV"; head -1 "$OV" | cut -c1-120; else echo "файла нет: $OV"; fi; ls -d "$DIR/app" "$DIR/data"
  echo "-- службы"; for u in nginx apache2 caddy dushanbe-city; do systemctl cat $u >/dev/null && echo "$u: $(systemctl is-active $u)"; done
  systemctl --failed --no-legend --plain | awk '{print "упала:",$1}'
  echo "-- адреса в nginx и caddy"; grep -rhE '^[^#]*(server_name|listen|proxy_pass)[[:space:]]' /etc/nginx/sites-enabled /etc/nginx/conf.d | sed 's/^[[:space:]]*//' | sort -u | cut -c1-160 | head -40; grep -E '^[^#[:space:]].*\{|^[[:space:]]*reverse_proxy' /etc/caddy/Caddyfile | head -30
  echo "-- папки донат"; find /opt /root /srv /var/www /home -maxdepth 3 -iname '*donat*' -not -path '*/node_modules/*' | head -20
  echo "-- память, МБ"; free -m | awk 'NR>1{print $1,"всего",$2,"занято",$3,"доступно",$7}'; df -h / | awk 'NR==2{print "диск свободно",$4,"из",$2}'; echo "нехватка памяти за 7 дней: $(journalctl -k --since -7d | grep -c 'Out of memory\|oom-kill')"
  echo "===== КОНЕЦ ====="; echo ); true; }
keep() { python3 "$SITES/sites.py" "$@"; }
code() { curl -ksS -o /dev/null --max-time 10 --resolve "$1:443:127.0.0.1" -w '%{http_code}' "https://$1/" 2>/dev/null || true; }
die() { echo; echo "ОШИБКА: $*"; exit 1; }
dc() { (cd "$AV" && docker compose --env-file "$ENVF" "$@") </dev/null; }
[ "$(id -u)" = 0 ] || die "запустите через sudo"
[ "${LOOK:-0}" = 1 ] && look; [ "${LOOK:-0}" = 1 ] && return
[[ $GAME_PATH =~ ^[a-z0-9-]{2,30}$ ]] || die "GAME_PATH: только латинские буквы, цифры и дефис"
[ -f "$AV/docker-compose.yml" ] && [ -f "$ENVF" ] || die "на этом сервере нет Averix ($AV). Запустите команду на том сервере, где работает сайт. Ничего не изменено."
command -v docker >/dev/null && docker compose version >/dev/null 2>&1 || die "не найден docker compose. Ничего не изменено."
[ ! -e "$OV" ] || head -1 "$OV" | grep -qF "$MARK" || die "файл $OV уже есть и создан не игрой. Ничего не изменено, пришлите эту строку."
HOST_=$(sed -n 's/^SITE_HOST=//p' "$ENVF" | tail -1 | tr -d "\"' \r"); [[ $HOST_ =~ ^[a-z0-9.-]+$ ]] || die "в $ENVF не найден SITE_HOST"
get() { curl -fsS --max-time 6 --resolve "$HOST_:443:127.0.0.1" "https://$HOST_$1" -o /dev/null 2>/dev/null; }
game() { curl -fsS --max-time 6 --resolve "$HOST_:443:127.0.0.1" "https://$HOST_/$GAME_PATH/net.json" 2>/dev/null | grep -q '"players"'; } # сайт биржи на любой адрес отвечает своей страницей, поэтому смотрим, что именно пришло
wait_() { for _ in $(seq "$2"); do get "$1" && return 0; sleep 2; done; return 1; }
off() { rm -f "$OV"; dc up -d --no-build --no-deps web; docker rm -f averix-dushanbe-1 >/dev/null 2>&1 || true; docker network rm averix_dushanbe >/dev/null 2>&1 || true; }
if [ "${REMOVE:-0}" = 1 ]; then [ -e "$OV" ] || die "игра к Averix не подключена"; rm -f "$SITES/game.json"; off; [ ! -f "$SITES/sites.py" ] || keep; wait_ / 20 && echo "Игра убрана, сайт Averix работает. Файлы игры и счета игроков остались в $DIR." || die "сайт не отвечает, посмотрите: cd $AV && docker compose --env-file $ENVF logs --tail=50 web"; return; fi
WAS=$(up)
get / || die "сайт https://$HOST_ сейчас сам не отвечает, сначала нужно починить его. Ничего не изменено."

for c in git curl python3; do command -v $c >/dev/null || die "не найдена программа $c: apt-get install -y $c"; done
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; echo "Скачиваю файлы игры и карту Таджикистана…"
git clone -q --depth 1 --filter=blob:none --sparse --branch "$BRANCH" "$REPO" "$T/r"; git -C "$T/r" sparse-checkout set "$SUB/web" "$SUB/server" >/dev/null
for f in server/run.sh server/server.js server/taj.js server/sites.py web/src/taj.js web/map_tj/atlas.bin.gz web/map_tj/h.bin.gz web/index.html web/map/city.json web/data/cars/vaz2106.glb web/data/places.json; do [ -f "$T/r/$SUB/$f" ] || die "не удалось скачать файлы игры. Ничего не изменено."; done
mkdir -p "$DIR"; rm -rf "$DIR/new"; mkdir "$DIR/new"; cp -r "$T/r/$SUB/web" "$T/r/$SUB/server" "$DIR/new/"
python3 "$DIR/new/server/build_packs.py" "$DIR/new/web" || die "не удалось подготовить карты для телефона. Предыдущая установка сохранена."
rm -rf "$DIR/app"; mv "$DIR/new" "$DIR/app"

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
    command: ["sh", "/game/server/run.sh", "8090"]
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
undo() { echo; echo "Последние строки журнала:"; docker logs --tail 8 averix-dushanbe-1 2>&1 || true; dc logs --tail 8 web 2>&1 || true; echo; echo "Возвращаю сайт как был…"; rm -f "$SITES/game.json"; off; keep || true; wait_ / 20 && die "$1. Сайт Averix возвращён и работает." || die "$1. Сайт пока не отвечает: cd $AV && docker compose --env-file $ENVF logs --tail=50 web"; }
dc config -q || { rm -f "$OV"; die "настройки не подошли к этой версии Docker. Ничего не изменено."; }
# запоминаем соседние сайты до любых перемен
mkdir -p "$SITES"; chmod 700 "$SITES"; cp "$DIR/app/server/sites.py" "$SITES/sites.py"; keep || die "не удалось запомнить соседние сайты. Сайты не тронуты."
cp "$OV" "$SITES/override.yml"; printf '{"host":"%s","path":"%s","dir":"%s","env":"%s"}\n' "$HOST_" "$GAME_PATH" "$AV" "$ENVF" > "$SITES/game.json"
NEAR=$(keep list | grep -v '(игра)' | tr ' ' '\n' | grep . || true); BEFORE=$(for h in $NEAR; do echo "$h $(code "$h")"; done); [ -z "$NEAR" ] || echo "Рядом живут и останутся: $(echo $NEAR)"
echo "Запускаю игру…"
dc up -d --no-build --no-deps --force-recreate dushanbe || undo "контейнер игры не запустился"
dc up -d --no-build --no-deps web || undo "веб-сервер не перезапустился"
for _ in 1 2 3 4 5 6; do keep && break; sleep 3; done
wait_ / 30 || undo "после подключения игры сайт не ответил"
for _ in $(seq 15); do game && break; sleep 2; done; game || undo "игра не ответила"
LOST=$(comm -23 <(echo "$WAS") <(up)); [ -z "$LOST" ] || undo "после подключения игры остановилось: $(echo $LOST)"
while read -r h c; do [ -n "$h" ] || continue; for _ in 1 2 3 4 5 6; do n=$(code "$h"); [ "$n" = "$c" ] && break; sleep 3; done; [ "$n" = "$c" ] || undo "сайт $h отвечал $c, а теперь $n"; echo "Проверено: $h отвечает как раньше ($c)"; done <<< "$BEFORE"
if [ -z "${NOUNIT:-}" ]; then
  printf '[Unit]\nDescription=Хранитель сайтов в веб-сервере Averix\nAfter=docker.service\n[Service]\nType=oneshot\nExecStart=/usr/bin/env python3 %s/sites.py\nEnvironment=SITES=%s\n' "$SITES" "$SITES" > /etc/systemd/system/averix-sites.service
  printf '[Unit]\nDescription=Хранитель сайтов, раз в полминуты\n[Timer]\nOnBootSec=20\nOnUnitActiveSec=30\nAccuracySec=2\n[Install]\nWantedBy=timers.target\n' > /etc/systemd/system/averix-sites.timer
  systemctl daemon-reload; systemctl enable -q averix-sites.timer; systemctl restart averix-sites.timer
  # старый caddy самого сервера спорит с Averix за порты 80 и 443; если он не работает, а его сайты уже здесь, автозапуск не нужен
  if systemctl is-enabled -q caddy 2>/dev/null && ! systemctl is-active -q caddy; then
    M=$(grep -oE '^[a-z0-9.-]+\.[a-z]+' /etc/caddy/Caddyfile 2>/dev/null | sort -u | grep -vxF "$(printf '%s\n' "$NEAR" "$HOST_" -)" || true)
    [ -n "$M" ] || { systemctl disable -q caddy; systemctl reset-failed caddy 2>/dev/null || true; echo "Автозапуск неработающего caddy выключен (вернуть: systemctl enable caddy)."; }
  fi
fi
if systemctl is-active -q dushanbe-city 2>/dev/null; then systemctl disable -q --now dushanbe-city; echo "Прежний отдельный запуск игры (dushanbe-city) остановлен, чтобы все игроки были в одном городе."; fi
case "$(docker logs averix-dushanbe-1 2>&1 | grep -a "^Сервер игры:" | tail -1)" in *Rust*) echo "Игра работает на новом сервере (Rust).";; *) echo "Игра работает на прежнем сервере (Node): новый на этой машине не запустился, причина в журнале игры.";; esac
if [ -n "${GOOGLE:-}" ]; then echo; python3 "$DIR/app/server/google-id.py" "$HOST_" "/$GAME_PATH" "$DIR/data" "$(tr -d "[:space:]\"'" <<< "$GOOGLE")" || true; fi
echo; echo "Проверено: сайт Averix работает, игра отвечает. Игра для всех:  https://$HOST_/$GAME_PATH"; echo "Журнал игры: docker logs -f averix-dushanbe-1"; echo "Счета игроков: $DIR/data (копии за 14 дней в папке backup). Эту папку не удаляйте."
echo "Выдача машин из магазина:  https://$HOST_/$GAME_PATH/shop/"; echo "Ключ магазина показать: sudo cat $DIR/data/shop.key   (никому не отправляйте)"
}
main "$@"
