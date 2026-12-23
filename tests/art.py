"""Helpers to build a small artistic branch in tests."""
from chain import with_docs

DIRECTION = {"Ambiance": "Jouet en bois, chaleureux.", "Palette": ["rouge #c0392b", "bleu #2980b9"]}
PAWN = {
    "text": "Pion du joueur, vu de dessus.",
    "sources": ["PROP-01", "PRD-04"],
    "spec": {"type": "image", "format": "png", "size": (64, 16), "grid": (4, 1), "alpha": True,
             "variants": ["rouge", "bleu"]},
}
DICE = {
    "text": "Dé qui roule.",
    "sources": ["PROP-04"],
    "spec": {"type": "sound", "format": "wav", "duration": (0.2, 1)},
}


def with_direction():
    project = with_docs()
    project.write_art_direction(DIRECTION).approve()
    return project


def with_assets(assets=(PAWN, DICE)):
    """ART-01, an image in two variants, and ART-02, a sound."""
    project = with_direction()
    project.write_asset_doc("plateau", list(assets)).approve()
    return project
