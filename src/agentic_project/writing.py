"""`Project.write()`: numbering, control and saving of a document or a story."""
from __future__ import annotations

import copy
from dataclasses import replace
from typing import TYPE_CHECKING

from .documents import Document, FunctionalDoc
from .elements import as_elements
from .errors import UnknownIdentifierError, WorkflowError
from .headers import ASSET_STORY, DRAFT, FAILED, TECHNICAL_STORY, TODO
from .identifiers import ASSET_PREFIX, TECHNICAL_PREFIX, next_identifier
from .layout import ART_DOMAIN, TECHNICAL_DOMAIN, markdown_name
from .snapshot import Snapshot
from .storage import write_atomic
from .stories import StoryDoc
from .workflow import check_links, check_sources, require_approved

if TYPE_CHECKING:
    from .project import Project


def write(project: Project, doc: Document) -> None:
    """Save `doc`, then make it hold what its file holds."""
    if not isinstance(doc, Document):
        raise TypeError(f"expected a document or a story, not {type(doc).__name__}")
    snapshot = Snapshot(project)
    new = copy.copy(doc)  # `doc` stays as it is if something is refused
    new._project = project
    if isinstance(new, StoryDoc):
        _prepare_story(new, snapshot)
        check_links(new, snapshot)
    else:
        _prepare_document(new, snapshot)
        check_sources(new, snapshot)
    require_approved(new, snapshot)
    text = new.to_markdown()
    path = new.path or project.path / new._location()
    write_atomic(path, text)
    vars(doc).update(vars(type(doc).read(project, path)))


# -- documents -----------------------------------------------------------------
def _prepare_document(doc: Document, snapshot: Snapshot) -> None:
    doc.status, doc.recorded = DRAFT, {}
    path = doc.path or snapshot.root / doc._location()
    same_kind = snapshot.read(type(doc))
    former = next((d for d in same_kind if d.path == path), None)
    others = [d for d in same_kind if d.path != path]
    if isinstance(doc, FunctionalDoc):
        _check_prefix(doc, others)
    if doc.ELEMENTS:
        _number(doc, snapshot)
        kept = {e.id for d in (doc, *others) for e in d.elements}
        if former and (lost := [e.id for e in former.elements if e.id not in kept]):
            raise WorkflowError(
                f"The new content of {former.file} drops {', '.join(lost)}: "
                "keep every element, `obsolete` if it is abandoned"
            )


def _number(doc: Document, snapshot: Snapshot) -> None:
    """Give the next free identifiers to the new elements."""
    elements = [replace(e) for e in as_elements(doc.elements)]
    used = snapshot.used_ids | {e.id for e in elements if e.id}
    for element in elements:
        if element.id is None:
            element.id = next_identifier(getattr(doc, "prefix", doc.PREFIX), used)
            used.add(element.id)
    ids = [e.id for e in elements]
    if twice := {i for i in ids if ids.count(i) > 1}:
        raise ValueError(f"given twice: {', '.join(sorted(twice))}")
    setattr(doc, doc.ELEMENTS, elements)


def _check_prefix(doc: FunctionalDoc, others: list[FunctionalDoc]) -> None:
    for other in others:
        if (other.domain == doc.domain) != (other.prefix == doc.prefix):
            raise ValueError(
                f"A domain has one prefix of its own, but {other.file} pairs "
                f"{other.domain!r} with {other.prefix!r}"
            )


# -- stories -------------------------------------------------------------------
def _prepare_story(story: StoryDoc, snapshot: Snapshot) -> None:
    texts = [story.sentence or "", *(story.criteria or [""])]
    if not all(text.strip() for text in texts):
        raise ValueError("a story needs a sentence and at least one acceptance criterion")
    for key in ("covers", "removes", "depends_on", "touches", "uses"):
        if isinstance(getattr(story, key), str):
            raise TypeError(f"{key} must be a list")
        setattr(story, key, list(dict.fromkeys(getattr(story, key))))
    story.touches = [markdown_name(name) for name in story.touches]
    if story.id is None:
        story.id = next_identifier(f"{_story_prefix(story, snapshot)}-S", snapshot.used_ids)
        story.status, story.recorded, story.path = TODO, {}, None
        return
    former = snapshot.stories.get(story.id)
    if former is None:
        raise UnknownIdentifierError(f"No story {story.id}: leave out `id` to create one")
    if former.status not in (TODO, FAILED):
        raise WorkflowError(f"{story.id} is {former.status}: only {TODO} and {FAILED} stories change")
    story.status, story.recorded, story.path = former.status, former.recorded, former.path
    if story.id in snapshot.dependencies(story.depends_on):
        raise WorkflowError(f"{story.id} would depend on itself")


def _story_prefix(story: StoryDoc, snapshot: Snapshot) -> str:
    if story.kind == ASSET_STORY:
        story.domain = story.domain or ART_DOMAIN
    if (story.kind == ASSET_STORY) != (story.domain == ART_DOMAIN):
        raise ValueError(f"Asset stories, and only them, belong to the domain {ART_DOMAIN!r}")
    if story.kind == ASSET_STORY:
        return ASSET_PREFIX
    if story.kind == TECHNICAL_STORY and story.domain == TECHNICAL_DOMAIN:
        return TECHNICAL_PREFIX
    for document in snapshot.functional:
        if document.domain == story.domain:
            return document.prefix
    raise WorkflowError(f"No functional document for the domain {story.domain!r}")
