"""Admin notifications in Telegram. Optional: does nothing until TG_BOT_TOKEN and TG_ADMIN_CHAT_ID are set.

Never blocks a request and never raises: messages go through one background thread.
"""
import html
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from .config import get_settings

log = logging.getLogger("notify")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="notify")
_last_sent: dict[str, float] = {}

# tests replace this to capture messages
sent_log: list[str] | None = None


def esc(v) -> str:
    return html.escape(str(v), quote=False)


def _send(text: str) -> None:
    s = get_settings()
    try:
        r = httpx.post(f"https://api.telegram.org/bot{s.tg_bot_token}/sendMessage",
                       json={"chat_id": s.tg_admin_chat_id, "text": text, "parse_mode": "HTML",
                             "disable_web_page_preview": True}, timeout=15)
        if r.status_code >= 400:
            log.warning("telegram notify failed: HTTP %s", r.status_code)
    except httpx.HTTPError as e:
        log.warning("telegram notify failed: %s", type(e).__name__)


def notify(text: str, dedupe_key: str | None = None, every_seconds: int = 3600) -> None:
    """Send `text` (HTML, values must be escaped with esc()). With dedupe_key, at most once per every_seconds."""
    if dedupe_key:
        now = time.monotonic()
        if now - _last_sent.get(dedupe_key, -1e9) < every_seconds:
            return
        _last_sent[dedupe_key] = now
    if sent_log is not None:
        sent_log.append(text)
        return
    s = get_settings()
    if not (s.tg_bot_token and s.tg_admin_chat_id):
        return
    _pool.submit(_send, text)
