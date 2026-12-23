"""Reading of the measurable properties of asset files, with the standard library only.

The files come from external generators: every reader checks that the content is
really of its format, stays within the data it was given and raises MediaError
on anything truncated, malformed or forbidden.
"""
from __future__ import annotations

from collections.abc import Callable

from . import fonts, images, models, sounds, svg
from .binary import MediaError

__all__ = ["MediaError", "measure"]

_READERS: dict[str, Callable[[bytes], dict]] = {
    "png": images.read_png,
    "jpg": images.read_jpeg,
    "webp": images.read_webp,
    "svg": svg.read_svg,
    "wav": sounds.read_wav,
    "ogg": sounds.read_ogg,
    "mp3": sounds.read_mp3,
    "glb": models.read_glb,
    "ttf": fonts.read_ttf,
    "otf": fonts.read_otf,
    "woff2": fonts.read_woff2,
}


def measure(data: bytes, format: str) -> dict[str, object]:
    """What can be measured among `size`, `alpha`, `duration` and `triangles`."""
    return _READERS[format](data)
