"""The YAML header at the top of each Markdown file, and what it must contain."""
from __future__ import annotations

from reprlib import repr as short_repr

import jsonschema
import yaml

from .errors import ERROR, CheckProblem, DocumentFormatError
from .identifiers import ASSET_PREFIX, IDENTIFIER, NEED_PREFIX, PREFIX, TECHNICAL_PREFIX
from .layout import NAME, RESERVED_DOMAINS

# Kinds of files
PRD = "prd"
FUNCTIONAL = "functional"
TECHNICAL = "technical"
ART_DIRECTION = "art_direction"
ASSETS = "assets"
STORY = "story"
RECORD = "record"  # how the files of an asset were made

# Statuses of documents, then of stories
DRAFT, APPROVED = "draft", "approved"
TODO, IN_PROGRESS, FAILED, DONE = "todo", "in_progress", "failed", "done"

# Kinds of stories
FEATURE_STORY, TECHNICAL_STORY, ASSET_STORY = "feature", "technical", "asset"

_FENCE = "---"


# -- schemas: `description` is what the error messages say was expected --------
def _text(description: str, pattern: str = "") -> dict:
    return {"type": "string", "pattern": rf"^(?:{pattern})\Z" if pattern else "", "description": description}


def _one_of(*values: str) -> dict:
    return {"enum": list(values), "description": " or ".join(values)}


def _list_of(items: dict, description: str) -> dict:
    return {"type": "array", "items": items, "description": description}


def _fingerprints(names: str = IDENTIFIER) -> dict:
    return {
        "type": "object",
        "propertyNames": {"pattern": rf"^(?:{names})\Z"},
        "additionalProperties": {"type": "string"},
        "description": "a fingerprint for each name",
    }


def _schema(required: dict, optional: dict) -> dict:
    return {
        "properties": {**required, **optional},
        "required": list(required),
        "additionalProperties": False,
    }


_RESERVED_PREFIXES = (NEED_PREFIX, TECHNICAL_PREFIX, ASSET_PREFIX)
_LINE = _text("a non-empty line of text", r"(?=.*\S)[^\r\n]+")
_TEXT = _text("a text")
_STORY_ID = _text("a story identifier, like PROP-S12", rf"(?=.*-S){IDENTIFIER}")
_LINKS = _list_of({"type": "string", "pattern": rf"^{IDENTIFIER}\Z"}, "a list of identifiers, like [PROP-04]")
_STATUS = {"status": _one_of(DRAFT, APPROVED)}
_DOMAIN = _text(
    f"a domain name that is not reserved ({', '.join(RESERVED_DOMAINS)} are)",
    rf"(?!(?i:{'|'.join(RESERVED_DOMAINS)})\Z){NAME}",
)
_PREFIX = _text(
    f"capital letters and digits, other than the reserved {', '.join(_RESERVED_PREFIXES)}",
    rf"(?!(?:{'|'.join(_RESERVED_PREFIXES)})\Z){PREFIX}",
)
_FILES = {
    "type": "object",
    "minProperties": 1,
    "propertyNames": {"pattern": rf"^{NAME}\Z"},
    "additionalProperties": _schema(
        # Files are read and copied by these names: no path is allowed.
        {"name": _text("", rf"{NAME}\.[a-z0-9]+"), "sha256": _text("", "[0-9a-f]{64}")}, {}
    ),
    "description": "for each variant, the `name` of its file and its `sha256`",
}
_IS_ASSET_ID = _text(f"an identifier like {ASSET_PREFIX}-S01, for asset stories only", rf"{ASSET_PREFIX}-.*")

# `approved_*` and `started_rules` are the fingerprints recorded by the library.
SCHEMAS = {
    PRD: _schema(_STATUS, {"approved_body": _TEXT}),
    FUNCTIONAL: _schema(
        {"domain": _DOMAIN, "prefix": _PREFIX, **_STATUS},
        {"approved_body": _TEXT, "approved_needs": _fingerprints()},
    ),
    TECHNICAL: _schema(_STATUS, {"approved_body": _TEXT}),
    ART_DIRECTION: _schema(_STATUS, {"approved_body": _TEXT, "approved_references": _fingerprints(".*")}),
    ASSETS: _schema(
        _STATUS,
        {"approved_body": _TEXT, "approved_needs": _fingerprints(), "approved_rules": _fingerprints()},
    ),
    STORY: {
        **_schema(
            {
                "id": _STORY_ID,
                "title": _LINE,
                "kind": _one_of(FEATURE_STORY, TECHNICAL_STORY, ASSET_STORY),
                "status": _one_of(TODO, IN_PROGRESS, FAILED, DONE),
            },
            {
                **dict.fromkeys(("covers", "removes", "depends_on", "uses"), _LINKS),
                "touches": _list_of({"type": "string", "minLength": 1}, "a list of names"),
                "started_rules": _fingerprints(),
                "last_failure": _TEXT,
            },
        ),
        "if": {"properties": {"kind": {"const": ASSET_STORY}}},
        "then": {"properties": {"id": _IS_ASSET_ID}},
        "else": {"properties": {"id": {"not": _IS_ASSET_ID, "description": _IS_ASSET_ID["description"]}}},
    },
    RECORD: _schema(
        {
            "id": _text("an asset identifier, like ART-12", rf"(?!.*-S){ASSET_PREFIX}-.*"),
            "story": _STORY_ID,
            "files": _FILES,
            "properties": {"type": "object", "description": "a specification"},
            "spec": _TEXT,  # the fingerprint of the asset
            "direction": _TEXT,
            "origin": _one_of("generated", "made", "licensed"),
            "license": _LINE,
        },
        {
            "tool": _LINE,
            "model": _LINE,
            "seed": {"type": ["integer", "string"], "description": "a number or a text"},
        },
    ),
}


# -- reading and writing -------------------------------------------------------
def read_header(text: str, kind: str, file: str) -> tuple[dict, str, int]:
    """Return the header, the body and the line number of the first body line."""

    def malformed(message: str, line: int = 1) -> DocumentFormatError:
        return DocumentFormatError([CheckProblem(ERROR, "malformed-header", None, file, line, message)])

    lines = text.split("\n")
    end = next((i for i, line in enumerate(lines) if i and line.rstrip() == _FENCE), None)
    if lines[0].rstrip() != _FENCE or end is None:
        raise malformed("the file must start with a `---` YAML header")
    try:
        header = yaml.safe_load("\n".join(lines[1:end]))
    # PyYAML lets ValueError (impossible dates) and RecursionError (deep nesting) escape.
    except (yaml.YAMLError, ValueError, RecursionError) as e:
        mark = getattr(e, "problem_mark", None)
        reason = getattr(e, "problem", None) or e
        raise malformed(f"invalid YAML header: {reason}", mark.line + 2 if mark else 1) from e
    if not isinstance(header, dict) or not all(isinstance(key, str) for key in header):
        raise malformed("the header must be a list of `key: value` lines")
    if problems := header_problems(header, kind, file):
        raise DocumentFormatError(problems)
    return header, "\n".join(lines[end + 1:]), end + 2


def header_problems(header: dict, kind: str, file: str) -> list[CheckProblem]:
    messages: dict[str, str] = {}  # one for each key
    for error in jsonschema.Draft202012Validator(SCHEMAS[kind]).iter_errors(header):
        if error.path:
            key = str(error.path[0])
            schema = error.schema if len(error.path) == 1 else SCHEMAS[kind]["properties"][key]
            expected = schema.get("description") or SCHEMAS[kind]["properties"][key]["description"]
            messages.setdefault(key, f"invalid `{key}` {short_repr(header[key])}, expected {expected}")
        else:  # a missing or an unknown key
            messages.setdefault(error.message, f"the header is wrong: {error.message}")
    return [
        CheckProblem(
            ERROR, "unknown-status" if key == "status" else "malformed-header", None, file, 1, message
        )
        for key, message in messages.items()
    ]


def render_header(header: dict) -> str:
    """The header block, ready to be followed by a body."""
    out = [_FENCE + "\n"]
    for key, value in header.items():
        out.append(
            yaml.safe_dump(
                {key: value},
                # None: keep `key:` on its own line but write its value as [a, b].
                default_flow_style=None if isinstance(value, (list, dict)) else False,
                allow_unicode=True,
                sort_keys=False,
                width=float("inf"),
            )
        )
    out.append(_FENCE + "\n")
    return "".join(out)
