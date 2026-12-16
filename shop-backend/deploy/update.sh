#!/usr/bin/env bash
# Safe update: backup → new code → dependencies → migrations → switch → check → automatic rollback,
# then a check of the supplier connection (asks for the supplier key if it is missing or wrong).
#   cd <папка репозитория> && git pull && sudo bash shop-backend/deploy/update.sh
source "$(dirname "$0")/lib.sh"
need_root "$@"
[ -f "$ENV_FILE" ] || die "Сайт ещё не установлен. Сначала: sudo bash install.sh"

say "1/6 Резервная копия базы перед обновлением"
bash "$DEPLOY_DIR/backup.sh" before-update

say "2/6 Копирую новую версию"
prev="$(readlink -f "$CURRENT" 2>/dev/null || true)"
rel="$(make_release)"
ok "$rel"

say "3/6 Устанавливаю зависимости"
install_requirements "$rel" || { rm -rf "$rel"; die "Не удалось установить зависимости. Сайт работает на старой версии."; }

say "4/6 Обновляю структуру базы"
migrate "$rel" || { rm -rf "$rel"; die "Миграция не прошла, база не изменена. Сайт работает на старой версии."; }

say "5/6 Переключаю сайт на новую версию"
new_keys="$(sync_env_keys)"
[ -n "$new_keys" ] && ok "Новые настройки в $ENV_FILE: $new_keys"
install -m 644 "$rel/backend/deploy/systemd/"*.service "$rel/backend/deploy/systemd/"*.timer /etc/systemd/system/
systemctl daemon-reload
switch_to "$rel"
systemctl restart shop

say "6/6 Проверяю, что сайт отвечает"
if wait_healthy; then
  prune_releases
  ok "Готово: сайт обновлён ($(basename "$rel"))"
  tg "✅ Сайт обновлён: $(basename "$rel")"
  # supplier: check the key and the connection; asks for the key if it is missing or rejected
  bash "$DEPLOY_DIR/supplier.sh" || warn "Сайт обновлён, но поставщик пока не подключён — причина написана выше."
  # the owner's Telegram bot (receipts, analytics, clients): asks for the token only if not set up yet
  bash "$DEPLOY_DIR/telegram.sh" --if-missing || warn "Сайт обновлён, но Telegram-бот пока не работает — причина написана выше."
else
  warn "Новая версия не отвечает — возвращаю предыдущую"
  if [ -n "$prev" ] && [ -d "$prev" ]; then
    switch_to "$prev"; systemctl restart shop
    if wait_healthy; then warn "Вернул предыдущую версию, сайт работает."; else warn "Сайт не отвечает! journalctl -u shop -n 100"; fi
  fi
  rm -rf "$rel"
  tg "❗ Обновление не удалось, возвращена прежняя версия ($(hostname))"
  die "Обновление не удалось. Подробности: journalctl -u shop -n 100. Копия базы: $BACKUPS"
fi
