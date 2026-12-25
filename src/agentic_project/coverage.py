"""Whether the stories implement the rules, and make and use the assets."""
from __future__ import annotations

from collections.abc import Collection

from .elements import Element
from .identifiers import ASSET, kind_of
from .stories import StoryDoc

# Coverage of an active rule or asset
COVERED = "covered"
UNCOVERED = "uncovered"
STALE = "stale"  # only implemented in a former version
REACTIVATED = "reactivated"  # active again although a done story removed its code
# Coverage of an obsolete rule or asset
OBSOLETE = "obsolete"  # nothing left to do
UNREMOVED = "unremoved"  # in the code, and no story removes it


def coverage(element: Element, stories: Collection[StoryDoc]) -> str:
    covering = [s for s in stories if element.id in s.covers]
    removing = [s for s in stories if element.id in s.removes]
    if not element.is_active:
        return UNREMOVED if _was_coded(element, stories) and not removing else OBSOLETE
    if any(s.is_done for s in removing):
        return REACTIVATED
    if any(not s.is_done or _made_as_it_is(element, s) for s in covering):
        return COVERED
    return STALE if covering else UNCOVERED


def is_served(asset: Element, stories: Collection[StoryDoc]) -> bool:
    """Whether the application needs the asset: it is active, or not removed from the code yet.

    A removal that is only planned is enough for the control, not for the application.
    """
    removed = any(s.is_done and asset.id in s.removes for s in stories)
    return asset.is_active or (_was_coded(asset, stories) and not removed)


def _was_coded(element: Element, stories: Collection[StoryDoc]) -> bool:
    """Whether a done story implements the rule, or uses the asset."""
    key = "uses" if kind_of(element.id) == ASSET else "covers"
    return any(s.is_done and element.id in getattr(s, key) for s in stories)


def _made_as_it_is(element: Element, story: StoryDoc) -> bool:
    return story.recorded.get("started_rules", {}).get(element.id) == element.fingerprint
