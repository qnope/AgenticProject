"""Deterministic control of the document chain. It checks links, not meaning."""
from __future__ import annotations

from collections.abc import Callable, Iterator

from .approval import outdated_approval
from .art_check import (
    check_accepted_files,
    check_art_documents,
    check_asset_coverage,
    check_assets,
    check_story_assets,
)
from .branch import has_art
from .coverage import REACTIVATED, STALE, UNCOVERED, UNREMOVED, cites, coverage
from .headers import ASSET_STORY, DONE, FEATURE_STORY, TECHNICAL_STORY
from .identifiers import ASSET, NEED, RULE, STORY, prefix_of, sort_key
from .layout import PRD_FILE, TECHNICAL_DIR, markdown_name
from .link_check import broken_ids, check_targets
from .problems import ERROR, WARNING, CheckProblem
from .snapshot import ParsedFile, Snapshot

STAGE_PRD = "prd"
STAGE_FUNCTIONAL = "functional"
STAGE_ART = "art"
STAGE_ALL = "all"
STAGES = (STAGE_PRD, STAGE_FUNCTIONAL, STAGE_ART, STAGE_ALL)

MAX_STORIES_PER_RULE = 5
MAX_RULES_PER_FILE = 20

_Problems = Iterator[CheckProblem]


def check(snapshot: Snapshot, stage: str = STAGE_ALL) -> list[CheckProblem]:
    """Every problem of the project, limited to what must exist at `stage`."""
    if stage not in STAGES:
        raise ValueError(f"Unknown stage {stage!r}, expected one of {', '.join(STAGES)}")
    files = [snapshot.prd] if snapshot.prd else []
    checks: list[Callable[[Snapshot], _Problems]] = [_check_prd]
    if stage != STAGE_PRD:
        files += snapshot.functional + snapshot.technical
        checks += [_check_technical, _check_domains, _check_needs, _check_rules]
    if stage in (STAGE_ART, STAGE_ALL):
        files += snapshot.art
        checks += [check_art_documents, check_assets]
    if stage == STAGE_ALL:
        files += snapshot.stories
        checks += [_check_stories, _check_cycles, _check_coverage]
        checks += [check_asset_coverage, check_accepted_files]

    problems = [p for f in files for p in f.problems]
    problems += snapshot.duplicates(files)
    problems += [p for f in files for p in outdated_approval(f, snapshot)]
    for run in checks:
        problems += run(snapshot)
    order = {f.file: i for i, f in enumerate(files)}
    return sorted(
        problems,
        key=lambda p: (
            p.severity != ERROR, order.get(p.file, -1), p.line or 0, p.code, p.id or "", p.message,
        ),
    )


# -- documents ---------------------------------------------------------------
def _check_prd(snapshot: Snapshot) -> _Problems:
    if snapshot.prd is None:
        yield CheckProblem(ERROR, "missing-document", None, PRD_FILE, None, "there is no PRD")


def _check_technical(snapshot: Snapshot) -> _Problems:
    if not snapshot.technical:
        message = "there is no technical document, at least one is required"
        yield CheckProblem(ERROR, "missing-document", None, TECHNICAL_DIR, None, message)


def _check_domains(snapshot: Snapshot) -> _Problems:
    prefixes: dict[str, str] = {}
    domains: dict[str, str] = {}
    for parsed in snapshot.functional:
        active = [r for r in parsed.items if r.is_active]
        if len(active) > MAX_RULES_PER_FILE:
            message = f"{len(active)} active rules in one file: split the domain"
            yield CheckProblem(WARNING, "large-document", None, parsed.file, None, message)
        if parsed.header is None:
            continue
        domain, prefix = parsed.header["domain"], parsed.header["prefix"]
        if prefixes.setdefault(domain, prefix) != prefix:
            message = f"domain {domain!r} already has the prefix {prefixes[domain]}"
        elif domains.setdefault(prefix, domain) != domain:
            message = f"the prefix {prefix} already belongs to domain {domains[prefix]!r}"
        else:
            continue
        line = parsed.line_of("prefix")
        yield CheckProblem(ERROR, "prefix-conflict", None, parsed.file, line, message)


def _check_needs(snapshot: Snapshot) -> _Problems:
    cited = {s for r in snapshot.rules.values() if r.is_active for s in r.sources}
    for need in snapshot.needs.values():
        if need.is_active and need.id not in cited:
            message = "no active rule serves this need"
            yield CheckProblem(ERROR, "need-without-rule", need.id, need.file, need.line, message)


def _check_rules(snapshot: Snapshot) -> _Problems:
    known = snapshot.needs.keys() | broken_ids([snapshot.prd])
    for parsed in snapshot.functional:
        for rule in parsed.items:

            def problem(severity: str, code: str, message: str) -> CheckProblem:
                return CheckProblem(severity, code, rule.id, rule.file, rule.line, message)

            yield from check_targets(rule.id, rule.file, rule.line, rule.sources, (NEED,), known)
            if not rule.sources:
                yield problem(ERROR, "rule-without-source", "this rule serves no need")
            obsolete = [
                s for s in rule.sources if s in snapshot.needs and not snapshot.needs[s].is_active
            ]
            if rule.is_active and obsolete:
                if len(obsolete) == len(rule.sources):
                    message = f"active, but serves only obsolete needs: {', '.join(obsolete)}"
                    yield problem(ERROR, "rule-without-active-source", message)
                else:
                    message = f"some of its needs are obsolete: {', '.join(obsolete)}"
                    yield problem(WARNING, "partly-obsolete-sources", message)
            if parsed.header and prefix_of(rule.id) != parsed.header["prefix"]:
                message = f"the prefix of this file is {parsed.header['prefix']}"
                yield problem(WARNING, "foreign-prefix", message)


# -- stories -----------------------------------------------------------------
def _valid_stories(snapshot: Snapshot) -> dict[str, ParsedFile]:
    stories: dict[str, ParsedFile] = {}
    for parsed in snapshot.stories:
        if parsed.header:
            stories.setdefault(parsed.header["id"], parsed)
    return stories


def _check_stories(snapshot: Snapshot) -> _Problems:
    known_rules = snapshot.rules.keys() | broken_ids(snapshot.functional)
    known_stories = _valid_stories(snapshot).keys() | broken_ids(snapshot.stories)
    known_assets = snapshot.assets.keys() | broken_ids(snapshot.inventories)
    documents = {d.path.name for d in snapshot.technical}
    removable = (RULE, ASSET) if has_art(snapshot) else (RULE,)
    for parsed in snapshot.stories:
        if parsed.header is None:
            continue
        header, identifier = parsed.header, parsed.header["id"]
        covers, removes = header.get("covers", []), header.get("removes", [])

        def problem(severity: str, code: str, key: str, message: str) -> CheckProblem:
            line = parsed.line_of(key)
            return CheckProblem(severity, code, identifier, parsed.file, line, message)

        coverable = ASSET if header["kind"] == ASSET_STORY else RULE
        for key, kinds, known in (
            ("covers", (coverable,), known_rules | known_assets),
            ("removes", removable, known_rules | known_assets),
            ("uses", (ASSET,), known_assets),
            ("depends_on", (STORY,), known_stories),
        ):
            line = parsed.line_of(key)
            yield from check_targets(
                identifier, parsed.file, line, header.get(key, []), kinds, known
            )
        yield from check_story_assets(snapshot, parsed)
        if header["kind"] == FEATURE_STORY and not covers and not removes:
            message = "a feature story must cite a rule in covers or removes"
            yield problem(ERROR, "feature-without-rule", "kind", message)
        if header["kind"] == TECHNICAL_STORY:
            message = f"technical story, check that it hides no feature: {header['title']}"
            yield problem(WARNING, "technical-story", "kind", message)
        if header["status"] == DONE:
            continue  # it cannot be modified any more, so the rest would never go away
        for rule in covers:
            if rule in snapshot.rules and not snapshot.rules[rule].is_active:
                message = f"implements {rule}, which is obsolete"
                yield problem(ERROR, "covers-obsolete-rule", "covers", message)
        for rule in removes:
            if rule in snapshot.rules and snapshot.rules[rule].is_active:
                message = f"removes {rule}, which is active"
                yield problem(ERROR, "removes-active-rule", "removes", message)
        for name in header.get("touches", []):
            if markdown_name(name) not in documents:
                message = f"technical document {name} not found"
                yield problem(WARNING, "unknown-document", "touches", message)


def _check_cycles(snapshot: Snapshot) -> _Problems:
    stories = _valid_stories(snapshot)
    reachable: dict[str, set[str]] = {}
    for start in stories:
        seen: set[str] = set()
        waiting = [start]
        while waiting:
            for target in stories[waiting.pop()].header.get("depends_on", []):
                if target in stories and target not in seen:
                    seen.add(target)
                    waiting.append(target)
        reachable[start] = seen
    reported: set[str] = set()
    for start in sorted(stories, key=sort_key):
        if start in reported or start not in reachable[start]:
            continue
        cycle = [s for s in reachable[start] if start in reachable[s]]
        reported.update(cycle)
        parsed = stories[start]
        message = f"dependency cycle between {', '.join(sorted(cycle, key=sort_key))}"
        line = parsed.line_of("depends_on")
        yield CheckProblem(ERROR, "dependency-cycle", start, parsed.file, line, message)


_COVERAGE_ERRORS = {
    UNCOVERED: ("rule-without-story", "no story implements this rule"),
    STALE: (
        "stale-rule",
        "implemented in a former version only: create a story for the current one",
    ),
    REACTIVATED: (
        "reactivated-rule",
        "a done story removed this rule: keep it obsolete and give the new rule a new identifier",
    ),
    UNREMOVED: ("rule-not-removed", "obsolete but implemented: create a story that removes it"),
}


def _check_coverage(snapshot: Snapshot) -> _Problems:
    stories = list(_valid_stories(snapshot).values())
    for rule in snapshot.rules.values():
        if error := _COVERAGE_ERRORS.get(coverage(rule, stories)):
            code, message = error
            yield CheckProblem(ERROR, code, rule.id, rule.file, rule.line, message)
        citing = sum(cites(s, "covers", rule.id) or cites(s, "removes", rule.id) for s in stories)
        if citing > MAX_STORIES_PER_RULE:
            message = f"cited by {citing} stories: this rule is probably too big"
            yield CheckProblem(WARNING, "large-rule", rule.id, rule.file, rule.line, message)
