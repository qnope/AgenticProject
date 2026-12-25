"""Deterministic control of the document chain. It checks links, not meaning."""
from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping

from .assets import accepted_folder, altered_files, read_record
from .coverage import REACTIVATED, STALE, UNCOVERED, UNREMOVED, coverage, is_served
from .documents import (
    ArtDirectionDoc,
    AssetDoc,
    Document,
    FunctionalDoc,
    PrdDoc,
    TechnicalDoc,
)
from .elements import ACTIVE, OBSOLETE, Element, fingerprint
from .errors import ERROR, WARNING, CheckProblem, DocumentFormatError
from .headers import APPROVED, ASSET_STORY, FEATURE_STORY, TECHNICAL_STORY
from .identifiers import ASSET, NEED, RULE, STORY, kind_of, prefix_of, sort_key
from .layout import ART_DIR, ASSETS_DIR, INVENTORY_DIR, PRD_FILE, RECORD_FILE, TECHNICAL_DIR
from .snapshot import Snapshot
from .specification import unmeasured
from .stories import StoryDoc
from .workflow import approval

# The kinds of files that must already exist at each stage
_FUNCTIONAL = (PrdDoc, FunctionalDoc, TechnicalDoc)
_ART = (*_FUNCTIONAL, ArtDirectionDoc, AssetDoc)
STAGES = {"prd": (PrdDoc,), "functional": _FUNCTIONAL, "art": _ART, "all": (*_ART, StoryDoc)}

MAX_STORIES_PER_RULE = 5
MAX_ACTIVE_PER_FILE = {RULE: 20, ASSET: 40}

_Problems = Iterator[CheckProblem]


def check(snapshot: Snapshot, stage: str = "all") -> list[CheckProblem]:
    """Every problem of the project, limited to what must exist at `stage`.

    As long as a file is malformed or an identifier defined twice, only this is
    reported: the links cannot be followed.
    """
    if stage not in STAGES:
        raise ValueError(f"Unknown stage {stage!r}, expected one of {', '.join(STAGES)}")
    kinds = STAGES[stage]
    if problems := [p for kind in kinds for p in _malformed(snapshot, kind)]:
        return problems
    if problems := [p for kind in kinds for p in snapshot.duplicates(kind)]:
        return problems

    documents = [d for kind in kinds for d in snapshot.read(kind)]
    problems = [p for d in documents for p in _check_approval(d, snapshot)]
    problems += _check_presence(snapshot, kinds)
    if FunctionalDoc in kinds:
        problems += _check_needs(snapshot)
        problems += _check_domains(snapshot.functional)
        problems += _check_elements(RULE, snapshot.functional, snapshot.needs)
    if AssetDoc in kinds:
        served = {**snapshot.needs, **snapshot.rules}
        problems += _check_elements(ASSET, snapshot.inventories, served)
    if StoryDoc in kinds:
        for story in snapshot.stories.values():
            problems += _check_story(story, snapshot)
        problems += _check_cycles(snapshot)
        problems += _check_coverage(snapshot)
        problems += _check_accepted_files(snapshot)
    order = {d.file: i for i, d in enumerate(documents)}
    return sorted(
        problems,
        key=lambda p: (
            p.severity != ERROR, order.get(p.file, -1), p.line or 0, p.code, p.id or "", p.message,
        ),
    )


def _malformed(snapshot: Snapshot, kind: type[Document]) -> list[CheckProblem]:
    try:
        snapshot.read(kind)
    except DocumentFormatError as e:
        return e.problems
    return []


def _about(item: Element | StoryDoc, code: str, message: str, severity: str = ERROR) -> CheckProblem:
    """A problem of an element or of a story."""
    line = item.line if isinstance(item, Element) else None
    return CheckProblem(severity, code, item.id, item.file, line, message)


# -- documents ---------------------------------------------------------------
def _check_presence(snapshot: Snapshot, kinds: Collection[type[Document]]) -> _Problems:
    required = {PrdDoc: PRD_FILE, TechnicalDoc: TECHNICAL_DIR}
    if snapshot.has_art:
        required |= {ArtDirectionDoc: ArtDirectionDoc.PATTERN, AssetDoc: f"{ART_DIR}/{INVENTORY_DIR}"}
    for kind, file in required.items():
        if kind in kinds and not snapshot.read(kind):
            message = f"there is no {kind.__name__}, at least one is required"
            yield CheckProblem(ERROR, "missing-document", None, file, None, message)


def _check_approval(document: Document, snapshot: Snapshot) -> _Problems:
    """Why the approval of a document no longer holds."""
    if document.status != APPROVED:
        return

    def problem(code: str, identifier: str | None, message: str) -> CheckProblem:
        return CheckProblem(ERROR, code, identifier, document.file, None, message)

    current = approval(document, snapshot)
    if document.recorded.get("approved_body") != current["approved_body"]:
        yield problem("modified-after-approval", None, "approved, then modified: approve it again")
    for what in ("need", "rule", "reference"):
        before = document.recorded.get(f"approved_{what}s", {})
        now = current.get(f"approved_{what}s", {})
        for name in sorted(before.keys() | now.keys()):
            if before.get(name) != now.get(name):
                message = f"the {what} {name} has changed since the approval: review, then approve again"
                yield problem(f"{what}-changed", None if what == "reference" else name, message)


def _check_domains(documents: list[FunctionalDoc]) -> _Problems:
    pairs: list[tuple[str, str]] = []
    for document in documents:
        domain, prefix = document.domain, document.prefix
        if other := next((p for p in pairs if (p[0] == domain) != (p[1] == prefix)), None):
            message = f"{domain!r} has the prefix {prefix}, but {other[0]!r} already has {other[1]}"
            yield CheckProblem(ERROR, "prefix-conflict", None, document.file, None, message)
        else:
            pairs.append((domain, prefix))


# -- elements ----------------------------------------------------------------
def _check_needs(snapshot: Snapshot) -> _Problems:
    served = {s for rule in snapshot.rules.values() if rule.is_active for s in rule.sources}
    for need in snapshot.needs.values():
        if need.is_active and need.id not in served:
            yield _about(need, "need-without-rule", "no active rule serves this need")


def _check_elements(
    what: str, documents: list[FunctionalDoc] | list[AssetDoc], known: Mapping[str, Element]
) -> _Problems:
    """The rules or the assets, `what`, and the `known` elements that they serve."""
    for document in documents:
        active = sum(e.is_active for e in document.elements)
        if active > MAX_ACTIVE_PER_FILE[what]:
            message = f"{active} active {what}s in one file: split it"
            yield CheckProblem(WARNING, "large-document", None, document.file, None, message)
        for element in document.elements:
            kinds = (NEED, RULE) if what == ASSET else (NEED,)
            yield from _check_links(element, element.sources, known, kinds)
            yield from _check_sources(what, element, known)
            if what == RULE and prefix_of(element.id) != document.prefix:
                message = f"the prefix of this file is {document.prefix}"
                yield _about(element, "foreign-prefix", message, WARNING)
            for key in unmeasured(element.spec) if element.is_active else ():
                message = f"`{key}` cannot be checked in a {element.spec['format']} file: review it"
                yield _about(element, "unchecked-property", message, WARNING)


def _check_sources(what: str, element: Element, known: Mapping[str, Element]) -> _Problems:
    if not element.sources:
        yield _about(element, f"{what}-without-source", f"this {what} serves nothing")
    obsolete = [s for s in element.sources if s in known and not known[s].is_active]
    if not element.is_active or not obsolete:
        return
    if len(obsolete) == len(element.sources):
        message = f"active, but serves only obsolete elements: {', '.join(obsolete)}"
        yield _about(element, f"{what}-without-active-source", message)
    else:
        message = f"some of its sources are obsolete: {', '.join(obsolete)}"
        yield _about(element, "partly-obsolete-sources", message, WARNING)


def _check_links(
    item: Element | StoryDoc, targets: list[str], known: Collection[str], kinds: tuple[str, ...]
) -> _Problems:
    """Links must lead to elements that exist and are of one of `kinds`."""
    for target in targets:
        if kind_of(target) not in kinds:
            message = f"{target} is of the kind {kind_of(target)}, expected here: {' or '.join(kinds)}"
            yield _about(item, "wrong-link-type", message)
        elif target not in known:
            code = "unknown-dependency" if kinds == (STORY,) else "unknown-id"
            yield _about(item, code, f"{target} does not exist")


# -- stories -----------------------------------------------------------------
def _check_story(story: StoryDoc, snapshot: Snapshot) -> _Problems:
    known = {**snapshot.rules, **snapshot.assets}
    made = ASSET if story.kind == ASSET_STORY else RULE
    yield from _check_links(story, story.covers, known, (made,))
    yield from _check_links(story, story.removes, known, (RULE, ASSET))
    yield from _check_links(story, story.uses, known, (ASSET,))
    yield from _check_links(story, story.depends_on, snapshot.stories, (STORY,))
    if story.kind == FEATURE_STORY and not story.covers and not story.removes:
        yield _about(story, "feature-without-rule", "a feature story must cite a rule in covers or removes")
    if story.kind == TECHNICAL_STORY:
        message = f"technical story, check that it hides no feature: {story.title}"
        yield _about(story, "technical-story", message, WARNING)
    if story.kind == ASSET_STORY and not story.covers:
        yield _about(story, "asset-story-without-asset", "an asset story must cite an asset in covers")
    if story.kind == ASSET_STORY and (story.removes or story.uses):
        message = "an asset story has only `covers`: move the rest to the story of the code"
        yield _about(story, "asset-story-links", message)
    if story.is_done:
        return  # it cannot be modified any more, so the rest would never go away
    for key, status in (("covers", ACTIVE), ("removes", OBSOLETE), ("uses", ACTIVE)):
        for i in getattr(story, key):
            if i in known and known[i].status != status:
                code = f"{key}-{known[i].status}-{kind_of(i)}"
                yield _about(story, code, f"{key} {i}, which is {known[i].status}")
    documents = {d.path.name for d in snapshot.technical}
    for name in story.touches:
        if f"{name.removesuffix('.md')}.md" not in documents:
            yield _about(story, "unknown-document", f"technical document {name} not found", WARNING)


def _check_cycles(snapshot: Snapshot) -> _Problems:
    stories = snapshot.stories
    reachable = {i: snapshot.dependencies(story.depends_on) for i, story in stories.items()}
    reported: set[str] = set()
    for start in stories:
        cycle = [i for i in stories if i in reachable[start] and start in reachable[i]]
        if cycle and start not in reported:
            reported.update(cycle)
            yield _about(stories[start], "dependency-cycle", f"cycle between {', '.join(cycle)}")


def _check_coverage(snapshot: Snapshot) -> _Problems:
    stories = snapshot.stories.values()
    for element in (*snapshot.rules.values(), *snapshot.assets.values()):
        what = kind_of(element.id)
        errors = {
            UNCOVERED: (f"{what}-without-story", f"no story makes this {what}"),
            STALE: (f"stale-{what}", "made in a former version only: create a story for the current one"),
            REACTIVATED: (
                f"reactivated-{what}",
                "a done story removed it: keep it obsolete and give the new one a new identifier",
            ),
            UNREMOVED: (f"{what}-not-removed", "obsolete but in the code: create a story that removes it"),
        }
        if error := errors.get(coverage(element, stories)):
            yield _about(element, *error)
        citing = sum(element.id in s.covers + s.removes for s in stories)
        if what == RULE and citing > MAX_STORIES_PER_RULE:
            message = f"cited by {citing} stories: this rule is probably too big"
            yield _about(element, "large-rule", message, WARNING)
        if what == ASSET and element.is_active and not any(element.id in s.uses for s in stories):
            yield _about(element, "unused-asset", "no story uses this asset", WARNING)


# -- accepted files ----------------------------------------------------------
def _check_accepted_files(snapshot: Snapshot) -> _Problems:
    stories = snapshot.stories.values()
    folders = {p.name for p in (snapshot.root / ASSETS_DIR).glob("*/") if kind_of(p.name) == ASSET}
    for identifier in sorted(folders | snapshot.assets.keys(), key=sort_key):
        folder = accepted_folder(snapshot.root, identifier)

        def problem(code: str, message: str, name: str = RECORD_FILE, severity: str = ERROR) -> CheckProblem:
            file = f"{ASSETS_DIR}/{identifier}/{name}"
            return CheckProblem(severity, code, identifier, file, None, message)

        try:
            record = read_record(folder)
        except DocumentFormatError as e:
            yield from (problem(p.code, p.message) for p in e.problems)
            continue
        asset = snapshot.assets.get(identifier)
        making = [s for s in stories if identifier in s.covers]
        is_needed = asset is not None and is_served(asset, stories)
        if record is None:
            if is_needed and any(s.is_done for s in making):
                yield problem("asset-file-missing", "a done story made this asset, but its record is missing")
            continue
        if asset is None:
            yield problem("unknown-id", "no inventory defines this asset")
        story = snapshot.stories.get(record["story"])
        if story and not story.is_done:
            message = f"{story.id} did not finish installing it: call mark_as_done() again"
            yield problem("unfinished-acceptance", message)
        if not is_needed:
            continue  # its files may have been cleaned up
        for path in altered_files(folder, record):
            if path.is_file():
                yield problem("asset-file-modified", "changed since its acceptance", path.name)
            else:
                yield problem("asset-file-missing", "this accepted file is missing", path.name)
        direction = snapshot.direction
        is_outdated = direction and record["direction"] != fingerprint(direction.body)
        if is_outdated and all(s.is_done for s in making):
            message = (
                "made for a former art direction: review it, then call confirm_direction() "
                "or create a story"
            )
            yield problem("outdated-direction", message, severity=WARNING)
