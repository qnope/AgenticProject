class InvalidProjectError(Exception):
    """project.json does not match the schema or is inconsistent."""


class CyclicDependencyError(ValueError):
    """A task dependency would introduce a cycle (or is invalid)."""


class SpecAlreadyExistsError(Exception):
    """spec.md already exists."""


class TaskDoneError(Exception):
    """The task is Done, its state can no longer change."""


class DocumentFormatError(ValueError):
    """A Markdown file is malformed; `problems` locates every fault found."""

    def __init__(self, problems) -> None:
        self.problems = list(problems)
        super().__init__("\n".join(str(p) for p in self.problems))


class UnknownIdentifierError(LookupError):
    """An identifier refers to nothing in the project, or to the wrong kind of element."""


class WorkflowError(Exception):
    """The operation is not allowed at this point of the document chain."""


class AssetRejectedError(ValueError):
    """Delivered files do not respect the specification; `reasons` lists every fault."""

    def __init__(self, identifier: str, reasons) -> None:
        self.reasons = list(reasons)
        super().__init__(f"{identifier} is refused: " + "; ".join(self.reasons))


class ProjectNotFoundError(LookupError):
    """No project has this name."""
