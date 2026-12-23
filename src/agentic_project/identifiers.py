"""Syntax of the identifiers linking documents: PRD-03, PROP-04, ART-12, PROP-S12."""
from __future__ import annotations

import re

NEED_PREFIX = "PRD"
ASSET_PREFIX = "ART"  # of the assets, and of the stories that make them

NEED = "need"
RULE = "rule"
ASSET = "asset"
STORY = "story"

_PREFIX = r"[A-Z][A-Z0-9]*"
# At least two digits, zero-padded to two only: one number has one spelling.
_NUMBER = r"(?:0[1-9]|[1-9][0-9]+)"
_PREFIX_RE = re.compile(_PREFIX)
_COUNTER_RE = re.compile(rf"{_PREFIX}(?:-S)?")
_ID_RE = re.compile(rf"({_PREFIX})-(S?)({_NUMBER})")


def is_prefix(value: object) -> bool:
    return isinstance(value, str) and _PREFIX_RE.fullmatch(value) is not None


def kind_of(identifier: object) -> str | None:
    """NEED, RULE, ASSET or STORY, or None when this is not an identifier."""
    match = _ID_RE.fullmatch(identifier) if isinstance(identifier, str) else None
    if match is None:
        return None
    if match[2]:
        return STORY
    return {NEED_PREFIX: NEED, ASSET_PREFIX: ASSET}.get(match[1], RULE)


def prefix_of(identifier: str) -> str:
    """The domain prefix: PROP for both PROP-04 and PROP-S12."""
    return identifier.partition("-")[0]


def sort_key(identifier: str) -> tuple[str, int, str]:
    """Order identifiers by number, so that PROP-99 comes before PROP-100."""
    head = identifier.rstrip("0123456789")
    digits = identifier[len(head):]
    return head, int(digits) if digits else -1, identifier


def next_identifier(prefix: str, used: set[str]) -> str:
    """The number after the highest one used with `prefix` ("PRD", "PROP" or "PROP-S")."""
    if not isinstance(prefix, str) or not _COUNTER_RE.fullmatch(prefix):
        raise ValueError(f"Invalid identifier prefix: {prefix!r}")
    head = prefix if prefix.endswith("-S") else f"{prefix}-"
    numbers = [n for h, n, _ in map(sort_key, used) if h == head]
    return f"{head}{max(numbers, default=0) + 1:02d}"
