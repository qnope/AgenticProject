"""Core of the library: the project and its persistence."""
from __future__ import annotations

import json
import os
from contextlib import AbstractContextManager
from pathlib import Path
from typing import TypeVar

from . import assets, manifest, matrix
from .check import check
from .documents import (
    ArtDirectionDoc,
    AssetDoc,
    Document,
    FunctionalDoc,
    PrdDoc,
    TechnicalDoc,
)
from .elements import Element
from .errors import CheckProblem, InvalidProjectError, UnknownIdentifierError
from .headers import TODO
from .identifiers import next_identifier
from .locking import locked, project_lock
from .snapshot import Snapshot
from .storage import read_text, validate, write_atomic
from .stories import StoryDoc
from .writing import write

ENV_ROOT = "AGENTIC_PROJECTS_PATH"

AnyDocument = TypeVar("AnyDocument", bound=Document)


def projects_root() -> Path:
    env = os.environ.get(ENV_ROOT)
    return Path(env).expanduser() if env else Path.home() / "AgenticProjects"


class Project:
    """A project directory. It keeps nothing in memory: every access reads the files again.

    Each call holds the project's lock while it reads several files or writes,
    so threads and processes can share a project. Use `lock()` to make several
    calls as one.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Project) and other.path == self.path

    def __hash__(self) -> int:
        return hash(self.path)

    def __repr__(self) -> str:
        return f"Project({self.path.name!r})"

    # -- project.json --------------------------------------------------------
    @property
    def _json_path(self) -> Path:
        return self.path / "project.json"

    def _read(self) -> dict:
        try:
            data = json.loads(read_text(self._json_path))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise InvalidProjectError(f"project.json is not valid JSON: {e}") from e
        validate(data)
        return data

    def _save(self, data: dict) -> None:
        validate(data)
        write_atomic(self._json_path, json.dumps(data, indent=2) + "\n")

    @property
    def name(self) -> str:
        return self._read()["name"]

    # -- reading and writing ---------------------------------------------------
    def lock(self) -> AbstractContextManager[None]:
        """Keep other threads and processes out during a `with` block.

        Needed when a write relies on an earlier read, to change a document for
        example. The same thread may enter it again.
        """
        return project_lock(self.path)

    def snapshot(self) -> Snapshot:
        """The whole contents, read once: for several questions about one state of the project."""
        return Snapshot(self)

    @locked
    def write(self, doc: AnyDocument) -> AnyDocument:
        """Save a PrdDoc, a FunctionalDoc, a StoryDoc... and return it as its file now is.

        A new object creates a file; one that was read, or written before,
        replaces its own. New elements and stories get their identifiers. A
        document becomes a draft; a story keeps its status, and changes only
        while it is `todo` or `failed`.
        """
        write(self, doc)
        return doc

    @locked
    def next_id(self, prefix: str) -> str:
        """The next identifier for "PRD", a domain prefix ("PROP") or its stories ("PROP-S")."""
        return next_identifier(prefix, self.snapshot().used_ids)

    # -- documents ---------------------------------------------------------------
    @property
    @locked
    def prd(self) -> PrdDoc | None:
        return self.snapshot().prd

    @property
    @locked
    def functional_docs(self) -> list[FunctionalDoc]:
        return self.snapshot().functional

    @property
    @locked
    def technical_docs(self) -> list[TechnicalDoc]:
        return self.snapshot().technical

    @property
    @locked
    def art_direction(self) -> ArtDirectionDoc | None:
        return self.snapshot().direction

    @property
    @locked
    def asset_docs(self) -> list[AssetDoc]:
        return self.snapshot().inventories

    @property
    @locked
    def needs(self) -> list[Element]:
        """All needs, obsolete ones included."""
        return list(self.snapshot().needs.values())

    @property
    @locked
    def rules(self) -> list[Element]:
        """All rules, obsolete ones included."""
        return list(self.snapshot().rules.values())

    @property
    @locked
    def assets(self) -> list[Element]:
        """All assets, obsolete ones included."""
        return list(self.snapshot().assets.values())

    # -- stories -------------------------------------------------------------------
    @property
    @locked
    def stories(self) -> list[StoryDoc]:
        """All stories, archived ones included."""
        return list(self.snapshot().stories.values())

    @property
    @locked
    def available_stories(self) -> list[StoryDoc]:
        """Stories to do whose dependencies are all done."""
        stories = self.snapshot().stories
        done = {i for i, story in stories.items() if story.is_done}
        return [s for s in stories.values() if s.status == TODO and done.issuperset(s.depends_on)]

    @locked
    def story(self, identifier: str) -> StoryDoc:
        if story := self.snapshot().stories.get(identifier):
            return story
        raise UnknownIdentifierError(f"No story {identifier}")

    # -- control -------------------------------------------------------------------
    @locked
    def check(self, stage: str = "all") -> list[CheckProblem]:
        """Every problem found, errors first. Never writes anything.

        `stage` limits the control to what must already exist: "prd",
        "functional" (PRD, functional and technical documents), "art" (the same
        with the art direction and the inventories) or "all".
        """
        return check(self.snapshot(), stage)

    @locked
    def matrix(self) -> dict:
        """Needs with their rules, rules and assets with their stories and coverage."""
        return matrix.build_matrix(self.snapshot())

    @locked
    def write_matrix(self) -> dict:
        """Regenerate `matrice.json`, the indexes and, with an artistic branch, the manifest."""
        return matrix.write_matrix(self.snapshot())

    @locked
    def impact(self, identifier: str) -> dict:
        """The `documents`, `rules`, `stories` and `assets` that depend on an element."""
        return matrix.impact(self.snapshot(), identifier)

    # -- files of the assets ---------------------------------------------------------
    @locked
    def deliver_asset(
        self,
        identifier: str,
        files: assets.Files,
        *,
        origin: str,
        license: str,
        tool: str | None = None,
        model: str | None = None,
        seed: int | str | None = None,
        prompt: str = "",
    ) -> dict[str, Path]:
        """Hand over the files of an asset that a story in progress covers.

        `files` is a path, or a dictionary from variant to path. `origin` is
        "generated", "made" or "licensed". Raises AssetRejectedError, with every
        reason, if the files do not respect the specification. Otherwise they
        are copied and wait for a review: returns `pending_files()`.
        """
        origins = {"origin": origin, "tool": tool, "model": model, "seed": seed, "license": license}
        assets.deliver(self.snapshot(), identifier, files, prompt, **origins)
        return self.pending_files(identifier)

    @locked
    def pending_files(self, identifier: str) -> dict[str, Path]:
        """Files delivered and waiting for a review, by variant."""
        return assets.asset_files(assets.pending_folder(self.path, identifier))

    @locked
    def asset_files(self, identifier: str) -> dict[str, Path]:
        """Accepted files by variant, under "default" without variants. Empty if none."""
        return assets.asset_files(assets.accepted_folder(self.path, identifier))

    @locked
    def asset_record(self, identifier: str) -> dict | None:
        """Origin, license, tool, prompt... of the accepted files."""
        return assets.read_record(assets.accepted_folder(self.path, identifier))

    @locked
    def confirm_direction(self, identifier: str) -> None:
        """Declare, after a review, that the accepted files suit the current direction."""
        assets.confirm_direction(self.snapshot(), identifier)

    @locked
    def export_assets(self, destination: str | os.PathLike) -> Path:
        """Copy an up-to-date manifest and the files it cites to the application's repository.

        In `destination`, only files cited by the manifest of a former export
        are deleted. Returns the path of the copied manifest, which gives paths
        relative to itself.
        """
        return manifest.export_assets(self.snapshot(), Path(destination))


def _project(name: str) -> Project:
    if not isinstance(name, str) or name in ("", ".", "..") or any(c in name for c in "/\\\0"):
        raise ValueError(f"Invalid project name: {name!r}")
    return Project(projects_root() / name)


def get_project(name: str) -> Project:
    """An existing project; unlike create_or_get_project(), never creates one."""
    project = _project(name)
    if not project._json_path.exists():
        raise UnknownIdentifierError(f"No project {name!r} in {projects_root()}")
    return project


def create_or_get_project(name: str) -> Project:
    project = _project(name)
    project.path.mkdir(parents=True, exist_ok=True)
    with project.lock():
        if project._json_path.exists():
            project._read()  # validate now so a corrupt project fails here
        else:
            project._save({"name": name})
    return project
