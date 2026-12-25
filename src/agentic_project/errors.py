"""Exceptions of the library, and the problems that readers and `Project.check()` report."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass

ERROR = "error"
WARNING = "warning"


@dataclass(frozen=True)
class CheckProblem:
    severity: str  # ERROR or WARNING
    code: str  # stable, machine-readable kind of problem
    id: str | None  # the element or story concerned, if any
    file: str  # relative to the project directory, with "/" separators
    line: int | None
    message: str

    def to_dict(self) -> dict:
        return asdict(self)

    def __str__(self) -> str:
        where = self.file if self.line is None else f"{self.file}:{self.line}"
        what = f"{self.id}: " if self.id else ""
        return f"{where}: {self.severity}: {what}{self.message} [{self.code}]"


class InvalidProjectError(Exception):
    """project.json is not valid JSON or does not match the schema."""


class DocumentFormatError(ValueError):
    """A Markdown file is malformed; `problems` locates every fault found."""

    def __init__(self, problems: Iterable[CheckProblem]) -> None:
        self.problems = list(problems)
        super().__init__("\n".join(map(str, self.problems)))


class UnknownIdentifierError(LookupError):
    """An identifier or a name refers to nothing, or to the wrong kind of element."""


class WorkflowError(Exception):
    """The operation is not allowed at this point of the document chain."""


class AssetRejectedError(ValueError):
    """Delivered files do not respect the specification; `reasons` lists every fault."""

    def __init__(self, identifier: str, reasons: Iterable[str]) -> None:
        self.reasons = list(reasons)
        super().__init__(f"{identifier} is refused: " + "; ".join(self.reasons))
