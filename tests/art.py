"""Helpers to build a small artistic branch in tests."""
from chain import new_story, put, with_docs

from agentic_project import AssetDoc, markdown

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


def write_direction(project, sections):
    body = "# Direction artistique\n\n" + markdown.render(sections)
    return put(project, "artistique/direction.md", body)


def with_direction():
    project = with_docs()
    write_direction(project, DIRECTION).approve()
    return project


def with_assets(assets=(PAWN, DICE)):
    """ART-01, an image in two variants, and ART-02, a sound."""
    project = with_direction()
    project.write(AssetDoc(name="plateau", assets=list(assets))).approve()
    return project


def asset_story(project, covers=("ART-01",), **kw):
    """An asset story, started."""
    story = new_story(project, "artistique", "Assets", "Les faire.", covers, kind="asset", **kw)
    story.start()
    return story


def deliver(project, identifier, files, **kw):
    """Deliver files given by their content, a single one or one for each variant."""
    folder = project.path.parent / "generated"
    folder.mkdir(exist_ok=True)

    def save(name, data):
        path = folder / name
        path.write_bytes(data)
        return path

    if isinstance(files, dict):
        paths = {variant: save(f"{variant}.bin", data) for variant, data in files.items()}
    else:
        paths = save("file.bin", files)
    kw = {"origin": "generated", "license": "CC0", **kw}
    return project.deliver_asset(identifier, paths, **kw)


def make(project, identifier, files):
    """A whole asset story, up to the acceptance."""
    story = asset_story(project, [identifier])
    deliver(project, identifier, files)
    story.mark_as_done()
    return story
