#!/usr/bin/env bash
# Установка одной командой:
#   curl -fsSL https://raw.githubusercontent.com/alijon26062006-bit/AlijonMahmadjonov/claude/fervent-cray-jjvlf6/inventory/deploy/start.sh -o revizia.sh && bash revizia.sh
# Скачивает программу в /opt/revizia и запускает install.sh. Повторный запуск обновляет её, данные и настройки остаются.
set -euo pipefail
REPO="${REVIZIA_REPO:-alijon26062006-bit/AlijonMahmadjonov}"
BRANCH="${REVIZIA_BRANCH:-claude/fervent-cray-jjvlf6}"
DIR=/opt/revizia
if [ "$(id -u)" != 0 ]; then
  command -v sudo >/dev/null || { echo "Войдите на сервер как root и запустите команду ещё раз."; exit 1; }
  exec sudo -E bash "$(readlink -f "$0")" "$@"
fi
command -v apt-get >/dev/null || { echo "Нужен сервер с Ubuntu или Debian."; exit 1; }
echo "Скачиваю программу…"
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
curl -fsSL --retry 5 "https://codeload.github.com/$REPO/tar.gz/refs/heads/$BRANCH" -o "$TMP/code.tgz"
tar -xzf "$TMP/code.tgz" -C "$TMP" --strip-components=1 --wildcards '*/inventory/*'
[ -f "$TMP/inventory/deploy/install.sh" ] || { echo "Программа скачалась не полностью. Запустите команду ещё раз."; exit 1; }
mkdir -p "$DIR"
cp -a "$TMP/inventory/." "$DIR/"                # .env, certs и backups в архиве нет, поэтому они не меняются
rm -rf "$TMP"; trap - EXIT
exec bash "$DIR/deploy/install.sh"
