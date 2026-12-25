"""The Markdown files of a project as Python objects: one class for each kind of file.

An object is a plain value: changing it changes no file until `project.write()`.
`approve()`, and the life cycle of a story, act on the file itself.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from . import markdown
from .elements import Element, Elements, as_elements, read_elements
from .errors import ERROR, CheckProblem, DocumentFormatError, UnknownIdentifierError, WorkflowError
from .headers import (
    APPROVED,
    ART_DIRECTION,
    ASSETS,
    DRAFT,
    FUNCTIONAL,
    PRD,
    TECHNICAL,
    header_problems,
    read_header,
    render_header,
)
from .identifiers import ASSET, ASSET_PREFIX, NEED, NEED_PREFIX, RULE
from .layout import (
    ART_DIR,
    ART_DIRECTION_FILE,
    FUNCTIONAL_DIR,
    INDEX_FILE,
    INVENTORY_DIR,
    PRD_FILE,
    TECHNICAL_DIR,
    markdown_name,
)
from .locking import locked
from .markdown import Content
from .storage import read_text, write_atomic
from .workflow import approval, check_sources, is_approved, require_approved

if TYPE_CHECKING:
    from .project import Project
    from .snapshot import Snapshot

ELEMENT_KINDS = {PRD: NEED, FUNCTIONAL: RULE, ASSETS: ASSET}  # what each kind of file defines


def section(heading: str, **options):
    """A field held by the section `heading`. None: the file has no such section."""
    return field(metadata={"heading": heading}, **options)


def optional(heading: str):
    return section(heading, default=None)


@dataclass(kw_only=True)
class Document:
    """What all the classes share."""

    title: str | None = None
    status: str = field(default=DRAFT, compare=False)
    # Sections that the class does not know, by heading. "" is the text under the title.
    other: dict[str, Content] = field(default_factory=dict)
    # Header entries managed by the library, such as the fingerprints of an approval.
    recorded: dict = field(default_factory=dict, repr=False, compare=False)

    KIND: ClassVar[str]
    PATTERN: ClassVar[str]  # where the files are, relative to the project
    HEADER: ClassVar[tuple[str, ...]] = ("status",)  # fields written in the header
    ELEMENTS: ClassVar[str | None] = None  # field of the needs, rules or assets
    PREFIX: ClassVar[str] = ""  # of the elements, unless the header gives it

    # Known once the object is in a project; not fields, so they do not count in comparisons.
    _project = None
    path = None  # absolute path of the file
    body = ""  # the text below the header, as it is in the file

    # -- elements ------------------------------------------------------------
    @property
    def elements(self) -> list[Element]:
        """The needs, rules or assets, whatever the document."""
        return getattr(self, self.ELEMENTS) if self.ELEMENTS else []

    def element(self, identifier: str) -> Element:
        for element in self.elements:
            if element.id == identifier:
                return element
        raise UnknownIdentifierError(f"No {identifier} in {self.name_in_messages}")

    # -- Markdown --------------------------------------------------------------
    @classmethod
    def from_markdown(cls, text: str, file: str = "(text)"):
        """Read the text of a whole file. Raises DocumentFormatError if it is malformed.

        `file` only names the text in error messages.
        """
        header, body, first_line = read_header(text, cls.KIND, file)
        values: dict = {name: header.pop(name) for name in cls.HEADER if name in header}
        headings = cls._headings()
        values.update(dict.fromkeys(headings))
        rest = body.replace("\r\n", "\n")
        if cls.ELEMENTS:
            prefix = values.get("prefix", cls.PREFIX)
            own_heading = headings.pop(cls.ELEMENTS)
            elements, rest = read_elements(
                body, ELEMENT_KINDS[cls.KIND], file, first_line, prefix, own_heading
            )
            values[cls.ELEMENTS] = elements
        sections = markdown.split(rest, 2)
        if cls.ELEMENTS:  # the text around the elements stays in `other`, if there is one
            sections = {
                h: c for h, c in sections.items() if c or not markdown.same_heading(h, own_heading)
            }
        if "title" not in cls.HEADER:
            values["title"], sections[""] = _take_title(sections[""])
        other: dict[str, Content] = {}
        for heading, content in sections.items():
            name = next((n for n, h in headings.items() if markdown.same_heading(h, heading)), None)
            parsed = markdown.parse(content, 3) if heading else content
            if name:
                values[name] = parsed
            elif heading or content:
                other[heading] = parsed
        doc = cls(**values, other=other, recorded=header)
        doc.body = body
        return doc

    def to_markdown(self) -> str:
        """The text of the whole file, header included."""
        header = self.header()
        if problems := header_problems(header, self.KIND, self.name_in_messages):
            raise DocumentFormatError(problems)
        text = render_header(header) + self.to_body()
        # A text can break the file around it: a heading, a code block left open...
        again = self.from_markdown(text, self.name_in_messages)
        if again._outline() != self._outline():
            raise ValueError(
                f"a text of {self.name_in_messages} adds, hides or changes sections or elements"
            )
        return text

    def to_body(self) -> str:
        """The text of the file below its header."""
        content: dict[str, Content] = {"": self.other.get("", "")}
        if "title" not in self.HEADER:
            title = markdown.heading(self.title or self._default_title(), 1)
            content[""] = markdown.join([title, content[""]])
        for name, heading in self._headings().items():
            value = getattr(self, name)
            if name == self.ELEMENTS:
                value = _definitions(value, self.other.get(heading, ""))
            if value is not None:
                content[heading] = value
        for heading, value in self.other.items():
            content.setdefault(heading, value)
        return markdown.render(content)

    def header(self) -> dict:
        return {**{key: getattr(self, key) for key in self.HEADER}, **self.recorded}

    @classmethod
    def _headings(cls) -> dict[str, str]:
        """Heading of each field that is a section, in the order of the file."""
        return {f.name: f.metadata["heading"] for f in fields(cls) if f.metadata}

    def _default_title(self) -> str:
        return ""

    def _outline(self) -> tuple:
        """What must be read back from the text of this object."""
        own = self._headings().get(self.ELEMENTS)
        others = {h.strip() for h, c in self.other.items() if h and (c or h != own)}
        present = [name for name in self._headings() if getattr(self, name) is not None]
        elements = [(e.id, e.status, e.sources, e.group, e.fingerprint) for e in self.elements]
        return others, present, sorted(elements)

    # -- file ------------------------------------------------------------------
    @classmethod
    def read(cls, project: Project, path: Path):
        """The object held by a file of the project."""
        file = path.relative_to(project.path).as_posix()
        try:
            doc = cls.from_markdown(read_text(path), file)
        except UnicodeDecodeError as e:
            line = e.object[: e.start].count(b"\n") + 1
            message = "the file is not valid UTF-8"
            problem = CheckProblem(ERROR, "malformed-file", None, file, line, message)
            raise DocumentFormatError([problem]) from e
        doc._project, doc.path = project, path
        doc._read_location()
        return doc

    @property
    def file(self) -> str:
        """The path relative to the project, with "/" separators."""
        return self.path.relative_to(self._project.path).as_posix()

    @property
    def name_in_messages(self) -> str:
        return self.file if self.path else f"the {type(self).__name__}"

    def _location(self) -> str:
        """Where a new document is written, relative to the project."""
        return self.PATTERN

    def _read_location(self) -> None:
        """Set the fields that depend on the path."""

    def lock(self):
        if self._project is None:
            raise WorkflowError(f"{self.name_in_messages} is not in a project: write() it first")
        return self._project.lock()

    def _refresh(self) -> Snapshot:
        """Take the current status from the file. Refuse if the rest differs from this object."""
        snapshot = self._project.snapshot()
        current = next((d for d in snapshot.read(type(self)) if self._is_same_file(d)), None)
        if current != self:
            raise WorkflowError(
                f"{self.file} is not what this object holds: write() it, or read it again"
            )
        vars(self).update(vars(current))
        return snapshot

    def _is_same_file(self, other: Document) -> bool:
        return other.path == self.path

    def _save_header(self) -> None:
        """Rewrite the header, and keep the body byte for byte."""
        write_atomic(self.path, render_header(self.header()) + self.body)

    # -- approval ----------------------------------------------------------------
    @property
    @locked
    def is_approved(self) -> bool:
        """Whether the file is approved and nothing it relies on has changed since."""
        return is_approved(type(self).read(self._project, self.path), self._project.snapshot())

    @locked
    def approve(self) -> None:
        """Approve the current content, recording the fingerprints that detect changes."""
        snapshot = self._refresh()
        own = {e.id for e in self.elements}
        if problems := [p for p in snapshot.duplicates(type(self)) if p.id in own]:
            raise DocumentFormatError(problems)
        check_sources(self, snapshot)
        require_approved(self, snapshot)
        self.status, self.recorded = APPROVED, approval(self, snapshot)
        self._save_header()


@dataclass(kw_only=True)
class PrdDoc(Document):
    """The PRD: why the application exists, for whom, and what it must do."""

    KIND = PRD
    PATTERN = PRD_FILE
    ELEMENTS = "needs"
    PREFIX = NEED_PREFIX

    problem: Content = section("Problème")  # why the application exists
    users: Content = section("Utilisateurs")  # who uses it, in which roles
    needs: Elements = section("Besoins")  # by domain: {"Prison": [Element("...")]}, or a plain list
    out_of_scope: Content = section("Hors périmètre")  # what will not be done
    constraints: Content = section("Contraintes")  # platform, language, deadlines, obligations
    success_criteria: Content = section("Critères de succès")  # how to tell that it does its job
    # Mood, references and audience of a project that needs assets
    art_direction: Content | None = optional("Intention artistique")

    def __post_init__(self) -> None:
        self.needs = as_elements(self.needs)

    def _default_title(self) -> str:
        return _as_title(self._project.path.name) if self._project else "PRD"


@dataclass(kw_only=True)
class FunctionalDoc(Document):
    """The functional document of a domain, or one of them if the domain is split."""

    KIND = FUNCTIONAL
    PATTERN = f"{FUNCTIONAL_DIR}/**/*.md"
    HEADER = ("domain", "prefix", "status")
    ELEMENTS = "rules"

    domain: str
    prefix: str  # of the rules: PROP for PROP-04
    context: Content = section("Contexte")  # what the domain is for, and for whom
    journey: Content = section("Parcours")  # the steps, as the user sees them
    rules: Elements = section("Règles métier")  # [Element("...", sources=["PRD-03"])]
    error_cases: Content = section("Cas d'erreur et cas limites")
    out_of_scope: Content = section("Hors périmètre")
    name: str | None = None  # of the file inside the domain's folder, for a split domain

    def __post_init__(self) -> None:
        self.rules = as_elements(self.rules)

    def _default_title(self) -> str:
        return _as_title(self.name or self.domain)

    def _location(self) -> str:
        if self.name is None:
            return f"{FUNCTIONAL_DIR}/{markdown_name(self.domain)}"
        return f"{FUNCTIONAL_DIR}/{self.domain}/{markdown_name(self.name)}"

    def _read_location(self) -> None:
        self.name = self.path.stem if self.path.parent.name != FUNCTIONAL_DIR else None


@dataclass(kw_only=True)
class TechnicalDoc(Document):
    """A technical document. One is enough at first; split it when it grows too long.

    Usual split: `stack` (stack, decisions), `donnees` (data_model), `api`, and
    `structure` (structure, conventions, tests).
    """

    KIND = TECHNICAL
    PATTERN = f"{TECHNICAL_DIR}/*.md"

    stack: Content | None = optional("Stack")  # language, frameworks, allowed libraries, versions
    data_model: Content | None = optional("Modèle de données")  # entities, fields, relations
    api: Content | None = optional("API")  # endpoints or functions: inputs, outputs, errors
    structure: Content | None = optional("Structure du dépôt")  # what goes where
    conventions: Content | None = optional("Conventions")  # naming, code style
    tests: Content | None = optional("Tests")  # which kinds, how to run them
    decisions: Content | None = optional("Décisions")  # {"choice": "reason"}
    name: str = "technique"  # of the file

    def _default_title(self) -> str:
        return _as_title(self.name)

    def _location(self) -> str:
        file = markdown_name(self.name)
        if file.casefold() == INDEX_FILE:
            raise ValueError(f"{TECHNICAL_DIR}/{INDEX_FILE} is generated")
        return f"{TECHNICAL_DIR}/{file}"

    def _read_location(self) -> None:
        self.name = self.path.stem


@dataclass(kw_only=True)
class ArtDirectionDoc(Document):
    """The style guide that every asset follows. Its approval also covers `references/`."""

    KIND = ART_DIRECTION
    PATTERN = f"{ART_DIR}/{ART_DIRECTION_FILE}"

    mood: Content | None = optional("Ambiance")
    references: Content | None = optional("Références")  # what to take from each reference file
    palette: Content | None = optional("Palette")
    shapes: Content | None = optional("Formes et proportions")
    lighting: Content | None = optional("Lumière et matières")
    typography: Content | None = optional("Typographie")
    animation: Content | None = optional("Animation")
    sound: Content | None = optional("Ambiance sonore")
    generation: Content | None = optional("Consignes de génération")  # common to all the prompts
    forbidden: Content | None = optional("Interdits")

    def _default_title(self) -> str:
        return "Direction artistique"


@dataclass(kw_only=True)
class AssetDoc(Document):
    """An inventory: one family of assets."""

    KIND = ASSETS
    PATTERN = f"{ART_DIR}/{INVENTORY_DIR}/*.md"
    ELEMENTS = "assets"
    PREFIX = ASSET_PREFIX

    # [Element("...", sources=["PROP-01"], spec={"type": "image", "format": "png"})]
    assets: Elements = section("Assets")
    name: str = "assets"  # of the file

    def __post_init__(self) -> None:
        self.assets = as_elements(self.assets)

    def _default_title(self) -> str:
        return _as_title(self.name)

    def _location(self) -> str:
        return f"{ART_DIR}/{INVENTORY_DIR}/{markdown_name(self.name)}"

    def _read_location(self) -> None:
        self.name = self.path.stem


def _definitions(elements: Elements, texts: Content) -> str:
    """The elements under the heading of their group, those without a group first.

    `texts` is what the section holds besides, and goes above the elements of the same group.
    """
    above = texts if isinstance(texts, Mapping) else {"": texts}
    groups: dict[str, list[str]] = {"": []}
    for element in as_elements(elements):
        groups.setdefault(element.group, []).append(element.to_markdown())
    return markdown.render({
        group: markdown.join([markdown.render(above.get(group, ""), 4), "\n".join(groups.get(group, []))])
        for group in dict.fromkeys([*groups, *above])
    }, 3)


def _as_title(name: str) -> str:
    words = re.sub("[-_]", " ", name.removesuffix(".md")).strip() or name
    return words[0].upper() + words[1:]


def _take_title(text: str) -> tuple[str | None, str]:
    """The first level-one heading, and the text without it."""
    before, *after = re.split(r"^# +(\S.*)$", text, maxsplit=1, flags=re.MULTILINE)
    return (after[0].strip(), before + after[1].lstrip("\n")) if after else (None, text)
