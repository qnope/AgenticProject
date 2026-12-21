"""The problem objects reported by readers and by `Project.check()`."""
from __future__ import annotations

from dataclasses import asdict, dataclass

ERROR = "error"
WARNING = "warning"


@dataclass(frozen=True)
class CheckProblem:
    severity: str  # ERROR or WARNING
    code: str  # stable, machine-readable kind of problem
    id: str | None  # the need, rule or story concerned, if any
    file: str  # relative to the project directory, with "/" separators
    line: int | None
    message: str

    def to_dict(self) -> dict:
        return asdict(self)

    def __str__(self) -> str:
        where = self.file if self.line is None else f"{self.file}:{self.line}"
        what = f"{self.id}: " if self.id else ""
        return f"{where}: {self.severity}: {what}{self.message} [{self.code}]"
