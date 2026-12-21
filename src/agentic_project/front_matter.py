"""The YAML header at the top of each Markdown file, and the body below it."""
from __future__ import annotations

import yaml

_FENCE = "---"


class FrontMatterError(ValueError):
    def __init__(self, message: str, line: int) -> None:
        super().__init__(message)
        self.line = line


def split(text: str) -> tuple[str | None, str, int]:
    """Return (header YAML or None, body, line number of the first body line)."""
    lines = text.split("\n")
    if lines[0].rstrip() == _FENCE:
        for i, line in enumerate(lines[1:], start=1):
            if line.rstrip() == _FENCE:
                return "\n".join(lines[1:i]), "\n".join(lines[i + 1:]), i + 2
    return None, text, 1


def parse(header: str) -> tuple[dict, dict[str, int]]:
    """Return the header's values, and the line of each key in the file."""
    try:
        data = yaml.safe_load(header)
        node = yaml.compose(header, Loader=yaml.SafeLoader)
    # Besides YAMLError, PyYAML lets ValueError (impossible dates) and
    # RecursionError (deep nesting) escape.
    except (yaml.YAMLError, ValueError, RecursionError) as e:
        mark = getattr(e, "problem_mark", None)
        reason = getattr(e, "problem", None) or str(e) or type(e).__name__
        raise FrontMatterError(f"invalid YAML header: {reason}", mark.line + 2 if mark else 1) from e
    if not isinstance(data, dict):
        raise FrontMatterError("the header must be a list of `key: value` lines", 1)
    lines: dict[str, int] = {}
    for key, _ in node.value:
        line = key.start_mark.line + 2
        if key.value in lines:  # YAML would silently keep the last one
            raise FrontMatterError(f"duplicate header key {key.value!r}", line)
        lines[key.value] = line
    return data, lines


def render(data: dict) -> str:
    """The header block for `data`, ready to be followed by a body."""
    out = [_FENCE + "\n"]
    for key, value in data.items():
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


def check_body(body: object) -> None:
    """Reject a body that is not a string or that brings its own header."""
    if not isinstance(body, str):
        raise TypeError("body must be a string")
    if body.split("\n", 1)[0].lstrip("\ufeff").rstrip() == _FENCE:
        raise ValueError("body must not contain a header: the library writes it")
