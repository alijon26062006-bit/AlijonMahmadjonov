#!/bin/bash
# Сборка: build.sh server | apk [emulator]. Нужны GODOT (движок 4.6.3 с шаблонами) и для apk — KEYS (папка с keystore.properties, вне репозитория).
set -e; cd "$(dirname "$0")"; : "${GODOT:?укажите путь к godot 4.6.3}"; OUT=${OUT:-$PWD/build}; mkdir -p "$OUT"
case "$1" in
server) "$GODOT" --headless --path game --export-pack Server "$OUT/dushanbe-server.pck"; cp "$OUT/dushanbe-server.pck" server/ ;;
apk) p() { grep "^$1=" "$KEYS/keystore.properties" | cut -d= -f2-; }; f=$(p storeFile); [ -f "$f" ] || f="$KEYS/$(basename "$f")"
  export GODOT_ANDROID_KEYSTORE_RELEASE_PATH="$f" GODOT_ANDROID_KEYSTORE_RELEASE_USER="$(p keyAlias)" GODOT_ANDROID_KEYSTORE_RELEASE_PASSWORD="$(p storePassword)"
  if [ "$2" = emulator ]; then "$GODOT" --headless --path game --export-release Emulator "$OUT/emulator.apk"; else "$GODOT" --headless --path game --export-release Android "$OUT/DUSHANBE-DRIVE-2.0.1.apk"; fi ;;
*) echo "build.sh server | apk [emulator]"; exit 1 ;;
esac
