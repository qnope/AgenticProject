"""The manifest: for each asset identifier, the files that the application must load."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .coverage import is_in_code
from .errors import WorkflowError
from .identifiers import ASSET, kind_of, sort_key
from .items import Asset
from .layout import ASSETS_DIR, DEFAULT_VARIANT, MANIFEST_FILE, PLACEHOLDERS_DIR, is_name
from .placeholders import placeholder
from .records import accepted_folder, altered_files, read_record
from .snapshot import Snapshot, require_consistent
from .specification import FORMATS
from .storage import write_atomic, write_bytes_atomic

_GENERATED = re.compile(r"ART-[0-9]+\.(?:png|wav|glb)")


def served_assets(snapshot: Snapshot) -> list[Asset]:
    """The active assets, and the obsolete ones that the code still uses."""
    assets = snapshot.assets.values()
    served = [a for a in assets if a.is_active or is_in_code(a, snapshot.stories)]
    return sorted(served, key=lambda asset: sort_key(asset.id))


def build_manifest(snapshot: Snapshot) -> tuple[dict, dict[str, bytes]]:
    """The manifest, and the content of the placeholders by file name."""
    require_consistent(snapshot)
    manifest: dict[str, dict] = {}
    placeholders: dict[str, bytes] = {}
    for asset in served_assets(snapshot):
        record = read_record(snapshot.root, accepted_folder(snapshot.root, asset.id))
        # Describe the files as they are, even if the inventory now asks for others.
        spec = record.properties if record else asset.spec
        files = {v: f"{asset.id}/{name}" for v, name in record.files.items()} if record else {}
        missing = [v for v in asset.spec.get("variants", (DEFAULT_VARIANT,)) if v not in files]
        if missing and (made := placeholder(asset.id, spec)):
            name = f"{asset.id}.{made[0]}"
            placeholders[name] = made[1]
            files.update(dict.fromkeys(missing, f"{PLACEHOLDERS_DIR}/{name}"))
        manifest[asset.id] = {
            "type": spec["type"],
            "files": dict(sorted(files.items())),
            **{key: spec[key] for key in ("size", "grid", "loop") if key in spec},
            "placeholder": bool(missing),
        }
    return manifest, placeholders


def write_manifest(snapshot: Snapshot) -> dict:
    """Regenerate the manifest and the placeholders."""
    manifest, placeholders = build_manifest(snapshot)
    base = snapshot.root / ASSETS_DIR
    folder = base / PLACEHOLDERS_DIR
    for name, content in placeholders.items():
        _write_if_changed(folder / name, content)
    write_atomic(base / MANIFEST_FILE, _as_text(manifest))
    for path in folder.glob("*"):
        if path.name not in placeholders and _GENERATED.fullmatch(path.name):
            path.unlink()
    return manifest


def export_assets(snapshot: Snapshot, destination: Path) -> Path:
    """Copy an up-to-date manifest and its files; return the path of the copied manifest."""
    root = snapshot.root.resolve()
    if destination.resolve().is_relative_to(root):
        raise ValueError("The assets must be exported outside of the project")
    target = destination / MANIFEST_FILE
    former = _cited_files(target)
    manifest = write_manifest(snapshot)
    _require_intact(snapshot, manifest)
    current = {file for entry in manifest.values() for file in entry["files"].values()}
    for file in sorted(current):
        _write_if_changed(destination / file, (root / ASSETS_DIR / file).read_bytes())
    write_atomic(target, _as_text(manifest))
    for file in former - current:
        path = destination / file
        # Never through a folder that leads somewhere else.
        if path.is_file() and not path.parent.is_symlink():
            path.unlink()
    return target


def _require_intact(snapshot: Snapshot, manifest: dict) -> None:
    altered = []
    for identifier in manifest:
        folder = accepted_folder(snapshot.root, identifier)
        if record := read_record(snapshot.root, folder):
            altered += [f"{identifier}/{name}" for name, _ in altered_files(folder, record)]
    if altered:
        raise WorkflowError(
            f"Cannot export: missing, or changed since their acceptance: {', '.join(altered)}"
        )


def _as_text(manifest: dict) -> str:
    return json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"


def _write_if_changed(path: Path, content: bytes) -> None:
    if not path.is_file() or path.read_bytes() != content:
        write_bytes_atomic(path, content)


def _cited_files(path: Path) -> set[str]:
    """Files of a manifest exported before, keeping only names that this module can write."""
    if not path.exists():
        return set()
    try:
        manifest = json.loads(path.read_text("utf-8"))
        files = {file for entry in manifest.values() for file in entry["files"].values()}
        return {file for file in files if _is_asset_file(file)}
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as e:
        raise ValueError(f"{path} exists and is not a manifest of assets") from e


def _is_asset_file(file: str) -> bool:
    folder, _, name = file.partition("/")
    stem, _, extension = name.rpartition(".")
    return (
        (folder == PLACEHOLDERS_DIR or kind_of(folder) == ASSET)
        and is_name(stem)
        and any(extension in formats for formats in FORMATS.values())
    )
