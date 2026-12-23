"""Reads the Markdown files of a project, collecting faults instead of stopping."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from . import front_matter
from .errors import DocumentFormatError
from .headers import ART_DIRECTION, ASSETS, BACKLOG, FUNCTIONAL, PRD, TECHNICAL, header_faults
from .identifiers import ASSET, ASSET_PREFIX, NEED, RULE, kind_of
from .items import Asset, Need, Rule, parse_items
from .layout import (
    ART_DIR,
    ART_DIRECTION_FILE,
    ASSETS_DIR,
    BACKLOG_DIR,
    FUNCTIONAL_DIR,
    INDEX_FILE,
    INVENTORY_DIR,
    PRD_FILE,
    REFERENCES_DIR,
    TECHNICAL_DIR,
)
from .problems import ERROR, CheckProblem
from .storage import file_hash, read_text

_LINKS = (
    "covers", "removes", "uses", "depends_on", "started_rules", "approved_needs", "approved_rules",
)
_ELEMENTS = {PRD: NEED, FUNCTIONAL: RULE, ASSETS: ASSET}  # what each kind of file defines


@dataclass
class ParsedFile:
    kind: str
    path: Path
    file: str  # relative to the project, with "/" separators
    header: dict | None = None  # None when it is malformed
    key_lines: dict[str, int] = field(default_factory=dict)
    body: str = ""
    body_line: int = 1
    items: list = field(default_factory=list)  # Need, Rule or Asset
    broken_ids: set[str] = field(default_factory=set)  # defined by a malformed line or header
    problems: list[CheckProblem] = field(default_factory=list)

    @property
    def ids(self) -> set[str]:
        """Identifiers this file defines, properly or not."""
        own = {self.header["id"]} if self.kind == BACKLOG and self.header else set()
        return own | {i.id for i in self.items} | self.broken_ids

    def line_of(self, key: str) -> int:
        return self.key_lines.get(key, 1)

    def fault(self, code: str, message: str, line: int, identifier: str | None = None) -> None:
        self.problems.append(CheckProblem(ERROR, code, identifier, self.file, line, message))


def parse_file(root: Path, path: Path, kind: str) -> ParsedFile:
    file = path.relative_to(root).as_posix()
    try:
        return parse_text(read_text(path), kind, path, file)
    except UnicodeDecodeError as e:
        parsed = ParsedFile(kind, path, file)
        own_id = _id_from_name(path, kind)
        parsed.broken_ids.update({own_id} if own_id else ())
        line = e.object[: e.start].count(b"\n") + 1
        parsed.fault("malformed-file", "the file is not valid UTF-8", line, own_id)
        return parsed


def _id_from_name(path: Path, kind: str) -> str | None:
    return path.stem if kind == BACKLOG and kind_of(path.stem) else None


def parse_text(text: str, kind: str, path: Path, file: str) -> ParsedFile:
    parsed = ParsedFile(kind, path, file)
    own_id = _id_from_name(path, kind)
    if own_id:
        parsed.broken_ids.add(own_id)  # until the header proves to be valid
    header, parsed.body, parsed.body_line = front_matter.split(text)
    data: dict = {}
    if header is None:
        parsed.fault("malformed-header", "the file must start with a `---` YAML header", 1, own_id)
    else:
        try:
            data, parsed.key_lines = front_matter.parse(header)
        except front_matter.FrontMatterError as e:
            parsed.fault("malformed-header", str(e), e.line, own_id)
        else:
            faults = header_faults(kind, data)
            for key, code, message in faults:
                parsed.fault(code, message, parsed.line_of(str(key)), own_id)
            if not faults:
                parsed.header = data
                parsed.broken_ids.clear()
    if kind in _ELEMENTS:
        prefix = data.get("prefix") if isinstance(data.get("prefix"), str) else None
        prefix = ASSET_PREFIX if kind == ASSETS else prefix
        found = parse_items(parsed.body, _ELEMENTS[kind], parsed.file, parsed.body_line, prefix)
        parsed.items = found.items
        parsed.broken_ids |= found.broken_ids
        parsed.problems += found.problems
    return parsed


def require_valid(files: Iterable[ParsedFile]) -> None:
    problems = [p for f in files for p in f.problems]
    if problems:
        raise DocumentFormatError(problems)


def require_consistent(snapshot: Snapshot) -> None:
    """A file generated from half-read documents would hide elements: refuse instead."""
    require_valid(snapshot.files)
    if duplicates := list(snapshot.duplicates()):
        raise DocumentFormatError(duplicates)


def document_paths(root: Path, kind: str) -> list[Path]:
    """The files of one kind, without the generated indexes."""
    if kind == PRD:
        paths = [root / PRD_FILE]
    elif kind == TECHNICAL:
        paths = list((root / TECHNICAL_DIR).glob("*.md"))
    elif kind == ART_DIRECTION:
        paths = [root / ART_DIR / ART_DIRECTION_FILE]
    elif kind == ASSETS:
        paths = list((root / ART_DIR / INVENTORY_DIR).glob("*.md"))
    else:
        paths = list((root / (FUNCTIONAL_DIR if kind == FUNCTIONAL else BACKLOG_DIR)).rglob("*.md"))
    generated = {root / FUNCTIONAL_DIR / INDEX_FILE, root / TECHNICAL_DIR / INDEX_FILE}
    return sorted(p for p in paths if p.is_file() and p not in generated)


def reference_paths(root: Path) -> list[Path]:
    """Images and sounds of reference, without the hidden files of the system."""
    base = root / ART_DIR / REFERENCES_DIR
    return sorted(
        p
        for p in base.rglob("*")
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(base).parts)
    )


class Snapshot:
    """The project's Markdown files as they are now; each kind is read once, on demand."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _files(self, kind: str) -> list[ParsedFile]:
        return [parse_file(self.root, p, kind) for p in document_paths(self.root, kind)]

    @cached_property
    def prd(self) -> ParsedFile | None:
        return next(iter(self._files(PRD)), None)

    @cached_property
    def functional(self) -> list[ParsedFile]:
        return self._files(FUNCTIONAL)

    @cached_property
    def technical(self) -> list[ParsedFile]:
        return self._files(TECHNICAL)

    @cached_property
    def direction(self) -> ParsedFile | None:
        return next(iter(self._files(ART_DIRECTION)), None)

    @cached_property
    def inventories(self) -> list[ParsedFile]:
        return self._files(ASSETS)

    @cached_property
    def references(self) -> dict[str, str]:
        """Fingerprint of each reference file, by its path in the references folder."""
        base = self.root / ART_DIR / REFERENCES_DIR
        paths = reference_paths(self.root)
        return {p.relative_to(base).as_posix(): file_hash(p)[:12] for p in paths}

    @property
    def art(self) -> list[ParsedFile]:
        """Documents of the artistic branch, none if the project does without it."""
        return ([self.direction] if self.direction else []) + self.inventories

    @cached_property
    def stories(self) -> list[ParsedFile]:
        return self._files(BACKLOG)

    @property
    def files(self) -> list[ParsedFile]:
        prd = [self.prd] if self.prd else []
        return prd + self.functional + self.technical + self.art + self.stories

    @cached_property
    def needs(self) -> dict[str, Need]:
        """Well-formed needs by identifier; the first definition wins."""
        return _first_by_id(self.prd.items if self.prd else [])

    @cached_property
    def rules(self) -> dict[str, Rule]:
        return _first_by_id(r for f in self.functional for r in f.items)

    @cached_property
    def assets(self) -> dict[str, Asset]:
        return _first_by_id(a for f in self.inventories for a in f.items)

    @property
    def used_ids(self) -> set[str]:
        """Every identifier defined anywhere, or cited by a link."""
        used: set[str] = set()
        for parsed in self.files:
            used |= parsed.ids
            if parsed.kind == BACKLOG:
                used.add(parsed.path.stem)
            for item in parsed.items:
                used.update(getattr(item, "sources", ()))
            for key in _LINKS:
                used.update((parsed.header or {}).get(key, ()))
        # Files outlive an inventory deleted by hand.
        used.update(p.name for p in (self.root / ASSETS_DIR).glob("**/ART-*") if kind_of(p.name))
        return used

    def duplicates(self, files: list[ParsedFile] | None = None) -> Iterator[CheckProblem]:
        """One problem for each definition of an identifier after the first one."""
        first: dict[str, str] = {}
        for parsed in self.files if files is None else files:
            if parsed.kind == BACKLOG:
                own = [(parsed.header["id"], parsed.line_of("id"))] if parsed.header else []
            else:
                own = [(i.id, i.line) for i in parsed.items]
            for identifier, line in own:
                where = f"{parsed.file}:{line}"
                if identifier in first:
                    message = f"already defined at {first[identifier]}"
                    yield CheckProblem(ERROR, "duplicate-id", identifier, parsed.file, line, message)
                else:
                    first[identifier] = where


def _first_by_id(items: Iterable) -> dict:
    result: dict = {}
    for item in items:
        result.setdefault(item.id, item)
    return result
