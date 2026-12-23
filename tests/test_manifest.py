import json

import pytest
from art import DICE, PAWN, deliver, make, with_assets, with_direction
from chain import replace, with_docs
from media import png, wav

from agentic_project import DocumentFormatError, WorkflowError
from agentic_project.formats import measure
from agentic_project.placeholders import placeholder

PAWNS = {"rouge": png(), "bleu": png()}


def manifest(p):
    p.write_matrix()
    return json.loads((p.path / "assets" / "manifeste.json").read_text("utf-8"))


def served(p, identifier, variant="default"):
    """What the application loads."""
    return (p.path / "assets" / manifest(p)[identifier]["files"][variant]).read_bytes()


def change(p, identifier, **values):
    p.asset_docs[0].update({identifier: values})
    p.asset_docs[0].approve()


def tree(base):
    return {f.relative_to(base).as_posix() for f in base.rglob("*") if f.is_file()}


# -- placeholders ------------------------------------------------------------
@pytest.mark.parametrize(
    "spec, format, expected",
    [
        ({"type": "image", "size": (33, 7)}, "png", {"size": (33, 7), "alpha": False}),
        ({"type": "image", "grid": (4, 2)}, "png", {"size": (256, 128), "alpha": False}),
        ({"type": "image", "size": (16384, 16384)}, "png", {"size": (16384, 16384), "alpha": False}),
        ({"type": "sound", "duration": (0.2, 1)}, "wav", {"duration": 0.2}),
        ({"type": "music", "duration": (0, 0.05)}, "wav", {"duration": 0.05}),
        ({"type": "music"}, "wav", {"duration": 1}),
        ({"type": "model"}, "glb", {"triangles": 12}),
    ],
)
def test_placeholders_are_valid_files(spec, format, expected):
    extension, content = placeholder("ART-01", spec)
    assert extension == format and measure(content, format) == expected
    assert len(content) < 200_000


def test_placeholder_colour_depends_on_the_identifier():
    spec = {"type": "image"}
    assert placeholder("ART-01", spec) == placeholder("ART-01", spec) != placeholder("ART-02", spec)
    assert placeholder("ART-01", {"type": "font"}) is None


# -- manifest ----------------------------------------------------------------
def test_nothing_is_written_without_art():
    p = with_docs()
    p.write_matrix()
    assert not (p.path / "assets").exists() and not (p.path / "artistique").exists()
    with pytest.raises(WorkflowError):
        p.export_assets(p.path.parent / "app")


def test_manifest_before_and_after_the_acceptance():
    p = with_assets()
    font = {"text": "Police.", "sources": ["PRD-03"], "spec": {"type": "font", "format": "ttf"}}
    p.asset_docs[0].update([font])
    first = manifest(p)
    assert first == {
        "ART-01": {
            "type": "image",
            "files": {"bleu": "provisoires/ART-01.png", "rouge": "provisoires/ART-01.png"},
            "size": [64, 16], "grid": [4, 1], "placeholder": True,
        },
        "ART-02": {"type": "sound", "files": {"default": "provisoires/ART-02.wav"}, "placeholder": True},
        "ART-03": {"type": "font", "files": {}, "placeholder": True},
    }
    assert list(first["ART-01"]["files"]) == ["bleu", "rouge"]
    assert "Plateau" in (p.path / "artistique" / "index.md").read_text("utf-8")
    p.asset_docs[0].approve()
    make(p, "ART-01", PAWNS)
    second = manifest(p)
    assert second["ART-01"] == {
        **first["ART-01"], "files": {"bleu": "ART-01/bleu.png", "rouge": "ART-01/rouge.png"}, "placeholder": False,
    }
    assert second["ART-02"] == first["ART-02"]
    assert {f.name for f in (p.path / "assets" / "provisoires").iterdir()} == {"ART-02.wav"}
    before = (p.path / "assets" / "manifeste.json").read_bytes()
    manifest(p)
    assert (p.path / "assets" / "manifeste.json").read_bytes() == before


def test_loop_is_passed_on():
    p = with_direction()
    p.write_asset_doc("sons", [{**DICE, "spec": {**DICE["spec"], "type": "music", "loop": True}}])
    assert manifest(p)["ART-01"]["loop"] is True


def test_pending_files_are_never_served():
    p = with_assets()
    make(p, "ART-02", wav(0.3))
    story = p.create_story("artistique", "Dé", "", ["ART-02"], kind="asset")
    story.start()
    deliver(p, "ART-02", wav(0.4))
    assert served(p, "ART-02") == wav(0.3)
    story.fail("")
    assert served(p, "ART-02") == wav(0.3)


def test_the_manifest_describes_the_served_file():
    p = with_assets()
    make(p, "ART-01", PAWNS)
    before = manifest(p)["ART-01"]
    change(p, "ART-01", spec={**PAWN["spec"], "size": "128x32", "grid": "2x1"})
    assert manifest(p)["ART-01"] == before


def test_a_new_variant_gets_a_placeholder_like_the_others():
    p = with_assets()
    make(p, "ART-01", PAWNS)
    change(p, "ART-01", spec={**PAWN["spec"], "size": "128x32", "variants": "rouge, vert"})
    entry = manifest(p)["ART-01"]
    assert entry["placeholder"] is True and entry["size"] == [64, 16]
    assert entry["files"] == {
        "bleu": "ART-01/bleu.png", "rouge": "ART-01/rouge.png", "vert": "provisoires/ART-01.png",
    }
    assert measure(served(p, "ART-01", "vert"), "png")["size"] == (64, 16)


def test_obsolete_assets_stay_while_the_code_uses_them():
    p = with_assets()
    user = p.create_story("proprietes", "Plateau", "", ["PROP-01"], uses=["ART-01"])
    user.start()
    user.mark_as_done()
    change(p, "ART-01", status="obsolete")
    change(p, "ART-02", status="obsolete")
    assert list(manifest(p)) == ["ART-01"]
    removal = p.create_story("proprietes", "Retirer", "", removes=["ART-01"])
    assert list(manifest(p)) == ["ART-01"]  # the code still asks for it
    removal.start()
    removal.mark_as_done()
    assert manifest(p) == {} and tree(p.path / "assets") == {"manifeste.json"}


def test_malformed_record():
    p = with_assets()
    make(p, "ART-02", wav())
    replace(p.path / "assets" / "ART-02" / "fiche.md", "license: CC0\n", "")
    with pytest.raises(DocumentFormatError):
        p.write_matrix()


# -- export ------------------------------------------------------------------
def test_export(tmp_path):
    p = with_assets()
    app = tmp_path / "app" / "assets"
    assert p.export_assets(app) == app / "manifeste.json"
    assert tree(app) == {"manifeste.json", "provisoires/ART-01.png", "provisoires/ART-02.wav"}
    (app / "ART-01").mkdir()
    (app / "ART-01" / "rouge.xcf").write_text("à garder")
    (app / "provisoires" / "ART-09.png").write_text("à garder")
    make(p, "ART-01", PAWNS)
    p.export_assets(str(app))
    assert tree(app) == {
        "manifeste.json", "provisoires/ART-02.wav", "provisoires/ART-09.png",
        "ART-01/rouge.xcf", "ART-01/rouge.png", "ART-01/bleu.png",
    }
    exported = json.loads((app / "manifeste.json").read_text("utf-8"))
    assert exported == manifest(p)
    assert (app / exported["ART-01"]["files"]["rouge"]).read_bytes() == PAWNS["rouge"]


def test_export_never_deletes_what_a_manifest_should_not_cite(tmp_path):
    p = with_assets()
    app = tmp_path / "app"
    app.mkdir()
    outside = tmp_path / "secret.png"
    outside.write_text("x")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "a.png").write_text("x")
    (app / "ART-08").symlink_to(elsewhere)
    (app / "main.py").write_text("x")
    files = ["../secret.png", str(outside), "main.py", "ART-08/a.png", "ART-08/../main.py"]
    former = {"ART-08": {"files": dict(enumerate(files))}}
    (app / "manifeste.json").write_text(json.dumps(former))
    p.export_assets(app)
    assert outside.exists() and (app / "main.py").exists() and (elsewhere / "a.png").exists()


@pytest.mark.parametrize("text", ["[]", "{", '{"name": "app"}'])
def test_export_does_not_overwrite_another_kind_of_file(tmp_path, text):
    p = with_assets()
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "manifeste.json").write_text(text)
    with pytest.raises(ValueError, match="not a manifest"):
        p.export_assets(tmp_path / "app")
    assert tree(tmp_path / "app") == {"manifeste.json"}


def test_export_refuses_the_project_itself_and_altered_files(tmp_path):
    p = with_assets()
    with pytest.raises(ValueError, match="outside"):
        p.export_assets(p.path / "assets")
    make(p, "ART-02", wav())
    p.asset("ART-02").files["default"].write_bytes(b"x")
    with pytest.raises(WorkflowError, match="ART-02/default.wav"):
        p.export_assets(tmp_path / "app")
    assert not (tmp_path / "app").exists()
