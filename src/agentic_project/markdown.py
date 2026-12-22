"""Markdown generator: titles, sections, paragraphs and lists from Python values.

Free content is a text (Markdown, written as is), a list (one bullet for each
text) or a dictionary (one section for each heading, in insertion order). The
heading "" stands for what comes above the first section.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Union

Content = Union[str, list, Mapping]

BULLET = "- "
CHECKBOX = "- [ ] "


def join(blocks: Iterable[str]) -> str:
    """Blocks separated by one blank line; empty ones are left out."""
    kept = [b.strip("\n") for b in blocks if b.strip()]
    return "\n\n".join(kept) + "\n" if kept else ""


def heading(text: object, level: int) -> str:
    if not isinstance(text, str):
        raise TypeError(f"a heading must be a string, not {text!r}")
    if not text.strip() or len(text.splitlines()) != 1:
        raise ValueError(f"a heading must be one non-empty line, not {text!r}")
    return f"{'#' * min(level, 6)} {text.strip()}"


def list_item(text: object, mark: str = BULLET) -> str:
    """One item; its other lines are indented so that they stay part of it."""
    if not isinstance(text, str):
        raise TypeError(f"a list item must be a string, not {text!r}")
    if not text.strip():
        raise ValueError("a list item must not be empty")
    first, *others = text.strip().split("\n")
    return "\n".join([mark + first, *(f"  {line}" if line.strip() else "" for line in others)])


def render(content: Content, level: int = 2) -> str:
    """Free content, whose own sections start at heading `level`."""
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        return "\n".join(list_item(text) for text in content)
    if isinstance(content, Mapping):
        if "" in list(content)[1:]:
            raise ValueError('the content under "" must come first')
        return join(
            block
            for title, value in content.items()
            for block in (heading(title, level) if title != "" else "", render(value, level + 1))
        )
    raise TypeError(f"expected a text, a list or a dictionary, not {type(content).__name__}")
