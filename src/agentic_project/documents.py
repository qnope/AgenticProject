"""PRD, functional and technical documents: handles, writing and approval."""
from __future__ import annotations

from collections.abc import Collection, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from . import front_matter
from .approval import approval_fingerprints, is_approved, require_approved_prd
from .composition import default_title, document_body, elements_body, updated_body
from .elements import ElementReader, Elements
from .errors import DocumentFormatError, UnknownIdentifierError, WorkflowError
from .headers import APPROVED, DRAFT, FUNCTIONAL, PRD, TECHNICAL, is_functional_prefix
from .identifiers import ASSET, NEED, NEED_PREFIX, RULE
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
from .markdown import Content
from .objects import FunctionalDoc, PrdDoc, TechnicalDoc
from .snapshot import ParsedFile, Snapshot, document_paths, parse_file, require_valid
from .storage import read_text, write_atomic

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
    def content(self) -> PrdDoc | FunctionalDoc | TechnicalDoc:
        """The document as an object, to read it or to change it and `project.write()` it."""
        text, file = read_text(self._path), self._path.relative_to(self._project.path).as_posix()
        if self._kind == PRD:
            return PrdDoc.from_markdown(text, file)
        content = TechnicalDoc.from_markdown(text, file)
        content.name = self._path.stem
        return content

    @property
    @locked
    def is_approved(self) -> bool:
        """Whether the document is approved and nothing it relies on has changed since."""
        return is_approved(self._parsed(), Snapshot(self._project.path))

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
        self._check_links(parsed, snapshot)
        header = {**parsed.header, "status": APPROVED}
        header.update(approval_fingerprints(parsed, snapshot))
        write_atomic(self._path, front_matter.render(header) + parsed.body)

    def _check_links(self, parsed: ParsedFile, snapshot: Snapshot) -> None:
        """Refuse to approve a document that relies on unknown or unapproved elements."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Document) and other._path == self._path

    def __hash__(self) -> int:
        return hash(self._path)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._path.relative_to(self._project.path).as_posix()!r})"


class ElementsDocument(Document):
    """A document that defines elements: the PRD, a functional document or an inventory."""

    @locked
    def update(self, elements: Elements) -> list[str]:
        """Change or add elements, leaving the rest of the document as it is.

        `elements` is what the project's `write_*` methods take, without groups.
        Returns the identifiers concerned. The document becomes a draft.
        """
        parsed = self._parsed()
        require_valid([parsed])
        snapshot = Snapshot(self._project.path)
        reader = self._reader(parsed, snapshot)
        body = updated_body(parsed, reader, elements)
        updated = [e.id for e in reader.elements]
        own = {i.id for i in parsed.items}
        for identifier in updated:
            if identifier not in own and identifier in reader.existing:
                raise ValueError(f"{identifier} is in {reader.existing[identifier].file}")
        if updated:
            header = {k: v for k, v in parsed.header.items() if not k.startswith("approved_")}
            header["status"] = DRAFT
            write_atomic(self._path, front_matter.render(header) + body)
        return updated

    def _reader(self, parsed: ParsedFile, snapshot: Snapshot) -> ElementReader:
        """The reader of new elements. Raises if the document cannot be written now."""
        return element_reader(snapshot, NEED, NEED_PREFIX)


class FunctionalDocument(ElementsDocument):
    def _reader(self, parsed: ParsedFile, snapshot: Snapshot) -> ElementReader:
        require_approved_prd(snapshot, f"update {parsed.file}")
        return element_reader(snapshot, RULE, parsed.header["prefix"])

    def _check_links(self, parsed: ParsedFile, snapshot: Snapshot) -> None:
        require_known_sources(parsed, snapshot.needs.keys(), "needs")

    @property
    def content(self) -> FunctionalDoc:
        file = self._path.relative_to(self._project.path).as_posix()
        content = FunctionalDoc.from_markdown(read_text(self._path), file)
        for name in (None, self._path.stem):
            if _functional_path(self._project.path, content.domain, name) == self._path:
                content.name = name
                break
        else:
            content.unplaced.append(f"{file} is not a file name that write() would choose")
        return content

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


def require_known_sources(parsed: ParsedFile, known: Collection[str], what: str) -> None:
    cited = {s for item in parsed.items for s in item.sources}
    if unknown := sorted(cited - set(known)):
        raise UnknownIdentifierError(
            f"{parsed.file} cites {what} that do not exist: {', '.join(unknown)}"
        )


def title_of(parsed: ParsedFile) -> str:
    """The first level-one heading, or the file name without extension."""
    for line in parsed.body.split("\n"):
        if line.startswith("# ") and line[2:].strip():
            return line[2:].strip()
    return parsed.path.stem


def list_documents(project: Project, kind: str) -> list[Document]:
    cls = {PRD: ElementsDocument, FUNCTIONAL: FunctionalDocument, TECHNICAL: Document}[kind]
    return [cls(project, path, kind) for path in document_paths(project.path, kind)]


def element_reader(snapshot: Snapshot, kind: str, prefix: str) -> ElementReader:
    existing = {NEED: snapshot.needs, RULE: snapshot.rules, ASSET: snapshot.assets}[kind]
    return ElementReader(kind, prefix, existing, snapshot.used_ids)


def text_only(title: str | None, sections: Mapping | None = None) -> None:
    if title is not None or sections is not None:
        raise ValueError("title and sections cannot be added to a text: put them in it")


def write_prd(
    project: Project,
    needs: Elements | str,
    title: str | None,
    sections: Mapping[str, Content] | None,
) -> ElementsDocument:
    snapshot = Snapshot(project.path)
    if isinstance(needs, str):
        text_only(title, sections)
        body = needs
    else:
        reader = element_reader(snapshot, NEED, NEED_PREFIX)
        title = default_title(project.path.name) if title is None else title
        body = elements_body(reader, needs, title, {} if sections is None else sections)
    front_matter.check_body(body)
    kept = parse_items(body, NEED, PRD_FILE)
    refuse_lost_ids(snapshot.prd, {i.id for i in kept.items} | kept.broken_ids)
    path = project.path / PRD_FILE
    write_atomic(path, front_matter.render({"status": DRAFT}) + body)
    return ElementsDocument(project, path, PRD)


def write_technical_doc(
    project: Project, name: str, content: Content, title: str | None
) -> Document:
    name = name.removesuffix(".md") if isinstance(name, str) else name
    check_name(name, "document")
    file = markdown_name(name)
    if file.casefold() == INDEX_FILE:
        raise ValueError(f"{TECHNICAL_DIR}/{INDEX_FILE} is generated")
    if isinstance(content, str):
        text_only(title)
        body = content
    else:
        body = document_body(default_title(name) if title is None else title, content)
    front_matter.check_body(body)
    require_approved_prd(Snapshot(project.path), "write a technical document")
    path = project.path / TECHNICAL_DIR / file
    write_atomic(path, front_matter.render({"status": DRAFT}) + body)
    return Document(project, path, TECHNICAL)


def write_functional_doc(
    project: Project,
    domain: str,
    prefix: str,
    rules: Elements | str,
    name: str | None,
    title: str | None,
    sections: Mapping[str, Content] | None,
) -> FunctionalDocument:
    check_functional_domain(domain)
    if not is_functional_prefix(prefix):
        raise ValueError(f"Invalid or reserved prefix: {prefix!r}")
    if name is not None:
        name = name.removesuffix(".md") if isinstance(name, str) else name
        check_name(name, "document")
    snapshot = Snapshot(project.path)
    if isinstance(rules, str):
        text_only(title, sections)
        body = rules
    else:
        reader = element_reader(snapshot, RULE, prefix)
        title = default_title(name or domain) if title is None else title
        body = elements_body(reader, rules, title, {} if sections is None else sections)
    front_matter.check_body(body)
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
    refuse_lost_ids(replaced, kept | {i.id for i in found.items} | found.broken_ids)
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


def refuse_lost_ids(replaced: ParsedFile | None, kept: set[str]) -> None:
    """An identifier that vanished could be given again to something else."""
    if replaced is None:
        return
    if lost := sorted(replaced.ids - kept):
        raise WorkflowError(
            f"The new content of {replaced.file} drops {', '.join(lost)}: "
            "keep every element, `obsolete` if it is abandoned, "
            "or call update() to change only some of them"
        )
