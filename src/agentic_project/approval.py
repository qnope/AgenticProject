"""Whether an approval still holds: fingerprints recorded against current ones."""
from __future__ import annotations

from .errors import WorkflowError
from .headers import APPROVED, FUNCTIONAL
from .items import Need, fingerprint
from .problems import ERROR, CheckProblem
from .snapshot import ParsedFile, Snapshot


def approval_fingerprints(parsed: ParsedFile, needs: dict[str, Need]) -> dict:
    """The header entries to record when `parsed` is approved."""
    entries: dict = {"approved_body": fingerprint(parsed.body)}
    if parsed.kind == FUNCTIONAL:
        cited = sorted({s for rule in parsed.items for s in rule.sources})
        entries["approved_needs"] = {s: needs[s].fingerprint for s in cited}
    return entries


def outdated_approval(parsed: ParsedFile, needs: dict[str, Need]) -> list[CheckProblem]:
    """Why the approval of a document no longer holds; empty if it does, or for a draft."""
    if parsed.header is None or parsed.header["status"] != APPROVED:
        return []
    line = parsed.line_of("status")
    problems = []
    if parsed.header.get("approved_body") != fingerprint(parsed.body):
        message = "approved, then modified: it must be approved again"
        problems.append(
            CheckProblem(ERROR, "modified-after-approval", None, parsed.file, line, message)
        )
    for identifier, recorded in parsed.header.get("approved_needs", {}).items():
        if identifier in needs and needs[identifier].fingerprint != recorded:
            message = (
                "this need has changed since the document was approved: "
                "review the document and approve it again"
            )
            problems.append(
                CheckProblem(ERROR, "need-changed", identifier, parsed.file, line, message)
            )
    return problems


def is_approved(parsed: ParsedFile, needs: dict[str, Need]) -> bool:
    return (
        parsed.header is not None
        and parsed.header["status"] == APPROVED
        and not parsed.problems
        and not outdated_approval(parsed, needs)
    )


def require_approved(files: list[ParsedFile], snapshot: Snapshot, action: str) -> None:
    waiting = [f.file for f in files if not is_approved(f, snapshot.needs)]
    if waiting:
        raise WorkflowError(
            f"Cannot {action}: not approved, or changed since approval: {', '.join(waiting)}"
        )


def require_approved_prd(snapshot: Snapshot, action: str) -> None:
    if snapshot.prd is None:
        raise WorkflowError(f"Cannot {action}: the project has no PRD")
    require_approved([snapshot.prd], snapshot, action)
