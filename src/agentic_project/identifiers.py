"""Syntax of the identifiers linking documents: PRD-03, PROP-04, ART-12, PROP-S12."""
from __future__ import annotations

import re
from collections.abc import Iterable

NEED_PREFIX = "PRD"
ASSET_PREFIX = "ART"  # of the assets, and of the stories that make them
TECHNICAL_PREFIX = "TECH"  # of the technical stories that belong to no functional domain

NEED = "need"
RULE = "rule"
ASSET = "asset"
STORY = "story"

PREFIX = r"[A-Z][A-Z0-9]*"
# At least two digits, zero-padded to two only: one number has one spelling.
IDENTIFIER = rf"{PREFIX}-S?(?:0[1-9]|[1-9][0-9]+)"


def kind_of(identifier: object) -> str | None:
    """NEED, RULE, ASSET or STORY, or None when this is not an identifier."""
    if not isinstance(identifier, str) or not re.fullmatch(IDENTIFIER, identifier):
        return None
    if "-S" in identifier:
        return STORY
    return {NEED_PREFIX: NEED, ASSET_PREFIX: ASSET}.get(prefix_of(identifier), RULE)


def prefix_of(identifier: str) -> str:
    """The domain prefix: PROP for both PROP-04 and PROP-S12."""
    return identifier.partition("-")[0]


def sort_key(identifier: str) -> tuple[str, int]:
    """Order identifiers by number, so that PROP-99 comes before PROP-100."""
    head = identifier.rstrip("0123456789")
    return head, int(identifier[len(head):] or -1)


def next_identifier(prefix: str, used: Iterable[str]) -> str:
    """The number after the highest one used with `prefix` ("PRD", "PROP" or "PROP-S")."""
    if not re.fullmatch(rf"{PREFIX}(-S)?", prefix):
        raise ValueError(f"Invalid identifier prefix: {prefix!r}")
    head = prefix if prefix.endswith("-S") else f"{prefix}-"
    numbers = [number for other, number in map(sort_key, used) if other == head]
    return f"{head}{max(numbers, default=0) + 1:02d}"
