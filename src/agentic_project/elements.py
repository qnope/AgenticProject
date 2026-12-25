"""Needs, rules and assets: the `- **ID** [status] (sources): text` lines of a document."""
from __future__ import annotations

import hashlib
import re
import textwrap
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Union

from . import markdown
from .errors import ERROR, CheckProblem, DocumentFormatError
from .identifiers import ASSET, IDENTIFIER, NEED, NEED_PREFIX, RULE, kind_of
from .specification import KEYS, read_specification, spec_lines

ACTIVE = "active"
OBSOLETE = "obsolete"

_SYNTAX = {
    NEED: "- **PRD-NN** [active|obsolete]: text",
    RULE: "- **PREFIX-NN** [active|obsolete] (PRD-NN, ...): text",
    ASSET: "- **ART-NN** [active|obsolete] (PREFIX-NN, PRD-NN, ...): text",
}
_DEFINITION = re.compile(
    rf"-\s+\*\*(?P<id>{IDENTIFIER})\*\*\s*\[\s*(?P<status>\w*)\s*\]\s*"
    r"(?:\((?P<sources>[^)]*)\))?\s*:(?P<text>.*)"
)
_SPEC_LINE = re.compile(r"\s*(?P<bullet>[-*+]\s+)?(?P<key>[\w -]+?)\s*:(?:\s+(?P<value>.*))?")


@dataclass
class Element:
    """A need of the PRD, a rule of a functional document or an asset of an inventory."""

    text: str
    id: str | None = None  # None: numbered when the project writes it
    status: str = ACTIVE
    sources: list[str] = field(default_factory=list)  # needs served by a rule, needs and rules by an asset
    spec: dict[str, object] = field(default_factory=dict)  # of an asset, see specification.py
    group: str = ""  # the heading above it in the document
    file: str | None = field(default=None, compare=False)  # where it was read, if it was
    line: int | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        self.sources = list(dict.fromkeys(self.sources))
        if self.spec:
            self.spec = read_specification(self.spec)

    @property
    def is_active(self) -> bool:
        return self.status == ACTIVE

    @property
    def fingerprint(self) -> str:
        """Short hash of the text, whitespace normalized, and of the specification."""
        text = " ".join(self.text.split())
        if self.spec:
            spec = read_specification(self.spec)
            if "variants" in spec:  # their order does not count
                spec["variants"] = sorted(spec["variants"])
            text += "\n" + "\n".join(spec_lines(spec))
        return fingerprint(text)

    def to_markdown(self) -> str:
        """The definition of this element, as a list item without final newline."""
        if self.id is None:
            raise ValueError("this element has no identifier yet: project.write() gives it one")
        sources = f" ({', '.join(self.sources)})" if self.sources else ""
        lines = [self.text.strip(), *spec_lines(self.spec)]
        return markdown.list_item(f"**{self.id}** [{self.status}]{sources}: " + "\n".join(lines))

    @classmethod
    def from_markdown(cls, text: str) -> Element:
        """Read one definition. Raises DocumentFormatError if it is malformed."""
        match = _DEFINITION.match(text)
        elements, rest = read_elements(text, kind_of(match["id"]) if match else RULE)
        if len(elements) != 1 or rest.strip():
            raise ValueError("expected the definition of one element and nothing else")
        return elements[0]


Elements = Union[list, Mapping]


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def as_elements(values: Elements, group: str = "") -> list[Element]:
    """Elements from a list or a dictionary.

    Each one is an Element, a text, or a dictionary of the fields of Element. A
    key is the identifier of an element, or a heading that groups several.
    """
    if isinstance(values, Mapping):
        result = []
        for key, value in values.items():
            found = as_elements([value] if kind_of(key) else value, group if kind_of(key) else key)
            if kind_of(key):
                found[0].id = key
            result += found
        return result
    if not isinstance(values, (list, tuple)):
        raise TypeError(f"expected a list or a dictionary of elements, not {values!r}")
    result = []
    for value in values:
        if isinstance(value, Mapping):
            value = Element(**value)
        elif isinstance(value, str):
            value = Element(value)
        elif not isinstance(value, Element):
            raise TypeError(f"expected an element, a text or a dictionary, not {value!r}")
        value.group = group or value.group
        result.append(value)
    return result


# -- reading -----------------------------------------------------------------
def read_elements(
    body: str,
    kind: str,
    file: str = "(text)",
    first_line: int = 1,
    prefix: str = NEED_PREFIX,
    own_heading: str = "",
) -> tuple[list[Element], str]:
    """The elements defined in `body`, and the text around them.

    Raises DocumentFormatError with every malformed line. `first_line` is the
    line number of the body in the file, `prefix` the one expected for the
    identifiers. Elements right under `own_heading` belong to no group.
    """
    lines = [line.rstrip() for line in body.split("\n")]
    code, left_open = markdown.code_lines(lines)
    attempt = _attempt(prefix)
    elements: list[Element] = []
    rest: list[str] = []
    problems: list[CheckProblem] = []
    group = ""
    above, grouping = None, set()  # headings in `rest`: the last one, those above an element

    def report(index: int, message: str, code: str = "malformed-item") -> None:
        identifier = re.search(r"\*\*\s*([\w-]+)", lines[index])
        found = identifier[1] if identifier else None
        problems.append(CheckProblem(ERROR, code, found, file, first_line + index, message))

    i = 0
    while i < len(lines):
        start, line = i, lines[i]
        i += 1
        if code[start] or not attempt.match(line):
            if not code[start] and (title := markdown.HEADING.fullmatch(line)):
                is_title = len(title[1]) == 1
                is_own = is_title or markdown.same_heading(title[2], own_heading)
                group, above = "" if is_own else title[2], None if is_title else len(rest)
            rest.append(line)
            continue
        # Indented and empty lines belong to the element, with whole code blocks.
        while i < len(lines) and (not lines[i] or lines[i][0].isspace() or (code[i] and code[i - 1])):
            if not code[i] and attempt.match(lines[i]):
                report(i, "a definition must not be indented")
            i += 1
        match = _DEFINITION.fullmatch(line)
        if match is None:
            report(start, f"malformed definition, expected `{_SYNTAX[kind]}`")
        elif match["status"] not in (ACTIVE, OBSOLETE):
            message = f"unknown status {match['status']!r}, expected {ACTIVE} or {OBSOLETE}"
            report(start, message, "unknown-status")
        else:
            try:
                element = _build(match, lines[start + 1 : i], code[start + 1 : i], kind)
            except ValueError as e:
                report(start, str(e))
            else:
                element.group, element.file, element.line = group, file, first_line + start
                elements.append(element)
                grouping.add(above)
    if left_open is not None:
        report(left_open, "this code block is never closed", "unclosed-code-block")
    if problems:
        raise DocumentFormatError(sorted(problems, key=lambda p: p.line))
    # A heading above nothing but elements goes with them.
    for i in sorted(grouping - {None}, reverse=True):
        after = next((line for line in rest[i + 1 :] if line), None)
        if after is None or markdown.HEADING.fullmatch(after):
            del rest[i]
    return elements, "\n".join(rest)


def _attempt(prefix: str) -> re.Pattern:
    """Whatever looks like a definition: it must either be one or be reported."""
    own = rf"(?i:{NEED_PREFIX}|{prefix})-?S?[0-9]+"
    return re.compile(
        rf"\s*[-*+]\s+(?:\*\*\s*(?:{own}|[A-Z][A-Z0-9]*-S?[0-9]{{2,}})\b"
        r"|(?:\*\*[^*]+\*\*|\S+)\s*\[\s*(?:active|obsolete)\s*\])"
    )


def _build(match: re.Match, more: list[str], code: list[bool], kind: str) -> Element:
    """The element of a well-formed line and of the lines below it. Raises ValueError."""
    identifier, sources = match["id"], match["sources"]
    if kind_of(identifier) != kind:
        raise ValueError(f"{identifier} cannot be defined here, expected `{_SYNTAX[kind]}`")
    if kind == NEED and sources is not None:
        raise ValueError("a need has no sources")
    cited = [s.strip() for s in sources.split(",")] if sources and sources.strip() else []
    if wrong := [s for s in cited if kind_of(s) is None]:
        raise ValueError(f"malformed source {wrong[0]!r}, expected (PRD-NN, ...)")
    values: dict[str, str] = {}
    if kind == ASSET:
        more = [line for line, c in zip(more, code) if c or not _read_spec_line(line, values)]
    text = "\n".join([match["text"].strip(), textwrap.dedent("\n".join(more))]).strip()
    if not text:
        raise ValueError("the definition has no text")
    spec = read_specification(values) if kind == ASSET else {}
    return Element(text, identifier, match["status"], cited, spec)


def _read_spec_line(line: str, values: dict[str, str]) -> bool:
    """Add a `- key: value` line to `values`. Nothing that looks like one is taken for text."""
    match = _SPEC_LINE.fullmatch(line)
    if match is None or not (match["bullet"] or match["key"].casefold() in KEYS):
        return False
    key = match["key"]
    if not (match["bullet"] or "").startswith("-"):
        raise ValueError(f"malformed specification {line.strip()!r}, expected `- {key}: value`")
    if key in values:
        raise ValueError(f"`{key}` is given twice")
    values[key] = match["value"] or ""
    return True
