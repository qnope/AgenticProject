"""Needs and rules given as Python values, and their Markdown definitions.

Elements are a list of new ones, numbered automatically, or a dictionary from
identifier to element. A key that is no identifier is a heading that groups the
elements under it, and the key "" stands for no heading. An element is:

- a text, or a dictionary with `text`, `status` and `sources`: what is not given
  is kept from the element that already has this identifier;
- a Need or a Rule, which is complete: nothing is kept.
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Union

from . import markdown
from .identifiers import NEED, NEED_PREFIX, RULE, kind_of, next_identifier
from .items import ACTIVE, ITEM_STATUSES, Need, Rule, definition

Elements = Union[list, tuple, Mapping]

_KEYS = {NEED: ("text", "status"), RULE: ("text", "status", "sources")}


class ElementReader:
    """Turns the values given by the caller into elements of one kind."""

    def __init__(self, kind: str, prefix: str, existing: Mapping[str, Need], used: set[str]) -> None:
        self.kind = kind
        self.prefix = prefix
        self.existing = existing
        self._used = set(used)
        self.elements: list[Need] = []

    def read(self, elements: Elements) -> None:
        """Read a flat list or dictionary into `self.elements`."""
        self._reserve(elements)
        for key, value in self._entries(elements):
            if self._is_group(key, value):
                raise ValueError(f"{key!r} is not {self._expected}")
            self._add(key, value)

    def render(self, elements: Elements, level: int) -> str:
        """Read elements, possibly grouped, and return their Markdown."""
        self._reserve(elements)
        blocks: list[str] = []
        definitions: list[str] = []
        for key, value in self._entries(elements):
            if self._is_group(key, value):
                if key == "" and (blocks or definitions):
                    raise ValueError('the elements under "" must come first')
                blocks += ["\n".join(definitions), markdown.heading(key, level) if key else ""]
                blocks.append(self.render(value, level + 1))
                definitions = []
            else:
                definitions.append(definition(self._add(key, value)))
        return markdown.join([*blocks, "\n".join(definitions)])

    @property
    def _expected(self) -> str:
        sample = f"{NEED_PREFIX}-01" if self.kind == NEED else f"{self.prefix}-01"
        return f"a {self.kind} identifier like {sample}"

    def _reserve(self, elements: Elements) -> None:
        """Set the given identifiers aside before numbering the other elements."""
        if isinstance(elements, Mapping):
            for key, value in elements.items():
                if kind_of(key):
                    self._used.add(key)
                else:
                    self._reserve(value)
        elif isinstance(elements, (list, tuple)):
            self._used.update(e.id for e in elements if isinstance(e, Need) and e.id)

    def _entries(self, elements: Elements) -> Iterator[tuple[str | None, object]]:
        if isinstance(elements, Mapping):
            yield from elements.items()
        elif isinstance(elements, (list, tuple)):
            yield from ((getattr(value, "id", None), value) for value in elements)
        else:
            raise TypeError(
                f"{self.kind}s must be a list or a dictionary, not {type(elements).__name__}"
            )

    def _is_group(self, key: str | None, value: object) -> bool:
        return key is not None and not kind_of(key) and isinstance(value, (list, tuple, Mapping))

    def _add(self, identifier: str | None, value: object) -> Need:
        if identifier is None:
            identifier = next_identifier(self.prefix, self._used)
            self._used.add(identifier)
        elif kind_of(identifier) != self.kind:
            raise ValueError(f"{identifier!r} is not {self._expected}")
        if any(e.id == identifier for e in self.elements):
            raise ValueError(f"{identifier} is given twice")
        element = self._element(identifier, value)
        self.elements.append(element)
        return element

    def _element(self, identifier: str, value: object) -> Need:
        if isinstance(value, Need):
            if value.id not in (None, identifier):
                raise ValueError(f"{identifier} is given {value.id}")
            keys = _KEYS[RULE if isinstance(value, Rule) else NEED]
            value = {key: getattr(value, key) for key in keys}
        if isinstance(value, str):
            value = {"text": value}
        if not isinstance(value, Mapping):
            raise TypeError(f"{identifier} must be a text or a dictionary, not {value!r}")
        if unknown := [k for k in value if k not in _KEYS[self.kind]]:
            allowed = ", ".join(_KEYS[self.kind])
            raise ValueError(f"{identifier}: unknown key {unknown[0]!r}, expected {allowed}")
        old = self.existing.get(identifier)
        text = value.get("text", old.text if old else None)
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{identifier} has no text")
        status = value.get("status", old.status if old else ACTIVE)
        if status not in ITEM_STATUSES:
            expected = " or ".join(ITEM_STATUSES)
            raise ValueError(f"{identifier}: unknown status {status!r}, expected {expected}")
        sources = value.get("sources", getattr(old, "sources", ()))
        if self.kind == RULE:
            if not isinstance(sources, (list, tuple)) or not sources:
                raise ValueError(f"{identifier} needs `sources`, the list of needs it serves")
            if wrong := [s for s in sources if kind_of(s) != NEED]:
                raise ValueError(f"{identifier}: {wrong[0]!r} is not a need identifier")
            unique = tuple(dict.fromkeys(sources))
            return Rule(text.strip(), id=identifier, status=status, sources=unique)
        return Need(text.strip(), id=identifier, status=status)
