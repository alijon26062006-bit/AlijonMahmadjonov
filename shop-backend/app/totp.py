"""Two-factor codes (TOTP, RFC 6238) — the 6 digits from Google Authenticator / Aegis / 1Password."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP, DIGITS, WINDOW = 30, 6, 1  # a code is accepted 30 s before/after its time (clock drift)


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    h = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    n = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITS
    return str(n).zfill(DIGITS)


def code_at(secret: str, t: float | None = None) -> str:
    return _code(secret, int((time.time() if t is None else t) // STEP))


def verify(secret: str, code: str, last_step: int | None = None, t: float | None = None) -> int | None:
    """Returns the time step of a valid code (save it: the same code must not work twice), else None."""
    code = (code or "").strip().replace(" ", "")
    if not (len(code) == DIGITS and code.isdigit()) or not secret:
        return None
    now = int((time.time() if t is None else t) // STEP)
    for step in range(now - WINDOW, now + WINDOW + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(_code(secret, step), code):
            return step
    return None


def otpauth_uri(secret: str, account: str, issuer: str) -> str:
    label = quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits={DIGITS}&period={STEP}"
