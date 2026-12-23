"""Core of the library: projects, tasks and their persistence."""
from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from pathlib import Path

from . import documents, stories
from .art_project import ArtBranch
from .check import STAGE_ALL, check
from .documents import Document, ElementsDocument, FunctionalDocument
from .elements import Elements
from .errors import (
    CyclicDependencyError,
    InvalidProjectError,
    ProjectNotFoundError,
    SpecAlreadyExistsError,
)
from .headers import FEATURE_STORY, FUNCTIONAL, PRD, TECHNICAL
from .identifiers import next_identifier
from .items import Need, Rule
from .locking import locked, project_lock
from .markdown import Content
from .matrix import build_matrix, impact, write_matrix
from .problems import CheckProblem
from .snapshot import Snapshot, require_valid
from .storage import read_text, validate, write_atomic
from .stories import UserStory
from .story_writing import create_story
from .task import DONE, Task
from .writing import ProjectObject, write_object

ENV_ROOT = "AGENTIC_PROJECTS_PATH"

SPEC_NOT_CREATED = "NotCreated"
SPEC_DRAFT = "Draft"
SPEC_APPROVED = "Approved"


def projects_root() -> Path:
    env = os.environ.get(ENV_ROOT)
    return Path(env).expanduser() if env else Path.home() / "AgenticProjects"


class Project(ArtBranch):
    """A handle on a project directory.

    The handle holds no state of its own: every read goes to `project.json`
    (validated each time) and every change is a read-modify-write of it, so
    several handles on the same project always agree with the disk.

    Each call holds the project's lock while it reads several files or writes,
    so threads and processes can share a project. Use `lock()` to make several
    calls as one.
    """

    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    # -- paths -------------------------------------------------------------
    @property
    def path(self) -> Path:
        return self._path

    @property
    def _json_path(self) -> Path:
        return self._path / "project.json"

    @property
    def _spec_path(self) -> Path:
        return self._path / "spec.md"

    def _task_path(self, index: int) -> Path:
        return self._path / "tasks" / f"task_{index}.md"

    def lock(self) -> AbstractContextManager[None]:
        """Keep other threads and processes out during a `with` block.

        Needed when a write relies on an earlier read, such as next_id() then
        write_prd(). The same thread may enter it again.
        """
        return project_lock(self._path)

    # -- persistence -------------------------------------------------------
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

    @locked
    def _update_task(self, index: int, state: str) -> None:
        data = self._read()
        data["tasks"][index]["state"] = state
        self._save(data)

    # -- API ---------------------------------------------------------------
    @property
    def name(self) -> str:
        return self._read()["name"]

    @property
    def spec_state(self) -> str:
        return self._read()["spec_state"]

    @property
    def specification(self) -> str | None:
        try:
            return read_text(self._spec_path)
        except FileNotFoundError:
            return None

    @locked
    def create_specification(self, content: str) -> None:
        if not isinstance(content, str):
            raise TypeError("content must be a string")
        if self._spec_path.exists():
            raise SpecAlreadyExistsError(f"{self._spec_path} already exists")
        data = self._read()
        data["spec_state"] = SPEC_DRAFT
        validate(data)
        write_atomic(self._spec_path, content)
        self._save(data)

    @locked
    def approve_specification(self) -> None:
        # Check the file rather than spec_state, which may lag behind it
        # after an interrupted create_specification().
        if not self._spec_path.exists():
            raise ValueError("No specification to approve")
        data = self._read()
        data["spec_state"] = SPEC_APPROVED
        self._save(data)

    @locked
    def create_task(
        self, content: str, depends_on: list[int] | None = None, name: str | None = None
    ) -> Task:
        if not isinstance(content, str):
            raise TypeError("content must be a string")
        if name is not None and not isinstance(name, str):
            raise TypeError("name must be a string")
        data = self._read()
        depends = list(depends_on or [])
        index = len(data["tasks"])
        for d in depends:
            if isinstance(d, bool) or not isinstance(d, int):
                raise TypeError("depends_on must contain integers")
            if d == index:
                raise CyclicDependencyError("A task cannot depend on itself")
            if d < 0 or d > index:
                raise CyclicDependencyError(f"Unknown task index {d}")
        depends = sorted(set(depends))
        if name is None:
            first = next((l.strip() for l in content.splitlines() if l.strip()), "")
            name = first.lstrip("#").strip() or f"Task {index}"
        data["tasks"].append({"name": name, "state": "Todo", "depends_on": depends})
        validate(data)  # reject before the task file is written
        write_atomic(self._task_path(index), content)
        self._save(data)
        return Task(self, index)

    @property
    def tasks(self) -> list[Task]:
        return [Task(self, i) for i in range(len(self._read()["tasks"]))]

    @property
    def available_tasks(self) -> list[Task]:
        ts = self._read()["tasks"]
        return [
            Task(self, i)
            for i, t in enumerate(ts)
            if t["state"] != DONE and all(ts[d]["state"] == DONE for d in t["depends_on"])
        ]

    # -- document chain --------------------------------------------------------
    # Everything below reads and writes Markdown files only, never project.json.
    @locked
    def write(self, content: ProjectObject) -> Document | UserStory:
        """Save a PrdDoc, FunctionalDoc, TechnicalDoc, StoryDoc... in its file.

        A document is created or replaced, and becomes a draft. A story without
        an `id` is created; with one, it is replaced, provided that nobody is
        working on it and that it is not done. The `status` of the object is
        ignored: it only changes through approve(), start() and so on.
        """
        return write_object(self, content)

    @property
    def prd(self) -> ElementsDocument | None:
        return next(iter(documents.list_documents(self, PRD)), None)

    @locked
    def write_prd(
        self,
        needs: Elements | str,
        *,
        title: str | None = None,
        sections: Mapping[str, Content] | None = None,
    ) -> ElementsDocument:
        """Create or rewrite the whole PRD, which becomes a draft.

        `needs` is a dictionary from identifier to text, or a list of texts to
        number. `sections` maps the other headings to their content. A string
        is taken as the complete Markdown body instead.
        """
        return documents.write_prd(self, needs, title, sections)

    @property
    def functional_docs(self) -> list[FunctionalDocument]:
        return documents.list_documents(self, FUNCTIONAL)

    @locked
    def write_functional_doc(
        self,
        domain: str,
        prefix: str,
        rules: Elements | str,
        name: str | None = None,
        *,
        title: str | None = None,
        sections: Mapping[str, Content] | None = None,
    ) -> FunctionalDocument:
        """Create or rewrite a whole document of `domain`, which becomes a draft.

        `rules` is like the needs of write_prd(), but a new rule is a dictionary
        with its `text` and its `sources`. `name` is the document's name inside
        the domain's folder, for a domain split into several files.
        """
        return documents.write_functional_doc(self, domain, prefix, rules, name, title, sections)

    @property
    def technical_docs(self) -> list[Document]:
        return documents.list_documents(self, TECHNICAL)

    @locked
    def write_technical_doc(
        self, name: str, content: Content, *, title: str | None = None
    ) -> Document:
        """Create or rewrite a technical document, which becomes a draft.

        `content` is a dictionary from heading to content, a list of texts, or
        the complete Markdown body as a string.
        """
        return documents.write_technical_doc(self, name, content, title)

    @property
    @locked
    def needs(self) -> list[Need]:
        """All needs, obsolete ones included. Raises if the PRD is malformed."""
        prd = Snapshot(self._path).prd
        require_valid([prd] if prd else [])
        return prd.items if prd else []

    @property
    @locked
    def rules(self) -> list[Rule]:
        """All rules, obsolete ones included. Raises if a functional document is malformed."""
        files = Snapshot(self._path).functional
        require_valid(files)
        return [rule for parsed in files for rule in parsed.items]

    @locked
    def next_id(self, prefix: str) -> str:
        """The next identifier for "PRD", a domain prefix ("PROP") or its stories ("PROP-S")."""
        return next_identifier(prefix, Snapshot(self._path).used_ids)

    # -- document chain: user stories ----------------------------------------
    @property
    @locked
    def stories(self) -> list[UserStory]:
        """All stories, archived ones included. Raises if a story file is malformed."""
        return stories.list_stories(self)

    @property
    @locked
    def available_stories(self) -> list[UserStory]:
        """Stories to do whose dependencies are all done."""
        return stories.list_available_stories(self)

    @locked
    def story(self, identifier: str) -> UserStory:
        return stories.get_story(self, identifier)

    @locked
    def create_story(
        self,
        domain: str,
        title: str,
        body: Content,
        covers: Iterable[str] = (),
        *,
        removes: Iterable[str] = (),
        depends_on: Iterable[str] = (),
        touches: Iterable[str] = (),
        kind: str = FEATURE_STORY,
        criteria: Sequence[str] = (),
        notes: Content | None = None,
        out_of_scope: Content | None = None,
        uses: Iterable[str] = (),
    ) -> UserStory:
        """Create the next story of `domain`.

        `body` is the story itself, `criteria` the list of acceptance criteria,
        `notes` the technical notes and `out_of_scope` what it leaves to others.

        A technical story that belongs to no functional domain goes to the
        reserved domain "technique" and is numbered TECH-S01, TECH-S02...

        A story of the kind "asset" makes the assets of `covers`. It goes to the
        reserved domain "artistique" and is numbered ART-S01, ART-S02... Other
        stories cite in `uses` the assets that their code shows or plays.
        """
        return create_story(
            self, domain, title, body, covers, removes, depends_on, touches, kind,
            criteria, notes, out_of_scope, uses,
        )

    # -- document chain: control ---------------------------------------------
    @locked
    def check(self, stage: str = STAGE_ALL) -> list[CheckProblem]:
        """Every problem found, errors first. Never writes anything.

        `stage` limits the control to what must already exist: "prd",
        "functional" (PRD, functional and technical documents), "art" (the same
        with the art direction and the inventories) or "all".
        """
        return check(Snapshot(self._path), stage)

    @locked
    def matrix(self) -> dict:
        """Needs with their rules, rules and assets with their stories and coverage."""
        return build_matrix(Snapshot(self._path))

    @locked
    def write_matrix(self) -> dict:
        """Regenerate `matrice.json`, the indexes and, with an artistic branch, the manifest.

        Returns the matrix.
        """
        return write_matrix(Snapshot(self._path))

    @locked
    def impact(self, identifier: str) -> dict:
        """What depends on a need, a rule or an asset, directly or not.

        Returns the `documents` citing the need, the `rules` serving it and the
        `stories` concerned, including those that depend on these stories. With an artistic
        branch, also the `assets` serving it.
        """
        return impact(Snapshot(self._path), identifier)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Project) and other._path == self._path

    def __hash__(self) -> int:
        return hash(self._path)

    def __repr__(self) -> str:
        return f"Project({self._path.name!r})"


def _project_path(name: str) -> Path:
    if (
        not isinstance(name, str)
        or not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or "\0" in name
    ):
        raise ValueError(f"Invalid project name: {name!r}")
    return projects_root() / name


def get_project(name: str) -> Project:
    """An existing project; unlike create_or_get_project(), never creates one."""
    project = Project(_project_path(name))
    if not project._json_path.exists():
        raise ProjectNotFoundError(f"No project {name!r} in {projects_root()}")
    return project


def create_or_get_project(name: str) -> Project:
    path = _project_path(name)
    project = Project(path)
    if (path / "project.json").exists():
        project._read()  # validate now so a corrupt project fails here
        return project
    (path / "tasks").mkdir(parents=True, exist_ok=True)
    with project.lock():
        if project._json_path.exists():  # another thread or process was faster
            return project
        # A spec.md left over without project.json (interrupted creation, manual
        # deletion) is still a spec: don't claim it was never created.
        spec_state = SPEC_DRAFT if project._spec_path.exists() else SPEC_NOT_CREATED
        project._save({"name": name, "spec_state": spec_state, "tasks": []})
    return project
