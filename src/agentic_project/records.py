"""The record kept beside the files of an asset, delivered or accepted: `fiche.md`."""
from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import front_matter, specification
from .headers import RECORD, header_faults
from .identifiers import ASSET, kind_of
from .layout import ASSETS_DIR, PENDING_DIR, RECORD_FILE
from .snapshot import ParsedFile, parse_file, require_valid
from .storage import file_hash, write_atomic


@dataclass(frozen=True, kw_only=True)
class AssetRecord:
    """Where the files of an asset come from, and what they were made for."""

    id: str
    story: str
    files: dict[str, str]  # file name of each variant
    hashes: dict[str, str]  # SHA-256 of each variant
    properties: dict[str, object]  # the specification at the time of the delivery
    spec: str  # fingerprint of the asset at that time
    direction: str  # fingerprint of the body of the art direction at that time
    origin: str
    license: str
    tool: str | None = None
    model: str | None = None
    seed: int | str | None = None
    prompt: str = ""  # or notes: the body of the file

    def to_markdown(self) -> str:
        header = {
            "id": self.id,
            "story": self.story,
            "files": {
                v: {"name": name, "sha256": self.hashes[v]} for v, name in self.files.items()
            },
            "properties": specification.as_text(self.properties),
            "spec": self.spec,
            "direction": self.direction,
            "origin": self.origin,
            "tool": self.tool,
            "model": self.model,
            "seed": self.seed,
            "license": self.license,
        }
        header = {key: value for key, value in header.items() if value is not None}
        if faults := header_faults(RECORD, header):
            raise ValueError("; ".join(message for _, _, message in faults))
        return front_matter.render(header) + self.prompt


def accepted_folder(root: Path, identifier: str) -> Path:
    return root / ASSETS_DIR / identifier


def pending_folder(root: Path, identifier: str) -> Path:
    return root / ASSETS_DIR / PENDING_DIR / identifier


def asset_folders(root: Path) -> list[str]:
    """Identifiers of the assets that have a folder, accepted or pending."""
    base = root / ASSETS_DIR
    folders = [*base.glob("*/"), *(base / PENDING_DIR).glob("*/")]
    return sorted({f.name for f in folders if f.is_dir() and kind_of(f.name) == ASSET})


def parse_record(root: Path, folder: Path) -> ParsedFile | None:
    """The record of a folder with its faults, or None if there is none."""
    path = folder / RECORD_FILE
    if not path.is_file():
        return None
    parsed = parse_file(root, path, RECORD)
    if parsed.header and parsed.header["id"] != folder.name:
        message = f"this record is about {parsed.header['id']}, not {folder.name}"
        parsed.fault("malformed-header", message, parsed.line_of("id"), folder.name)
    return parsed


def read_record(root: Path, folder: Path) -> AssetRecord | None:
    """Raises DocumentFormatError if the record is malformed."""
    parsed = parse_record(root, folder)
    if parsed is None:
        return None
    require_valid([parsed])
    return as_record(parsed)


def as_record(parsed: ParsedFile) -> AssetRecord:
    values: Mapping = parsed.header
    return AssetRecord(
        **{
            **values,
            "files": {v: entry["name"] for v, entry in values["files"].items()},
            "hashes": {v: entry["sha256"] for v, entry in values["files"].items()},
            "properties": specification.from_values(values["properties"]),
        },
        prompt=parsed.body,
    )


def write_record(folder: Path, record: AssetRecord) -> None:
    write_atomic(folder / RECORD_FILE, record.to_markdown())


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def altered_files(folder: Path, record: AssetRecord) -> Iterator[tuple[str, bool]]:
    """Name of each file that is not the recorded one, and whether it exists at all."""
    for variant, name in record.files.items():
        path = folder / name
        if not path.is_file():
            yield name, False
        elif file_hash(path) != record.hashes[variant]:
            yield name, True


def remove_other_files(folder: Path, record: AssetRecord) -> None:
    """Remove the asset files that `record` does not mention, and nothing else."""
    extensions = {f".{f}" for formats in specification.FORMATS.values() for f in formats}
    for path in folder.iterdir():
        if path.name not in record.files.values() and path.suffix in extensions:
            path.unlink()
