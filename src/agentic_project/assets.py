"""Files of the assets: delivery by an agent, then acceptance with the end of the story.

Beside its files, each delivery has a record, `fiche.md`: a header that tells
what they were made for and where they come from, and the prompt as its body.
Without its record, a delivery interrupted halfway does not count.
"""
from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Union

from .elements import Element, fingerprint
from .errors import (
    ERROR,
    AssetRejectedError,
    CheckProblem,
    DocumentFormatError,
    UnknownIdentifierError,
    WorkflowError,
)
from .formats import MediaError
from .headers import ASSET_STORY, IN_PROGRESS, RECORD, header_problems, read_header, render_header
from .layout import ASSETS_DIR, DEFAULT_VARIANT, PENDING_DIR, RECORD_FILE
from .specification import EXTENSIONS, as_text, file_faults, read_media, read_specification
from .storage import file_hash, read_text, write_atomic, write_bytes_atomic
from .workflow import is_approved

if TYPE_CHECKING:
    from .snapshot import Snapshot
    from .stories import StoryDoc

Files = Union[str, os.PathLike, Mapping[str, Union[str, os.PathLike]]]


def accepted_folder(root: Path, identifier: str) -> Path:
    return root / ASSETS_DIR / identifier


def pending_folder(root: Path, identifier: str) -> Path:
    return root / ASSETS_DIR / PENDING_DIR / identifier


# -- records -------------------------------------------------------------------
def read_record(folder: Path) -> dict | None:
    """The header of the record, with its body under `prompt`; None if there is no record."""
    path = folder / RECORD_FILE
    if not path.is_file():
        return None
    file = path.as_posix()
    header, prompt, _ = read_header(read_text(path), RECORD, file)
    problem = f"this record is about {header['id']}" if header["id"] != folder.name else None
    try:
        header["properties"] = read_specification(header["properties"])
    except ValueError as e:
        problem = str(e)
    if problem:
        raise DocumentFormatError([CheckProblem(ERROR, "malformed-header", folder.name, file, 1, problem)])
    return {**header, "prompt": prompt}


def record_text(record: Mapping) -> str:
    """The text of the record. Raises DocumentFormatError if a value is wrong."""
    header = {**record, "properties": as_text(record["properties"])}
    prompt = header.pop("prompt")
    if problems := header_problems(header, RECORD, RECORD_FILE):
        raise DocumentFormatError(problems)
    return render_header(header) + prompt


def asset_files(folder: Path) -> dict[str, Path]:
    """Path of each variant, empty if the folder holds no delivery."""
    record = read_record(folder)
    return {v: folder / entry["name"] for v, entry in record["files"].items()} if record else {}


def altered_files(folder: Path, record: Mapping) -> list[Path]:
    """The files that are missing, or are not the recorded ones."""
    expected = {folder / entry["name"]: entry["sha256"] for entry in record["files"].values()}
    return [path for path, digest in expected.items() if not path.is_file() or file_hash(path) != digest]


# -- delivery ------------------------------------------------------------------
def deliver(snapshot: Snapshot, identifier: str, files: Files, prompt: str, **origin) -> None:
    """Check the files and copy them to the pending folder, replacing a former delivery."""
    if identifier not in snapshot.assets:
        raise UnknownIdentifierError(f"No asset {identifier}")
    asset = snapshot.assets[identifier]
    story = _story_making(asset, snapshot)
    if snapshot.direction is None:
        raise WorkflowError(f"Cannot deliver {identifier}: the project has no art direction")
    contents = _read_all(asset, files)
    names = {variant: f"{variant}.{asset.spec['format']}" for variant in contents}
    hashes = {variant: hashlib.sha256(data).hexdigest() for variant, data in contents.items()}
    record = record_text({
        "id": identifier,
        "story": story.id,
        "files": {v: {"name": names[v], "sha256": hashes[v]} for v in contents},
        "properties": asset.spec,
        "spec": asset.fingerprint,
        "direction": fingerprint(snapshot.direction.body),
        **{key: value for key, value in origin.items() if value is not None},
        "prompt": prompt,
    })
    folder = pending_folder(snapshot.root, identifier)
    shutil.rmtree(folder, ignore_errors=True)
    for variant, data in contents.items():
        write_bytes_atomic(folder / names[variant], data)
    write_atomic(folder / RECORD_FILE, record)


def _story_making(asset: Element, snapshot: Snapshot) -> StoryDoc:
    """The only story in progress that covers this version of the asset."""
    found = [
        story
        for story in snapshot.stories.values()
        if story.kind == ASSET_STORY and story.status == IN_PROGRESS and asset.id in story.covers
    ]
    if len(found) != 1:
        making = ", ".join(s.id for s in found) or "no asset story"
        raise WorkflowError(f"Cannot deliver {asset.id}: one story in progress must cover it, not {making}")
    if found[0].recorded.get("started_rules", {}).get(asset.id) != asset.fingerprint:
        raise WorkflowError(
            f"Cannot deliver {asset.id}: it has changed since {found[0].id} was started. "
            "Call fail(), reset() and start() to work on the current version"
        )
    return found[0]


def _read_all(asset: Element, files: Files) -> dict[str, bytes]:
    """The content of each variant. Raises AssetRejectedError with every fault."""
    expected = asset.spec.get("variants", (DEFAULT_VARIANT,))
    if not isinstance(files, Mapping):
        files = {DEFAULT_VARIANT: files}
    reasons = [f"unknown variant {name!r}" for name in files if name not in expected]
    contents: dict[str, bytes] = {}
    for variant in expected:
        if variant not in files:
            reasons.append(f"{variant}: this variant is missing")
            continue
        try:
            contents[variant] = read_media(Path(files[variant]))
        except (MediaError, OSError) as e:
            reasons.append(f"{variant}: {e}")
        else:
            reasons += [f"{variant}: {fault}" for fault in file_faults(asset.spec, contents[variant])]
    if reasons:
        raise AssetRejectedError(asset.id, reasons)
    return contents


# -- acceptance ----------------------------------------------------------------
def accept(story: StoryDoc, snapshot: Snapshot) -> None:
    """Replace the accepted files of every asset of the story, or raise without any change."""
    records = {i: read_record(pending_folder(snapshot.root, i)) for i in story.covers}
    reasons = [r for i, record in records.items() for r in _refusals(i, record, story, snapshot)]
    if reasons:
        raise WorkflowError(f"{story.id} cannot be done: " + "; ".join(reasons))
    for identifier, record in records.items():
        source, target = (f(snapshot.root, identifier) for f in (pending_folder, accepted_folder))
        names = [entry["name"] for entry in record["files"].values()]
        for name in names:
            write_bytes_atomic(target / name, read_media(source / name))
        write_atomic(target / RECORD_FILE, record_text(record))
        for path in target.iterdir():  # the files of former variants, and nothing else
            if path.name not in names and path.suffix[1:] in EXTENSIONS:
                path.unlink()


def _refusals(
    identifier: str, record: dict | None, story: StoryDoc, snapshot: Snapshot
) -> Iterator[str]:
    if record is None:
        yield f"{identifier} has no pending delivery"
        return
    if record["story"] != story.id:
        yield f"the pending delivery of {identifier} belongs to {record['story']}"
    if record["spec"] != snapshot.assets[identifier].fingerprint:
        yield f"{identifier} has changed since the delivery"
    if snapshot.direction is None or record["direction"] != fingerprint(snapshot.direction.body):
        yield f"the art direction has changed since the delivery of {identifier}"
    for path in altered_files(pending_folder(snapshot.root, identifier), record):
        yield f"{identifier}: {path.name} is not the file that was delivered"


def clear_pending(story: StoryDoc) -> None:
    """Remove the pending files of a story that is done."""
    for identifier in story.covers:
        folder = pending_folder(story._project.path, identifier)
        record = read_record(folder)
        if record is None or record["story"] == story.id:
            shutil.rmtree(folder, ignore_errors=True)


def confirm_direction(snapshot: Snapshot, identifier: str) -> None:
    """Record, after a review, that the accepted files suit the current direction."""
    folder = accepted_folder(snapshot.root, identifier)
    record = read_record(folder)
    if record is None:
        raise WorkflowError(f"Cannot confirm {identifier}: it has no accepted file")
    direction = snapshot.direction
    if direction is None or not is_approved(direction, snapshot):
        raise WorkflowError(f"Cannot confirm {identifier}: the art direction is not approved")
    record["direction"] = fingerprint(direction.body)
    write_atomic(folder / RECORD_FILE, record_text(record))
