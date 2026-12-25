#!/bin/bash
# DUSHANBE DRIVE — сервер одной командой (Ubuntu/Debian, x86-64 или ARM):
#   curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/godot/server/server.sh | sudo bash
# Можно задать: PORT=7788 NAME="Мой сервер" BOTS=6 (пример: … | sudo NAME="Друзья" bash). Повторный запуск обновляет сервер.
set -euo pipefail; export LC_ALL=C.UTF-8
PORT=${PORT:-7788}; NAME=${NAME:-Сервер Душанбе}; BOTS=${BOTS:-6}; DIR=${DIR:-/opt/dushanbe-drive}; V=4.6.3-stable
FROM=${FROM:-https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/exciting-lovelace-nv3k7j/dushanbe-drive/godot/server}
[[ $PORT =~ ^[0-9]{2,5}$ && $BOTS =~ ^[0-9]{1,2}$ ]] || { echo "PORT и BOTS должны быть числами"; exit 1; }
[[ $NAME =~ ^[[:alnum:]\ ._-]{1,30}$ ]] || { echo "NAME: до 30 букв, цифр и пробелов"; exit 1; }
[ "$(id -u)" = 0 ] || { echo "Запустите через sudo"; exit 1; }
case "$(uname -m)" in
  x86_64) A=x86_64; SUM=a035258da32b77f966a5376f9fa29c30a6adde826a85ba918e1605bd1fc9823eba7d85f1dd5e748956bd2ba72827c0025ffa11bb82aec91128c407a2e723c99c ;;
  aarch64) A=arm64; SUM=447381de9ccc68aa02f37e279322289f7ddf88ce9b839ed88a97c73e01cdcda46e026897e5d88722e08491f71b3d74f72dfeb22ec7e3add6fd3e9bfbbdad6751 ;;
  *) echo "Нужен 64-битный сервер x86 или ARM"; exit 1 ;;
esac
need=(); command -v curl >/dev/null || need+=(curl ca-certificates); command -v unzip >/dev/null || need+=(unzip)
[ ${#need[@]} = 0 ] || { apt-get update -qq; apt-get install -y -qq "${need[@]}"; }
mkdir -p "$DIR"; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
if [ ! -x "$DIR/godot-$V" ]; then
  echo "Скачиваю движок (70 МБ)…"; Z=Godot_v${V}_linux.$A
  curl -fL --retry 3 -sS -o "$T/g.zip" "https://github.com/godotengine/godot/releases/download/$V/$Z.zip"
  echo "$SUM  $T/g.zip" | sha512sum -c --quiet || { echo "Файл движка повреждён"; exit 1; }
  unzip -q "$T/g.zip" -d "$T"; install -m 755 "$T/$Z" "$DIR/godot-$V"
fi
echo "Скачиваю сервер игры…"; curl -fsSL --retry 3 -o "$T/s.pck" "$FROM/dushanbe-server.pck"; install -m 644 "$T/s.pck" "$DIR/dushanbe-server.pck"
CMD=("$DIR/godot-$V" --headless --main-pack "$DIR/dushanbe-server.pck" -- --server "--port=$PORT" "--bots=$BOTS" "--name=$NAME")
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then ufw allow "$PORT/udp" >/dev/null; fi
if [ -d /run/systemd/system ]; then
  id dushanbe >/dev/null 2>&1 || useradd --system --home-dir "$DIR/data" --shell /usr/sbin/nologin dushanbe
  install -d -o dushanbe -g dushanbe "$DIR/data"
  cat > /etc/systemd/system/dushanbe-drive.service <<S
[Unit]
Description=DUSHANBE DRIVE server
After=network-online.target
Wants=network-online.target
[Service]
User=dushanbe
Environment=HOME=$DIR/data
WorkingDirectory=$DIR/data
ExecStart=$DIR/godot-$V --headless --main-pack $DIR/dushanbe-server.pck -- --server --port=$PORT --bots=$BOTS "--name=$NAME"
Restart=always
RestartSec=2
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths=$DIR/data
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
S
  systemctl daemon-reload; systemctl enable -q dushanbe-drive; systemctl restart dushanbe-drive; sleep 4
  if ! systemctl is-active -q dushanbe-drive; then echo "Сервер не запустился:"; journalctl -u dushanbe-drive -n 20 --no-pager; exit 1; fi
  IP=$(curl -4 -fsS --max-time 5 https://api.ipify.org || hostname -I | cut -d' ' -f1)
  echo; echo "Сервер работает. В игре введите адрес:  $IP$([ "$PORT" = 7788 ] || echo ":$PORT")"
  echo "Если не заходит: откройте порт UDP $PORT в панели хостинга. Журнал: journalctl -u dushanbe-drive -f"
else
  echo "systemd нет — запускаю прямо здесь (Ctrl+C — остановить)"; exec "${CMD[@]}"
fi
