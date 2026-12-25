"""The Markdown text given to the agent that works on a story."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from . import assets
from .documents import Document
from .elements import Element
from .headers import ASSET_STORY
from .identifiers import ASSET, kind_of, prefix_of
from .layout import ASSETS_DIR, INDEX_FILE, MANIFEST_FILE, markdown_name

if TYPE_CHECKING:
    from .snapshot import Snapshot
    from .stories import StoryDoc

_USES = f"""Ask the manifest, `{ASSETS_DIR}/{MANIFEST_FILE}`, for the files of these identifiers. Never write
the name of an asset file in the code: the manifest gives the path of each variant, a placeholder
until the final file is accepted.

"""


def story_context(story: StoryDoc, snapshot: Snapshot) -> str:
    """The story, then what its kind needs to know."""
    is_asset_story = story.kind == ASSET_STORY
    facts = {
        "Kind": [story.kind],
        "Assets to make" if is_asset_story else "Rules to implement": story.covers,
        "Rules to remove": [i for i in story.removes if kind_of(i) != ASSET],
        "Assets to remove from the code": [i for i in story.removes if kind_of(i) == ASSET],
        "Assets used": story.uses,
        "Depends on": story.depends_on,
        "Technical documents concerned": story.touches,
    }
    listed = "\n".join(f"- {label}: {', '.join(names)}" for label, names in facts.items() if names)
    parts = [f"# {story.id}: {story.title}\n\n{listed}", story.body]
    if story.last_failure:
        parts.append(f"## Previous failure\n\n{story.last_failure}")
    parts += _for_assets(story, snapshot) if is_asset_story else _for_code(story, snapshot)
    return "\n\n".join(p.strip("\n") for p in parts if p and p.strip()) + "\n"


def _for_code(story: StoryDoc, snapshot: Snapshot) -> list[str]:
    """What the story removes and uses, its functional documents, the technical ones."""
    removed_rules = _definitions(snapshot.rules, story.removes)
    removed_assets = _definitions(snapshot.assets, story.removes)
    used = _definitions(snapshot.assets, story.uses)
    prefix = prefix_of(story.id)
    cited = [d for d in snapshot.defining(story.covers) if d in snapshot.functional]
    own = [d for d in snapshot.functional if d.prefix == prefix]
    own.sort(key=lambda d: d.path.name != INDEX_FILE)  # the common context of the domain first
    return [
        # Obsolete rules are hidden from the documents below, so quote them here.
        removed_rules and f"## Obsolete rules whose code must be removed\n\n{removed_rules}",
        removed_assets and f"## Obsolete assets that the code must no longer use\n\n{removed_assets}",
        used and f"## Assets used\n\n{_USES}{used}",
        *(_quote("Functional", d) for d in own + [d for d in cited if d not in own]),
        *(_quote("Technical", d) for d in snapshot.technical),
    ]


def _for_assets(story: StoryDoc, snapshot: Snapshot) -> list[str]:
    """The art direction, and only what these assets rely on."""
    sources = dict.fromkeys(s for i in story.covers for s in snapshot.assets[i].sources)
    served = _definitions({**snapshot.needs, **snapshot.rules}, sources)
    pending = "\n".join(
        f"- {i}: {path.absolute()}"
        for i in story.covers
        for path in assets.asset_files(assets.pending_folder(snapshot.root, i)).values()
    )
    references = "\n".join(f"- {path.absolute()}" for path in snapshot.reference_paths)
    touched = {markdown_name(name) for name in story.touches}
    return [
        f"## Assets to make\n\n{_definitions(snapshot.assets, story.covers)}",
        pending and story.last_failure and f"## Files delivered before the failure\n\n{pending}",
        served and f"## Rules and needs served\n\n{served}",
        references and f"## Reference files\n\n{references}",
        _quote("Art direction", snapshot.direction) if snapshot.direction else "",
        *(_quote("Technical", d) for d in snapshot.technical if d.path.name in touched),
    ]


def _quote(kind: str, document: Document) -> str:
    """The text of a document, without its obsolete elements."""
    body = document.body
    if any(not e.is_active for e in document.elements):
        active = [e for e in document.elements if e.is_active]
        body = replace(document, **{document.ELEMENTS: active}).to_body()
    return f"---\n\n<!-- {kind} document: {document.file} -->\n\n" + body.strip("\n")


def _definitions(elements: Mapping[str, Element], identifiers: Iterable[str]) -> str:
    return "\n".join(elements[i].to_markdown() for i in identifiers if i in elements)
