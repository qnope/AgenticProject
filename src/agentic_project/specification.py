"""The measurable specification of an asset: the `- key: value` lines below its text.

It is a dictionary of typed values, in the order of `KEYS`: `size` is a pair of
integers, `alpha` a boolean, `variants` a tuple of names...
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

from .formats import MediaError, measure
from .layout import NAME

IMAGE = "image"
SOUND = "sound"
MUSIC = "music"
MODEL = "model"
FONT = "font"

FORMATS = {
    IMAGE: ("png", "jpg", "webp", "svg"),
    SOUND: ("wav", "ogg", "mp3"),
    MUSIC: ("wav", "ogg", "mp3"),
    MODEL: ("glb",),
    FONT: ("ttf", "otf", "woff2"),
}
EXTENSIONS = tuple(dict.fromkeys(f for formats in FORMATS.values() for f in formats))
_COMMON_KEYS = ("type", "format", "max_kb", "variants")
_OWN_KEYS = {
    IMAGE: ("size", "grid", "alpha"),
    SOUND: ("duration", "loop"),
    MUSIC: ("duration", "loop"),
    MODEL: ("max_triangles",),
    FONT: (),
}

# Placeholders are generated from these values: keep them within reason.
MAX_SIDE = 16384  # pixels
MAX_SECONDS = 3600
MAX_BYTES = 128 * 1024 * 1024  # no bigger file is read, whatever the specification

# What some formats do not tell, as (format, key). `loop` is an instruction, never measured.
_UNMEASURED = {("svg", "alpha"), ("mp3", "duration")}


# -- values: each reader returns a typed value or raises ValueError(what was expected)
def _one_of(*values: str) -> Callable[[str], str]:
    def read(text: str) -> str:
        if text not in values:
            raise ValueError(" or ".join(values))
        return text

    return read


def _pair(sample: str) -> Callable[[str], tuple[int, int]]:
    def read(text: str) -> tuple[int, int]:
        match = re.fullmatch(r"([1-9][0-9]{0,4})\s*x\s*([1-9][0-9]{0,4})", text)
        if match is None or max(int(match[1]), int(match[2])) > MAX_SIDE:
            raise ValueError(f"{sample}, at most {MAX_SIDE} each")
        return int(match[1]), int(match[2])

    return read


def _boolean(text: str) -> bool:
    return _one_of("true", "false")(text) == "true"


def _duration(text: str) -> tuple[float, float]:
    seconds = r"([0-9]{1,4}(?:\.[0-9]{1,3})?)"
    match = re.fullmatch(rf"{seconds}\s*-\s*{seconds}", text)
    low, high = (float(match[1]), float(match[2])) if match else (0.0, 0.0)
    if not low <= high <= MAX_SECONDS or high == 0:
        raise ValueError(f"minimum-maximum in seconds, like 0.2-1, at most {MAX_SECONDS}")
    return low, high


def _integer(text: str) -> int:
    if not re.fullmatch("[1-9][0-9]{0,9}", text):
        raise ValueError("a positive integer")
    return int(text)


def _variants(text: str) -> tuple[str, ...]:
    names = tuple(name.strip() for name in text.split(","))
    # Some file systems ignore case: `Rouge` and `rouge` would be the same file.
    if not all(re.fullmatch(NAME, n) for n in names) or len({n.casefold() for n in names}) < len(names):
        raise ValueError("different names of letters, digits, '-' and '_', separated by commas")
    return names


_READERS: dict[str, Callable[[str], object]] = {
    "type": _one_of(*FORMATS),
    "format": _one_of(*EXTENSIONS),
    "size": _pair("width x height in pixels, like 256x64"),
    "grid": _pair("columns x rows, like 4x1"),
    "alpha": _boolean,
    "duration": _duration,
    "loop": _boolean,
    "max_triangles": _integer,
    "max_kb": _integer,
    "variants": _variants,
}
KEYS = tuple(_READERS)


# -- whole specifications ----------------------------------------------------
def read_specification(values: Mapping[str, object]) -> dict[str, object]:
    """Check values, typed or as text. Raises ValueError with every fault."""
    spec: dict[str, object] = {}
    faults: list[str] = []
    for key, value in values.items():
        text = _text_of(key, value)
        if key not in _READERS:
            faults.append(f"unknown key {key!r} in the specification, expected {', '.join(KEYS)}")
            continue
        try:
            spec[key] = _READERS[key](text)
        except ValueError as e:
            faults.append(f"invalid `{key}` {text[:80]!r}, expected {e}")
    faults += [f"the specification has no `{key}`" for key in ("type", "format") if key not in values]
    faults += _contradictions(spec)
    if faults:
        raise ValueError("; ".join(faults))
    return {key: spec[key] for key in KEYS if key in spec}


def _contradictions(spec: Mapping) -> Iterator[str]:
    if kind := spec.get("type"):
        for key in spec:
            if key not in _COMMON_KEYS + _OWN_KEYS[kind]:
                yield f"`{key}` does not apply to the type {kind}"
        if spec.get("format", FORMATS[kind][0]) not in FORMATS[kind]:
            yield f"the type {kind} cannot be {spec['format']}, expected {' or '.join(FORMATS[kind])}"
    if "size" in spec and "grid" in spec and not _divides(spec["grid"], spec["size"]):
        yield "`grid` does not divide `size` into cells of whole pixels"
    if spec.get("alpha") and spec.get("format") == "jpg":
        yield "a jpg file has no transparency"


def _divides(grid: tuple, size: tuple) -> bool:
    return size[0] % grid[0] == 0 and size[1] % grid[1] == 0


def _text_of(key: str, value: object) -> str:
    """A value as it is written in a file. Only correct for the type of `key`."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (list, tuple)):
        separator = {"variants": ", ", "duration": "-"}.get(key, "x")
        return separator.join(_text_of(key, v) for v in value)
    return str(value).strip()


def as_text(spec: Mapping[str, object]) -> dict[str, str]:
    """The values as written in a file, in the order of `KEYS`."""
    return {key: _text_of(key, spec[key]) for key in KEYS if key in spec}


def spec_lines(spec: Mapping[str, object]) -> list[str]:
    return [f"- {key}: {text}" for key, text in as_text(spec).items()]


# -- files against their specification ---------------------------------------
def unmeasured(spec: Mapping) -> list[str]:
    """The keys that ask for something that this format does not let measure."""
    return [key for key in spec if (spec["format"], key) in _UNMEASURED]


def read_media(path: Path) -> bytes:
    """The content of a regular file. Raises MediaError if it cannot be used."""
    if not path.is_file():  # a device or a pipe could block or never end
        raise MediaError("there is no such file")
    if path.stat().st_size > MAX_BYTES:
        raise MediaError(f"the file is over {MAX_BYTES // 1024} kB, the limit for any asset")
    return path.read_bytes()


def file_faults(spec: Mapping, data: bytes) -> list[str]:
    """Every reason to refuse the content of a file."""
    found = []
    if "max_kb" in spec and len(data) > spec["max_kb"] * 1024:
        found.append(f"{len(data) / 1024:.1f} kB, max_kb is {spec['max_kb']}")
    try:
        return found + list(_compare(spec, measure(data, spec["format"])))
    except MediaError as e:
        return [*found, str(e)]


def _compare(spec: Mapping, measured: Mapping) -> Iterator[str]:
    asked, unknown = as_text(spec), unmeasured(spec)
    size = measured.get("size")
    if size is None and ("size" in spec or "grid" in spec):
        yield "the file does not tell its size"
    elif "size" in spec and size != spec["size"]:
        yield f"size is {size[0]:g}x{size[1]:g}, expected {asked['size']}"
    elif "grid" in spec and not _divides(spec["grid"], size):
        yield f"size is {size[0]:g}x{size[1]:g}, which a grid of {asked['grid']} does not divide"
    if "alpha" in spec and "alpha" not in unknown and measured["alpha"] != spec["alpha"]:
        yield "the image has no transparency" if spec["alpha"] else "the image has transparency"
    if "duration" in spec and "duration" not in unknown:
        low, high = spec["duration"]
        if not low <= measured["duration"] <= high:
            yield f"duration is {measured['duration']:.3f} s, expected {asked['duration']}"
    if "max_triangles" in spec and measured["triangles"] > spec["max_triangles"]:
        yield f"{measured['triangles']} triangles, max_triangles is {spec['max_triangles']}"
