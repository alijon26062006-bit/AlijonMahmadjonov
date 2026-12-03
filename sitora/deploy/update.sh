#!/usr/bin/env bash
# Обновить Sitora (Donatix не трогает):  sudo bash /home/sitora/app/sitora/deploy/update.sh
set -euo pipefail
APP_DIR=/home/sitora/app
BRANCH="${SITORA_BRANCH:-claude/website-api-sales-96wxcs}"
REPO="${SITORA_REPO:-https://github.com/alijon26062006-bit/AlijonMahmadjonov.git}"
SRC=/home/sitora/src.git   # своя копия репозитория: Sitora не зависит от Donatix (Donatix живёт в отдельном репозитории)
if [ ! -d "$SRC" ]; then
  sudo -u sitora git clone -q --bare --filter=blob:none "$REPO" "$SRC"
fi
sudo -u sitora git -C "$SRC" fetch -q "$REPO" "$BRANCH"
sudo -u sitora git -C "$SRC" archive FETCH_HEAD sitora | tar -x -C "$APP_DIR"
chown -R sitora:sitora "$APP_DIR"
sudo -u sitora "$APP_DIR/sitora/.venv/bin/pip" install -q -r "$APP_DIR/sitora/requirements.txt"
systemctl restart sitora
bash "$APP_DIR/sitora/deploy/nginx-path.sh" || true   # строка в nginx Donatix на месте (вернёт, если пропала)
sleep 2
systemctl is-active --quiet sitora && echo "✅ Sitora обновлена: $(sudo -u sitora git -C "$SRC" log -1 --format='%h %s' FETCH_HEAD)" \
  || { journalctl -u sitora -n 30 --no-pager; exit 1; }
