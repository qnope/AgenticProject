"""The Markdown text given to the agent that develops a story."""
from __future__ import annotations

from .identifiers import prefix_of
from .layout import INDEX_FILE
from .snapshot import ParsedFile, Snapshot, require_valid


def story_context(story: ParsedFile, snapshot: Snapshot) -> str:
    """The story, its functional documents without obsolete elements, the technical ones."""
    require_valid(snapshot.functional + snapshot.technical)
    header = story.header
    covers, removes = header.get("covers", []), header.get("removes", [])
    facts = [f"- Kind: {header['kind']}"]
    for label, key in (
        ("Rules to implement", "covers"),
        ("Rules to remove", "removes"),
        ("Depends on", "depends_on"),
        ("Technical documents concerned", "touches"),
    ):
        if header.get(key):
            facts.append(f"- {label}: {', '.join(header[key])}")
    parts = [f"# {header['id']}: {header['title']}\n\n" + "\n".join(facts), story.body]
    if header.get("last_failure"):
        parts.append(f"## Previous failure\n\n{header['last_failure']}")
    if removes:
        # Obsolete rules are hidden from the documents below, so quote them here.
        quoted = [
            f"- **{r}**: " + snapshot.rules[r].text.replace("\n", "\n  ")
            for r in removes
            if r in snapshot.rules
        ]
        parts.append("## Obsolete rules whose code must be removed\n\n" + "\n".join(quoted))

    prefix = prefix_of(header["id"])
    cited = {snapshot.rules[r].file for r in covers if r in snapshot.rules}
    functional = [d for d in snapshot.functional if d.header["prefix"] == prefix or d.file in cited]
    functional.sort(key=lambda d: (d.header["prefix"] != prefix, d.path.name != INDEX_FILE, d.file))
    parts += [_section("Functional", d, _without_obsolete(d)) for d in functional]
    parts += [_section("Technical", d, d.body) for d in snapshot.technical]
    return "\n\n".join(p.strip("\n") for p in parts if p.strip()) + "\n"


def _section(kind: str, document: ParsedFile, body: str) -> str:
    return f"---\n\n<!-- {kind} document: {document.file} -->\n\n" + body.strip("\n")


def _without_obsolete(document: ParsedFile) -> str:
    hidden = {
        number
        for item in document.items
        if not item.is_active
        for number in range(item.line, item.end_line + 1)
    }
    lines = document.body.split("\n")
    return "\n".join(l for n, l in enumerate(lines, document.body_line) if n not in hidden)
