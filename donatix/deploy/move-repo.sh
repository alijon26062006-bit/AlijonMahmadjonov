#!/usr/bin/env bash
# Переезд сервера Donatix на отдельный приватный репозиторий (в нём только Donatix, боты партнёров и приложение).
#
#   sudo bash /home/donatix/app/donatix/deploy/move-repo.sh
#
# 1) ключ доступа сервера к новому репозиторию (покажет ключ — добавьте его в Deploy keys);
# 2) сервер переключается на ветку main нового репозитория;
# 3) обычное обновление (update.sh). База, .env, чеки и данные ботов не трогаются.
set -euo pipefail
APP_USER=donatix; APP_DIR=/home/donatix/app
NEW="${1:-git@github.com:alijon26062006-bit/Donatix-.git}"
die() { printf '\n\033[1;31m✖ %s\033[0m\n' "$*"; exit 1; }
[ "$(id -u)" = 0 ] || die "Запустите через sudo."
sed -i 's#AlijonMahmadjonov/settings/keys/new#Donatix-/settings/keys/new#' "$APP_DIR/donatix/deploy/github-key.sh"
bash "$APP_DIR/donatix/deploy/github-key.sh" "$NEW"
sudo -u "$APP_USER" git -C "$APP_DIR" checkout -q -f -B main origin/main
sudo -u "$APP_USER" git -C "$APP_DIR" branch -q -u origin/main main
printf '\033[1;32m✔ Donatix теперь обновляется из %s (ветка main)\033[0m\n' "$NEW"
bash "$APP_DIR/donatix/deploy/update.sh"
