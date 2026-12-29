"""Pictures people upload (bank icons, payment receipts).

Every picture is opened and saved again by Pillow: only PNG/JPEG/WEBP are accepted, the result is a
clean new file (no hidden content, no phone location data) with a random name. Nothing is ever served
with a type the browser could run.
"""
import base64
import binascii
import hashlib
import io
import re
import secrets
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import get_settings

Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse «decompression bombs»
ALLOWED = {"PNG", "JPEG", "WEBP"}
NAME_RE = re.compile(r"^[a-f0-9]{32}\.(png|jpg|webp)$")
MEDIA = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


class UploadError(Exception):
    pass


def _dir(kind: str) -> Path:
    d = Path(get_settings().upload_dir) / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


def decode_data_url(data: str, max_bytes: int) -> bytes:
    """Accepts «data:image/png;base64,...» or plain base64."""
    if "," in data[:100]:
        data = data.split(",", 1)[1]
    if len(data) > max_bytes * 4 // 3 + 8:
        raise UploadError(f"Файл больше {max_bytes // 1_000_000} МБ")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise UploadError("Файл повреждён — выберите картинку ещё раз")
    if not raw or len(raw) > max_bytes:
        raise UploadError(f"Файл больше {max_bytes // 1_000_000} МБ")
    return raw


def save_image(kind: str, raw: bytes, max_side: int, fmt: str, max_bytes: int | None = None) -> tuple[str, str]:
    """Re-encode the picture and store it. Returns (file name, sha256 of the ORIGINAL bytes).
    For JPEG with `max_bytes`, the quality steps down (not below 55) until the file fits."""
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ALLOWED:
                raise UploadError("Нужна картинка PNG, JPG или WEBP")
            im.load()
            im = ImageOps.exif_transpose(im)
            im.thumbnail((max_side, max_side))
            if fmt == "jpg":
                im = im.convert("RGB")
            elif im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA")
            quality = 82
            while True:
                out = io.BytesIO()
                im.save(out, {"png": "PNG", "jpg": "JPEG", "webp": "WEBP"}[fmt],
                        **({"quality": quality, "optimize": True, "progressive": True} if fmt == "jpg" else {}))
                if fmt != "jpg" or max_bytes is None or out.tell() <= max_bytes or quality <= 55:
                    break
                quality -= 9
    except UploadError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise UploadError("Не получилось открыть картинку. Нужен PNG, JPG или WEBP")
    name = f"{secrets.token_hex(16)}.{fmt}"
    tmp = _dir(kind) / (name + ".part")
    tmp.write_bytes(out.getvalue())
    tmp.replace(_dir(kind) / name)
    return name, hashlib.sha256(raw).hexdigest()


def path_of(kind: str, name: str | None) -> Path | None:
    if not name or not NAME_RE.match(name):
        return None
    p = _dir(kind) / name
    return p if p.is_file() else None


def media_type(name: str) -> str:
    return MEDIA[name.rsplit(".", 1)[1]]


def remove(kind: str, name: str | None) -> None:
    p = path_of(kind, name)
    if p is not None:
        p.unlink(missing_ok=True)
