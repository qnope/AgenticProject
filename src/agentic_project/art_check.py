"""Control of the artistic branch: documents, assets, their stories and their files."""
from __future__ import annotations

import dataclasses
from collections.abc import Iterator

from .branch import has_art
from .coverage import REACTIVATED, STALE, UNCOVERED, UNREMOVED, asset_coverage, cites
from .headers import ASSET_STORY, DONE
from .identifiers import ASSET, NEED, RULE, kind_of
from .items import Asset, fingerprint
from .layout import ART_DIR, ART_DIRECTION_FILE, INVENTORY_DIR, RECORD_FILE
from .link_check import broken_ids, check_targets
from .manifest import served_assets
from .problems import ERROR, WARNING, CheckProblem
from .records import accepted_folder, altered_files, as_record, asset_folders, parse_record
from .snapshot import ParsedFile, Snapshot
from .verification import unmeasured

MAX_ASSETS_PER_FILE = 40

_Problems = Iterator[CheckProblem]


def _about(asset: Asset, severity: str, code: str, message: str) -> CheckProblem:
    return CheckProblem(severity, code, asset.id, asset.file, asset.line, message)


# -- documents ---------------------------------------------------------------
def check_art_documents(snapshot: Snapshot) -> _Problems:
    if not has_art(snapshot):
        return
    if snapshot.direction is None:
        file = f"{ART_DIR}/{ART_DIRECTION_FILE}"
        yield CheckProblem(ERROR, "missing-document", None, file, None, "there is no art direction")
    if not snapshot.inventories:
        file = f"{ART_DIR}/{INVENTORY_DIR}"
        message = "there is no inventory of assets, at least one is required"
        yield CheckProblem(ERROR, "missing-document", None, file, None, message)
    for parsed in snapshot.inventories:
        active = sum(asset.is_active for asset in parsed.items)
        if active > MAX_ASSETS_PER_FILE:
            message = f"{active} active assets in one file: split the inventory"
            yield CheckProblem(WARNING, "large-document", None, parsed.file, None, message)


def check_assets(snapshot: Snapshot) -> _Problems:
    served = {**snapshot.needs, **snapshot.rules}
    known = served.keys() | broken_ids([snapshot.prd, *snapshot.functional])
    for parsed in snapshot.inventories:
        for asset in parsed.items:
            yield from check_targets(
                asset.id, asset.file, asset.line, asset.sources, (NEED, RULE), known
            )
            if not asset.sources:
                message = "this asset serves no rule and no need"
                yield _about(asset, ERROR, "asset-without-source", message)
            if not asset.is_active:
                continue
            obsolete = [s for s in asset.sources if s in served and not served[s].is_active]
            if obsolete and len(obsolete) == len(asset.sources):
                message = f"active, but serves only obsolete elements: {', '.join(obsolete)}"
                yield _about(asset, ERROR, "asset-without-active-source", message)
            elif obsolete:
                message = f"some of its sources are obsolete: {', '.join(obsolete)}"
                yield _about(asset, WARNING, "partly-obsolete-sources", message)
            for key in unmeasured(asset.spec):
                message = f"`{key}` cannot be checked in a {asset.spec['format']} file: review it"
                yield _about(asset, WARNING, "unchecked-property", message)


# -- stories -----------------------------------------------------------------
def check_story_assets(snapshot: Snapshot, parsed: ParsedFile) -> _Problems:
    """What the assets cited by a well-formed story must respect."""
    header = parsed.header

    def problem(code: str, key: str, message: str) -> CheckProblem:
        return CheckProblem(ERROR, code, header["id"], parsed.file, parsed.line_of(key), message)

    if header["kind"] == ASSET_STORY:
        if not any(kind_of(i) == ASSET for i in header.get("covers", [])):
            message = "an asset story must cite an asset in covers"
            yield problem("asset-story-without-asset", "kind", message)
        for key in ("removes", "uses"):
            if header.get(key):
                message = f"an asset story has only `covers`: move `{key}` to the story of the code"
                yield problem("asset-story-links", key, message)
    if header["status"] == DONE:
        return
    for key, wanted, code, message in (
        ("covers", True, "covers-obsolete-asset", "makes {}, which is obsolete"),
        ("uses", True, "uses-obsolete-asset", "uses {}, which is obsolete"),
        ("removes", False, "removes-active-asset", "removes {}, which is active"),
    ):
        for asset in header.get(key, []):
            if asset in snapshot.assets and snapshot.assets[asset].is_active != wanted:
                yield problem(code, key, message.format(asset))


_COVERAGE_ERRORS = {
    UNCOVERED: ("asset-without-story", "no story makes this asset"),
    STALE: ("stale-asset", "made in a former version only: create a story for the current one"),
    REACTIVATED: (
        "reactivated-asset",
        "a done story removed this asset: keep it obsolete and give the new one a new identifier",
    ),
    UNREMOVED: ("asset-not-removed", "obsolete but used: create a story that removes its use"),
}


def check_asset_coverage(snapshot: Snapshot) -> _Problems:
    stories = [s for s in snapshot.stories if s.header]
    for asset in snapshot.assets.values():
        if error := _COVERAGE_ERRORS.get(asset_coverage(asset, stories)):
            yield _about(asset, ERROR, *error)
        if asset.is_active and not any(cites(s, "uses", asset.id) for s in stories):
            message = "no story uses this asset"
            yield _about(asset, WARNING, "unused-asset", message)


# -- accepted files ----------------------------------------------------------
def check_accepted_files(snapshot: Snapshot) -> _Problems:
    stories = {s.header["id"]: s for s in snapshot.stories if s.header}
    served = {asset.id for asset in served_assets(snapshot)}
    known = snapshot.assets.keys() | broken_ids(snapshot.inventories)
    for identifier in sorted({*asset_folders(snapshot.root), *served}):
        folder = accepted_folder(snapshot.root, identifier)
        base = folder.relative_to(snapshot.root).as_posix()

        def problem(code: str, file: str, message: str, severity: str = ERROR) -> CheckProblem:
            return CheckProblem(severity, code, identifier, f"{base}/{file}", None, message)

        parsed = parse_record(snapshot.root, folder)
        making = [s for s in stories.values() if cites(s, "covers", identifier)]
        if parsed is None:
            if identifier in served and any(s.header["status"] == DONE for s in making):
                message = "a done story made this asset, but its record is missing"
                yield problem("asset-file-missing", RECORD_FILE, message)
            continue
        if parsed.problems:
            yield from (dataclasses.replace(p, id=identifier) for p in parsed.problems)
            continue
        if identifier not in known:
            yield problem("unknown-id", RECORD_FILE, "no inventory defines this asset")
        record = as_record(parsed)
        if record.story in stories and stories[record.story].header["status"] != DONE:
            message = f"{record.story} did not finish installing it: call mark_as_done() again"
            yield problem("unfinished-acceptance", RECORD_FILE, message)
        if identifier not in served:
            continue  # its files may have been cleaned up
        for name, exists in altered_files(folder, record):
            if exists:
                yield problem("asset-file-modified", name, "changed since its acceptance")
            else:
                yield problem("asset-file-missing", name, "this accepted file is missing")
        redone = any(s.header["status"] != DONE for s in making)
        direction = snapshot.direction
        if direction and record.direction != fingerprint(direction.body) and not redone:
            message = (
                "made for a former art direction: review it, then call confirm_direction() "
                "or create a story"
            )
            yield problem("outdated-direction", RECORD_FILE, message, WARNING)
