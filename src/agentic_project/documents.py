"""PRD, functional and technical documents: handles, writing and approval."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from . import front_matter
from .approval import approval_fingerprints, is_approved, require_approved_prd
from .errors import DocumentFormatError, UnknownIdentifierError, WorkflowError
from .headers import APPROVED, DRAFT, FUNCTIONAL, PRD, TECHNICAL, is_functional_prefix
from .identifiers import NEED, RULE
from .items import Rule, parse_items
from .layout import (
    FUNCTIONAL_DIR,
    INDEX_FILE,
    PRD_FILE,
    TECHNICAL_DIR,
    check_functional_domain,
    check_name,
    markdown_name,
)
from .locking import locked
from .snapshot import ParsedFile, Snapshot, document_paths, parse_file, require_valid
from .storage import write_atomic

if TYPE_CHECKING:
    from .project import Project


class Document:
    """A view on one Markdown document; every access reads the file again."""

    def __init__(self, project: Project, path: Path, kind: str) -> None:
        self._project = project
        self._path = path
        self._kind = kind

    def _parsed(self) -> ParsedFile:
        return parse_file(self._project.path, self._path, self._kind)

    def _header(self) -> dict:
        parsed = self._parsed()
        if parsed.header is None:
            raise DocumentFormatError(parsed.problems)
        return parsed.header

    @property
    def path(self) -> Path:
        return self._path

    @property
    def body(self) -> str:
        """The content below the header, readable even if its elements are malformed."""
        parsed = self._parsed()
        if parsed.header is None:
            raise DocumentFormatError(parsed.problems)
        return parsed.body

    @property
    def title(self) -> str:
        return title_of(self._parsed())

    @property
    def status(self) -> str:
        """`draft` or `approved`, as written in the header."""
        return self._header()["status"]

    @property
    @locked
    def is_approved(self) -> bool:
        """Whether the document is approved and nothing it relies on has changed since."""
        return is_approved(self._parsed(), Snapshot(self._project.path).needs)

    @locked
    def approve(self) -> None:
        """Approve the current content, recording the fingerprints that detect changes."""
        parsed = self._parsed()
        require_valid([parsed])
        snapshot = Snapshot(self._project.path)
        if self._kind != PRD:
            require_approved_prd(snapshot, f"approve {parsed.file}")
        duplicates = [p for p in snapshot.duplicates() if p.id in parsed.ids]
        if duplicates:
            raise DocumentFormatError(duplicates)
        if self._kind == FUNCTIONAL:
            cited = {s for rule in parsed.items for s in rule.sources}
            if unknown := sorted(cited - snapshot.needs.keys()):
                raise UnknownIdentifierError(
                    f"{parsed.file} cites needs that do not exist: {', '.join(unknown)}"
                )
        header = {**parsed.header, "status": APPROVED}
        header.update(approval_fingerprints(parsed, snapshot.needs))
        write_atomic(self._path, front_matter.render(header) + parsed.body)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Document) and other._path == self._path

    def __hash__(self) -> int:
        return hash(self._path)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._path.relative_to(self._project.path).as_posix()!r})"


class FunctionalDocument(Document):
    @property
    def domain(self) -> str:
        return self._header()["domain"]

    @property
    def prefix(self) -> str:
        return self._header()["prefix"]

    @property
    def rules(self) -> list[Rule]:
        parsed = self._parsed()
        require_valid([parsed])
        return parsed.items


def title_of(parsed: ParsedFile) -> str:
    """The first level-one heading, or the file name without extension."""
    for line in parsed.body.split("\n"):
        if line.startswith("# ") and line[2:].strip():
            return line[2:].strip()
    return parsed.path.stem


def list_documents(project: Project, kind: str) -> list[Document]:
    cls = FunctionalDocument if kind == FUNCTIONAL else Document
    return [cls(project, path, kind) for path in document_paths(project.path, kind)]


def write_prd(project: Project, body: str) -> Document:
    front_matter.check_body(body)
    snapshot = Snapshot(project.path)
    kept = parse_items(body, NEED, PRD_FILE)
    _refuse_lost_ids(snapshot.prd, {i.id for i in kept.items} | kept.broken_ids)
    path = project.path / PRD_FILE
    write_atomic(path, front_matter.render({"status": DRAFT}) + body)
    return Document(project, path, PRD)


def write_technical_doc(project: Project, name: str, body: str) -> Document:
    name = name.removesuffix(".md") if isinstance(name, str) else name
    check_name(name, "document")
    file = markdown_name(name)
    if file.casefold() == INDEX_FILE:
        raise ValueError(f"{TECHNICAL_DIR}/{INDEX_FILE} is generated")
    front_matter.check_body(body)
    require_approved_prd(Snapshot(project.path), "write a technical document")
    path = project.path / TECHNICAL_DIR / file
    write_atomic(path, front_matter.render({"status": DRAFT}) + body)
    return Document(project, path, TECHNICAL)


def write_functional_doc(
    project: Project, domain: str, prefix: str, body: str, name: str | None = None
) -> FunctionalDocument:
    check_functional_domain(domain)
    if not is_functional_prefix(prefix):
        raise ValueError(f"Invalid or reserved prefix: {prefix!r}")
    if name is not None:
        name = name.removesuffix(".md") if isinstance(name, str) else name
        check_name(name, "document")
    front_matter.check_body(body)
    snapshot = Snapshot(project.path)
    require_approved_prd(snapshot, "write a functional document")

    path = _functional_path(project.path, domain, name)
    replaced = None
    kept: set[str] = set()
    for parsed in snapshot.functional:
        if parsed.path == path:
            replaced = parsed
            if parsed.header and parsed.header["domain"] != domain:
                raise ValueError(f"{parsed.file} belongs to {parsed.header['domain']!r}")
            continue
        kept |= parsed.ids
        if parsed.header and (parsed.header["domain"] == domain) != (
            parsed.header["prefix"] == prefix
        ):
            raise ValueError(
                f"A domain has one prefix of its own, but {parsed.file} pairs "
                f"{parsed.header['domain']!r} with {parsed.header['prefix']!r}"
            )
    found = parse_items(body, RULE, path.name, prefix=prefix)
    _refuse_lost_ids(replaced, kept | {i.id for i in found.items} | found.broken_ids)
    header = {"domain": domain, "prefix": prefix, "status": DRAFT}
    write_atomic(path, front_matter.render(header) + body)
    return FunctionalDocument(project, path, FUNCTIONAL)


def _functional_path(root: Path, domain: str, name: str | None) -> Path:
    """`<domain>/<name>.md`; without a name, `<domain>.md` or a split domain's index."""
    base = root / FUNCTIONAL_DIR
    single, folder = base / markdown_name(domain), base / domain
    if name is not None:
        return folder / markdown_name(name)
    return folder / INDEX_FILE if folder.is_dir() and not single.exists() else single


def _refuse_lost_ids(replaced: ParsedFile | None, kept: set[str]) -> None:
    """An identifier that vanished could be given again to something else."""
    if replaced is None:
        return
    if lost := sorted(replaced.ids - kept):
        raise WorkflowError(
            f"The new content of {replaced.file} drops {', '.join(lost)}: "
            "keep abandoned elements with the status `obsolete`"
        )
