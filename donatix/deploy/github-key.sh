#!/usr/bin/env bash
# Доступ сервера к ПРИВАТНОМУ репозиторию GitHub (Donatix и Sitora обновляются из него).
#
#   sudo bash /home/donatix/app/donatix/deploy/github-key.sh
#
# 1) создаёт ключ «только чтение» для пользователя donatix (если его ещё нет) и показывает его;
# 2) вы добавляете ключ в GitHub: репозиторий → Settings → Deploy keys → Add deploy key (БЕЗ галочки «Allow write access»);
# 3) скрипт переключает сервер на этот ключ и проверяет, что обновления скачиваются.
# Потом репозиторий можно делать приватным — update.sh продолжит работать.
set -euo pipefail
APP_USER=donatix; APP_DIR=/home/donatix/app
REPO_SSH="${1:-git@github.com:alijon26062006-bit/AlijonMahmadjonov.git}"
die() { printf '\n\033[1;31m✖ %s\033[0m\n' "$*"; exit 1; }
ok() { printf '\033[1;32m✔ %s\033[0m\n' "$*"; }
[ "$(id -u)" = 0 ] || die "Запустите через sudo."
[ -d "$APP_DIR/.git" ] || die "Не найден $APP_DIR — Donatix не установлен."

HOME_DIR=$(getent passwd "$APP_USER" | cut -d: -f6)
KEY="$HOME_DIR/.ssh/github_deploy"
sudo -u "$APP_USER" mkdir -p "$HOME_DIR/.ssh"; chmod 700 "$HOME_DIR/.ssh"
if [ ! -f "$KEY" ]; then
  sudo -u "$APP_USER" ssh-keygen -q -t ed25519 -N "" -C "donatix-server-deploy" -f "$KEY"
  ok "Ключ создан"
fi
# github.com — проверенный ключ хоста, чтобы git не задавал вопросов
sudo -u "$APP_USER" bash -c "ssh-keyscan -t ed25519 github.com 2>/dev/null >> '$HOME_DIR/.ssh/known_hosts'; sort -u -o '$HOME_DIR/.ssh/known_hosts' '$HOME_DIR/.ssh/known_hosts'"
cat > "$HOME_DIR/.ssh/config.github" <<EOF
Host github.com
  IdentityFile $KEY
  IdentitiesOnly yes
EOF
CFG="$HOME_DIR/.ssh/config"; touch "$CFG"
grep -q '^Include config.github' "$CFG" || { { echo "Include config.github"; cat "$CFG"; } > "$CFG.new" && mv "$CFG.new" "$CFG"; }
chown "$APP_USER:$APP_USER" "$HOME_DIR/.ssh/config" "$HOME_DIR/.ssh/config.github"; chmod 600 "$HOME_DIR/.ssh/config" "$HOME_DIR/.ssh/config.github"

echo
echo "Скопируйте эту строку целиком (это ПУБЛИЧНЫЙ ключ, его можно показывать):"
echo
cat "$KEY.pub"
echo
echo "Откройте: https://github.com/alijon26062006-bit/AlijonMahmadjonov/settings/keys/new"
echo "  Title: donatix-server · Key: вставьте строку выше · галочку «Allow write access» НЕ ставьте · Add key"
read -rp "Добавили ключ на GitHub? Нажмите Enter… " _

if sudo -u "$APP_USER" git ls-remote -q "$REPO_SSH" HEAD >/dev/null 2>&1; then
  sudo -u "$APP_USER" git -C "$APP_DIR" remote set-url origin "$REPO_SSH"
  sudo -u "$APP_USER" git -C "$APP_DIR" fetch -q origin && ok "Сервер скачивает обновления по ключу. Теперь репозиторий можно сделать приватным."
else
  die "GitHub не принял ключ. Проверьте, что добавили его в Deploy keys именно этого репозитория, и запустите скрипт снова."
fi
