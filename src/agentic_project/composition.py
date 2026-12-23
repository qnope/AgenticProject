"""Bodies of documents and stories, generated from Python values."""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from . import markdown
from .elements import ElementReader, Elements
from .errors import DocumentFormatError
from .identifiers import ASSET, NEED, RULE
from .items import Need, definition, parse_items, signature
from .layout import ASSET_HEADINGS, FUNCTIONAL_HEADINGS, PRD_HEADINGS, STORY_HEADINGS
from .markdown import Content
from .snapshot import ParsedFile

# Template of the documents that define each kind of element, and its own section
_TEMPLATES = {
    NEED: (PRD_HEADINGS, "needs"),
    RULE: (FUNCTIONAL_HEADINGS, "rules"),
    ASSET: (ASSET_HEADINGS, "assets"),
}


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
) -> str:
    """A PRD, a functional document or an inventory.

    The elements come where the document's template puts them: before the first
    section that the template places after them.
    """
    if not isinstance(sections, Mapping):
        raise TypeError("sections must be a dictionary from heading to content")
    own = _elements_heading(reader.kind)
    template = list(_TEMPLATES[reader.kind][0].values())
    later = template[template.index(own) + 1 :]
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
    _verify(body, reader, [signature(e) for e in reader.elements])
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
        signature(changed.get(i.id, i)) for i in parsed.items
    ]
    _verify(body, reader, expected + [signature(e) for e in added])
    return body


def story_body(
    body: Content,
    criteria: Sequence[str],
    notes: Content | None,
    out_of_scope: Content | None,
    others: Mapping[str, Content] | None = None,
) -> str:
    if isinstance(criteria, str) or not isinstance(criteria, Sequence):
        raise TypeError("criteria must be a list of texts")
    text = markdown.render(body)
    if not criteria and notes is None and out_of_scope is None and not others:
        return text
    checklist = "\n".join(markdown.list_item(c, markdown.CHECKBOX) for c in criteria)
    sections = {
        STORY_HEADINGS["criteria"]: checklist or None,
        STORY_HEADINGS["notes"]: notes,
        STORY_HEADINGS["out_of_scope"]: out_of_scope,
        **(others or {}),
    }
    given = {heading: content for heading, content in sections.items() if content is not None}
    return markdown.join([text, markdown.render(given)])


def _elements_heading(kind: str) -> str:
    headings, field = _TEMPLATES[kind]
    return headings[field]


def _definitions(elements: list[Need]) -> list[str]:
    return [line for e in elements for line in definition(e).split("\n")]


def _with_first_elements(lines: list[str], added: list[Need], heading: str) -> list[str]:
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
