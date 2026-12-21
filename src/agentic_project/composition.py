"""Bodies of documents and stories, generated from Python values."""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from . import markdown
from .elements import Element, ElementReader, Elements, signature
from .errors import DocumentFormatError
from .identifiers import NEED
from .items import parse_items
from .layout import CRITERIA_HEADING, NEEDS_HEADING, NOTES_HEADING, RULES_HEADING
from .markdown import Content
from .snapshot import ParsedFile


def default_title(name: str) -> str:
    words = name.replace("-", " ").replace("_", " ").strip() or name
    return words[0].upper() + words[1:]


def document_body(title: str, content: Content) -> str:
    return markdown.join([markdown.heading(title, 1), markdown.render(content)])


def elements_body(
    reader: ElementReader,
    elements: Elements,
    title: str,
    sections: Mapping[str, Content],
    later: Collection[str],
) -> str:
    """A PRD or a functional document.

    The elements come before the first section whose heading is in `later`,
    which is where the document's template puts them.
    """
    if not isinstance(sections, Mapping):
        raise TypeError("sections must be a dictionary from heading to content")
    own = _elements_heading(reader.kind)
    if own in sections:
        raise ValueError(f"the section {own!r} is generated from the {reader.kind}s")
    headings = list(sections)
    split = next((i for i, h in enumerate(headings) if h in later), len(headings))

    def render(names: list[str]) -> str:
        return markdown.render({name: sections[name] for name in names})

    body = markdown.join(
        [
            markdown.heading(title, 1),
            render(headings[:split]),
            markdown.heading(own, 2),
            reader.render(elements, 3),
            render(headings[split:]),
        ]
    )
    _verify(body, reader, [e.signature for e in reader.elements])
    return body


def updated_body(parsed: ParsedFile, reader: ElementReader, elements: Elements) -> str:
    """The body of `parsed` with some elements replaced or added, the rest untouched."""
    reader.read(elements)
    current = {item.id: item for item in parsed.items}
    lines = parsed.body.split("\n")
    changed = {e.id: e for e in reader.elements if e.id in current}
    added = [e for e in reader.elements if e.id not in current]
    if current:
        after_last = max(i.end_line for i in parsed.items) - parsed.body_line + 1
        lines[after_last:after_last] = _definitions(added)
    elif added:
        lines = _with_first_elements(lines, added, _elements_heading(reader.kind))
    for item in sorted(parsed.items, key=lambda i: i.line, reverse=True):
        if item.id in changed:
            first = item.line - parsed.body_line
            last = item.end_line - parsed.body_line
            lines[first : last + 1] = _definitions([changed[item.id]])
    body = "\n".join(lines)
    expected = [
        changed[i.id].signature if i.id in changed else signature(i) for i in parsed.items
    ]
    _verify(body, reader, expected + [e.signature for e in added])
    return body


def story_body(body: Content, criteria: Sequence[str], notes: Content | None) -> str:
    if isinstance(criteria, str) or not isinstance(criteria, Sequence):
        raise TypeError("criteria must be a list of texts")
    text = markdown.render(body)
    if not criteria and notes is None:
        return text
    blocks = [text]
    if criteria:
        blocks.append(markdown.heading(CRITERIA_HEADING, 2))
        blocks.append("\n".join(markdown.list_item(c, markdown.CHECKBOX) for c in criteria))
    if notes is not None:
        blocks += [markdown.heading(NOTES_HEADING, 2), markdown.render(notes, 3)]
    return markdown.join(blocks)


def _elements_heading(kind: str) -> str:
    return NEEDS_HEADING if kind == NEED else RULES_HEADING


def _definitions(elements: list[Element]) -> list[str]:
    return [line for e in elements for line in e.markdown.split("\n")]


def _with_first_elements(lines: list[str], added: list[Element], heading: str) -> list[str]:
    """Add elements to a document that has none, under their usual heading."""
    title = markdown.heading(heading, 2)
    stripped = [line.rstrip() for line in lines]
    if title in stripped:
        where = stripped.index(title) + 1
        return [*lines[:where], "", *_definitions(added), *lines[where:]]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    before = [*lines, ""] if lines else []
    return [*before, title, "", *_definitions(added), ""]


def _verify(body: str, reader: ElementReader, expected: list[tuple]) -> None:
    """The file must define the given elements and nothing else.

    A text can break the document around it, with a code block left open or a
    line that is itself a definition.
    """
    found = parse_items(body, reader.kind, "(generated)", prefix=reader.prefix)
    if found.problems:
        raise DocumentFormatError(found.problems)
    written = [signature(i) for i in found.items]
    if sorted(written) != sorted(expected):
        extra = [s[0] for s in written if s not in expected]
        lost = [s[0] for s in expected if s not in written]
        raise ValueError(
            f"a text changes the definitions of the document, near {', '.join(lost or extra)}"
        )
