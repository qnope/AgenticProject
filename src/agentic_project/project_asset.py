"""An asset of a project, with the files delivered and accepted for it."""
from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import TYPE_CHECKING

from .approval import require_approved_direction
from .errors import WorkflowError
from .items import Asset, fingerprint
from .locking import locked
from .records import AssetRecord, accepted_folder, pending_folder, read_record, write_record
from .snapshot import Snapshot

if TYPE_CHECKING:
    from .project import Project


@dataclasses.dataclass(frozen=True, eq=False)
class ProjectAsset(Asset):
    """The asset as it was read; its files and record are read again at each access."""

    _: dataclasses.KW_ONLY
    _project: Project = dataclasses.field(repr=False)

    @classmethod
    def of(cls, project: Project, asset: Asset) -> ProjectAsset:
        values = {f.name: getattr(asset, f.name) for f in dataclasses.fields(asset)}
        return cls(**values, _project=project)

    def __eq__(self, other: object) -> bool:
        """Equal to any asset with the same content."""
        return isinstance(other, Asset) and _content(self) == _content(other)

    __hash__ = Asset.__hash__

    @property
    @locked
    def record(self) -> AssetRecord | None:
        """Origin, license, tool... of the accepted files."""
        return read_record(self._project.path, accepted_folder(self._project.path, self.id))

    @property
    @locked
    def files(self) -> dict[str, Path]:
        """Accepted file of each variant, under "default" without variants. Empty if none."""
        return self._files(accepted_folder(self._project.path, self.id))

    @property
    @locked
    def pending_files(self) -> dict[str, Path]:
        """Files delivered and waiting for a review, like `files`."""
        return self._files(pending_folder(self._project.path, self.id))

    def _files(self, folder: Path) -> dict[str, Path]:
        record = read_record(self._project.path, folder)
        return {v: folder / name for v, name in record.files.items()} if record else {}

    @locked
    def confirm_direction(self) -> None:
        """Declare, after a review, that the accepted files suit the current direction."""
        record = self.record
        if record is None:
            raise WorkflowError(f"Cannot confirm {self.id}: it has no accepted file")
        snapshot = Snapshot(self._project.path)
        require_approved_direction(snapshot, f"confirm {self.id}")
        current = fingerprint(snapshot.direction.body)
        folder = accepted_folder(self._project.path, self.id)
        write_record(folder, dataclasses.replace(record, direction=current))


def _content(asset: Asset) -> tuple:
    return asset.id, asset.status, asset.text, asset.sources, asset.spec
