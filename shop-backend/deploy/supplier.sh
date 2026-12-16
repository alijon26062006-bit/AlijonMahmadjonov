#!/usr/bin/env bash
# Check the connection to the supplier and fix what can be fixed here:
#   - no key / wrong key  → asks for the key (input is hidden), saves it to shop.env, restarts the site;
#   - no network          → shows whether DNS and HTTPS to the supplier work from this server;
#   - inactive subscription or other errors → explains what to do.
# The key never appears on the screen, in the command line or in logs.
#   sudo bash shop-backend/deploy/supplier.sh
source "$(dirname "$0")/lib.sh"
need_root "$@"
[ -f "$ENV_FILE" ] || die "Сайт ещё не установлен. Сначала: sudo bash install.sh"

check() { ( cd "$CURRENT/backend" && as_app "$VENV/bin/python" -m app.cli supplier-check ); }

net_diag() {
  local url host code
  url="$(env_get SUPPLIER_API_URL)"; url="${url:-https://api.fzr.cards}"
  host="${url#*://}"; host="${host%%/*}"; host="${host%%:*}"
  if getent hosts "$host" >/dev/null 2>&1; then ok "DNS: адрес $host найден"; else warn "DNS: сервер не может найти $host — проверьте DNS сервера (/etc/resolv.conf)"; fi
  code="$(curl -s -m 15 -o /dev/null -w '%{http_code}' "$url/api/v2/me" || true)"
  case "$code" in
    401) ok "Связь с поставщиком есть (без ключа он отвечает 401, так и должно быть). Запустите проверку ещё раз.";;
    000|"") warn "Соединение с $host не проходит. Возможно, хостинг или фаервол сервера блокирует исходящие соединения — спросите в поддержке хостинга.";;
    *) warn "Поставщик ответил HTTP $code";;
  esac
}

save_key() {  # $1 = key; rewrites shop.env keeping every other line
  local tmp line found=0
  tmp="$(mktemp "$ENV_FILE.XXXXXX")"
  while IFS= read -r line || [ -n "$line" ]; do
    if [[ "$line" == SUPPLIER_API_KEY=* ]]; then
      if [ "$found" -eq 0 ]; then printf 'SUPPLIER_API_KEY=%s\n' "$1"; fi
      found=1
    else
      printf '%s\n' "$line"
    fi
  done < "$ENV_FILE" > "$tmp"
  if [ "$found" -eq 0 ]; then printf 'SUPPLIER_API_KEY=%s\n' "$1" >> "$tmp"; fi
  chown root:"$APP_USER" "$tmp"; chmod 640 "$tmp"
  mv -f "$tmp" "$ENV_FILE"
}

ask_key() {
  local key
  if [ ! -t 0 ]; then warn "Чтобы вставить ключ, запустите: sudo bash $DEPLOY_DIR/supplier.sh"; return 1; fi
  printf '\nВставьте ключ поставщика (из профиля у поставщика) и нажмите Enter.\n'
  printf 'Символы при вставке не видны — так и задумано. Пустой Enter — пропустить: '
  IFS= read -rs key || true; echo
  key="${key//$'\r'/}"; key="${key//[[:space:]]/}"
  key="${key#\"}"; key="${key%\"}"; key="${key#\'}"; key="${key%\'}"; key="${key#<}"; key="${key%>}"
  key="${key#SUPPLIER_API_KEY=}"
  if [ -z "$key" ]; then warn "Пропущено."; return 1; fi
  if ! [[ "$key" =~ ^[A-Za-z0-9_-]{10,200}$ ]]; then warn "Это не похоже на ключ (только буквы, цифры, _ и -). Ключ не сохранён."; return 1; fi
  save_key "$key"
  ok "Ключ сохранён в $ENV_FILE"
  systemctl restart shop
  wait_healthy && ok "Сайт перезапущен с новым ключом" || warn "Сайт не отвечает после перезапуска: journalctl -u shop -n 50"
  return 0
}

say "Проверяю связь с поставщиком"
rc=1
for attempt in 1 2 3; do
  if check; then rc=0; else rc=$?; fi
  case "$rc" in
    0) ok "Поставщик работает: каталог и заказы будут работать на сайте."; exit 0;;
    3|4) [ "$attempt" -lt 3 ] && ask_key && continue; break;;
    5) net_diag; break;;
    *) break;;
  esac
done
warn "Поставщик пока не работает — причина написана выше."
warn "Когда исправите, проверьте снова: sudo bash $DEPLOY_DIR/supplier.sh"
exit 1
