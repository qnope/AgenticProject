"""What the YAML header of each kind of file must contain."""
from __future__ import annotations

import re
from collections.abc import Callable
from reprlib import repr as short_repr

from . import specification
from .identifiers import ASSET, ASSET_PREFIX, NEED_PREFIX, STORY, is_prefix, kind_of, prefix_of
from .layout import RESERVED_DOMAINS, TECHNICAL_PREFIX, is_functional_domain, is_name

# Kinds of files
PRD = "prd"
FUNCTIONAL = "functional"
TECHNICAL = "technical"
ART_DIRECTION = "art_direction"
ASSETS = "assets"
RECORD = "record"  # how the files of an asset were made
BACKLOG = "story"

# Document statuses
DRAFT = "draft"
APPROVED = "approved"

# Where the files of an asset come from
ORIGINS = ("generated", "made", "licensed")

# Story statuses
TODO = "todo"
IN_PROGRESS = "in_progress"
FAILED = "failed"
DONE = "done"

# Story kinds
FEATURE_STORY = "feature"
TECHNICAL_STORY = "technical"
ASSET_STORY = "asset"
STORY_KINDS = (FEATURE_STORY, TECHNICAL_STORY, ASSET_STORY)

_Check = Callable[[object], "str | None"]  # returns what was expected, or None


def _one_of(*values: str) -> _Check:
    return lambda v: None if v in values else " or ".join(values)


def _title(value: object) -> str | None:
    ok = isinstance(value, str) and value.strip() and len(value.splitlines()) == 1
    return None if ok else "a non-empty line of text"


def _text(value: object) -> str | None:
    return None if isinstance(value, str) else "a text"


def _texts(value: object) -> str | None:
    ok = isinstance(value, list) and all(isinstance(v, str) and v for v in value)
    return None if ok else "a list of names"


def _identifiers(value: object) -> str | None:
    ok = isinstance(value, list) and all(kind_of(v) for v in value)
    return None if ok else "a list of identifiers, like [PROP-04]"


def _fingerprints(value: object) -> str | None:
    ok = isinstance(value, dict) and all(
        kind_of(k) and isinstance(v, str) for k, v in value.items()
    )
    return None if ok else "a fingerprint for each identifier"


def _asset_id(value: object) -> str | None:
    return None if kind_of(value) == ASSET else "an asset identifier, like ART-12"


_FILE_FORMATS = {f for formats in specification.FORMATS.values() for f in formats}


def _files(value: object) -> str | None:
    """The names are checked too, since files are read and copied by these names."""

    def is_file(variant: object, entry: object) -> bool:
        if not is_name(variant) or not isinstance(entry, dict) or set(entry) != {"name", "sha256"}:
            return False
        name, digest = entry["name"], entry["sha256"]
        return (
            isinstance(name, str)
            and name in {f"{variant}.{extension}" for extension in _FILE_FORMATS}
            and isinstance(digest, str)
            and re.fullmatch(r"[0-9a-f]{64}", digest) is not None
        )

    ok = isinstance(value, dict) and value and all(is_file(k, v) for k, v in value.items())
    return None if ok else "for each variant, `name: VARIANT.FORMAT` and its `sha256`"


def _properties(value: object) -> str | None:
    try:
        specification.from_values(value)
    except (TypeError, ValueError) as e:
        return f"a specification: {e}"
    return None


def _seed(value: object) -> str | None:
    ok = isinstance(value, (int, str)) and not isinstance(value, bool)
    return None if ok else "a number or a text"


def _story_id(value: object) -> str | None:
    return None if kind_of(value) == STORY else "a story identifier, like PROP-S12"


def _domain(value: object) -> str | None:
    if is_functional_domain(value):
        return None
    return f"a domain name that is not reserved ({', '.join(RESERVED_DOMAINS)} are)"


def _named_fingerprints(value: object) -> str | None:
    ok = isinstance(value, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    )
    return None if ok else "a fingerprint for each file"


_RESERVED_PREFIXES = (NEED_PREFIX, TECHNICAL_PREFIX, ASSET_PREFIX)


def is_functional_prefix(value: object) -> bool:
    return is_prefix(value) and value not in _RESERVED_PREFIXES


def _prefix(value: object) -> str | None:
    if is_functional_prefix(value):
        return None
    return f"capital letters and digits, other than the reserved {', '.join(_RESERVED_PREFIXES)}"


_REQUIRED: dict[str, dict[str, _Check]] = {
    PRD: {"status": _one_of(DRAFT, APPROVED)},
    FUNCTIONAL: {"domain": _domain, "prefix": _prefix, "status": _one_of(DRAFT, APPROVED)},
    TECHNICAL: {"status": _one_of(DRAFT, APPROVED)},
    ART_DIRECTION: {"status": _one_of(DRAFT, APPROVED)},
    ASSETS: {"status": _one_of(DRAFT, APPROVED)},
    BACKLOG: {
        "id": _story_id,
        "title": _title,
        "kind": _one_of(*STORY_KINDS),
        "status": _one_of(TODO, IN_PROGRESS, FAILED, DONE),
    },
    RECORD: {
        "id": _asset_id,
        "story": _story_id,
        "files": _files,
        "properties": _properties,  # the specification itself, `spec` is its fingerprint
        "spec": _text,
        "direction": _text,
        "origin": _one_of(*ORIGINS),
        "license": _title,
    },
}

# `approved_*` and `started_rules` are the fingerprints recorded by the library.
_OPTIONAL: dict[str, dict[str, _Check]] = {
    PRD: {"approved_body": _text},
    FUNCTIONAL: {"approved_body": _text, "approved_needs": _fingerprints},
    TECHNICAL: {"approved_body": _text},
    ART_DIRECTION: {"approved_body": _text, "approved_references": _named_fingerprints},
    ASSETS: {
        "approved_body": _text,
        "approved_needs": _fingerprints,
        "approved_rules": _fingerprints,
    },
    BACKLOG: {
        "covers": _identifiers,
        "removes": _identifiers,
        "depends_on": _identifiers,
        "touches": _texts,
        "uses": _identifiers,
        "started_rules": _fingerprints,
        "last_failure": _text,
    },
    RECORD: {"tool": _title, "model": _title, "seed": _seed},
}


def header_faults(kind: str, data: dict) -> list[tuple[str, str, str]]:
    """Every fault of a header, as (key, problem code, message)."""
    required, optional = _REQUIRED[kind], _OPTIONAL[kind]
    faults = [
        (key, "malformed-header", f"the header has no `{key}`")
        for key in required
        if key not in data
    ]
    for key, value in data.items():
        check = required.get(key) or optional.get(key)
        if check is None:
            faults.append((key, "malformed-header", f"unknown header key {key!r}"))
        elif expected := check(value):
            code = "unknown-status" if key == "status" else "malformed-header"
            faults.append((key, code, f"invalid `{key}` {short_repr(value)}, expected {expected}"))
    if kind == BACKLOG and not {"id", "kind"} & {key for key, _, _ in faults}:
        if message := _misnumbered(data["id"], data["kind"]):
            faults.append(("id", "malformed-header", message))
    return faults


def _misnumbered(identifier: str, kind: str) -> str | None:
    if (prefix_of(identifier) == ASSET_PREFIX) == (kind == ASSET_STORY):
        return None
    if kind == ASSET_STORY:
        return f"an asset story is numbered {ASSET_PREFIX}-SNN, not {identifier}"
    return f"{identifier}: the prefix {ASSET_PREFIX} is reserved for stories of the kind {ASSET_STORY}"
