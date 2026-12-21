"""User stories: creation, life cycle and archive."""
from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from . import front_matter
from .approval import require_approved
from .context import story_context
from .errors import DocumentFormatError, UnknownIdentifierError, WorkflowError
from .headers import (
    BACKLOG,
    DONE,
    FAILED,
    FEATURE_STORY,
    IN_PROGRESS,
    TECHNICAL_STORY,
    TODO,
    header_faults,
)
from .identifiers import STORY, kind_of, next_identifier, prefix_of, sort_key
from .layout import (
    ARCHIVE_DIR,
    BACKLOG_DIR,
    TECHNICAL_DOMAIN,
    TECHNICAL_PREFIX,
    markdown_name,
)
from .snapshot import ParsedFile, Snapshot, parse_file, require_valid
from .storage import write_atomic

if TYPE_CHECKING:
    from .project import Project


class UserStory:
    """A view on one story, found by its identifier wherever its file is."""

    def __init__(self, project: Project, identifier: str) -> None:
        self._project = project
        self._id = identifier

    # -- reading -----------------------------------------------------------
    def _parsed(self) -> ParsedFile:
        root = self._project.path
        named = [p for p in (root / BACKLOG_DIR).rglob(f"{self._id}.md") if p.is_file()]
        if len(named) == 1:
            parsed = parse_file(root, named[0], BACKLOG)
            require_valid([parsed])
            if parsed.header["id"] == self._id:
                return parsed
        # The file was renamed, copied or deleted: look at every header.
        found = story_files(Snapshot(root)).get(self._id)
        if found is None:
            raise UnknownIdentifierError(f"No story {self._id}")
        return found

    def _get(self, key: str):
        return self._parsed().header.get(key)

    @property
    def id(self) -> str:
        return self._id

    @property
    def path(self) -> Path:
        return self._parsed().path

    @property
    def domain(self) -> str:
        """Known from the identifier's prefix, so that it survives archiving."""
        prefix = prefix_of(self._id)
        if prefix == TECHNICAL_PREFIX:
            return TECHNICAL_DOMAIN
        for doc in Snapshot(self._project.path).functional:
            if doc.header and doc.header["prefix"] == prefix:
                return doc.header["domain"]
        return self.path.parent.name

    @property
    def title(self) -> str:
        return self._get("title")

    @property
    def kind(self) -> str:
        """`feature` or `technical`."""
        return self._get("kind")

    @property
    def status(self) -> str:
        """`todo`, `in_progress`, `failed` or `done`."""
        return self._get("status")

    @property
    def covers(self) -> list[str]:
        """Rules this story implements."""
        return self._get("covers") or []

    @property
    def removes(self) -> list[str]:
        """Obsolete rules whose code this story removes."""
        return self._get("removes") or []

    @property
    def depends_on(self) -> list[str]:
        return self._get("depends_on") or []

    @property
    def touches(self) -> list[str]:
        """Technical documents concerned."""
        return self._get("touches") or []

    @property
    def last_failure(self) -> str | None:
        """Reason given to the last `fail()`; forgotten once the story is done."""
        return self._get("last_failure")

    @property
    def body(self) -> str:
        return self._parsed().body

    @property
    def is_done(self) -> bool:
        return self.status == DONE

    @property
    def is_archived(self) -> bool:
        return self.path.parent == self._archive_dir

    @property
    def _archive_dir(self) -> Path:
        return self._project.path / BACKLOG_DIR / ARCHIVE_DIR

    def context(self) -> str:
        """Markdown for the developer agent: story, functional and technical documents."""
        return story_context(self._parsed(), Snapshot(self._project.path))

    # -- life cycle ----------------------------------------------------------
    def start(self) -> None:
        """todo -> in_progress, recording the version of the rules being implemented."""
        parsed = self._require(TODO, "start")
        snapshot = Snapshot(self._project.path)
        require_valid(snapshot.functional)
        stories = story_files(snapshot)
        waiting = [d for d in parsed.header.get("depends_on", ()) if not _is_done(stories.get(d))]
        if waiting:
            raise WorkflowError(f"Cannot start {self._id}: not done yet: {', '.join(waiting)}")
        covers = parsed.header.get("covers", [])
        _check_rules(snapshot, covers, parsed.header.get("removes", []))
        rules = {rule: snapshot.rules[rule].fingerprint for rule in covers}
        self._write(parsed, status=IN_PROGRESS, started_rules=rules)

    def fail(self, reason: str) -> None:
        """in_progress -> failed."""
        if not isinstance(reason, str):
            raise TypeError("reason must be a string")
        parsed = self._require(IN_PROGRESS, "fail")
        self._write(parsed, status=FAILED, last_failure=reason, started_rules=None)

    def reset(self) -> None:
        """failed -> todo."""
        self._write(self._require(FAILED, "reset"), status=TODO)

    def mark_as_done(self) -> None:
        """in_progress -> done, for good. Refused if a rule has changed since `start()`."""
        parsed = self._require(IN_PROGRESS, "finish")
        snapshot = Snapshot(self._project.path)
        require_valid(snapshot.functional)
        covers = parsed.header.get("covers", [])
        _check_rules(snapshot, covers, parsed.header.get("removes", []))
        started = parsed.header.get("started_rules", {})
        changed = [r for r in covers if started.get(r) != snapshot.rules[r].fingerprint]
        if changed:
            raise WorkflowError(
                f"Cannot finish {self._id}: changed since it was started: {', '.join(changed)}. "
                "Call fail(), reset() and start() to work on the current version"
            )
        self._write(parsed, status=DONE, last_failure=None)

    def archive(self) -> None:
        """Move the file of a done story to the archive, without changing its content."""
        parsed = self._require(DONE, "archive")
        target = self._archive_dir / markdown_name(self._id)
        if parsed.path.parent == self._archive_dir:
            return
        if target.exists():
            raise WorkflowError(f"Cannot archive {self._id}: {target} already exists")
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(parsed.path, target)

    def _require(self, status: str, action: str) -> ParsedFile:
        parsed = self._parsed()
        current = parsed.header["status"]
        if current != status:
            raise WorkflowError(f"Cannot {action} {self._id}: it is {current}, not {status}")
        return parsed

    def _write(self, parsed: ParsedFile, **changes) -> None:
        header = {k: v for k, v in {**parsed.header, **changes}.items() if v is not None}
        write_atomic(parsed.path, front_matter.render(header) + parsed.body)

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, UserStory)
            and other._project == self._project
            and other._id == self._id
        )

    def __hash__(self) -> int:
        return hash((self._project, self._id))

    def __repr__(self) -> str:
        return f"UserStory({self._id!r})"


def _is_done(parsed: ParsedFile | None) -> bool:
    return parsed is not None and parsed.header["status"] == DONE


def story_files(snapshot: Snapshot) -> dict[str, ParsedFile]:
    """Story files by identifier. Raises if one is malformed or defined twice."""
    require_valid(snapshot.stories)
    if duplicates := list(snapshot.duplicates(snapshot.stories)):
        raise DocumentFormatError(duplicates)
    files = {f.header["id"]: f for f in snapshot.stories}
    return dict(sorted(files.items(), key=lambda entry: sort_key(entry[0])))


def list_stories(project: Project) -> list[UserStory]:
    return [UserStory(project, i) for i in story_files(Snapshot(project.path))]


def list_available_stories(project: Project) -> list[UserStory]:
    files = story_files(Snapshot(project.path))
    return [
        UserStory(project, i)
        for i, f in files.items()
        if f.header["status"] == TODO
        and all(_is_done(files.get(d)) for d in f.header.get("depends_on", ()))
    ]


def get_story(project: Project, identifier: str) -> UserStory:
    if kind_of(identifier) != STORY:
        raise UnknownIdentifierError(f"{identifier!r} is not a story identifier")
    story = UserStory(project, identifier)
    story._parsed()  # fail now if it does not exist
    return story


def create_story(
    project: Project,
    domain: str,
    title: str,
    body: str,
    covers: Iterable[str],
    removes: Iterable[str],
    depends_on: Iterable[str],
    touches: Iterable[str],
    kind: str,
) -> UserStory:
    links = {
        "covers": _unique(covers, "covers"),
        "removes": _unique(removes, "removes"),
        "depends_on": _unique(depends_on, "depends_on"),
        "touches": [markdown_name(t) for t in _unique(touches, "touches")],
    }
    front_matter.check_body(body)
    if kind not in (FEATURE_STORY, TECHNICAL_STORY):
        raise ValueError(f"Invalid story kind: {kind!r}")
    rules = links["covers"] + links["removes"]
    if kind == FEATURE_STORY and not rules:
        raise ValueError("A feature story must cite at least one rule in covers or removes")

    snapshot = Snapshot(project.path)
    require_valid(snapshot.functional)
    stories = story_files(snapshot)
    docs = [d for d in snapshot.functional if d.header["domain"] == domain]
    if docs:
        prefix = docs[0].header["prefix"]
    elif kind == TECHNICAL_STORY and domain == TECHNICAL_DOMAIN:
        prefix = TECHNICAL_PREFIX
    else:
        raise WorkflowError(f"Cannot create a story: no functional document for {domain!r}")

    _check_rules(snapshot, links["covers"], links["removes"])
    if unknown := [d for d in links["depends_on"] if d not in stories]:
        raise UnknownIdentifierError(f"No such story: {', '.join(unknown)}")
    if not snapshot.technical:
        raise WorkflowError("Cannot create a story: the project has no technical document")
    # A cited rule may belong to another domain: its document counts too.
    cited = {snapshot.rules[r].file for r in rules}
    if kind == FEATURE_STORY:
        cited |= {d.file for d in docs}
    needed = [d for d in snapshot.functional if d.file in cited] + snapshot.technical
    require_approved(needed, snapshot, "create a story")

    identifier = next_identifier(f"{prefix}-S", snapshot.used_ids)
    header = {"id": identifier, "title": title, "kind": kind, "status": TODO, **links}
    if faults := header_faults(BACKLOG, header):
        raise ValueError("; ".join(message for _, _, message in faults))
    path = project.path / BACKLOG_DIR / domain / markdown_name(identifier)
    write_atomic(path, front_matter.render(header) + body)
    return UserStory(project, identifier)


def _unique(values: Iterable[str], what: str) -> list[str]:
    values = None if isinstance(values, str) else list(values)
    if values is None or not all(isinstance(v, str) for v in values):
        raise TypeError(f"{what} must be a list of strings")
    return list(dict.fromkeys(values))


def _check_rules(snapshot: Snapshot, covers: list[str], removes: list[str]) -> None:
    """A story implements active rules and removes obsolete ones."""
    if unknown := [r for r in covers + removes if r not in snapshot.rules]:
        raise UnknownIdentifierError(f"No such rule: {', '.join(unknown)}")
    if obsolete := [r for r in covers if not snapshot.rules[r].is_active]:
        raise WorkflowError(f"Obsolete rules cannot be in covers: {', '.join(obsolete)}")
    if active := [r for r in removes if snapshot.rules[r].is_active]:
        raise WorkflowError(f"Active rules cannot be in removes: {', '.join(active)}")
