"""Bounded reading of binary data."""
from __future__ import annotations

import struct


class MediaError(ValueError):
    """The content is not a valid file of the expected format."""


def unpack(layout: str, data: bytes, offset: int) -> tuple:
    """`struct.unpack_from`, where missing bytes mean a truncated file."""
    try:
        return struct.unpack_from(layout, data, offset)
    except struct.error:
        raise MediaError("the file is truncated") from None


def riff_chunks(data: bytes, form: bytes) -> list[tuple[bytes, int, int]]:
    """Name, offset and size of each chunk of a RIFF file (WAV, WebP)."""
    if data[:4] != b"RIFF" or data[8:12] != form:
        raise MediaError(f"the content is not {form.decode().strip()}")
    end = unpack("<I", data, 4)[0] + 8
    if end > len(data):
        raise MediaError("the file is truncated")
    chunks = []
    offset = 12
    while offset + 8 <= end:
        name, size = unpack("<4sI", data, offset)
        if offset + 8 + size > end:
            raise MediaError("the file is truncated")
        chunks.append((name, offset + 8, size))
        offset += 8 + size + size % 2
    return chunks
