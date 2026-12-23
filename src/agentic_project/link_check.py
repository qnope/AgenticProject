"""Control of the links from one element to another."""
from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator

from .identifiers import ASSET, STORY, kind_of
from .problems import ERROR, CheckProblem
from .snapshot import ParsedFile


def broken_ids(files: Iterable[ParsedFile | None]) -> set[str]:
    """Identifiers of malformed elements: already reported, so not also "unknown"."""
    return {i for f in files if f for i in f.broken_ids}


def check_targets(
    owner: str, file: str, line: int, targets: Iterable[str], kinds: tuple[str, ...], known: Collection[str]
) -> Iterator[CheckProblem]:
    """Links must lead to elements that exist and are of one of `kinds`."""
    for target in targets:
        if kind_of(target) not in kinds:
            expected = " or ".join(map(_with_article, kinds))
            message = f"{target} is {_with_article(kind_of(target))}, {expected} is expected here"
            yield CheckProblem(ERROR, "wrong-link-type", owner, file, line, message)
        elif target not in known:
            code = "unknown-dependency" if kinds == (STORY,) else "unknown-id"
            yield CheckProblem(ERROR, code, owner, file, line, f"{target} does not exist")


def _with_article(kind: str) -> str:
    return f"an {kind}" if kind == ASSET else f"a {kind}"
