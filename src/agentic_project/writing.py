"""Saving of the objects of `objects.py` in a project."""
from __future__ import annotations

from typing import TYPE_CHECKING, Union

from .art_documents import write_art_object
from .art_objects import ArtDirectionDoc, AssetDoc
from .composition import default_title
from .documents import (
    Document,
    element_reader,
    write_functional_doc,
    write_prd,
    write_technical_doc,
)
from .headers import is_functional_prefix
from .identifiers import NEED, NEED_PREFIX, RULE
from .layout import check_functional_domain
from .objects import FunctionalDoc, PrdDoc, StoryDoc, TechnicalDoc
from .snapshot import Snapshot
from .stories import UserStory, get_story
from .story_writing import create_story, rewrite_story

if TYPE_CHECKING:
    from .project import Project

ProjectObject = Union[PrdDoc, FunctionalDoc, TechnicalDoc, StoryDoc, ArtDirectionDoc, AssetDoc]


def write_object(project: Project, content: ProjectObject) -> Document | UserStory:
    if isinstance(content, StoryDoc):
        return _write_story(project, content)
    if isinstance(content, (ArtDirectionDoc, AssetDoc)):
        return write_art_object(project, content)
    if isinstance(content, TechnicalDoc):
        if not any(getattr(content, name) is not None for name in content.HEADINGS):
            raise ValueError("a technical document needs at least one section")
        return write_technical_doc(project, content.name, content.to_body(), None)
    if isinstance(content, PrdDoc):
        _require(content, ("problem", "users", "out_of_scope", "constraints", "success_criteria"))
        reader = element_reader(Snapshot(project.path), NEED, NEED_PREFIX)
        body = content.to_body(reader, default_title(project.path.name))
        return write_prd(project, body, None, None)
    if isinstance(content, FunctionalDoc):
        check_functional_domain(content.domain)
        _require(content, ("context", "journey", "error_cases", "out_of_scope"))
        if not is_functional_prefix(content.prefix):
            raise ValueError(f"Invalid or reserved prefix: {content.prefix!r}")
        reader = element_reader(Snapshot(project.path), RULE, content.prefix)
        body = content.to_body(reader)
        return write_functional_doc(
            project, content.domain, content.prefix, body, content.name, None, None
        )
    raise TypeError(f"cannot write a {type(content).__name__} in a project")


def _write_story(project: Project, content: StoryDoc) -> UserStory:
    _require(content, ("notes",))
    if not isinstance(content.sentence, str) or not content.sentence.strip():
        raise ValueError("StoryDoc.sentence is empty")
    if not content.criteria:
        raise ValueError("StoryDoc.criteria is empty: a story needs an acceptance criterion")
    links = (content.covers, content.removes, content.depends_on, content.touches, content.kind)
    if content.id is None:
        if content.domain is None:
            raise ValueError("StoryDoc.domain is needed to create a story")
        return create_story(
            project, content.domain, content.title, content.to_body(), *links, (), None, None,
            content.uses,
        )
    story = get_story(project, content.id)
    if content.domain not in (None, story.domain):
        raise ValueError(f"{content.id} belongs to {story.domain!r}, not to {content.domain!r}")
    return rewrite_story(story, content.title, content.to_body(), *links, content.uses)


def _require(content: ProjectObject, names: tuple[str, ...]) -> None:
    missing = [name for name in names if getattr(content, name) is None]
    if missing:
        raise ValueError(
            f"{type(content).__name__} has no {', '.join(missing)}: "
            "give [] when there is nothing to say"
        )
