"""What a story may cite: rules or assets, active or obsolete, depending on its kind."""
from __future__ import annotations

from collections.abc import Iterable, Mapping

from .errors import UnknownIdentifierError, WorkflowError
from .headers import ASSET_STORY
from .identifiers import ASSET, kind_of
from .items import Need
from .snapshot import Snapshot, require_valid

_ASSET_KEYS = ("covers", "removes", "uses")


def cited_assets(header: Mapping) -> list[str]:
    cited = (i for key in _ASSET_KEYS for i in header.get(key, ()))
    return [i for i in dict.fromkeys(cited) if kind_of(i) == ASSET]


def covered_elements(snapshot: Snapshot, header: Mapping) -> Mapping[str, Need]:
    """The elements that `covers` refers to: assets for an asset story, otherwise rules."""
    return snapshot.assets if header["kind"] == ASSET_STORY else snapshot.rules


def check_links(snapshot: Snapshot, header: Mapping) -> None:
    """Refuse links to unknown elements, or to elements of the wrong kind or status."""
    require_valid(snapshot.functional)
    if cited_assets(header):
        require_valid(snapshot.inventories)
    covers, removes = header.get("covers", []), header.get("removes", [])
    uses = header.get("uses", [])
    if header["kind"] == ASSET_STORY:
        if removes or uses:
            raise ValueError("An asset story has only `covers`: the code is removed by another one")
        if not covers:
            raise ValueError("An asset story must cite at least one asset in covers")
        _check_assets(snapshot, covers, "covers", active=True)
        return
    if assets := [i for i in covers if kind_of(i) == ASSET]:
        raise UnknownIdentifierError(
            f"Assets in covers: {', '.join(assets)}. Only an asset story makes assets; "
            "a story whose code shows or plays them cites them in uses"
        )
    check_rules(snapshot, covers, [i for i in removes if kind_of(i) != ASSET])
    _check_assets(snapshot, [i for i in removes if kind_of(i) == ASSET], "removes", active=False)
    _check_assets(snapshot, uses, "uses", active=True)


def check_rules(snapshot: Snapshot, covers: list[str], removes: list[str]) -> None:
    """A story implements active rules and removes obsolete ones."""
    if unknown := [r for r in covers + removes if r not in snapshot.rules]:
        raise UnknownIdentifierError(f"No such rule: {', '.join(unknown)}")
    if obsolete := [r for r in covers if not snapshot.rules[r].is_active]:
        raise WorkflowError(f"Obsolete rules cannot be in covers: {', '.join(obsolete)}")
    if active := [r for r in removes if snapshot.rules[r].is_active]:
        raise WorkflowError(f"Active rules cannot be in removes: {', '.join(active)}")


def _check_assets(snapshot: Snapshot, cited: Iterable[str], key: str, active: bool) -> None:
    if unknown := [a for a in cited if a not in snapshot.assets]:
        raise UnknownIdentifierError(f"No such asset: {', '.join(unknown)}")
    if wrong := [a for a in cited if snapshot.assets[a].is_active != active]:
        status = "Obsolete" if active else "Active"
        raise WorkflowError(f"{status} assets cannot be in {key}: {', '.join(wrong)}")
