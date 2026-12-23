"""Writing of user stories, once the documents they rely on are approved."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from . import front_matter
from .approval import require_approved, require_approved_direction
from .composition import story_body
from .errors import CyclicDependencyError, UnknownIdentifierError, WorkflowError
from .headers import (
    ASSET_STORY,
    BACKLOG,
    FAILED,
    FEATURE_STORY,
    IN_PROGRESS,
    STORY_KINDS,
    TECHNICAL_STORY,
    TODO,
    header_faults,
)
from .identifiers import ASSET_PREFIX, next_identifier
from .layout import ART_DOMAIN, BACKLOG_DIR, TECHNICAL_DOMAIN, TECHNICAL_PREFIX, markdown_name
from .markdown import Content
from .snapshot import ParsedFile, Snapshot, require_valid
from .storage import write_atomic
from .stories import UserStory, story_files
from .story_links import check_links, cited_assets

if TYPE_CHECKING:
    from .project import Project


def create_story(
    project: Project,
    domain: str,
    title: str,
    body: Content,
    covers: Iterable[str],
    removes: Iterable[str],
    depends_on: Iterable[str],
    touches: Iterable[str],
    kind: str,
    criteria: Sequence[str],
    notes: Content | None,
    out_of_scope: Content | None,
    uses: Iterable[str],
) -> UserStory:
    links = _links(covers, removes, depends_on, touches, uses)
    body = story_body(body, criteria, notes, out_of_scope)
    front_matter.check_body(body)
    snapshot = Snapshot(project.path)
    prefix = _check(snapshot, domain, kind, links)
    identifier = next_identifier(f"{prefix}-S", snapshot.used_ids)
    header = {"id": identifier, "title": title, "kind": kind, "status": TODO, **links}
    _write(project.path / BACKLOG_DIR / domain / markdown_name(identifier), header, body)
    return UserStory(project, identifier)


def rewrite_story(
    story: UserStory,
    title: str,
    body: str,
    covers: Iterable[str],
    removes: Iterable[str],
    depends_on: Iterable[str],
    touches: Iterable[str],
    kind: str,
    uses: Iterable[str],
) -> UserStory:
    """Replace a story nobody is working on; its status does not change."""
    parsed = story._parsed()
    status = parsed.header["status"]
    if status not in (TODO, FAILED):
        advice = "call fail() first" if status == IN_PROGRESS else "create a new story"
        raise WorkflowError(f"Cannot rewrite {story.id}: it is {status}, {advice}")
    links = _links(covers, removes, depends_on, touches, uses)
    front_matter.check_body(body)
    snapshot = Snapshot(story._project.path)
    _check(snapshot, story.domain, kind, links)
    _refuse_cycle(story_files(snapshot), story.id, links["depends_on"])
    header = {key: value for key, value in parsed.header.items() if key != "uses"}
    _write(parsed.path, {**header, "title": title, "kind": kind, **links}, body)
    return story


def _links(covers, removes, depends_on, touches, uses) -> dict[str, list[str]]:
    links = {
        "covers": _unique(covers, "covers"),
        "removes": _unique(removes, "removes"),
        "depends_on": _unique(depends_on, "depends_on"),
        "touches": [markdown_name(t) for t in _unique(touches, "touches")],
    }
    # Left out when empty: most projects have no assets.
    return {**links, "uses": used} if (used := _unique(uses, "uses")) else links


def _check(snapshot: Snapshot, domain: str, kind: str, links: dict[str, list[str]]) -> str:
    """Refuse a story with wrong links or unapproved documents; return its prefix."""
    if kind not in STORY_KINDS:
        raise ValueError(f"Invalid story kind: {kind!r}")
    rules = links["covers"] + links["removes"]
    if kind == FEATURE_STORY and not rules:
        raise ValueError("A feature story must cite at least one rule in covers or removes")
    if (kind == ASSET_STORY) != (domain == ART_DOMAIN):
        raise ValueError(f"Asset stories, and only them, belong to the domain {ART_DOMAIN!r}")
    require_valid(snapshot.functional)
    stories = story_files(snapshot)
    docs = [d for d in snapshot.functional if d.header["domain"] == domain]
    if kind == ASSET_STORY:
        prefix = ASSET_PREFIX
    elif docs:
        prefix = docs[0].header["prefix"]
    elif kind == TECHNICAL_STORY and domain == TECHNICAL_DOMAIN:
        prefix = TECHNICAL_PREFIX
    else:
        raise WorkflowError(f"Cannot write a story: no functional document for {domain!r}")

    check_links(snapshot, {"kind": kind, **links})
    if unknown := [d for d in links["depends_on"] if d not in stories]:
        raise UnknownIdentifierError(f"No such story: {', '.join(unknown)}")
    if not snapshot.technical:
        raise WorkflowError("Cannot write a story: the project has no technical document")
    # A cited rule may belong to another domain: its document counts too.
    cited = {snapshot.rules[r].file for r in rules if r in snapshot.rules}
    if kind == FEATURE_STORY:
        cited |= {d.file for d in docs}
    needed = [d for d in snapshot.functional if d.file in cited] + snapshot.technical
    if kind == ASSET_STORY:
        require_approved_direction(snapshot, "write an asset story")
    if assets := cited_assets(links):
        inventories = {snapshot.assets[a].file for a in assets}
        needed += [d for d in snapshot.inventories if d.file in inventories]
    require_approved(needed, snapshot, "write a story")
    return prefix


def _refuse_cycle(stories: dict[str, ParsedFile], identifier: str, depends_on: list[str]) -> None:
    seen: set[str] = set()
    waiting = list(depends_on)
    while waiting:
        current = waiting.pop()
        if current == identifier:
            raise CyclicDependencyError(f"{identifier} would depend on itself")
        if current in stories and current not in seen:
            seen.add(current)
            waiting += stories[current].header.get("depends_on", [])


def _write(path: Path, header: dict, body: str) -> None:
    if faults := header_faults(BACKLOG, header):
        raise ValueError("; ".join(message for _, _, message in faults))
    write_atomic(path, front_matter.render(header) + body)


def _unique(values: Iterable[str], what: str) -> list[str]:
    values = None if isinstance(values, str) else list(values)
    if values is None or not all(isinstance(v, str) for v in values):
        raise TypeError(f"{what} must be a list of strings")
    return list(dict.fromkeys(values))
