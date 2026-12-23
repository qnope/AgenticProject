"""Whether an approval still holds: fingerprints recorded against current ones."""
from __future__ import annotations

from collections.abc import Iterator

from .errors import WorkflowError
from .headers import APPROVED, ART_DIRECTION, ASSETS, FUNCTIONAL
from .items import fingerprint
from .problems import ERROR, CheckProblem
from .snapshot import ParsedFile, Snapshot


def approval_fingerprints(parsed: ParsedFile, snapshot: Snapshot) -> dict:
    """The header entries to record when `parsed` is approved."""
    entries: dict = {"approved_body": fingerprint(parsed.body)}
    cited = sorted({s for item in parsed.items for s in getattr(item, "sources", ())})
    if parsed.kind in (FUNCTIONAL, ASSETS):
        needs = snapshot.needs
        entries["approved_needs"] = {s: needs[s].fingerprint for s in cited if s in needs}
    if parsed.kind == ASSETS:
        rules = snapshot.rules
        entries["approved_rules"] = {s: rules[s].fingerprint for s in cited if s in rules}
    if parsed.kind == ART_DIRECTION:
        entries["approved_references"] = snapshot.references
    return entries


def outdated_approval(parsed: ParsedFile, snapshot: Snapshot) -> list[CheckProblem]:
    """Why the approval of a document no longer holds; empty if it does, or for a draft."""
    if parsed.header is None or parsed.header["status"] != APPROVED:
        return []
    line = parsed.line_of("status")
    return [
        CheckProblem(ERROR, code, identifier, parsed.file, line, message)
        for code, identifier, message in _changes(parsed, snapshot)
    ]


def _changes(parsed: ParsedFile, snapshot: Snapshot) -> Iterator[tuple[str, str | None, str]]:
    header = parsed.header
    if header.get("approved_body") != fingerprint(parsed.body):
        message = "approved, then modified: it must be approved again"
        yield "modified-after-approval", None, message
    for key, what in (("approved_needs", "need"), ("approved_rules", "rule")):
        if not header.get(key):
            continue
        known = snapshot.needs if what == "need" else snapshot.rules
        for identifier, recorded in header[key].items():
            if identifier in known and known[identifier].fingerprint != recorded:
                message = (
                    f"this {what} has changed since the document was approved: "
                    "review the document and approve it again"
                )
                yield f"{what}-changed", identifier, message
    if parsed.kind == ART_DIRECTION:
        recorded, current = header.get("approved_references", {}), snapshot.references
        for name in sorted(recorded.keys() | current.keys()):
            if recorded.get(name) != current.get(name):
                verb = "added" if name not in recorded else (
                    "removed" if name not in current else "replaced"
                )
                message = f"reference {name} {verb} since the approval: approve the direction again"
                yield "reference-changed", None, message


def is_approved(parsed: ParsedFile, snapshot: Snapshot) -> bool:
    return (
        parsed.header is not None
        and parsed.header["status"] == APPROVED
        and not parsed.problems
        and not outdated_approval(parsed, snapshot)
    )


def require_approved(files: list[ParsedFile], snapshot: Snapshot, action: str) -> None:
    waiting = [f.file for f in files if not is_approved(f, snapshot)]
    if waiting:
        raise WorkflowError(
            f"Cannot {action}: not approved, or changed since approval: {', '.join(waiting)}"
        )


def require_approved_prd(snapshot: Snapshot, action: str) -> None:
    if snapshot.prd is None:
        raise WorkflowError(f"Cannot {action}: the project has no PRD")
    require_approved([snapshot.prd], snapshot, action)


def require_approved_direction(snapshot: Snapshot, action: str) -> None:
    if snapshot.direction is None:
        raise WorkflowError(f"Cannot {action}: the project has no art direction")
    require_approved([snapshot.direction], snapshot, action)
