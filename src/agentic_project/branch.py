"""Whether a project has an artistic branch. Without one, nothing changes for it."""
from __future__ import annotations

from .layout import ART_DIR, PRD_HEADINGS
from .sections import find_headings, heading_key
from .snapshot import Snapshot


def has_art(snapshot: Snapshot) -> bool:
    """The PRD states an artistic intention, or the folder of the branch exists."""
    if (snapshot.root / ART_DIR).is_dir():
        return True
    if snapshot.prd is None:
        return False
    wanted = heading_key(PRD_HEADINGS["art_direction"])
    headings = find_headings(snapshot.prd.body.split("\n")).values()
    return any(level == 2 and heading_key(text) == wanted for level, text in headings)
