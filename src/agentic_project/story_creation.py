"""Creation of user stories, once the documents they rely on are approved."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

from . import front_matter
from .approval import require_approved
from .composition import story_body
from .errors import UnknownIdentifierError, WorkflowError
from .headers import BACKLOG, FEATURE_STORY, TECHNICAL_STORY, TODO, header_faults
from .identifiers import next_identifier
from .layout import BACKLOG_DIR, TECHNICAL_DOMAIN, TECHNICAL_PREFIX, markdown_name
from .markdown import Content
from .snapshot import Snapshot, require_valid
from .storage import write_atomic
from .stories import UserStory, check_rules, story_files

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
) -> UserStory:
    links = {
        "covers": _unique(covers, "covers"),
        "removes": _unique(removes, "removes"),
        "depends_on": _unique(depends_on, "depends_on"),
        "touches": [markdown_name(t) for t in _unique(touches, "touches")],
    }
    body = story_body(body, criteria, notes)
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

    check_rules(snapshot, links["covers"], links["removes"])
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
