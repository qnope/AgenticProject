"""User stories: their contents and their life cycle."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from . import assets
from .context import story_context
from .documents import Document, optional, section
from .errors import WorkflowError
from .headers import ASSET_STORY, DONE, FAILED, FEATURE_STORY, IN_PROGRESS, STORY, TODO
from .layout import ARCHIVE_DIR, BACKLOG_DIR, markdown_name
from .locking import locked
from .markdown import Content
from .workflow import check_links

if TYPE_CHECKING:
    from .snapshot import Snapshot


@dataclass(kw_only=True)
class StoryDoc(Document):
    """A user story."""

    KIND = STORY
    PATTERN = f"{BACKLOG_DIR}/**/*.md"
    HEADER = ("id", "title", "kind", "status", "covers", "removes", "depends_on", "touches", "uses")

    title: str = field()
    sentence: str = section("")  # "En tant que ..., je veux ..., pour ..."
    criteria: list[str] = section("Critères d'acceptation")  # each testable, error cases included
    notes: Content | None = optional("Notes techniques")  # data, functions, endpoints concerned
    out_of_scope: Content | None = optional("Hors périmètre")  # what is left to another story
    kind: str = FEATURE_STORY  # or "technical", or "asset"
    covers: list[str] = field(default_factory=list)  # rules implemented, or assets made
    removes: list[str] = field(default_factory=list)  # obsolete rules and assets to remove from the code
    depends_on: list[str] = field(default_factory=list)  # stories
    touches: list[str] = field(default_factory=list)  # technical documents concerned
    uses: list[str] = field(default_factory=list)  # assets that the code shows or plays
    # Needed to create the story. Read back from its folder, None once it is archived.
    domain: str | None = field(default=None, compare=False)
    id: str | None = None  # None: given when the project creates the story
    status: str = field(default=TODO, compare=False)

    @classmethod
    def from_markdown(cls, text: str, file: str = "(text)") -> StoryDoc:
        story = super().from_markdown(text, file)
        if isinstance(story.criteria, list):
            story.criteria = [re.sub(r"^\[[ xX]\] ", "", c) for c in story.criteria]
        return story

    def to_body(self) -> str:
        if not isinstance(self.criteria, (list, tuple)):
            return super().to_body()
        boxes = [f"[ ] {criterion}" for criterion in self.criteria]
        return Document.to_body(replace(self, criteria=boxes))

    def header(self) -> dict:
        header = super().header()
        if not self.uses:  # most projects have no assets
            del header["uses"]
        return header

    def _location(self) -> str:
        return f"{BACKLOG_DIR}/{self.domain}/{markdown_name(self.id)}"

    def _read_location(self) -> None:
        self.domain = None if self.is_archived else self.path.parent.name

    def _is_same_file(self, other: StoryDoc) -> bool:
        return other.id == self.id  # wherever it is now

    @property
    def is_done(self) -> bool:
        return self.status == DONE

    @property
    def is_archived(self) -> bool:
        return self.path is not None and self.path.parent.name == ARCHIVE_DIR

    @property
    def last_failure(self) -> str | None:
        """Reason given to the last `fail()`; forgotten once the story is done."""
        return self.recorded.get("last_failure")

    @locked
    def context(self) -> str:
        """Markdown for the developer agent: story, functional and technical documents."""
        return story_context(self, self._refresh())

    # -- life cycle ------------------------------------------------------------
    @locked
    def start(self) -> None:
        """todo -> in_progress, recording the version of the rules or assets concerned."""
        snapshot = self._leave(TODO)
        check_links(self, snapshot)
        if waiting := [d for d in self.depends_on if not snapshot.stories[d].is_done]:
            raise WorkflowError(f"{self.id} must wait for {', '.join(waiting)}")
        self._enter(IN_PROGRESS, started_rules=self._fingerprints(snapshot))

    @locked
    def fail(self, reason: str) -> None:
        """in_progress -> failed."""
        self._leave(IN_PROGRESS)
        self._enter(FAILED, started_rules=None, last_failure=reason)

    @locked
    def reset(self) -> None:
        """failed -> todo."""
        self._leave(FAILED)
        self._enter(TODO)

    @locked
    def mark_as_done(self) -> None:
        """in_progress -> done, for good. Refused if a rule or asset changed since `start()`.

        An asset story needs a pending delivery for each of its assets, which
        replaces the accepted files. Call this again after an interruption.
        """
        if self.kind == ASSET_STORY and self._refresh() and self.is_done:
            assets.clear_pending(self)
            return
        snapshot = self._leave(IN_PROGRESS)
        check_links(self, snapshot)
        started, current = self.recorded.get("started_rules", {}), self._fingerprints(snapshot)
        if changed := [i for i in self.covers if started.get(i) != current[i]]:
            raise WorkflowError(
                f"{self.id} cannot be done, changed since it was started: {', '.join(changed)}. "
                "Call fail(), reset() and start() to work on the current version"
            )
        if self.kind == ASSET_STORY:
            assets.accept(self, snapshot)
        self._enter(DONE, last_failure=None)
        if self.kind == ASSET_STORY:
            assets.clear_pending(self)

    @locked
    def archive(self) -> None:
        """Move the file of a done story to the archive, without changing its content."""
        self._leave(DONE)
        target = self._project.path / BACKLOG_DIR / ARCHIVE_DIR / markdown_name(self.id)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self.path, target)
        self.path, self.domain = target, None

    def _fingerprints(self, snapshot: Snapshot) -> dict[str, str]:
        covered = {**snapshot.rules, **snapshot.assets}
        return {i: covered[i].fingerprint for i in self.covers}

    def _leave(self, status: str) -> Snapshot:
        """Check that the story has this status now, whatever this object says."""
        snapshot = self._refresh()
        if self.status != status:
            raise WorkflowError(f"{self.id} is {self.status}, not {status}")
        return snapshot

    def _enter(self, status: str, **recorded) -> None:
        self.status = status
        merged = {**self.recorded, **recorded}
        self.recorded = {key: value for key, value in merged.items() if value is not None}
        self._save_header()
