"""Whether the stories implement the rules, and make and use the assets."""
from __future__ import annotations

from collections.abc import Iterable

from .headers import DONE
from .items import Asset, Rule
from .snapshot import ParsedFile

# Coverage of an active rule or asset
COVERED = "covered"
UNCOVERED = "uncovered"
STALE = "stale"  # only implemented in a former version
REACTIVATED = "reactivated"  # active again although a done story removed its code
# Coverage of an obsolete rule or asset
OBSOLETE = "obsolete"  # nothing left to do
UNREMOVED = "unremoved"  # in the code, and no story removes it


def cites(story: ParsedFile, key: str, identifier: str) -> bool:
    return story.header is not None and identifier in story.header.get(key, ())


def coverage(rule: Rule | Asset, stories: Iterable[ParsedFile]) -> str:
    covering = [s for s in stories if cites(s, "covers", rule.id)]
    removing = [s for s in stories if cites(s, "removes", rule.id)]
    done = [s for s in covering if s.header["status"] == DONE]
    if not rule.is_active:
        return UNREMOVED if done and not removing else OBSOLETE
    if any(s.header["status"] == DONE for s in removing):
        return REACTIVATED
    if len(done) < len(covering):
        return COVERED
    if any(s.header.get("started_rules", {}).get(rule.id) == rule.fingerprint for s in done):
        return COVERED
    return STALE if done else UNCOVERED


def asset_coverage(asset: Asset, stories: Iterable[ParsedFile]) -> str:
    """Like a rule, but what counts for an obsolete asset is the code that uses it."""
    if asset.is_active:
        return coverage(asset, stories)
    used = any(cites(s, "uses", asset.id) and s.header["status"] == DONE for s in stories)
    removed = any(cites(s, "removes", asset.id) for s in stories)
    return UNREMOVED if used and not removed else OBSOLETE


def is_in_code(asset: Asset, stories: Iterable[ParsedFile]) -> bool:
    """Whether a done story uses the asset and none has removed it yet.

    A removal that is only planned is enough for the control, not for the
    application, which needs the files until the removal is done.
    """
    done = [s for s in stories if s.header and s.header["status"] == DONE]
    return any(cites(s, "uses", asset.id) for s in done) and not any(
        cites(s, "removes", asset.id) for s in done
    )
