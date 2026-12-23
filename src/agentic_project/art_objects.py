"""The contents of the art direction and of the inventories, as plain Python objects."""
from __future__ import annotations

from dataclasses import dataclass

from .composition import default_title
from .elements import Elements
from .headers import ART_DIRECTION, ASSETS, DRAFT
from .identifiers import ASSET, ASSET_PREFIX
from .layout import ART_DIRECTION_HEADINGS, ASSET_HEADINGS
from .markdown import Content
from .objects import _FileContent, _WithElements

DIRECTION_TITLE = "Direction artistique"


@dataclass(kw_only=True)
class ArtDirectionDoc(_FileContent):
    """The style guide of the project, which every asset follows."""

    KIND = ART_DIRECTION
    HEADINGS = ART_DIRECTION_HEADINGS

    mood: Content | None = None
    references: Content | None = None  # what to take from each file of `references/`
    palette: Content | None = None
    shapes: Content | None = None  # shapes and proportions
    lighting: Content | None = None  # light and materials
    typography: Content | None = None
    animation: Content | None = None
    sound: Content | None = None  # sounds and music
    generation: Content | None = None  # text common to all the prompts of the generators
    forbidden: Content | None = None
    title: str | None = None
    status: str = DRAFT

    def to_body(self) -> str:
        return self._free_body(DIRECTION_TITLE)


@dataclass(kw_only=True)
class AssetDoc(_WithElements, _FileContent):
    """An inventory: one family of assets."""

    KIND = ASSETS
    HEADINGS = ASSET_HEADINGS
    ELEMENTS = "assets"
    ELEMENT_KIND = ASSET

    # [Asset("...", sources=["PROP-01"], spec={"type": "image", "format": "png"})]
    assets: Elements
    name: str = "assets"  # file name
    title: str | None = None
    status: str = DRAFT

    def _prefix(self) -> str:
        return ASSET_PREFIX

    def _default_title(self) -> str:
        return default_title(self.name.removesuffix(".md"))
