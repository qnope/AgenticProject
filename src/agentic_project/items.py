"""Needs, rules and assets: the `- **ID** [status] (sources): text` lines of a document."""
from __future__ import annotations

import hashlib
import re
import textwrap
from dataclasses import KW_ONLY, dataclass, field
from typing import ClassVar

from . import markdown, specification
from .errors import DocumentFormatError
from .identifiers import ASSET, NEED, NEED_PREFIX, RULE, kind_of
from .problems import ERROR, CheckProblem

ACTIVE = "active"
OBSOLETE = "obsolete"
ITEM_STATUSES = (ACTIVE, OBSOLETE)

_SYNTAX = {
    NEED: "- **PRD-NN** [active|obsolete]: text",
    RULE: "- **PREFIX-NN** [active|obsolete] (PRD-NN, ...): text",
    ASSET: "- **ART-NN** [active|obsolete] (PREFIX-NN, PRD-NN, ...): text",
}
_OWNERS = {
    NEED: "the PRD defines needs (PRD-NN)",
    RULE: "a functional document defines rules (PREFIX-NN)",
    ASSET: "an inventory defines assets (ART-NN)",
}

_DEFINITION = re.compile(
    r"-\s+\*\*(?P<id>[^*\s]+)\*\*\s*\[(?P<status>[^\]]*)\]\s*"
    r"(?:\((?P<sources>[^)]*)\))?\s*:(?P<text>.*)"
)
# Deliberately looser than the syntax: whatever looks like a definition must
# either be one or be reported.
_ATTEMPT = re.compile(
    r"(?P<indent>\s*)[-*+]\s+\*\*\s*(?P<id>(?P<prefix>[A-Za-z][A-Za-z0-9]*)-[Ss]?(?P<number>[0-9]+))"
    r"\s*(?P<next>\*\*\s*\[|\*\*|[\[(:])"
)
# Same idea for a line whose identifier is too damaged to be recognized.
_STATUS_ATTEMPT = re.compile(
    r"\s*[-*+]\s+(?:\*\*[^*\[]+\*\*|[^\s\[]+)\s*\[\s*(?:active|obsolete)\s*\]"
)
CODE_FENCE = re.compile(r"(?P<indent>\s*)(?P<mark>`{3,}|~{3,})(?P<rest>.*)")


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class Need:
    """A need of the PRD. `file` and `line` tell where it was read, if it was."""

    text: str
    _: KW_ONLY
    id: str | None = None  # None: numbered when the project writes it
    status: str = ACTIVE
    file: str | None = field(default=None, compare=False)
    line: int | None = field(default=None, compare=False)
    end_line: int | None = field(default=None, compare=False, repr=False)  # included

    KIND: ClassVar[str] = NEED

    @property
    def is_active(self) -> bool:
        return self.status == ACTIVE

    @property
    def fingerprint(self) -> str:
        """Short hash of the text alone, whitespace normalized."""
        return fingerprint(" ".join(self.text.split()))

    def to_markdown(self) -> str:
        """The definition of this element, as a list item without final newline."""
        if self.id is None:
            raise ValueError("this element has no identifier yet: give it an `id`")
        text = definition(self)
        if signature(type(self).from_markdown(text)) != signature(self):
            raise ValueError(f"{self.id} would not be read back as it is")
        return text

    @classmethod
    def from_markdown(cls, text: str) -> Need:
        """Read one definition. Raises DocumentFormatError if it is malformed."""
        found = parse_items(text.strip("\n"), cls.KIND, "(text)")
        if found.problems:
            raise DocumentFormatError(found.problems)
        lines = len(text.strip("\n").split("\n"))
        if len(found.items) != 1 or (found.items[0].line, found.items[0].end_line) != (1, lines):
            raise ValueError("expected the definition of one element and nothing else")
        return found.items[0]


@dataclass(frozen=True)
class Rule(Need):
    """A business rule of a functional document; `sources` are the needs it serves."""

    _: KW_ONLY
    sources: tuple[str, ...] = ()

    KIND: ClassVar[str] = RULE

    def __post_init__(self) -> None:
        if isinstance(self.sources, list):
            object.__setattr__(self, "sources", tuple(self.sources))


@dataclass(frozen=True)
class Asset(Need):
    """An image, a sound, a model or a font; `sources` are the rules and needs it serves."""

    _: KW_ONLY
    sources: tuple[str, ...] = ()
    spec: dict[str, object] = field(hash=False)  # typed values, see specification.py

    KIND: ClassVar[str] = ASSET

    def __post_init__(self) -> None:
        if isinstance(self.sources, list):
            object.__setattr__(self, "sources", tuple(self.sources))
        object.__setattr__(self, "spec", specification.from_values(self.spec))

    @property
    def fingerprint(self) -> str:
        """Short hash of the text and of the specification."""
        words = " ".join(self.text.split())
        return fingerprint(f"{words}\n{specification.signature(self.spec)}")


def definition(item: Need) -> str:
    sources = getattr(item, "sources", ())
    cited = f" ({', '.join(sources)})" if sources else ""
    lines = [item.text, *specification.to_lines(getattr(item, "spec", {}))]
    return markdown.list_item(f"**{item.id}** [{item.status}]{cited}: " + "\n".join(lines))


def signature(item: Need) -> tuple:
    """What must be read back from a file after this element was written to it."""
    return item.id, item.status, tuple(getattr(item, "sources", ())), item.fingerprint


@dataclass
class ParsedItems:
    items: list[Need] = field(default_factory=list)
    problems: list[CheckProblem] = field(default_factory=list)
    broken_ids: set[str] = field(default_factory=set)  # identifiers of malformed lines


def _attempt(line: str, prefix: str | None) -> tuple[bool, str | None]:
    """Whether `line` tries to define an element, and the identifier it gives."""
    match = _ATTEMPT.match(line)
    if match is None:
        return _STATUS_ATTEMPT.match(line) is not None, None
    if match["next"].endswith("[") and match["next"].startswith("**"):
        return True, match["id"]
    # "- **UTF-8**: ..." is ordinary prose, "- **PROP-4**: ..." is not.
    known = {NEED_PREFIX, (prefix or NEED_PREFIX).upper()}
    attempted = match["prefix"].upper() in known or (
        match["prefix"].isupper() and len(match["number"]) >= 2
    )
    return attempted and not match["indent"], match["id"]


def parse_items(
    body: str, kind: str, file: str, first_line: int = 1, prefix: str | None = None
) -> ParsedItems:
    """Read the elements of `body`, reporting every malformed line.

    `first_line` is the line number of the body's first line in the file, and
    `prefix` the prefix declared in the header of a functional document.
    """
    result = ParsedItems()
    match: re.Match | None = None  # definition being read; None if it is malformed
    inside = False  # whether indented lines belong to a definition
    start = end = 0
    more: list[str] = []
    fence: tuple[str, int] | None = None

    def report(line: int, message: str, identifier: str | None, code: str = "malformed-item") -> None:
        if identifier and kind_of(identifier) == kind:
            result.broken_ids.add(identifier)
        result.problems.append(CheckProblem(ERROR, code, identifier, file, line, message))

    def finish() -> None:
        nonlocal match, inside
        if match is not None:
            _build(match, "\n".join(more), kind, file, start, end, result, report)
        match, inside = None, False

    for number, raw in enumerate(body.split("\n"), start=first_line):
        line = raw.rstrip()
        if fence is not None:
            if inside:
                more.append(line)
                end = number
            mark = line.strip()
            if len(mark) >= len(fence[0]) and set(mark) == {fence[0][0]}:
                fence = None
            continue
        if not line:
            more.append("")
            continue
        indented = line[0].isspace()
        if not indented:
            finish()
        opening = CODE_FENCE.fullmatch(line)
        if (
            opening
            and not (opening["mark"][0] == "`" and "`" in opening["rest"])
            and (inside or len(opening["indent"].expandtabs(4)) <= 3)
        ):
            fence = (opening["mark"], number)
            if inside:
                more.append(line)
                end = number
            continue
        attempted, identifier = _attempt(line, prefix)
        if indented:
            columns = line.expandtabs(4)
            is_code = not inside and columns.startswith("    ")
            if attempted and not is_code:
                report(number, "a definition must not be indented", identifier)
            if inside:
                more.append(line)
                end = number
            continue
        if not attempted:
            continue
        match = _DEFINITION.fullmatch(line)
        inside, start, end, more = True, number, number, []
        if match is None:
            report(number, f"malformed definition, expected `{_SYNTAX[kind]}`", identifier)
    finish()
    if fence is not None:
        report(fence[1], "this code block is never closed", None, "unclosed-code-block")
    return result


def _build(match, more, kind, file, start, end, result, report) -> None:
    identifier, status = match["id"], match["status"].strip()
    if kind_of(identifier) != kind:
        reserved = ", whose prefix is reserved for assets" if kind_of(identifier) == ASSET else ""
        report(start, f"{_OWNERS[kind]}, not {identifier!r}{reserved}", identifier)
        return
    if status not in ITEM_STATUSES:
        expected = " or ".join(ITEM_STATUSES)
        report(start, f"unknown status {status!r}, expected {expected}", identifier, "unknown-status")
        return
    spec: dict = {}
    if kind == ASSET:
        found = specification.from_lines(more.split("\n"))
        for position, message in found.faults:
            report(start if position is None else start + 1 + position, message, identifier)
        if found.faults:
            return
        more, spec = "\n".join(found.text), found.spec
    text = "\n".join(p for p in (match["text"].strip(), textwrap.dedent(more).strip("\n")) if p)
    if not text.strip():
        report(start, "the definition has no text", identifier)
        return
    where = {"file": file, "line": start, "end_line": end}
    if kind == NEED:
        if match["sources"] is not None:
            report(start, "a need has no sources", identifier)
            return
        result.items.append(Need(text, id=identifier, status=status, **where))
        return
    listed = (match["sources"] or "").strip()
    sources = [s.strip() for s in listed.split(",")] if listed else []
    for source in sources:
        if kind_of(source) is None:
            report(start, f"malformed source {source!r}, expected (PRD-NN, ...)", identifier)
            return
    where["sources"] = tuple(dict.fromkeys(sources))
    if kind == ASSET:
        result.items.append(Asset(text, id=identifier, status=status, spec=spec, **where))
        return
    result.items.append(Rule(text, id=identifier, status=status, **where))
