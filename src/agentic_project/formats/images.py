"""Size and transparency of PNG, JPEG and WebP files."""
from __future__ import annotations

import re
import zlib

from .binary import MediaError, riff_chunks, unpack


_PADDING = re.compile(rb"\xff*")


def _size(width: int, height: int) -> tuple[int, int]:
    if not width or not height:
        raise MediaError("the image has no size")
    return width, height


def read_png(data: bytes) -> dict:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise MediaError("the content is not PNG")
    offset = 8
    seen: set[bytes] = set()
    size, colour = (0, 0), 0
    while b"IEND" not in seen:
        length, name = unpack(">I4s", data, offset)
        (recorded,) = unpack(">I", data, offset + 8 + length)
        if zlib.crc32(memoryview(data)[offset + 4 : offset + 8 + length]) != recorded:
            raise MediaError("the PNG is corrupted")
        if (name == b"IHDR") != (not seen) or (name == b"IHDR" and length != 13):
            raise MediaError("the PNG has no valid header")
        if name == b"IHDR":
            width, height, _, colour = unpack(">IIBB", data, offset + 8)
            size = _size(width, height)
        seen.add(name)
        offset += 12 + length
    if b"IDAT" not in seen:
        raise MediaError("the PNG has no pixels")
    return {"size": size, "alpha": colour in (4, 6) or b"tRNS" in seen}


def read_jpeg(data: bytes) -> dict:
    if data[:3] != b"\xff\xd8\xff":
        raise MediaError("the content is not JPEG")
    offset, size = 2, None
    while True:
        mark, code = unpack(">BB", data, offset)
        if mark != 0xFF:
            raise MediaError("the JPEG is corrupted")
        if code == 0xFF:  # padding
            offset = _PADDING.match(data, offset).end() - 1
            continue
        if code == 0x01 or 0xD0 <= code <= 0xD8:  # markers without content
            offset += 2
            continue
        (length,) = unpack(">H", data, offset + 2)
        if code == 0xD9 or length < 2:
            raise MediaError("the JPEG has no pixels")
        if 0xC0 <= code <= 0xCF and code not in (0xC4, 0xC8, 0xCC):
            height, width = unpack(">HH", data, offset + 5)
            size = _size(width, height)
        offset += 2 + length
        if code == 0xDA:  # the pixels follow
            break
    if size is None:
        raise MediaError("the JPEG has no size")
    if data.find(b"\xff\xd9", offset) < 0:
        raise MediaError("the file is truncated")
    return {"size": size, "alpha": False}


def read_webp(data: bytes) -> dict:
    found: dict | None = None
    has_pixels = False
    for name, offset, _ in riff_chunks(data, b"WEBP"):
        if name == b"VP8X":
            flags, width, height = unpack("<B3x3s3s", data, offset)
            size = tuple(int.from_bytes(side, "little") + 1 for side in (width, height))
            found = {"size": size, "alpha": bool(flags & 0x10)}
        elif name == b"VP8 ":
            code, width, height = unpack("<3x3sHH", data, offset)
            if code != b"\x9d\x01\x2a":
                raise MediaError("the WebP is corrupted")
            # In an extended file, the header above has the last word.
            found = found or {"size": _size(width & 0x3FFF, height & 0x3FFF), "alpha": False}
            has_pixels = True
        elif name == b"VP8L":
            code, bits = unpack("<BI", data, offset)
            if code != 0x2F:
                raise MediaError("the WebP is corrupted")
            size = (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
            found = found or {"size": size, "alpha": bool(bits >> 28 & 1)}
            has_pixels = True
        elif name == b"ANMF":
            has_pixels = True
    if found is None or not has_pixels:
        raise MediaError("the WebP has no pixels")
    return found
