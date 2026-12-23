"""Triangles of GLB files, counted in their JSON part."""
from __future__ import annotations

import json

from .binary import MediaError, unpack

_MAX_JSON = 32 * 1024 * 1024
_TRIANGLES, _STRIP, _FAN = 4, 5, 6


def read_glb(data: bytes) -> dict:
    if data[:4] != b"glTF":
        raise MediaError("the content is not GLB")
    version, length, size = unpack("<III", data, 4)
    if version != 2:
        raise MediaError(f"unknown version {version} of GLB, expected 2")
    if length > len(data) or 20 + size > length:
        raise MediaError("the file is truncated")
    if data[16:20] != b"JSON" or size > _MAX_JSON:
        raise MediaError("the GLB has no valid JSON part")
    offset = 20 + size
    while offset < length:
        (chunk,) = unpack("<I", data, offset)
        offset += 8 + chunk
    if offset > length:
        raise MediaError("the file is truncated")
    try:
        document = json.loads(data[20 : 20 + size].decode("utf-8"))
        _refuse_external(document)
        return {"triangles": _triangles(document)}
    except MediaError:
        raise
    # Whatever a wrong value or structure can raise below
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        raise MediaError("the JSON part of the GLB is malformed") from None


def _refuse_external(document: dict) -> None:
    for key in ("buffers", "images"):
        for item in document.get(key, []):
            uri = item.get("uri")
            if uri is not None and not uri.startswith("data:"):
                raise MediaError("the GLB refers to another file, which is refused")


def _triangles(document: dict) -> int:
    """Triangles drawn: a mesh counts once for each node that shows it."""
    accessors, meshes = document.get("accessors", []), document.get("meshes", [])
    if not meshes:
        raise MediaError("the GLB has no mesh")
    shown = [0] * len(meshes)
    for node in document.get("nodes", []):
        if "mesh" in node:
            shown[_index(node["mesh"])] += 1
    total = 0
    for mesh, times in zip(meshes, shown):
        for primitive in mesh["primitives"]:
            mode = primitive.get("mode", _TRIANGLES)
            vertices = primitive.get("indices", primitive["attributes"].get("POSITION"))
            if mode not in (_TRIANGLES, _STRIP, _FAN) or vertices is None:
                continue
            count = _index(accessors[_index(vertices)]["count"])
            total += max(times, 1) * (count // 3 if mode == _TRIANGLES else max(0, count - 2))
    return total


def _index(value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(value)
    return value
