"""Files that stand for assets that are not accepted yet, made without any dependency."""
from __future__ import annotations

import hashlib
import json
import struct
import zlib
from collections.abc import Mapping

from .specification import FONT, IMAGE, MODEL

_CELL = 64  # pixels, when the specification gives no size
_RATE = 8000  # samples per second, of 8 bits each


def placeholder(identifier: str, spec: Mapping) -> tuple[str, bytes] | None:
    """Extension and content of the placeholder, or None for a font."""
    if spec["type"] == FONT:
        return None
    if spec["type"] == IMAGE:
        columns, rows = spec.get("grid", (1, 1))
        size = spec.get("size", (columns * _CELL, rows * _CELL))
        return "png", _png(size, _colour(identifier))
    if spec["type"] == MODEL:
        return "glb", _cube(_colour(identifier))
    low, high = spec.get("duration", (1, 1))
    return "wav", _silence(low or min(high, 0.1))


def _colour(identifier: str) -> tuple[int, int, int]:
    """Always the same for an asset, neither too dark nor too light."""
    red, green, blue = hashlib.sha256(identifier.encode()).digest()[:3]
    return 64 + red % 160, 64 + green % 160, 64 + blue % 160


def _png(size: tuple[int, int], colour: tuple[int, int, int]) -> bytes:
    """One colour in a palette and one bit for each pixel."""
    width, height = size

    def chunk(name: bytes, content: bytes) -> bytes:
        checksum = zlib.crc32(name + content)
        return struct.pack(">I", len(content)) + name + content + struct.pack(">I", checksum)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 1, 3, 0, 0, 0))
        + chunk(b"PLTE", bytes(colour))
        + chunk(b"IDAT", zlib.compress(bytes((1 + (width + 7) // 8) * height), 9))
        + chunk(b"IEND", b"")
    )


def _silence(seconds: float) -> bytes:
    samples = b"\x80" * max(1, round(seconds * _RATE))
    samples += b"\x80" * (len(samples) % 2)
    layout = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, _RATE, _RATE, 1, 8)
    content = b"WAVE" + layout + struct.pack("<4sI", b"data", len(samples)) + samples
    return struct.pack("<4sI", b"RIFF", len(content)) + content


def _cube(colour: tuple[int, int, int]) -> bytes:
    """A cube of one metre, in the middle of the origin."""
    corners = [(x, y, z) for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    indices = [i for a, b, c, d in faces for i in (a, b, c, a, c, d)]
    binary = struct.pack("<24f", *(v for corner in corners for v in corner))
    binary += struct.pack("<36H", *indices)
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "materials": [
            {
                "pbrMetallicRoughness": {
                    "baseColorFactor": [*(round(c / 255, 3) for c in colour), 1],
                    "metallicFactor": 0,
                }
            }
        ],
        "accessors": [
            {
                "bufferView": 0, "componentType": 5126, "count": 8, "type": "VEC3",
                "min": [-0.5] * 3, "max": [0.5] * 3,
            },
            {"bufferView": 1, "componentType": 5123, "count": 36, "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": 96, "target": 34962},
            {"buffer": 0, "byteOffset": 96, "byteLength": 72, "target": 34963},
        ],
        "buffers": [{"byteLength": len(binary)}],
    }
    text = json.dumps(document, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    chunks = struct.pack("<I4s", len(text), b"JSON") + text
    chunks += struct.pack("<I4s", len(binary), b"BIN\0") + binary
    return struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks
