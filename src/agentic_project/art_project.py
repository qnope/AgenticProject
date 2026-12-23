"""The part of `Project` that deals with the optional artistic branch."""
from __future__ import annotations

from collections.abc import Mapping

from . import art_documents
from .art_documents import ArtDirection, AssetDocument
from .elements import Elements
from .errors import UnknownIdentifierError
from .items import Asset
from .locking import locked
from .markdown import Content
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
    def assets(self) -> list[Asset]:
        """All assets, obsolete ones included. Raises if an inventory is malformed."""
        files = Snapshot(self.path).inventories
        require_valid(files)
        return [asset for parsed in files for asset in parsed.items]

    @locked
    def asset(self, identifier: str) -> Asset:
        found = next((a for a in self.assets if a.id == identifier), None)
        if found is None:
            raise UnknownIdentifierError(f"No asset {identifier}")
        return found
