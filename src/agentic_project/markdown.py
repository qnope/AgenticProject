"""Markdown from Python values, and back.

Content is a text (Markdown, written as is), a list (one bullet for each text)
or a dictionary (one section for each heading, in insertion order). The heading
"" stands for what comes above the first section.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Union

Content = Union[str, list, Mapping]

HEADING = re.compile(r"(#{1,6})\s+(.*\S)\s*")
_FENCE = re.compile(r"\s*(`{3,}(?!.*`)|~{3,})")


# -- writing -----------------------------------------------------------------
def join(blocks: Iterable[str]) -> str:
    """Blocks separated by one blank line; empty ones are left out."""
    kept = [b.strip("\n") for b in blocks if b.strip()]
    return "\n\n".join(kept) + "\n" if kept else ""


def heading(text: str, level: int) -> str:
    if not text.strip() or len(text.splitlines()) != 1:
        raise ValueError(f"a heading must be one non-empty line, not {text!r}")
    return f"{'#' * min(level, 6)} {text.strip()}"


def list_item(text: str) -> str:
    """One item; its other lines are indented so that they stay part of it."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"a list item must be a non-empty text, not {text!r}")
    first, *others = text.strip().split("\n")
    return "\n".join([f"- {first}", *(f"  {line}".rstrip() for line in others)])


def render(content: Content, level: int = 2) -> str:
    """The Markdown of `content`, whose own sections start at heading `level`."""
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        return "\n".join(map(list_item, content))
    if not isinstance(content, Mapping):
        raise TypeError(f"expected a text, a list or a dictionary, not {type(content).__name__}")
    if "" in list(content)[1:]:
        raise ValueError('the content under "" must come first')
    blocks = []
    for title, value in content.items():
        blocks += [heading(title, level) if title else "", render(value, level + 1)]
    return join(blocks)


# -- reading -----------------------------------------------------------------
def parse(text: str, level: int = 2) -> Content:
    """The reverse of `render`."""
    sections = split(text, level)
    if len(sections) > 1:
        return {t: parse(s, level + 1) for t, s in sections.items() if t or s.strip()}
    items = _bullets(text)
    return text.strip("\n") if items is None else items


def split(text: str, level: int) -> dict[str, str]:
    """The text under each heading of `level`. Sections with the same heading are merged."""
    lines = text.split("\n")
    code, _ = code_lines(lines)
    sections: dict[str, list[str]] = {"": []}
    current = sections[""]
    for line, is_code in zip(lines, code):
        found = None if is_code else HEADING.fullmatch(line)
        if found and len(found[1]) == level:
            title = next((t for t in sections if same_heading(t, found[2])), found[2])
            current = sections.setdefault(title, [])
        else:
            current.append(line)
    return {title: "\n".join(kept).strip("\n") for title, kept in sections.items()}


def same_heading(one: str, other: str) -> bool:
    """Case and the shape of the apostrophes do not count."""
    one, other = (h.replace("\u2019", "'").strip().casefold() for h in (one, other))
    return one == other


def code_lines(lines: list[str]) -> tuple[list[bool], int | None]:
    """Whether each line belongs to a code block, and where a block left open starts."""
    flags: list[bool] = []
    mark, start = "", None
    for i, line in enumerate(lines):
        if start is not None:
            flags.append(True)
            if len(line.strip()) >= len(mark) and set(line.strip()) == {mark[0]}:
                start = None
        elif opening := _FENCE.match(line):
            flags.append(True)
            mark, start = opening[1], i
        else:
            flags.append(False)
    return flags, start


def _bullets(text: str) -> list[str] | None:
    """The items of a text that is nothing but a list, or None."""
    items: list[list[str]] = []
    for line in text.split("\n"):
        if line.startswith("- ") and line[2:].strip():
            items.append([line[2:]])
        elif items and (not line.strip() or line.startswith("  ")):
            items[-1].append(line[2:])
        elif line.strip():
            return None
    return ["\n".join(item).strip() for item in items]
