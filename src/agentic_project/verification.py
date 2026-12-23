"""Whether an asset file respects the measurable part of its specification."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path

from .formats import MediaError, measure
from .specification import as_text, divides

MAX_BYTES = 128 * 1024 * 1024  # nothing bigger is read, whatever the specification
_KILOBYTE = 1024

# What some formats do not tell. The control warns about it: see `unmeasured`.
_UNMEASURED = {("svg", "alpha"), ("mp3", "duration")}


def unmeasured(spec: Mapping) -> list[str]:
    """The keys that ask for something that this format does not let measure.

    `loop` is not one of them: it is an instruction, not a property of the file.
    """
    return [key for key in spec if (spec.get("format"), key) in _UNMEASURED]


def read_bounded(path: Path) -> bytes:
    """The content of a regular file. Raises MediaError if it cannot be used."""
    try:
        if not path.is_file():  # a device or a pipe could block or never end
            raise MediaError("there is no such file")
        with path.open("rb") as f:
            data = f.read(MAX_BYTES + 1)
    except (OSError, ValueError) as e:
        if isinstance(e, MediaError):
            raise
        raise MediaError(f"the file cannot be read: {e}") from e
    if len(data) > MAX_BYTES:
        raise MediaError(f"the file is over {MAX_BYTES // _KILOBYTE} kB, the limit for any asset")
    return data


def faults(spec: Mapping, data: bytes) -> list[str]:
    """Every reason to refuse a file."""
    found = []
    if "max_kb" in spec and len(data) > spec["max_kb"] * _KILOBYTE:
        found.append(f"{len(data) / _KILOBYTE:.1f} kB, max_kb is {spec['max_kb']}")
    try:
        measured = measure(data, spec["format"])
    except MediaError as e:
        return [*found, str(e)]
    return found + list(_compare(spec, measured))


def _compare(spec: Mapping, measured: Mapping) -> Iterator[str]:
    asked, unknown = as_text(spec), unmeasured(spec)
    size = measured.get("size")
    if size is None and ("size" in spec or "grid" in spec):
        yield "the file does not tell its size"
    elif "size" in spec and size != spec["size"]:
        yield f"size is {size[0]:g}x{size[1]:g}, expected {asked['size']}"
    elif "grid" in spec and not divides(spec["grid"], size):
        yield f"size is {size[0]:g}x{size[1]:g}, which a grid of {asked['grid']} does not divide"
    if "alpha" in spec and "alpha" not in unknown and measured["alpha"] != spec["alpha"]:
        yield "the image has no transparency" if spec["alpha"] else "the image has transparency"
    if "duration" in spec and "duration" not in unknown:
        low, high = spec["duration"]
        if not low <= measured["duration"] <= high:
            yield f"duration is {measured['duration']:.3f} s, expected {asked['duration']}"
    if "max_triangles" in spec and measured["triangles"] > spec["max_triangles"]:
        yield f"{measured['triangles']} triangles, max_triangles is {spec['max_triangles']}"
