"""TTF, OTF and WOFF2 files: nothing to measure, only their structure is checked."""
from __future__ import annotations

from .binary import MediaError, unpack


def _read_tables(data: bytes, format: str, signatures: tuple[bytes, ...]) -> dict:
    if data[:4] not in signatures:
        raise MediaError(f"the content is not {format}")
    (count,) = unpack(">H", data, 4)
    names = set()
    for i in range(count):
        name, offset, length = unpack(">4s4xII", data, 12 + 16 * i)
        if offset + length > len(data):
            raise MediaError("the file is truncated")
        names.add(name)
    if not {b"cmap", b"head"} <= names:
        raise MediaError("the font has no characters")
    return {}


def read_ttf(data: bytes) -> dict:
    return _read_tables(data, "TTF", (b"\0\1\0\0", b"true"))


def read_otf(data: bytes) -> dict:
    return _read_tables(data, "OTF", (b"OTTO",))


def read_woff2(data: bytes) -> dict:
    if data[:4] != b"wOF2":
        raise MediaError("the content is not WOFF2")
    (length,) = unpack(">I", data, 8)
    if length > len(data):
        raise MediaError("the file is truncated")
    if length < 48 or not unpack(">H", data, 12)[0]:
        raise MediaError("the font has no characters")
    return {}
