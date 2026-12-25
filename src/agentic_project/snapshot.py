"""The contents of a project as they are now, each kind of file read once, on demand."""
from __future__ import annotations

import re
from collections.abc import Iterable
from functools import cached_property
from typing import TYPE_CHECKING

from .documents import (
    ArtDirectionDoc,
    AssetDoc,
    Document,
    FunctionalDoc,
    PrdDoc,
    TechnicalDoc,
)
from .elements import Element
from .errors import ERROR, CheckProblem, DocumentFormatError
from .identifiers import IDENTIFIER, sort_key
from .layout import ART_DIR, FUNCTIONAL_DIR, INDEX_FILE, REFERENCES_DIR, TECHNICAL_DIR
from .stories import StoryDoc
from .storage import file_hash

if TYPE_CHECKING:
    from pathlib import Path

    from .project import Project

DOCUMENTS = (PrdDoc, FunctionalDoc, TechnicalDoc, ArtDirectionDoc, AssetDoc)
_GENERATED = (f"{FUNCTIONAL_DIR}/{INDEX_FILE}", f"{TECHNICAL_DIR}/{INDEX_FILE}")


class Snapshot:
    """Reading raises DocumentFormatError if a file of the kind asked for is malformed."""

    def __init__(self, project: Project) -> None:
        self.project = project
        self.root = project.path
        self._documents: dict[type[Document], list[Document]] = {}

    # -- files -----------------------------------------------------------------
    def read(self, kind: type[Document]) -> list[Document]:
        """Every document of a class, sorted by path."""
        if kind not in self._documents:
            documents, problems = [], []
            generated = [self.root / file for file in _GENERATED]
            for path in sorted(p for p in self.root.glob(kind.PATTERN) if p not in generated):
                try:
                    documents.append(kind.read(self.project, path))
                except DocumentFormatError as e:
                    problems += e.problems
            if problems:
                raise DocumentFormatError(problems)
            self._documents[kind] = documents
        return self._documents[kind]

    @property
    def prd(self) -> PrdDoc | None:
        return next(iter(self.read(PrdDoc)), None)

    @property
    def functional(self) -> list[FunctionalDoc]:
        return self.read(FunctionalDoc)

    @property
    def technical(self) -> list[TechnicalDoc]:
        return self.read(TechnicalDoc)

    @property
    def direction(self) -> ArtDirectionDoc | None:
        return next(iter(self.read(ArtDirectionDoc)), None)

    @property
    def inventories(self) -> list[AssetDoc]:
        return self.read(AssetDoc)

    @cached_property
    def stories(self) -> dict[str, StoryDoc]:
        """By identifier, archived ones included."""
        if problems := self.duplicates(StoryDoc):
            raise DocumentFormatError(problems)
        return {s.id: s for s in sorted(self.read(StoryDoc), key=lambda s: sort_key(s.id))}

    @cached_property
    def references(self) -> dict[str, str]:
        """Fingerprint of each visible file of the references folder, by its path there."""
        paths = {p.relative_to(self._references).as_posix(): p for p in self.reference_paths}
        return {name: file_hash(path)[:12] for name, path in paths.items()}

    @property
    def reference_paths(self) -> list[Path]:
        found = (p for p in self._references.rglob("*") if p.is_file())
        return sorted(p for p in found if "/." not in f"/{p.relative_to(self._references).as_posix()}")

    @property
    def _references(self) -> Path:
        return self.root / ART_DIR / REFERENCES_DIR

    # -- elements ----------------------------------------------------------------
    @cached_property
    def needs(self) -> dict[str, Element]:
        return self._elements(PrdDoc)

    @cached_property
    def rules(self) -> dict[str, Element]:
        return self._elements(FunctionalDoc)

    @cached_property
    def assets(self) -> dict[str, Element]:
        return self._elements(AssetDoc)

    def _elements(self, kind: type[Document]) -> dict[str, Element]:
        """Elements by identifier, in the order of the files; the first definition wins."""
        found: dict[str, Element] = {}
        for document in self.read(kind):
            for element in document.elements:
                found.setdefault(element.id, element)
        return found

    def defining(self, identifiers: Iterable[str]) -> list[Document]:
        """The documents that define some of these elements."""
        wanted = set(identifiers)
        documents = [d for kind in DOCUMENTS for d in self.read(kind)]
        return [d for d in documents if any(e.id in wanted for e in d.elements)]

    def dependencies(self, identifiers: Iterable[str]) -> set[str]:
        """These stories and all those they depend on, directly or not."""
        found: set[str] = set()
        waiting = list(identifiers)
        while waiting:
            current = waiting.pop()
            if current in self.stories and current not in found:
                found.add(current)
                waiting += self.stories[current].depends_on
        return found

    @property
    def used_ids(self) -> set[str]:
        """Every identifier met in a text or in the name of a file, even malformed ones."""
        paths = [*self.root.rglob("*.md")]
        names = " ".join(p.relative_to(self.root).as_posix() for p in paths)
        texts = [p.read_text("utf-8", errors="replace") for p in paths]
        return set(re.findall(rf"\b{IDENTIFIER}\b", " ".join([names, *texts])))

    # -- control -----------------------------------------------------------------
    @property
    def has_art(self) -> bool:
        """Whether the PRD states an artistic intention, or the folder of the branch exists."""
        states_it = self.prd is not None and self.prd.art_direction is not None
        return states_it or (self.root / ART_DIR).is_dir()

    def duplicates(self, kind: type[Document]) -> list[CheckProblem]:
        """One problem for each definition of an identifier after the first one."""
        first: dict[str, str] = {}
        problems = []
        for document in self.read(kind):
            for item in [document] if kind is StoryDoc else document.elements:
                line = None if kind is StoryDoc else item.line
                if item.id in first:
                    message = f"already defined in {first[item.id]}"
                    problem = CheckProblem(ERROR, "duplicate-id", item.id, document.file, line, message)
                    problems.append(problem)
                first.setdefault(item.id, document.file if line is None else f"{document.file}:{line}")
        return problems

    def require_consistent(self) -> None:
        """What is generated from ambiguous documents would hide elements: refuse instead."""
        if problems := [p for kind in (*DOCUMENTS, StoryDoc) for p in self.duplicates(kind)]:
            raise DocumentFormatError(problems)
