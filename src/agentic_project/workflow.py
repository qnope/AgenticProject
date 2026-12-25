"""Order imposed on the documents and stories: which links and approvals each one needs."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .elements import ACTIVE, OBSOLETE, Element, fingerprint
from .errors import UnknownIdentifierError, WorkflowError
from .headers import (
    APPROVED,
    ART_DIRECTION,
    ASSET_STORY,
    ASSETS,
    FEATURE_STORY,
    FUNCTIONAL,
    PRD,
    STORY,
)
from .identifiers import prefix_of

if TYPE_CHECKING:
    from .documents import Document
    from .snapshot import Snapshot
    from .stories import StoryDoc


# -- approval ------------------------------------------------------------------
def approval(doc: Document, snapshot: Snapshot) -> dict:
    """What an approval of `doc` relies on now: the fingerprints to record in its header."""
    cited = sorted({s for element in doc.elements for s in element.sources})

    def fingerprints(elements: dict[str, Element]) -> dict[str, str]:
        return {i: elements[i].fingerprint for i in cited if i in elements}

    recorded: dict = {"approved_body": fingerprint(doc.body)}
    if doc.KIND in (FUNCTIONAL, ASSETS):
        recorded["approved_needs"] = fingerprints(snapshot.needs)
    if doc.KIND == ASSETS:
        recorded["approved_rules"] = fingerprints(snapshot.rules)
    if doc.KIND == ART_DIRECTION:
        recorded["approved_references"] = snapshot.references
    return recorded


def is_approved(doc: Document, snapshot: Snapshot) -> bool:
    """Whether `doc` is approved and nothing it relies on has changed since."""
    return doc.status == APPROVED and doc.recorded == approval(doc, snapshot)


def require_approved(doc: Document, snapshot: Snapshot) -> None:
    """Refuse to write or approve `doc` before the documents it relies on are approved."""
    waiting = [d.file for d in _upstream(doc, snapshot) if not is_approved(d, snapshot)]
    if waiting:
        raise WorkflowError(
            f"{doc.name_in_messages} needs documents that are not approved, "
            f"or changed since their approval: {', '.join(waiting)}"
        )


def _upstream(doc: Document, snapshot: Snapshot) -> list[Document]:
    if doc.KIND == PRD:
        return []
    if doc.KIND == STORY:
        return _upstream_of_story(doc, snapshot)
    if snapshot.prd is None:
        raise WorkflowError(f"{doc.name_in_messages} needs a PRD")
    if doc.KIND != ASSETS:
        return [snapshot.prd]
    cited = snapshot.defining(s for asset in doc.elements for s in asset.sources)
    return [snapshot.prd, _direction(doc, snapshot), *(d for d in cited if d.KIND == FUNCTIONAL)]


def _upstream_of_story(story: StoryDoc, snapshot: Snapshot) -> list[Document]:
    if not snapshot.technical:
        raise WorkflowError(f"{story.name_in_messages} needs a technical document")
    needed = snapshot.technical + snapshot.defining(story.covers + story.removes + story.uses)
    if story.kind == ASSET_STORY:
        needed.append(_direction(story, snapshot))
    if story.kind == FEATURE_STORY:
        prefix = prefix_of(story.id)
        needed += [d for d in snapshot.functional if d.prefix == prefix and d not in needed]
    return needed


def _direction(doc: Document, snapshot: Snapshot) -> Document:
    if snapshot.direction is None:
        raise WorkflowError(f"{doc.name_in_messages} needs an art direction")
    return snapshot.direction


# -- links ---------------------------------------------------------------------
def check_sources(doc: Document, snapshot: Snapshot) -> None:
    """The rules must serve existing needs, the assets existing needs and rules."""
    if doc.KIND not in (FUNCTIONAL, ASSETS):
        return
    known = snapshot.needs if doc.KIND == FUNCTIONAL else {**snapshot.needs, **snapshot.rules}
    for element in doc.elements:
        if not element.sources:
            raise ValueError(f"{element.id} needs `sources`, the elements that it serves")
        _require_known(element.id, element.sources, known)


def check_links(story: StoryDoc, snapshot: Snapshot) -> None:
    """A story covers and uses active elements, and removes obsolete ones."""
    if story.kind == ASSET_STORY:
        if not story.covers or story.removes or story.uses:
            raise ValueError("an asset story cites assets in `covers`, and nothing in `removes` or `uses`")
    elif story.kind == FEATURE_STORY and not story.covers and not story.removes:
        raise ValueError("a feature story must cite at least one rule in `covers` or `removes`")
    rules, assets = snapshot.rules, snapshot.assets
    for key, known, status in (
        ("covers", assets if story.kind == ASSET_STORY else rules, ACTIVE),
        ("removes", {**rules, **assets}, OBSOLETE),
        ("uses", assets, ACTIVE),
    ):
        cited = getattr(story, key)
        _require_known(f"`{key}`", cited, known)
        if wrong := [i for i in cited if known[i].status != status]:
            raise WorkflowError(f"`{key}` accepts only {status} elements, unlike {', '.join(wrong)}")
    _require_known("`depends_on`", story.depends_on, snapshot.stories)


def _require_known(owner: str, cited: list[str], known: dict) -> None:
    if unknown := [i for i in cited if i not in known]:
        raise UnknownIdentifierError(
            f"{owner} cites what does not exist, or is of the wrong kind: {', '.join(unknown)}"
        )
