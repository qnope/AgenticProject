"""The measurable specification of an asset: the `- key: value` lines below its text.

A specification is a dictionary of typed values, in the order of `KEYS`: `size`
is a pair of integers, `alpha` a boolean, `variants` a tuple of names...
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from .layout import is_name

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

_PAIR = re.compile(r"([1-9][0-9]{0,4})\s*x\s*([1-9][0-9]{0,4})")
_SECONDS = r"([0-9]{1,4}(?:\.[0-9]{1,3})?)"
_RANGE = re.compile(rf"{_SECONDS}\s*-\s*{_SECONDS}")
_INTEGER = re.compile(r"[1-9][0-9]{0,9}")
_LINE = re.compile(r"\s*(?P<bullet>[-*+]\s+)?(?P<key>[^:]+?)\s*:(?P<space>\s*)(?P<value>.*)")
_FENCE = re.compile(r"\s*(`{3,}|~{3,})")


# -- values: each reader returns a typed value or raises ValueError(what was expected)
def _one_of(*values: str) -> Callable[[str], str]:
    def read(text: str) -> str:
        if text not in values:
            raise ValueError(" or ".join(values))
        return text

    return read


def _pair(sample: str) -> Callable[[str], tuple[int, int]]:
    def read(text: str) -> tuple[int, int]:
        match = _PAIR.fullmatch(text)
        if match is None or max(int(match[1]), int(match[2])) > MAX_SIDE:
            raise ValueError(f"{sample}, at most {MAX_SIDE} each")
        return int(match[1]), int(match[2])

    return read


def _boolean(text: str) -> bool:
    return _one_of("true", "false")(text) == "true"


def _duration(text: str) -> tuple[float, float]:
    match = _RANGE.fullmatch(text)
    low, high = (float(match[1]), float(match[2])) if match else (0.0, 0.0)
    if not low <= high <= MAX_SECONDS or high == 0:
        raise ValueError(f"minimum-maximum in seconds, like 0.2-1, at most {MAX_SECONDS}")
    return low, high


def _integer(text: str) -> int:
    if not _INTEGER.fullmatch(text):
        raise ValueError("a positive integer")
    return int(text)


def _variants(text: str) -> tuple[str, ...]:
    names = tuple(name.strip() for name in text.split(","))
    # Some file systems ignore case: `Rouge` and `rouge` would be the same file.
    if not all(map(is_name, names)) or len({n.casefold() for n in names}) < len(names):
        raise ValueError("different names of letters, digits, '-' and '_', separated by commas")
    return names


_READERS: dict[str, Callable[[str], object]] = {
    "type": _one_of(*FORMATS),
    "format": _one_of(*dict.fromkeys(f for formats in FORMATS.values() for f in formats)),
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


def _text_of(key: str, value: object) -> str:
    """A value as it is written in a file. Only correct for the type of `key`."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, (list, tuple)):
        separator = {"variants": ", ", "duration": "-"}.get(key, "x")
        return separator.join(_text_of(key, v) for v in value)
    return str(value)


def as_text(spec: Mapping[str, object]) -> dict[str, str]:
    """The values as written in a file, in the order of `KEYS`."""
    return {key: _text_of(key, spec[key]) for key in KEYS if key in spec}


def to_lines(spec: Mapping[str, object]) -> list[str]:
    return [f"- {key}: {text}" for key, text in as_text(spec).items()]


def signature(spec: Mapping[str, object]) -> str:
    """What the fingerprint of an asset covers: the order of the variants does not count."""
    if "variants" in spec:
        spec = {**spec, "variants": sorted(spec["variants"])}
    return "\n".join(to_lines(spec))


# -- whole specifications ----------------------------------------------------
@dataclass
class ReadSpecification:
    text: list[str] = field(default_factory=list)  # the lines that are no specification
    spec: dict[str, object] = field(default_factory=dict)
    # Position of the line, None for the specification as a whole, and message
    faults: list[tuple[int | None, str]] = field(default_factory=list)


def from_lines(lines: list[str]) -> ReadSpecification:
    """Split what is below a definition into free text and specification.

    A line that looks like a specification is one, or is a fault: nothing is
    taken for text silently.
    """
    result = ReadSpecification()
    values: dict[str, str] = {}
    where: dict[str, int] = {}
    fence = ""
    for i, line in enumerate(lines):
        mark = _FENCE.match(line)
        if fence or mark:
            if not fence:
                fence = mark[1]
            elif set(line.strip()) == {fence[0]} and len(line.strip()) >= len(fence):
                fence = ""
            result.text.append(line)
            continue
        match = _LINE.fullmatch(line)
        known = match and re.sub(r"[\s-]+", "_", match["key"].strip()).casefold() in KEYS
        if not match or not (known or (match["bullet"] and (match["space"] or not match["value"]))):
            result.text.append(line)
            continue
        key = match["key"]
        if not match["bullet"] or match["bullet"][0] != "-":
            message = f"malformed specification, expected `- {key.casefold()}: value`"
            result.faults.append((i, message))
        elif key in values:
            result.faults.append((i, f"`{key}` is given twice"))
        else:
            values[key], where[key] = match["value"].strip(), i
    result.spec, faults = _read(values)
    result.faults += [(where.get(key), message) for key, message in faults]
    return result


def from_values(values: object) -> dict[str, object]:
    """A complete specification from Python values, typed or as text. Raises ValueError."""
    if not isinstance(values, Mapping):
        raise TypeError(f"a specification must be a dictionary, not {type(values).__name__}")
    spec, faults = _read({key: _text_of(key, value) for key, value in values.items()})
    if faults:
        raise ValueError("; ".join(message for _, message in faults))
    return spec


def _read(values: Mapping[str, str]) -> tuple[dict[str, object], list[tuple[str | None, str]]]:
    spec: dict[str, object] = {}
    faults: list[tuple[str | None, str]] = []
    for key, text in values.items():
        if key not in _READERS:
            faults.append((key, f"unknown key {key!r} in the specification, expected {', '.join(KEYS)}"))
            continue
        try:
            spec[key] = _READERS[key](text)
        except ValueError as e:
            faults.append((key, f"invalid `{key}` {text[:80]!r}, expected {e}"))
    faults += _contradictions(spec, values)
    return {key: spec[key] for key in KEYS if key in spec}, faults


def _contradictions(spec: dict, given: Mapping[str, str]) -> list[tuple[str | None, str]]:
    faults: list[tuple[str | None, str]] = [
        (None, f"the specification has no `{key}`") for key in ("type", "format") if key not in given
    ]
    if "type" in spec:
        kind = spec["type"]
        allowed = _COMMON_KEYS + _OWN_KEYS[kind]
        faults += [(key, f"`{key}` does not apply to the type {kind}") for key in spec if key not in allowed]
        if "format" in spec and spec["format"] not in FORMATS[kind]:
            expected = " or ".join(FORMATS[kind])
            faults.append(("format", f"the type {kind} cannot be {spec['format']}, expected {expected}"))
    if "size" in spec and "grid" in spec and not divides(spec["grid"], spec["size"]):
        faults.append(("grid", "`grid` does not divide `size` into cells of whole pixels"))
    if spec.get("alpha") and spec.get("format") == "jpg":
        faults.append(("alpha", "a jpg file has no transparency"))
    return faults


def divides(grid: tuple, size: tuple) -> bool:
    return size[0] % grid[0] == 0 and size[1] % grid[1] == 0
