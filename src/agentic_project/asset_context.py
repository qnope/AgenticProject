"""What the context of a story says about assets."""
from __future__ import annotations

from collections.abc import Iterable

from .items import definition
from .layout import ASSETS_DIR, MANIFEST_FILE, markdown_name
from .records import pending_folder, read_record
from .snapshot import ParsedFile, Snapshot, reference_paths, require_valid

_USES = f"""## Assets used

Ask the manifest, `{ASSETS_DIR}/{MANIFEST_FILE}`, for the files of these identifiers. Never write
the name of an asset file in the code: the manifest gives the path of each variant, a placeholder
until the final file is accepted."""


def used_assets(snapshot: Snapshot, identifiers: Iterable[str]) -> str:
    require_valid(snapshot.inventories)
    return f"{_USES}\n\n{_definitions(snapshot.assets, identifiers)}"


def removed_assets(snapshot: Snapshot, identifiers: Iterable[str]) -> str:
    require_valid(snapshot.inventories)
    quoted = _definitions(snapshot.assets, identifiers)
    return f"## Obsolete assets that the code must no longer use\n\n{quoted}"


def asset_story_parts(story: ParsedFile, snapshot: Snapshot) -> list[str]:
    """For the agent that makes assets: the direction, and only what these assets rely on."""
    require_valid(snapshot.art)
    covers = [i for i in story.header.get("covers", []) if i in snapshot.assets]
    parts = [f"## Assets to make\n\n{_definitions(snapshot.assets, covers)}"]
    if story.header.get("last_failure") and (pending := _pending_files(snapshot, covers)):
        parts.append(f"## Files delivered before the failure\n\n{pending}")
    sources = dict.fromkeys(s for i in covers for s in snapshot.assets[i].sources)
    if served := _definitions({**snapshot.needs, **snapshot.rules}, sources):
        parts.append(f"## Rules and needs served\n\n{served}")
    if references := reference_paths(snapshot.root):
        listed = "\n".join(f"- {path.absolute()}" for path in references)
        parts.append(f"## Reference files\n\n{listed}")
    if snapshot.direction:
        parts.append(section("Art direction", snapshot.direction, snapshot.direction.body))
    touched = {markdown_name(name) for name in story.header.get("touches", [])}
    parts += [
        section("Technical", d, d.body) for d in snapshot.technical if d.path.name in touched
    ]
    return parts


def _pending_files(snapshot: Snapshot, identifiers: Iterable[str]) -> str:
    lines = []
    for identifier in identifiers:
        folder = pending_folder(snapshot.root, identifier)
        if record := read_record(snapshot.root, folder):
            lines += [f"- {identifier}: {(folder / name).absolute()}" for name in record.files.values()]
    return "\n".join(lines)


def section(kind: str, document: ParsedFile, body: str) -> str:
    return f"---\n\n<!-- {kind} document: {document.file} -->\n\n" + body.strip("\n")


def _definitions(elements: dict, identifiers: Iterable[str]) -> str:
    return "\n".join(definition(elements[i]) for i in identifiers if i in elements)
