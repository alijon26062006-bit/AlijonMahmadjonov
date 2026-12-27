#!/bin/sh
# Запуск сервера города: новый (Rust, server/bin) или, если он здесь не подходит, прежний (Node, server.js). Папка счетов у них одна.
#   sh run.sh [порт]     прежний принудительно: ENGINE=node
D=$(cd "$(dirname "$0")" && pwd); B="$D/bin/dushanbe-$(uname -m)"; P=${1:-${PORT:-8080}}; NODE=${NODE:-node}; c=; stop=0; n=0
trap 'stop=1; [ -z "$c" ] || kill -TERM "$c" 2>/dev/null' TERM INT
if [ "${ENGINE:-}" != node ] && [ -x "$B" ] && "$B" --check; then
  while [ $n -lt 3 ] && [ $stop = 0 ]; do
    echo "Сервер игры: Rust"; t=$(date +%s); "$B" "$P" & c=$!; [ $stop = 0 ] || kill -TERM $c 2>/dev/null
    wait $c; r=$?; while kill -0 $c 2>/dev/null; do wait $c; r=$?; done
    [ $stop = 0 ] || exit $r
    [ $(($(date +%s) - t)) -lt 600 ] || n=0
    n=$((n + 1)); echo "Сервер игры остановился сам, код $r (раз $n из 3)"; sleep 1
  done
fi
[ $stop = 0 ] || exit 0
trap - TERM INT; echo "Сервер игры: Node"; exec "$NODE" "$D/server.js" "$P"
