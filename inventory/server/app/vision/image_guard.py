"""Проверка снимка до распаковки: маленький файл может распаковаться в гигабайты."""

import struct

MAX_SIDE, MIN_SIDE = 4000, 16
FRAMES = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def jpeg_size(raw: bytes) -> tuple[int, int] | None:
    """Ширина и высота из заголовка JPEG. Картинка при этом не распаковывается."""
    if raw[:3] != b"\xff\xd8\xff":
        return None
    i, size = 2, None
    while i + 9 <= len(raw):
        if raw[i] != 0xFF:
            return size
        m = raw[i + 1]
        if m == 0xFF:
            i += 1
            continue
        if m in FRAMES:
            h, w = struct.unpack(">HH", raw[i + 5:i + 9])
            if size and size != (w, h):              # два разных размера в одном файле: подделка
                return None
            size = (w, h)
        if m == 0xDA:                                 # дальше сами данные
            return size
        i += 2 if 0xD0 <= m <= 0xD9 or m == 0x01 else 2 + struct.unpack(">H", raw[i + 2:i + 4])[0]
    return size


def jpeg_ok(raw: bytes) -> bool:
    s = jpeg_size(raw)
    return bool(s) and min(s) >= MIN_SIDE and max(s) <= MAX_SIDE
