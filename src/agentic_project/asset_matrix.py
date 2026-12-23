"""The assets in the traceability matrix."""
from __future__ import annotations

from collections.abc import Iterable

from .coverage import asset_coverage, cites
from .identifiers import sort_key
from .items import ACTIVE
from .snapshot import Snapshot


def asset_entries(snapshot: Snapshot) -> dict[str, dict]:
    stories = snapshot.stories

    def citing(key: str, asset: str) -> list[str]:
        return _sorted(s.header["id"] for s in stories if cites(s, key, asset))

    return {
        identifier: {
            "status": asset.status,
            "sources": _sorted(asset.sources),
            "coverage": asset_coverage(asset, stories),
            "stories": citing("covers", identifier),
            "used_by": citing("uses", identifier),
            "removed_by": citing("removes", identifier),
        }
        for identifier, asset in ((i, snapshot.assets[i]) for i in _sorted(snapshot.assets))
    }


def asset_table(matrix: dict) -> str:
    """The assets as a Markdown table, then the active rules that no active asset serves."""
    lines = [
        "| Asset | Asset status | Sources | Asset coverage | Stories | Used by | Removed by |",
        "|---|---|---|---|---|---|---|",
    ]
    for identifier, entry in matrix["assets"].items():
        lists = {k: ", ".join(entry[k]) or "-" for k in ("sources", "stories", "used_by", "removed_by")}
        cells = (
            identifier, entry["status"], lists["sources"], entry["coverage"],
            lists["stories"], lists["used_by"], lists["removed_by"],
        )
        lines.append(f"| {' | '.join(cells)} |")
    without = rules_without_asset(matrix)
    return "\n".join([*lines, "", f"Active rules without asset: {', '.join(without) or '-'}", ""])


def rules_without_asset(matrix: dict) -> list[str]:
    served = {s for a in matrix["assets"].values() if a["status"] == ACTIVE for s in a["sources"]}
    rules = matrix["rules"].items()
    return [r for r, entry in rules if entry["status"] == ACTIVE and r not in served]


def assets_serving(snapshot: Snapshot, identifiers: Iterable[str]) -> set[str]:
    """Assets that serve one of these needs and rules."""
    wanted = set(identifiers)
    return {a.id for a in snapshot.assets.values() if wanted & set(a.sources)}


def _sorted(identifiers: Iterable[str]) -> list[str]:
    return sorted(identifiers, key=sort_key)
