"""Acceptance of delivered assets, when the story that makes them is done.

The files are copied first, the story becomes `done` next, and the pending
folder is emptied last: after an interruption, calling mark_as_done() again
finishes the work.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from .errors import WorkflowError
from .formats import MediaError
from .items import Asset, fingerprint
from .layout import RECORD_FILE
from .records import (
    accepted_folder,
    altered_files,
    as_record,
    parse_record,
    pending_folder,
    read_record,
    remove_other_files,
    write_record,
)
from .snapshot import ParsedFile, Snapshot
from .storage import write_bytes_atomic
from .verification import faults, read_bounded


def install(snapshot: Snapshot, story: ParsedFile) -> None:
    """Replace the accepted files of every asset of the story, or raise without any change."""
    identifier, covers = story.header["id"], story.header["covers"]
    reasons = [r for a in covers for r in _refusals(snapshot, snapshot.assets[a], identifier)]
    if reasons:
        raise WorkflowError(f"Cannot finish {identifier}: " + "; ".join(reasons))
    for asset in covers:
        source = pending_folder(snapshot.root, asset)
        target = accepted_folder(snapshot.root, asset)
        record = read_record(snapshot.root, source)
        for name in record.files.values():
            write_bytes_atomic(target / name, read_bounded(source / name))
        write_record(target, record)
        remove_other_files(target, record)


def _refusals(snapshot: Snapshot, asset: Asset, story: str) -> Iterator[str]:
    folder = pending_folder(snapshot.root, asset.id)
    parsed = parse_record(snapshot.root, folder)
    if parsed is None:
        yield f"{asset.id} has no pending delivery"
        return
    if parsed.problems:
        yield from map(str, parsed.problems)
        return
    record = as_record(parsed)
    if record.story != story:
        yield f"the pending delivery of {asset.id} belongs to {record.story}"
    if record.spec != asset.fingerprint:
        yield f"{asset.id} has changed since the delivery"
    if snapshot.direction is None or record.direction != fingerprint(snapshot.direction.body):
        yield f"the art direction has changed since the delivery of {asset.id}"
    altered = {name for name, _ in altered_files(folder, record)}
    for name in record.files.values():
        if name in altered:
            yield f"{asset.id}: {name} is not the file that was delivered"
            continue
        try:
            wrong = faults(asset.spec, read_bounded(folder / name))
        except MediaError as e:
            wrong = [str(e)]
        yield from (f"{asset.id}: {name}: {fault}" for fault in wrong)


def leftovers(root: Path, story: ParsedFile) -> list[Path]:
    """Pending folders that this story has not emptied yet."""
    folders = [pending_folder(root, asset) for asset in story.header.get("covers", [])]
    return [f for f in folders if _belongs_to(root, f, story.header["id"])]


def _belongs_to(root: Path, folder: Path, story: str) -> bool:
    parsed = parse_record(root, folder)
    return parsed is not None and parsed.header is not None and parsed.header["story"] == story


def clear(root: Path, story: ParsedFile) -> None:
    """Empty the pending folders, the record last so that this can be resumed."""
    for folder in leftovers(root, story):
        for path in sorted(folder.iterdir(), key=lambda p: p.name == RECORD_FILE):
            if path.is_file():
                path.unlink()
        if not any(folder.iterdir()):
            folder.rmdir()
