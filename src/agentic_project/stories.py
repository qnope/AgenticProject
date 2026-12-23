"""User stories: lookup, life cycle and archive."""
from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from . import acceptance, front_matter
from .context import story_context
from .errors import DocumentFormatError, UnknownIdentifierError, WorkflowError
from .headers import ASSET_STORY, BACKLOG, DONE, FAILED, IN_PROGRESS, TODO
from .identifiers import ASSET_PREFIX, STORY, kind_of, prefix_of, sort_key
from .layout import (
    ARCHIVE_DIR,
    ART_DOMAIN,
    BACKLOG_DIR,
    TECHNICAL_DOMAIN,
    TECHNICAL_PREFIX,
    markdown_name,
)
from .locking import locked
from .objects import StoryDoc
from .snapshot import ParsedFile, Snapshot, parse_file, require_valid
from .storage import read_text, write_atomic
from .story_links import check_links, covered_elements

if TYPE_CHECKING:
    from .project import Project


class UserStory:
    """A view on one story, found by its identifier wherever its file is."""

    def __init__(self, project: Project, identifier: str) -> None:
        self._project = project
        self._id = identifier

    # -- reading -----------------------------------------------------------
    @locked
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
    @locked
    def domain(self) -> str:
        """Known from the identifier's prefix, so that it survives archiving."""
        prefix = prefix_of(self._id)
        if prefix == TECHNICAL_PREFIX:
            return TECHNICAL_DOMAIN
        if prefix == ASSET_PREFIX:
            return ART_DOMAIN
        for doc in Snapshot(self._project.path).functional:
            if doc.header and doc.header["prefix"] == prefix:
                return doc.header["domain"]
        return self.path.parent.name

    @property
    def title(self) -> str:
        return self._get("title")

    @property
    def kind(self) -> str:
        """`feature`, `technical` or `asset`."""
        return self._get("kind")

    @property
    def status(self) -> str:
        """`todo`, `in_progress`, `failed` or `done`."""
        return self._get("status")

    @property
    def covers(self) -> list[str]:
        """Rules this story implements, or assets it makes."""
        return self._get("covers") or []

    @property
    def removes(self) -> list[str]:
        """Obsolete rules and assets that this story removes from the code."""
        return self._get("removes") or []

    @property
    def uses(self) -> list[str]:
        """Assets that the code of this story shows or plays."""
        return self._get("uses") or []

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
    @locked
    def content(self) -> StoryDoc:
        """The story as an object, to read it or to change it and `project.write()` it."""
        parsed = self._parsed()
        content = StoryDoc.from_markdown(read_text(parsed.path), parsed.file)
        content.domain = self.domain
        return content

    @property
    def is_done(self) -> bool:
        return self.status == DONE

    @property
    def is_archived(self) -> bool:
        return self.path.parent == self._archive_dir

    @property
    def _archive_dir(self) -> Path:
        return self._project.path / BACKLOG_DIR / ARCHIVE_DIR

    @locked
    def context(self) -> str:
        """Markdown for the developer agent: story, functional and technical documents."""
        return story_context(self._parsed(), Snapshot(self._project.path))

    # -- life cycle ----------------------------------------------------------
    @locked
    def start(self) -> None:
        """todo -> in_progress, recording the version of the rules or assets concerned."""
        parsed = self._require(TODO, "start")
        snapshot = Snapshot(self._project.path)
        stories = story_files(snapshot)
        waiting = [d for d in parsed.header.get("depends_on", ()) if not _is_done(stories.get(d))]
        if waiting:
            raise WorkflowError(f"Cannot start {self._id}: not done yet: {', '.join(waiting)}")
        check_links(snapshot, parsed.header)
        elements = covered_elements(snapshot, parsed.header)
        started = {i: elements[i].fingerprint for i in parsed.header.get("covers", [])}
        self._write(parsed, status=IN_PROGRESS, started_rules=started)

    @locked
    def fail(self, reason: str) -> None:
        """in_progress -> failed."""
        if not isinstance(reason, str):
            raise TypeError("reason must be a string")
        parsed = self._require(IN_PROGRESS, "fail")
        self._write(parsed, status=FAILED, last_failure=reason, started_rules=None)

    @locked
    def reset(self) -> None:
        """failed -> todo."""
        self._write(self._require(FAILED, "reset"), status=TODO)

    @locked
    def mark_as_done(self) -> None:
        """in_progress -> done, for good. Refused if a rule or asset changed since `start()`.

        An asset story needs a pending delivery for each of its assets, which
        replaces the accepted files. Call this again after an interruption.
        """
        root = self._project.path
        parsed = self._parsed()
        is_asset_story = parsed.header["kind"] == ASSET_STORY
        if is_asset_story and parsed.header["status"] == DONE and acceptance.leftovers(root, parsed):
            acceptance.clear(root, parsed)
            return
        parsed = self._require(IN_PROGRESS, "finish")
        snapshot = Snapshot(self._project.path)
        check_links(snapshot, parsed.header)
        elements = covered_elements(snapshot, parsed.header)
        covers = parsed.header.get("covers", [])
        started = parsed.header.get("started_rules", {})
        changed = [i for i in covers if started.get(i) != elements[i].fingerprint]
        if changed:
            raise WorkflowError(
                f"Cannot finish {self._id}: changed since it was started: {', '.join(changed)}. "
                "Call fail(), reset() and start() to work on the current version"
            )
        if is_asset_story:
            acceptance.install(snapshot, parsed)
        self._write(parsed, status=DONE, last_failure=None)
        if is_asset_story:
            acceptance.clear(root, parsed)

    @locked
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
