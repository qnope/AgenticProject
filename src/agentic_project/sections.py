"""Reading of a Markdown body back into sections, elements and Python values.

The reverse of `markdown.render`. A text becomes a list or a dictionary only if
rendering it gives the same lines again; otherwise it stays a text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import markdown
from .elements import Elements
from .items import CODE_FENCE, Need
from .markdown import Content
from .snapshot import ParsedFile

_HEADING = re.compile(r"(#{1,6})\s+(.*\S)\s*")
_CHECKBOX = re.compile(r"[-*+] (?:\[[ xX]\] )?(?=\S)")


@dataclass
class ReadBody:
    title: str | None = None
    sections: dict[str, Content] = field(default_factory=dict)  # by heading; "" comes first
    elements: Elements = field(default_factory=list)
    unplaced: list[str] = field(default_factory=list)  # what the fields above do not hold


def find_headings(lines: list[str]) -> dict[int, tuple[int, str]]:
    """Level and text of the headings, by line index, leaving code blocks out."""
    found: dict[int, tuple[int, str]] = {}
    fence = ""
    for i, line in enumerate(lines):
        mark = line.strip()
        if fence:
            if len(mark) >= len(fence) and set(mark) == {fence[0]}:
                fence = ""
        elif (opening := CODE_FENCE.fullmatch(line.rstrip())) and not (
            opening["mark"][0] == "`" and "`" in opening["rest"]
        ):
            fence = opening["mark"]
        elif heading := _HEADING.fullmatch(line):
            found[i] = len(heading[1]), heading[2]
    return found


def heading_key(heading: str) -> str:
    """Compare headings without regard to case or to the shape of apostrophes."""
    return heading.replace("\u2019", "'").strip().casefold()


def read_body(parsed: ParsedFile, elements_heading: str | None = None) -> ReadBody:
    """Split a body at its level-two headings.

    `elements_heading` is the section of the needs or rules. Any other section
    that defines some is read as a group of them, under its own heading.
    """
    result = ReadBody()
    lines = parsed.body.split("\n")
    headings = find_headings(lines)
    starts = [i for i, (level, _) in headings.items() if level == 2]
    top = starts[0] if starts else len(lines)
    title = next((i for i, (level, _) in headings.items() if level == 1 and i < top), None)
    if title is not None:
        result.title = headings[title][1]

    items = {i.line - parsed.body_line: i for i in parsed.items}
    groups: dict[str, list[Need]] = {"": []}
    own = heading_key(elements_heading) if elements_heading else None
    for start, stop in zip([-1, *starts], [*starts, len(lines)]):
        name = headings[start][1] if start >= 0 else ""
        inside = [i for i in range(start + 1, stop) if i != title]
        if (start >= 0 and heading_key(name) == own) or any(i in items for i in inside):
            group = "" if heading_key(name) == own else name
            _read_elements(lines, headings, items, inside, group, groups, result.unplaced)
            continue
        text = "\n".join(lines[i] for i in inside).strip("\n")
        if name in result.sections:
            result.unplaced += [lines[start], text]
        elif name or text.strip():
            result.sections[name] = read_content(text, 3) if name else text
    if not groups[""] and len(groups) > 1:
        del groups[""]
    result.elements = groups if set(groups) != {""} else groups[""]
    return result


def _read_elements(lines, headings, items, inside, group, groups, unplaced) -> None:
    groups.setdefault(group, [])
    last = -1  # last line of the current element
    for i in inside:
        if i in items:
            groups[group].append(items[i])
            last = i + items[i].end_line - items[i].line
        elif i > last and i in headings and headings[i][0] > 2:
            group = headings[i][1]
            groups.setdefault(group, [])
        elif i > last and lines[i].strip():
            unplaced.append(lines[i])


def read_content(text: str, level: int) -> Content:
    """The list, dictionary or text that `markdown.render` turns into `text`."""
    if not text.strip():
        return []
    for read in (_read_list, lambda t: _read_sections(t, level)):
        value = read(text)
        if value is not None and _lines(markdown.render(value, level)) == _lines(text):
            return value
    return text


def _lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.split("\n") if line.strip()]


def _read_list(text: str) -> list[str] | None:
    items: list[list[str]] = []
    for line in text.split("\n"):
        line = line.rstrip()
        if line.startswith(markdown.BULLET) and line[2:].strip():
            items.append([line[2:]])
        elif items and (not line or line.startswith("  ")):
            items[-1].append(line[2:])
        elif line:
            return None
    return ["\n".join(item).strip() for item in items]


def _read_sections(text: str, level: int) -> dict[str, Content] | None:
    lines = text.split("\n")
    starts = [i for i, (depth, _) in find_headings(lines).items() if depth == level]
    if not starts:
        return None
    result: dict[str, Content] = {}
    above = "\n".join(lines[: starts[0]]).strip("\n")
    if above.strip():
        result[""] = above
    for start, stop in zip(starts, [*starts[1:], len(lines)]):
        name = _HEADING.fullmatch(lines[start])[2]
        result[name] = read_content("\n".join(lines[start + 1 : stop]).strip("\n"), level + 1)
    return result


def read_checklist(text: str) -> tuple[list[str], list[str]]:
    """The items of a checklist, ticked or not, and the lines that are no item."""
    items: list[list[str]] = []
    others: list[str] = []
    for line in text.split("\n"):
        line = line.rstrip()
        if mark := _CHECKBOX.match(line):
            items.append([line[mark.end():]])
        elif items and (not line or line.startswith("  ")):
            items[-1].append(line[2:])
        elif line:
            others.append(line)
    return ["\n".join(item).strip() for item in items], others
