#!/bin/bash
# DUSHANBE DRIVE, гонки: сервер одной командой (Ubuntu/Debian):
#   curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/race/server/install.sh | sudo bash
# Свой домен: … | sudo DOMAIN=game.example.tj bash     Без https (голоса не будет): … | sudo HTTPS=0 PORT=8080 bash
# Повторный запуск обновляет игру. Удалить: systemctl disable --now dushanbe-race; rm -r /opt/dushanbe-race /etc/systemd/system/dushanbe-race.service
set -euo pipefail; export LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive
PORT=${PORT:-8080}; HTTPS=${HTTPS:-1}; DOMAIN=${DOMAIN:-}; DIR=${DIR:-/opt/dushanbe-race}; REPO=${REPO:-https://github.com/alijon26062006-bit/AlijonMahmadjonov}; BRANCH=${BRANCH:-claude/exciting-lovelace-nv3k7j}; SUB=dushanbe-drive/race
[ "$(id -u)" = 0 ] || { echo "Запустите через sudo"; exit 1; }
[[ $PORT =~ ^[0-9]{2,5}$ ]] || { echo "PORT должен быть числом"; exit 1; }
[[ -z $DOMAIN || $DOMAIN =~ ^[a-z0-9.-]+\.[a-z]{2,}$ ]] || { echo "DOMAIN: только имя, например game.example.tj"; exit 1; }
need=(); for c in git curl; do command -v $c >/dev/null || need+=($c); done; command -v node >/dev/null || need+=(nodejs)
[ ${#need[@]} = 0 ] || { echo "Ставлю: ${need[*]}…"; apt-get update -qq; apt-get install -y -qq ca-certificates "${need[@]}" >/dev/null; }
[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 12 ] || { echo "Нужен Node 12 или новее"; exit 1; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; echo "Скачиваю игру (около 40 МБ)…"
git clone -q --depth 1 --filter=blob:none --sparse --branch "$BRANCH" "$REPO" "$T/r"; git -C "$T/r" sparse-checkout set "$SUB/web" "$SUB/server" >/dev/null
[ -f "$T/r/$SUB/server/server.js" ] && [ -f "$T/r/$SUB/web/data/city.json" ] || { echo "Не удалось скачать файлы игры"; exit 1; }
mkdir -p "$DIR"; rm -rf "$DIR/new"; mkdir "$DIR/new"; cp -r "$T/r/$SUB/web" "$T/r/$SUB/server" "$DIR/new/"; chmod -R a+rX "$DIR"; rm -rf "$DIR/app"; mv "$DIR/new" "$DIR/app"
if [ ! -d /run/systemd/system ]; then echo "systemd нет, запускаю прямо здесь (Ctrl+C — остановить)"; exec node "$DIR/app/server/server.js" "$PORT"; fi
IP=$(curl -4 -fsS --max-time 6 https://api.ipify.org || hostname -I | cut -d' ' -f1); BIND=127.0.0.1; [ "$HTTPS" = 1 ] || BIND=0.0.0.0
cat > /etc/systemd/system/dushanbe-race.service <<S
[Unit]
Description=DUSHANBE DRIVE race server
After=network-online.target
Wants=network-online.target
[Service]
DynamicUser=yes
Environment=HOST=$BIND
ExecStart=$(command -v node) $DIR/app/server/server.js $PORT
Restart=always
RestartSec=2
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
S
systemctl daemon-reload; systemctl enable -q dushanbe-race; systemctl restart dushanbe-race; sleep 2
curl -fsS "http://127.0.0.1:$PORT/net.json" >/dev/null || { echo "Сервер не запустился:"; journalctl -u dushanbe-race -n 20 --no-pager; exit 1; }
URL="http://$IP:$PORT"
if [ "$HTTPS" = 1 ]; then # голос в браузере разрешён только по https: сертификат получает Caddy
  H=${DOMAIN:-${IP//./-}.sslip.io}
  if ! command -v caddy >/dev/null; then echo "Ставлю Caddy…"; apt-get install -y -qq caddy >/dev/null 2>&1 || { curl -fsSL "https://caddyserver.com/api/download?os=linux&arch=$(dpkg --print-architecture)" -o /usr/local/bin/caddy; chmod 755 /usr/local/bin/caddy; }; fi
  mkdir -p /etc/caddy /var/lib/caddy; F=/etc/caddy/Caddyfile; touch $F
  if ! grep -q "dushanbe-race" $F; then if grep -qE '^\s*(root|file_server|respond|reverse_proxy)' $F && ! grep -q '/usr/share/caddy' $F; then cp $F "$F.bak"; else : > $F; fi; fi
  sed -i '/# dushanbe-race начало/,/# dushanbe-race конец/d' $F; printf '# dushanbe-race начало\n%s {\n\treverse_proxy 127.0.0.1:%s\n}\n# dushanbe-race конец\n' "$H" "$PORT" >> $F
  if [ ! -f /lib/systemd/system/caddy.service ] && [ ! -f /etc/systemd/system/caddy.service ]; then printf '[Unit]\nDescription=Caddy\nAfter=network-online.target\n[Service]\nEnvironment=XDG_DATA_HOME=/var/lib/caddy XDG_CONFIG_HOME=/var/lib/caddy\nExecStart=/usr/local/bin/caddy run --config /etc/caddy/Caddyfile\nRestart=always\n[Install]\nWantedBy=multi-user.target\n' > /etc/systemd/system/caddy.service; systemctl daemon-reload; fi
  systemctl enable -q caddy; systemctl restart caddy; echo "Получаю сертификат…"; ok=0; for _ in $(seq 20); do curl -fsS --max-time 4 "https://$H/net.json" >/dev/null 2>&1 && { ok=1; break; }; sleep 3; done
  if [ $ok = 1 ]; then URL="https://$H"; else echo "Сертификат пока не получен. Откройте порты 80 и 443 в панели хостинга и посмотрите: journalctl -u caddy -n 30"; URL="https://$H (когда появится сертификат)"; fi
fi
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then [ "$HTTPS" = 1 ] && ufw allow 80,443/tcp >/dev/null || ufw allow "$PORT/tcp" >/dev/null; fi
echo; echo "Игра работает. Отправьте друзьям адрес:  $URL"; echo "Журнал: journalctl -u dushanbe-race -f"
