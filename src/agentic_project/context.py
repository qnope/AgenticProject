"""The Markdown text given to the agent that develops a story."""
from __future__ import annotations

from .asset_context import asset_story_parts, removed_assets, section, used_assets
from .headers import ASSET_STORY
from .identifiers import ASSET, kind_of, prefix_of
from .layout import INDEX_FILE
from .snapshot import ParsedFile, Snapshot, require_valid


def story_context(story: ParsedFile, snapshot: Snapshot) -> str:
    """The story, its functional documents without obsolete elements, the technical ones."""
    require_valid(snapshot.functional + snapshot.technical)
    header = story.header
    covers, uses = header.get("covers", []), header.get("uses", [])
    removes = [i for i in header.get("removes", []) if kind_of(i) != ASSET]
    unused = [i for i in header.get("removes", []) if kind_of(i) == ASSET]
    is_asset_story = header["kind"] == ASSET_STORY
    facts = [f"- Kind: {header['kind']}"]
    for label, names in (
        ("Assets to make" if is_asset_story else "Rules to implement", covers),
        ("Rules to remove", removes),
        ("Assets to remove from the code", unused),
        ("Assets used", uses),
        ("Depends on", header.get("depends_on")),
        ("Technical documents concerned", header.get("touches")),
    ):
        if names:
            facts.append(f"- {label}: {', '.join(names)}")
    parts = [f"# {header['id']}: {header['title']}\n\n" + "\n".join(facts), story.body]
    if header.get("last_failure"):
        parts.append(f"## Previous failure\n\n{header['last_failure']}")
    if is_asset_story:
        return _join(parts + asset_story_parts(story, snapshot))
    if removes:
        # Obsolete rules are hidden from the documents below, so quote them here.
        quoted = [
            f"- **{r}**: " + snapshot.rules[r].text.replace("\n", "\n  ")
            for r in removes
            if r in snapshot.rules
        ]
        parts.append("## Obsolete rules whose code must be removed\n\n" + "\n".join(quoted))
    if unused:
        parts.append(removed_assets(snapshot, unused))
    if uses:
        parts.append(used_assets(snapshot, uses))

    prefix = prefix_of(header["id"])
    cited = {snapshot.rules[r].file for r in covers if r in snapshot.rules}
    functional = [d for d in snapshot.functional if d.header["prefix"] == prefix or d.file in cited]
    functional.sort(key=lambda d: (d.header["prefix"] != prefix, d.path.name != INDEX_FILE, d.file))
    parts += [section("Functional", d, _without_obsolete(d)) for d in functional]
    parts += [section("Technical", d, d.body) for d in snapshot.technical]
    return _join(parts)


def _join(parts: list[str]) -> str:
    return "\n\n".join(p.strip("\n") for p in parts if p.strip()) + "\n"


def _without_obsolete(document: ParsedFile) -> str:
    hidden = {
        number
        for item in document.items
        if not item.is_active
        for number in range(item.line, item.end_line + 1)
    }
    lines = document.body.split("\n")
    return "\n".join(l for n, l in enumerate(lines, document.body_line) if n not in hidden)
