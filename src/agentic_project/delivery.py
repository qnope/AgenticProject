"""Delivery of the files of an asset by the agent that made them."""
from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Union

from . import front_matter
from .errors import AssetRejectedError, UnknownIdentifierError, WorkflowError
from .formats import MediaError
from .headers import ASSET_STORY, IN_PROGRESS
from .items import Asset, fingerprint
from .layout import DEFAULT_VARIANT, RECORD_FILE
from .records import (
    AssetRecord,
    pending_folder,
    remove_other_files,
    sha256,
    write_record,
)
from .snapshot import Snapshot, require_valid
from .storage import write_bytes_atomic
from .stories import story_files
from .verification import faults, read_bounded

if TYPE_CHECKING:
    from .project import Project

Files = Union[str, os.PathLike, Mapping[str, Union[str, os.PathLike]]]


def deliver_asset(
    project: Project,
    identifier: str,
    files: Files,
    origin: str,
    license: str,
    tool: str | None,
    model: str | None,
    seed: int | str | None,
    prompt: str | None,
) -> None:
    """Check the files and copy them to the pending folder, replacing a former delivery."""
    snapshot = Snapshot(project.path)
    require_valid(snapshot.inventories)
    asset = snapshot.assets.get(identifier)
    if asset is None:
        raise UnknownIdentifierError(f"No asset {identifier}")
    story = _story_making(snapshot, asset)
    if snapshot.direction is None:
        raise WorkflowError(f"Cannot deliver {identifier}: the project has no art direction")
    variants = asset.spec.get("variants", (DEFAULT_VARIANT,))
    names = {variant: f"{variant}.{asset.spec['format']}" for variant in variants}
    record = AssetRecord(
        id=identifier,
        story=story,
        files=names,
        hashes=dict.fromkeys(names, sha256(b"")),  # until the files are read
        properties=asset.spec,
        spec=asset.fingerprint,
        direction=fingerprint(snapshot.direction.body),
        origin=origin,
        license=license,
        tool=tool,
        model=model,
        seed=seed,
        prompt="" if prompt is None else prompt,
    )
    front_matter.check_body(record.prompt)
    record.to_markdown()  # refuse a wrong origin or license before reading the files

    contents = _read_all(asset, files)
    record.hashes.update({variant: sha256(data) for variant, data in contents.items()})
    folder = pending_folder(project.path, identifier)
    # Without its record, a delivery interrupted halfway does not count.
    (folder / RECORD_FILE).unlink(missing_ok=True)
    for variant, data in contents.items():
        write_bytes_atomic(folder / names[variant], data)
    write_record(folder, record)
    remove_other_files(folder, record)


def _story_making(snapshot: Snapshot, asset: Asset) -> str:
    """The only story in progress that covers this version of the asset."""
    found = {
        i: f.header
        for i, f in story_files(snapshot).items()
        if f.header["kind"] == ASSET_STORY
        and f.header["status"] == IN_PROGRESS
        and asset.id in f.header.get("covers", ())
    }
    if len(found) != 1:
        reason = f"several stories make it: {', '.join(found)}" if found else (
            "no asset story in progress covers it"
        )
        raise WorkflowError(f"Cannot deliver {asset.id}: {reason}")
    ((story, header),) = found.items()
    if header.get("started_rules", {}).get(asset.id) != asset.fingerprint:
        raise WorkflowError(
            f"Cannot deliver {asset.id}: it has changed since {story} was started. "
            "Call fail(), reset() and start() to work on the current version"
        )
    return story


def _read_all(asset: Asset, files: Files) -> dict[str, bytes]:
    """The content of each variant. Raises AssetRejectedError with every fault."""
    variants = asset.spec.get("variants")
    if not isinstance(files, Mapping):
        if variants:
            reason = f"one file for each variant is expected: {', '.join(variants)}"
            raise AssetRejectedError(asset.id, [reason])
        files = {DEFAULT_VARIANT: files}
    expected = variants or (DEFAULT_VARIANT,)
    reasons = [f"unknown variant {name!r}" for name in files if name not in expected]
    contents: dict[str, bytes] = {}
    for variant in expected:
        label = f"{variant}: " if variants else ""
        if variant not in files:
            reasons.append(f"{label}this variant is missing")
            continue
        try:
            contents[variant] = read_bounded(Path(files[variant]))
        except MediaError as e:
            reasons.append(f"{label}{e}")
        else:
            reasons += [f"{label}{fault}" for fault in faults(asset.spec, contents[variant])]
    if reasons:
        raise AssetRejectedError(asset.id, reasons)
    return contents
