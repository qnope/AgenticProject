"""The part of `Project` that deals with the optional artistic branch."""
from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from . import art_documents
from .art_documents import ArtDirection, AssetDocument
from .branch import has_art
from .delivery import Files, deliver_asset
from .elements import Elements
from .errors import UnknownIdentifierError, WorkflowError
from .locking import locked
from .manifest import export_assets
from .markdown import Content
from .project_asset import ProjectAsset
from .snapshot import Snapshot, require_valid


class ArtBranch:
    """Base class of `Project`. A project that never calls it has no artistic folder."""

    @property
    def art_direction(self) -> ArtDirection | None:
        return art_documents.get_art_direction(self)

    @locked
    def write_art_direction(self, content: Content, *, title: str | None = None) -> ArtDirection:
        """Create or rewrite the art direction, which becomes a draft.

        `content` is a dictionary from heading to content, a list of texts, or
        the complete Markdown body as a string.
        """
        return art_documents.write_art_direction(self, content, title)

    @property
    def asset_docs(self) -> list[AssetDocument]:
        return art_documents.list_asset_docs(self)

    @locked
    def write_asset_doc(
        self,
        name: str,
        assets: Elements | str,
        *,
        title: str | None = None,
        sections: Mapping[str, Content] | None = None,
    ) -> AssetDocument:
        """Create or rewrite an inventory, which becomes a draft.

        `assets` is like the needs of write_prd(), but a new asset is a
        dictionary with its `text`, its `sources` and its `spec`.
        """
        return art_documents.write_asset_doc(self, name, assets, title, sections)

    @property
    @locked
    def assets(self) -> list[ProjectAsset]:
        """All assets, obsolete ones included. Raises if an inventory is malformed."""
        files = Snapshot(self.path).inventories
        require_valid(files)
        return [ProjectAsset.of(self, asset) for parsed in files for asset in parsed.items]

    @locked
    def asset(self, identifier: str) -> ProjectAsset:
        found = next((a for a in self.assets if a.id == identifier), None)
        if found is None:
            raise UnknownIdentifierError(f"No asset {identifier}")
        return found

    @locked
    def deliver_asset(
        self,
        identifier: str,
        files: Files,
        *,
        origin: str,
        license: str,
        tool: str | None = None,
        model: str | None = None,
        seed: int | str | None = None,
        prompt: str | None = None,
    ) -> ProjectAsset:
        """Hand over the files of an asset that a story in progress covers.

        `files` is a path, or a dictionary from variant to path. `origin` is
        "generated", "made" or "licensed". Raises AssetRejectedError, with every
        reason, if the files do not respect the specification. Otherwise they
        are copied and wait for a review: see `asset.pending_files`.
        """
        deliver_asset(self, identifier, files, origin, license, tool, model, seed, prompt)
        return self.asset(identifier)

    @locked
    def export_assets(self, destination: str | os.PathLike) -> Path:
        """Copy the manifest and the files it cites to the application's repository.

        The manifest is regenerated first. In `destination`, only files cited by
        the manifest of a former export are deleted. Returns the path of the
        copied manifest, which gives paths relative to itself.
        """
        snapshot = Snapshot(self.path)
        if not has_art(snapshot):
            raise WorkflowError("Cannot export: the project has no artistic branch")
        return export_assets(snapshot, Path(destination))
