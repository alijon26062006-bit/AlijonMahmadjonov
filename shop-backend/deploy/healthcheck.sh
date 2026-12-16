#!/usr/bin/env bash
# Runs every 2 minutes (shop-health.timer): restarts the site if it stopped answering, tells the admin.
source "$(dirname "$0")/lib.sh"
state=/run/shop-health.fails
if curl -fsS -m 5 "http://$(app_host):$PORT/api/health" >/dev/null 2>&1; then
  if [ -f "$state" ]; then rm -f "$state"; tg "✅ Сайт снова работает ($(hostname))"; fi
  exit 0
fi
n=$(( $(cat "$state" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$state"
if [ "$n" -ge 2 ]; then
  systemctl restart shop || true
  [ "$n" -eq 2 ] && tg "⚠️ Сайт не отвечал — перезапущен автоматически ($(hostname)). Если повторится: journalctl -u shop -n 100"
fi
