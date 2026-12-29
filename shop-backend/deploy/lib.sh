#!/usr/bin/env bash
# shellcheck disable=SC2034  # variables are used by the scripts that source this file
# Common settings and helpers for install.sh / update.sh / backup.sh / restore.sh
set -Eeuo pipefail
# never fail silently: show which command broke
trap 'printf "\033[1;31m✘ Ошибка в %s, строка %s: %s\033[0m\n" "$(basename "$0")" "$LINENO" "$BASH_COMMAND" >&2' ERR

APP_USER=shop
BASE=/opt/shop
RELEASES=$BASE/releases
CURRENT=$BASE/current
VENV=$BASE/venv
ENV_FILE=/etc/shop/shop.env
BACKUPS=/var/backups/shop
DB_NAME=shop
PORT=8000
# set by install.sh --behind-docker: the app listens on the Docker bridge, not on 127.0.0.1
LISTEN_FILE=/etc/shop/listen.env
KEEP_RELEASES=5
KEEP_BACKUP_DAYS=14

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_SRC="$(cd "$DEPLOY_DIR/.." && pwd)"
REPO_ROOT="$(cd "$BACKEND_SRC/.." && pwd)"
WEB_SRC="$REPO_ROOT/shop-demo"

say()  { printf '\n\033[1;35m▶ %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m✔ %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m! %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m✘ %s\033[0m\n' "$*" >&2; exit 1; }

need_root() { [ "$(id -u)" -eq 0 ] || die "Запустите через sudo: sudo bash $0 $*"; }

# run a command as the app user with the server settings file
as_app() { runuser -u "$APP_USER" -- env SHOP_ENV_FILE="$ENV_FILE" "$@"; }

env_get() { grep -E "^$1=" "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- || true; }

env_set() {  # env_set NAME VALUE — rewrites shop.env keeping every other line (value never printed)
  local tmp line found=0
  tmp="$(mktemp "$ENV_FILE.XXXXXX")"
  while IFS= read -r line || [ -n "$line" ]; do
    if [[ "$line" == "$1="* ]]; then
      if [ "$found" -eq 0 ]; then printf '%s=%s\n' "$1" "$2"; fi
      found=1
    else
      printf '%s\n' "$line"
    fi
  done < "$ENV_FILE" > "$tmp"
  if [ "$found" -eq 0 ]; then printf '%s=%s\n' "$1" "$2" >> "$tmp"; fi
  chown root:"$APP_USER" "$tmp"; chmod 640 "$tmp"
  mv -f "$tmp" "$ENV_FILE"
}

tg() {  # best-effort admin message in Telegram, if configured
  local token chat
  token="$(env_get TG_BOT_TOKEN)"; chat="$(env_get TG_ADMIN_CHAT_ID)"
  [ -n "$token" ] && [ -n "$chat" ] || return 0
  curl -fsS -m 10 "https://api.telegram.org/bot${token}/sendMessage" \
    --data-urlencode "chat_id=${chat}" --data-urlencode "text=$1" >/dev/null 2>&1 || true
}

app_host() {  # the address the app listens on
  local h
  h="$(grep -E '^SHOP_HOST=' "$LISTEN_FILE" 2>/dev/null | tail -1 | cut -d= -f2- || true)"
  echo "${h:-127.0.0.1}"
}

wait_healthy() {  # wait until the app answers /api/health (max ~40 s)
  local _ host
  host="$(app_host)"
  for _ in $(seq 1 40); do
    if curl -fsS -m 3 "http://$host:$PORT/api/health" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  return 1
}

# copy the code from this checkout into a new release folder, print its path
make_release() {
  local rel
  rel="$RELEASES/$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$rel/backend" "$rel/web"
  tar -C "$BACKEND_SRC" --exclude=.venv --exclude=.env --exclude=tests --exclude='__pycache__' \
      --exclude='*.db' --exclude=.pytest_cache -cf - . | tar -C "$rel/backend" -xf -
  cp "$WEB_SRC/index.html" "$rel/web/"
  [ -f "$WEB_SRC/admin.html" ] && cp "$WEB_SRC/admin.html" "$rel/web/"
  [ -f "$WEB_SRC/docs.html" ] && cp "$WEB_SRC/docs.html" "$rel/web/"
  [ -d "$WEB_SRC/img" ] && cp -r "$WEB_SRC/img" "$rel/web/"
  chown -R root:"$APP_USER" "$rel"
  chmod -R u=rwX,g=rX,o= "$rel"
  echo "$rel"
}

install_requirements() {
  [ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q --upgrade pip
  "$VENV/bin/pip" install -q -r "$1/backend/requirements.txt"
  chown -R root:"$APP_USER" "$VENV"; chmod -R g+rX,o= "$VENV"
}

migrate() {  # $1 = release dir. PostgreSQL runs each migration in a transaction: a failure changes nothing.
  ( cd "$1/backend" && as_app "$VENV/bin/alembic" upgrade head )
}

switch_to() {  # atomic symlink switch
  ln -sfn "$1" "$CURRENT.new" && mv -Tf "$CURRENT.new" "$CURRENT"
}

prune_releases() {
  local cur
  cur="$(readlink -f "$CURRENT" || true)"
  find "$RELEASES" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' | sort -rn | cut -d' ' -f2- \
    | tail -n +$((KEEP_RELEASES + 1)) | while read -r d; do
      [ "$(readlink -f "$d")" = "$cur" ] || rm -rf "$d"
    done
}

# Settings added in newer versions: append the missing keys (with their default values) to shop.env.
# Existing values are never changed. Prints the names it added.
sync_env_keys() {
  local line key added=""
  while IFS= read -r line; do
    [[ "$line" =~ ^([A-Z][A-Z0-9_]*)= ]] || continue
    key="${BASH_REMATCH[1]}"
    case "$key" in DATABASE_URL|SECRET_KEY|COOKIE_SECURE|CORS_ORIGINS|PUBLIC_BASE_URL|ADMIN_EMAILS) continue;; esac
    grep -qE "^${key}=" "$ENV_FILE" && continue
    [ -z "$added" ] && printf '\n# Добавлено при обновлении %s\n' "$(date +%F)" >> "$ENV_FILE"
    printf '%s\n' "$line" >> "$ENV_FILE"
    added="$added $key"
  done < "$BACKEND_SRC/.env.example"
  echo "${added# }"
}
