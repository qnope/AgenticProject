"""The manifest: for each asset identifier, the files that the application must load."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .assets import accepted_folder, altered_files, read_record
from .coverage import is_served
from .errors import WorkflowError
from .identifiers import ASSET_PREFIX, sort_key
from .layout import ASSETS_DIR, DEFAULT_VARIANT, MANIFEST_FILE, NAME, PLACEHOLDERS_DIR
from .placeholders import placeholder
from .snapshot import Snapshot
from .specification import EXTENSIONS
from .storage import write_atomic, write_bytes_atomic

# The only files that a manifest may cite: nothing else is ever deleted from an application
_ASSET_FILE = re.compile(rf"(?:{ASSET_PREFIX}-[0-9]+|{PLACEHOLDERS_DIR})/{NAME}\.(?:{'|'.join(EXTENSIONS)})")


def write_manifest(snapshot: Snapshot) -> dict:
    """Regenerate the manifest and the placeholders."""
    snapshot.require_consistent()
    base = snapshot.root / ASSETS_DIR
    manifest: dict[str, dict] = {}
    placeholders: dict[str, bytes] = {}
    for identifier in sorted(snapshot.assets, key=sort_key):
        asset = snapshot.assets[identifier]
        if not is_served(asset, snapshot.stories.values()):
            continue
        record = read_record(accepted_folder(snapshot.root, identifier))
        # Describe the files as they are, even if the inventory now asks for others.
        spec = record["properties"] if record else asset.spec
        accepted = record["files"] if record else {}
        files = {variant: f"{identifier}/{entry['name']}" for variant, entry in accepted.items()}
        missing = [v for v in asset.spec.get("variants", (DEFAULT_VARIANT,)) if v not in files]
        if missing and (made := placeholder(identifier, spec)):
            extension, content = made
            name = f"{PLACEHOLDERS_DIR}/{identifier}.{extension}"
            placeholders[name] = content
            files.update(dict.fromkeys(missing, name))
        manifest[identifier] = {
            "type": spec["type"],
            "files": dict(sorted(files.items())),
            **{key: spec[key] for key in ("size", "grid", "loop") if key in spec},
            "placeholder": bool(missing),
        }
    for name, content in placeholders.items():
        _write_if_changed(base / name, content)
    write_atomic(base / MANIFEST_FILE, _as_text(manifest))
    for path in (base / PLACEHOLDERS_DIR).glob(f"{ASSET_PREFIX}-*.*"):
        if f"{PLACEHOLDERS_DIR}/{path.name}" not in placeholders:
            path.unlink()
    return manifest


def export_assets(snapshot: Snapshot, destination: Path) -> Path:
    """Copy an up-to-date manifest and its files; return the path of the copied manifest."""
    if not snapshot.has_art:
        raise WorkflowError("Cannot export: the project has no artistic branch")
    if destination.resolve().is_relative_to(snapshot.root.resolve()):
        raise ValueError("The assets must be exported outside of the project")
    target = destination / MANIFEST_FILE
    former = _cited_files(target)
    manifest = write_manifest(snapshot)
    folders = [accepted_folder(snapshot.root, identifier) for identifier in manifest]
    records = {folder: record for folder in folders if (record := read_record(folder))}
    altered = [p for folder, record in records.items() for p in altered_files(folder, record)]
    if altered:
        names = ", ".join(f"{p.parent.name}/{p.name}" for p in altered)
        raise WorkflowError(f"Cannot export: missing, or changed since their acceptance: {names}")
    current = {file for entry in manifest.values() for file in entry["files"].values()}
    for file in sorted(current):
        _write_if_changed(destination / file, (snapshot.root / ASSETS_DIR / file).read_bytes())
    write_atomic(target, _as_text(manifest))
    for file in former - current:
        # Never through a folder that leads somewhere else.
        if not (destination / file).parent.is_symlink():
            (destination / file).unlink(missing_ok=True)
    return target


def _cited_files(manifest: Path) -> set[str]:
    """The files cited by the manifest of a former export, if there is one."""
    if not manifest.exists():
        return set()
    try:
        entries = json.loads(manifest.read_text("utf-8")).values()
        files = {file for entry in entries for file in entry["files"].values()}
        return {file for file in files if _ASSET_FILE.fullmatch(file)}
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        raise ValueError(f"{manifest} exists and is not a manifest of assets") from e


def _as_text(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def _write_if_changed(path: Path, content: bytes) -> None:
    if not path.is_file() or path.read_bytes() != content:
        write_bytes_atomic(path, content)
