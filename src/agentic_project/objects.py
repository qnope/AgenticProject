"""The contents of the PRD, documents and stories, as plain Python objects.

These objects are values: changing one changes no file. `project.write()` saves
them, `document.content` and `story.content` read them from the project, and
`to_markdown()` / `from_markdown()` convert them to and from the text of a whole
file, header included.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from . import front_matter, markdown
from .composition import default_title, elements_body, story_body
from .elements import ElementReader, Elements
from .headers import (
    BACKLOG,
    DRAFT,
    FEATURE_STORY,
    FUNCTIONAL,
    PRD,
    TECHNICAL,
    TODO,
    header_faults,
)
from .identifiers import NEED, NEED_PREFIX, RULE
from .layout import (
    FUNCTIONAL_HEADINGS,
    PRD_HEADINGS,
    STORY_HEADINGS,
    TECHNICAL_FILE,
    TECHNICAL_HEADINGS,
)
from .markdown import Content
from .sections import find_headings, heading_key, read_body, read_checklist
from .snapshot import ParsedFile, parse_text, require_valid


@dataclass(kw_only=True)
class _FileContent:
    """What all the classes share. A section that is None is absent from the file."""

    status: str = DRAFT
    # Sections that the class does not know, by heading. "" is the text under the title.
    other: dict[str, Content] = field(default_factory=dict)
    # Header entries managed by the library, such as the fingerprints of an approval.
    recorded: dict = field(default_factory=dict, repr=False, compare=False)
    # Lines of the file that fit nowhere above. to_markdown() refuses to drop them.
    unplaced: list[str] = field(default_factory=list, repr=False, compare=False)

    KIND: ClassVar[str]
    HEADINGS: ClassVar[dict[str, str]]  # field name -> heading, in the order of the template
    ELEMENTS: ClassVar[str | None] = None  # field of the needs, rules or assets
    HEADER: ClassVar[tuple[str, ...]] = ("status",)
    LEFT_OUT_WHEN_EMPTY: ClassVar[tuple[str, ...]] = ()  # keys of the header

    def to_markdown(self) -> str:
        """The text of the whole file, header included."""
        header = {key: getattr(self, key) for key in self.HEADER}
        header = {k: v for k, v in header.items() if v or k not in self.LEFT_OUT_WHEN_EMPTY}
        header.update(self.recorded)
        if faults := header_faults(self.KIND, header):
            raise ValueError("; ".join(message for _, _, message in faults))
        return front_matter.render(header) + self.to_body()

    @classmethod
    def from_markdown(cls, text: str, file: str = "(text)"):
        """Read the text of a whole file. Raises DocumentFormatError if it is malformed.

        `file` only names the text in error messages.
        """
        parsed = parse_text(text, cls.KIND, Path(file), file)
        require_valid([parsed])
        return cls(**cls._read(parsed))

    def to_body(self) -> str:
        """The text of the file below its header."""
        raise NotImplementedError

    # -- shared by the subclasses ----------------------------------------------
    @classmethod
    def _read(cls, parsed: ParsedFile) -> dict:
        """The arguments to build the object from a file."""
        found = read_body(parsed, cls.HEADINGS.get(cls.ELEMENTS))
        values: dict = {name: parsed.header.get(name) for name in cls.HEADER}
        values["recorded"] = {k: v for k, v in parsed.header.items() if k not in cls.HEADER}
        names = {heading_key(heading): name for name, heading in cls.HEADINGS.items()}
        values.update(dict.fromkeys(names.values()))
        other: dict[str, Content] = {}
        for heading, content in found.sections.items():
            name = names.get(heading_key(heading))
            if name is None or values[name] is not None:
                other[heading] = content
            else:
                values[name] = content
        if cls.ELEMENTS:
            values[cls.ELEMENTS] = found.elements
        if "title" not in cls.HEADER:
            values["title"] = found.title
        elif found.title:
            found.unplaced.insert(0, f"# {found.title}")
        return {**values, "other": other, "unplaced": found.unplaced}

    def _sections(self) -> dict[str, Content]:
        """Free sections by heading: the text on top, the known ones, then the others."""
        if self.unplaced:
            raise ValueError(
                "some lines of the file fit in no field and would be lost: "
                + " / ".join(self.unplaced[:3])
                + ". Move them in the file, or empty `unplaced` to drop them"
            )
        known = {heading_key(h) for h in self.HEADINGS.values()}
        if clash := [h for h in self.other if heading_key(h) in known]:
            raise ValueError(f"the section {clash[0]!r} has its own field")
        sections = {"": self.other[""]} if "" in self.other else {}
        for name, heading in self.HEADINGS.items():
            if name != self.ELEMENTS and getattr(self, name) is not None:
                sections[heading] = getattr(self, name)
        return {**sections, **self.other}

    def _free_body(self, title: str) -> str:
        """The body of a document made of free sections only."""
        sections = self._sections()
        body = markdown.join([markdown.heading(self.title or title, 1), markdown.render(sections)])
        return self._check(body, [*filter(None, sections)])

    def _check(self, body: str, headings: list[str]) -> str:
        """Refuse a text that adds a section, or hides the next ones in a code block."""
        found = [h for level, h in find_headings(body.split("\n")).values() if level == 2]
        expected = [h.strip() for h in headings]
        if extra := [h for h in found if h not in expected]:
            raise ValueError(f"a text contains the level-two heading {extra[0]!r}: use `other`")
        if hidden := [h for h in expected if h not in found]:
            raise ValueError(f"the section {hidden[0]!r} is hidden by a code block left open")
        return body


class _WithElements:
    """Documents that define needs, rules or assets."""

    ELEMENT_KIND: ClassVar[str]

    def _prefix(self) -> str:
        """The prefix of the elements' identifiers."""
        raise NotImplementedError

    def to_body(self, reader: ElementReader | None = None, title: str | None = None) -> str:
        """The text below the header.

        Elements without an identifier are numbered by `reader`; without one,
        only the identifiers of this very object are taken into account.
        """
        reader = reader or ElementReader(self.ELEMENT_KIND, self._prefix(), {}, set())
        sections = self._sections()
        title = self.title or title or self._default_title()
        body = elements_body(reader, getattr(self, self.ELEMENTS), title, sections)
        return self._check(body, [*filter(None, sections), self.HEADINGS[self.ELEMENTS]])


@dataclass(kw_only=True)
class PrdDoc(_WithElements, _FileContent):
    """The PRD: why the application exists, for whom, and what it must do."""

    KIND = PRD
    HEADINGS = PRD_HEADINGS
    ELEMENTS = "needs"
    ELEMENT_KIND = NEED

    problem: Content | None  # why the application exists
    users: Content | None  # who uses it, in which roles
    needs: Elements  # by domain: {"Prison": [Need("...")]}, or a plain list
    out_of_scope: Content | None  # what will not be done
    constraints: Content | None  # platform, language, deadlines, obligations
    success_criteria: Content | None  # how to tell that the application does its job
    # Mood, references and audience of a project that needs assets
    art_direction: Content | None = None
    title: str | None = None
    status: str = DRAFT

    def _prefix(self) -> str:
        return NEED_PREFIX

    def _default_title(self) -> str:
        return "PRD"


@dataclass(kw_only=True)
class FunctionalDoc(_WithElements, _FileContent):
    """The functional document of a domain, or one of them if the domain is split."""

    KIND = FUNCTIONAL
    HEADINGS = FUNCTIONAL_HEADINGS
    ELEMENTS = "rules"
    ELEMENT_KIND = RULE
    HEADER = ("domain", "prefix", "status")

    domain: str
    prefix: str  # of the rules: PROP for PROP-04
    context: Content | None  # what the domain is for, and for whom
    journey: Content | None  # the steps, as the user sees them
    rules: Elements  # [Rule("...", sources=["PRD-03"])]
    error_cases: Content | None
    out_of_scope: Content | None
    name: str | None = None  # file name inside the domain's folder, for a split domain
    title: str | None = None
    status: str = DRAFT

    def _prefix(self) -> str:
        return self.prefix

    def _default_title(self) -> str:
        return default_title(self.name or self.domain)


@dataclass(kw_only=True)
class TechnicalDoc(_FileContent):
    """A technical document. One is enough at first; split it when it grows too long.

    Usual split: `stack` (stack, decisions), `donnees` (data_model), `api`, and
    `structure` (structure, conventions, tests).
    """

    KIND = TECHNICAL
    HEADINGS = TECHNICAL_HEADINGS

    stack: Content | None = None  # language, frameworks, allowed libraries, versions
    data_model: Content | None = None  # entities, fields, relations
    api: Content | None = None  # endpoints or main functions: inputs, outputs, errors
    structure: Content | None = None  # what goes where in the repository
    conventions: Content | None = None  # naming, code style
    tests: Content | None = None  # which kinds, how to run them
    decisions: Content | None = None  # {"choice": "reason"}
    name: str = TECHNICAL_FILE  # file name
    title: str | None = None
    status: str = DRAFT

    def to_body(self) -> str:
        return self._free_body(default_title(self.name.removesuffix(".md")))


@dataclass(kw_only=True)
class StoryDoc(_FileContent):
    """A user story."""

    KIND = BACKLOG
    HEADINGS = STORY_HEADINGS
    HEADER = ("id", "title", "kind", "status", "covers", "removes", "depends_on", "touches", "uses")
    LEFT_OUT_WHEN_EMPTY = ("uses",)

    title: str
    sentence: str  # "En tant que ..., je veux ..., pour ..."
    criteria: list[str]  # each one testable, error cases included
    notes: Content | None  # data, functions and endpoints concerned
    out_of_scope: Content | None = None  # what the story leaves to another one
    kind: str = FEATURE_STORY  # or "technical", or "asset"
    covers: list[str] = field(default_factory=list)  # rules implemented, or assets made
    removes: list[str] = field(default_factory=list)  # obsolete rules and assets to remove from the code
    depends_on: list[str] = field(default_factory=list)  # stories
    touches: list[str] = field(default_factory=list)  # technical documents concerned
    uses: list[str] = field(default_factory=list)  # assets that the code shows or plays
    domain: str | None = None  # needed to create the story, not written in the file
    id: str | None = None  # None: given when the project creates the story
    status: str = TODO

    def to_markdown(self) -> str:
        """The text of the whole file, header included."""
        if self.id is None:
            raise ValueError("this story has no identifier yet: project.write() gives it one")
        return super().to_markdown()

    def to_body(self) -> str:
        sections = self._sections()
        if not self.criteria:
            sections.pop(self.HEADINGS["criteria"], None)
        body = story_body(self.sentence, self.criteria, self.notes, self.out_of_scope, self.other)
        return self._check(body, [*sections])

    @classmethod
    def _read(cls, parsed: ParsedFile) -> dict:
        values = super()._read(parsed)
        for key in ("covers", "removes", "depends_on", "touches", "uses"):
            values[key] = list(values[key] or [])
        values["sentence"] = values["other"].pop("", "")
        criteria = values["criteria"]
        text = criteria if isinstance(criteria, str) else markdown.render(criteria or [])
        values["criteria"], lost = read_checklist(text)
        values["unplaced"] += lost
        return values
