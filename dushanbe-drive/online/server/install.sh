#!/bin/bash
# DUSHANBE DRIVE, город: сервер одной командой (Ubuntu/Debian):
#   curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/online/server/install.sh | sudo bash
# Свой домен: … | sudo DOMAIN=game.example.tj bash     Без https (микрофона не будет): … | sudo HTTPS=0 PORT=8090 bash
# Повторный запуск обновляет игру. Удалить: systemctl disable --now dushanbe-city; rm -r /opt/dushanbe-city /etc/systemd/system/dushanbe-city.service
set -euo pipefail; export LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive
PORT=${PORT:-8090}; HTTPS=${HTTPS:-1}; DOMAIN=${DOMAIN:-}; DIR=${DIR:-/opt/dushanbe-city}; REPO=${REPO:-https://github.com/alijon26062006-bit/AlijonMahmadjonov}; BRANCH=${BRANCH:-claude/exciting-lovelace-nv3k7j}; SUB=dushanbe-drive/online; NAME=dushanbe-city
die() { echo; echo "ОШИБКА: $*"; exit 1; }
[ "$(id -u)" = 0 ] || die "запустите через sudo"
[[ $PORT =~ ^[0-9]{2,5}$ ]] || die "PORT должен быть числом"
[[ -z $DOMAIN || $DOMAIN =~ ^[a-z0-9.-]+\.[a-z]{2,}$ ]] || die "DOMAIN: только имя, например game.example.tj"
busy() { ss -Hltnp "sport = :$1" 2>/dev/null | grep -o 'users:(("[^"]*' | cut -d'"' -f2 | sort -u | head -1 || true; } # кто занял порт
[ "$HTTPS" != 1 ] || [ -n "$DOMAIN" ] || [ ! -f /opt/averix/src/deploy/docker-compose.yml ] || die "на этом сервере работает Averix. Для него есть своя команда, вместо install.sh в конце адреса напишите averix.sh. Ничего не изменено."
# чужие программы не трогаем: если нужный порт занят, останавливаемся до каких-либо изменений
if command -v ss >/dev/null; then
  systemctl is-active -q $NAME 2>/dev/null || { b=$(busy "$PORT"); [ -z "$b" ] || die "порт $PORT уже занят программой «$b». Запустите с другим: … | sudo PORT=8095 bash"; }
  if [ "$HTTPS" = 1 ]; then for p in 80 443; do b=$(busy $p); [ -z "$b" ] || [ "$b" = caddy ] || die "порт $p занят программой «$b» (на сервере уже есть сайт). Ничего не изменено. Пришлите эту строку, добавим игру к этому сайту; или без микрофона: … | sudo HTTPS=0 bash"; done; fi
fi
need=(); for c in git curl; do command -v $c >/dev/null || need+=($c); done; command -v node >/dev/null || need+=(nodejs)
[ ${#need[@]} = 0 ] || { echo "Ставлю: ${need[*]}…"; apt-get update -qq; apt-get install -y -qq ca-certificates "${need[@]}" >/dev/null; }
node -e 'const [a,b]=process.versions.node.split(".").map(Number);process.exit(a>12||a===12&&b>=20?0:1)' || die "нужен Node 12.20 или новее, сейчас $(node -v)"
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; echo "Скачиваю игру (около 60 МБ)…"
git clone -q --depth 1 --filter=blob:none --sparse --branch "$BRANCH" "$REPO" "$T/r"; git -C "$T/r" sparse-checkout set "$SUB/web" "$SUB/server" >/dev/null
[ -f "$T/r/$SUB/server/server.js" ] && [ -f "$T/r/$SUB/server/run.sh" ] && [ -f "$T/r/$SUB/web/map/city.json" ] && [ -f "$T/r/$SUB/web/data/cars/vaz2106.glb" ] && [ -f "$T/r/$SUB/web/data/places.json" ] || die "не удалось скачать файлы игры"
mkdir -p "$DIR"; rm -rf "$DIR/new"; mkdir "$DIR/new"; cp -r "$T/r/$SUB/web" "$T/r/$SUB/server" "$DIR/new/"; chmod -R a+rX "$DIR/new"; rm -rf "$DIR/app"; mv "$DIR/new" "$DIR/app"
if [ ! -d /run/systemd/system ]; then echo "systemd нет, запускаю прямо здесь (Ctrl+C — остановить)"; mkdir -p "$DIR/data"; chmod 700 "$DIR/data"; DATA="$DIR/data" exec sh "$DIR/app/server/run.sh" "$PORT"; fi
IP=$(curl -4 -fsS --max-time 6 https://api.ipify.org || hostname -I | cut -d' ' -f1); BIND=127.0.0.1; [ "$HTTPS" = 1 ] || BIND=0.0.0.0
cat > /etc/systemd/system/$NAME.service <<S
[Unit]
Description=DUSHANBE DRIVE city server
After=network-online.target
Wants=network-online.target
[Service]
DynamicUser=yes
# счета игроков: /var/lib/dushanbe-city, обновление игры их не трогает
StateDirectory=dushanbe-city
StateDirectoryMode=0700
Environment=HOST=$BIND DATA=/var/lib/dushanbe-city NODE=$(command -v node)
ExecStart=/bin/sh $DIR/app/server/run.sh $PORT
Restart=always
RestartSec=2
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
S
systemctl daemon-reload; systemctl enable -q $NAME; systemctl restart $NAME; ok=0
for _ in $(seq 15); do curl -fsS "http://127.0.0.1:$PORT/net.json" >/dev/null 2>&1 && { ok=1; break; }; sleep 1; done
[ $ok = 1 ] || { journalctl -u $NAME -n 20 --no-pager; die "сервер не запустился, причина выше"; }
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then if [ "$HTTPS" = 1 ]; then ufw allow 80,443/tcp >/dev/null; else ufw allow "$PORT/tcp" >/dev/null; fi; fi
URL="http://$IP:$PORT"
if [ "$HTTPS" = 1 ]; then # микрофон в браузере разрешён только по https: сертификат получает Caddy
  H=${DOMAIN:-${IP//./-}.sslip.io}; F=/etc/caddy/Caddyfile
  if ! command -v caddy >/dev/null; then echo "Ставлю Caddy…"; apt-get install -y -qq caddy >/dev/null 2>&1 || { curl -fsSL "https://caddyserver.com/api/download?os=linux&arch=$(dpkg --print-architecture)" -o /usr/local/bin/caddy; chmod 755 /usr/local/bin/caddy; }; fi
  mkdir -p /etc/caddy /var/lib/caddy; touch $F; cp $F "$F.bak-$(date +%s)"
  if grep -q '/usr/share/caddy' $F && ! grep -q '# dushanbe-' $F; then : > $F; fi # только страница-заглушка из пакета
  sed -i "/# $NAME начало/,/# $NAME конец/d" $F
  if grep -A1 '# dushanbe-race начало' $F | grep -q "^$H {"; then sed -i '/# dushanbe-race начало/,/# dushanbe-race конец/d' $F; echo "Прежняя гоночная игра занимала этот же адрес, теперь по нему открывается город."; fi
  if grep -qF "$H {" $F; then die "адрес $H уже занят другим сайтом в $F. Игра работает внутри на порту $PORT; задайте другой адрес: … | sudo DOMAIN=имя bash"; fi
  printf '# %s начало\n%s {\n\treverse_proxy 127.0.0.1:%s\n}\n# %s конец\n' "$NAME" "$H" "$PORT" "$NAME" >> $F
  if [ ! -f /lib/systemd/system/caddy.service ] && [ ! -f /etc/systemd/system/caddy.service ]; then printf '[Unit]\nDescription=Caddy\nAfter=network-online.target\n[Service]\nEnvironment=XDG_DATA_HOME=/var/lib/caddy XDG_CONFIG_HOME=/var/lib/caddy\nExecStart=%s run --config /etc/caddy/Caddyfile\nRestart=always\n[Install]\nWantedBy=multi-user.target\n' "$(command -v caddy)" > /etc/systemd/system/caddy.service; systemctl daemon-reload; fi
  systemctl enable -q caddy; systemctl restart caddy; echo "Получаю сертификат…"; ok=0; for _ in $(seq 20); do curl -fsS --max-time 4 "https://$H/net.json" >/dev/null 2>&1 && { ok=1; break; }; sleep 3; done
  URL="https://$H"; [ $ok = 1 ] || { URL="$URL (сертификат пока не получен)"; echo "Откройте порты 80 и 443 в панели хостинга. Журнал: journalctl -u caddy -n 30"; }
fi
echo; echo "Игра работает. Адрес для всех игроков:  $URL"; echo "Журнал: journalctl -u $NAME -f"; echo "Выдача машин из магазина: $URL/shop/   Ключ показать: sudo cat /var/lib/$NAME/shop.key (никому не отправляйте)"
