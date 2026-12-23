"""Art direction and inventories: handles, writing and conditions of approval."""
from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from . import front_matter
from .approval import require_approved, require_approved_direction, require_approved_prd
from .art_objects import DIRECTION_TITLE, ArtDirectionDoc, AssetDoc
from .composition import default_title, document_body, elements_body
from .documents import (
    Document,
    ElementsDocument,
    element_reader,
    refuse_lost_ids,
    require_known_sources,
    text_only,
)
from .elements import ElementReader, Elements
from .headers import ART_DIRECTION, ASSETS, DRAFT
from .identifiers import ASSET, ASSET_PREFIX
from .items import Asset, parse_items
from .layout import ART_DIR, ART_DIRECTION_FILE, INVENTORY_DIR, check_name, markdown_name
from .markdown import Content
from .snapshot import ParsedFile, Snapshot, document_paths, require_valid
from .storage import read_text, write_atomic

if TYPE_CHECKING:
    from .project import Project


class ArtDirection(Document):
    """The art direction. Its approval also covers the files of `references/`."""

    @property
    def content(self) -> ArtDirectionDoc:
        file = self._path.relative_to(self._project.path).as_posix()
        return ArtDirectionDoc.from_markdown(read_text(self._path), file)


class AssetDocument(ElementsDocument):
    """An inventory: the assets of one family."""

    @property
    def content(self) -> AssetDoc:
        file = self._path.relative_to(self._project.path).as_posix()
        content = AssetDoc.from_markdown(read_text(self._path), file)
        content.name = self._path.stem
        return content

    @property
    def assets(self) -> list[Asset]:
        parsed = self._parsed()
        require_valid([parsed])
        return parsed.items

    def _reader(self, parsed: ParsedFile, snapshot: Snapshot) -> ElementReader:
        _require_upstream(snapshot, f"update {parsed.file}")
        return element_reader(snapshot, ASSET, ASSET_PREFIX)

    def _check_links(self, parsed: ParsedFile, snapshot: Snapshot) -> None:
        require_known_sources(parsed, snapshot.needs.keys() | snapshot.rules.keys(), "elements")
        action = f"approve {parsed.file}"
        require_approved_direction(snapshot, action)
        cited = {s for asset in parsed.items for s in asset.sources}
        files = {snapshot.rules[s].file for s in cited if s in snapshot.rules}
        require_approved([d for d in snapshot.functional if d.file in files], snapshot, action)


def _require_upstream(snapshot: Snapshot, action: str) -> None:
    require_approved_prd(snapshot, action)
    require_approved_direction(snapshot, action)


def get_art_direction(project: Project) -> ArtDirection | None:
    paths = document_paths(project.path, ART_DIRECTION)
    return ArtDirection(project, paths[0], ART_DIRECTION) if paths else None


def list_asset_docs(project: Project) -> list[AssetDocument]:
    return [AssetDocument(project, p, ASSETS) for p in document_paths(project.path, ASSETS)]


def write_art_direction(project: Project, content: Content, title: str | None) -> ArtDirection:
    if isinstance(content, str):
        text_only(title)
        body = content
    else:
        body = document_body(DIRECTION_TITLE if title is None else title, content)
    front_matter.check_body(body)
    require_approved_prd(Snapshot(project.path), "write the art direction")
    path = project.path / ART_DIR / ART_DIRECTION_FILE
    write_atomic(path, front_matter.render({"status": DRAFT}) + body)
    return ArtDirection(project, path, ART_DIRECTION)


def write_asset_doc(
    project: Project,
    name: str,
    assets: Elements | str,
    title: str | None,
    sections: Mapping[str, Content] | None,
) -> AssetDocument:
    name = name.removesuffix(".md") if isinstance(name, str) else name
    check_name(name, "document")
    snapshot = Snapshot(project.path)
    if isinstance(assets, str):
        text_only(title, sections)
        body = assets
    else:
        reader = element_reader(snapshot, ASSET, ASSET_PREFIX)
        title = default_title(name) if title is None else title
        body = elements_body(reader, assets, title, {} if sections is None else sections)
    front_matter.check_body(body)
    _require_upstream(snapshot, "write an inventory")

    path = project.path / ART_DIR / INVENTORY_DIR / markdown_name(name)
    found = parse_items(body, ASSET, path.name, prefix=ASSET_PREFIX)
    kept = {i.id for i in found.items} | found.broken_ids
    replaced = None
    for parsed in snapshot.inventories:
        if parsed.path == path:
            replaced = parsed
        else:
            kept |= parsed.ids
    refuse_lost_ids(replaced, kept)
    write_atomic(path, front_matter.render({"status": DRAFT}) + body)
    return AssetDocument(project, path, ASSETS)


def write_art_object(project: Project, content: ArtDirectionDoc | AssetDoc) -> Document:
    if isinstance(content, ArtDirectionDoc):
        if not any(getattr(content, name) is not None for name in content.HEADINGS):
            raise ValueError("an art direction needs at least one section")
        return write_art_direction(project, content.to_body(), None)
    reader = element_reader(Snapshot(project.path), ASSET, ASSET_PREFIX)
    return write_asset_doc(project, content.name, content.to_body(reader), None, None)
