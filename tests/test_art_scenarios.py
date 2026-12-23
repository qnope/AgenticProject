"""Complete runs of the artistic branch: direction -> inventory -> stories -> files."""
import json

import pytest
from art import DICE, DIRECTION, PAWN, asset_story, deliver, make, with_assets
from chain import with_docs
from media import png, wav

from agentic_project import AssetRejectedError, WorkflowError

PAWNS = {"rouge": png(), "bleu": png()}


def codes(p):
    return [(q.severity, q.code, q.id) for q in p.check()]


def manifest(p):
    p.write_matrix()
    return json.loads((p.path / "assets" / "manifeste.json").read_text("utf-8"))


def finish(story):
    story.start()
    story.mark_as_done()


def finished():
    """A pawn and the sound of a die, accepted and used by finished stories."""
    p = with_assets()
    finish(p.create_story("proprietes", "Acheter", "", ["PROP-01"], uses=["ART-01"]))
    finish(p.create_story("proprietes", "Loyer", "", ["PROP-04"], uses=["ART-02"]))
    make(p, "ART-01", PAWNS)
    make(p, "ART-02", wav())
    assert p.check() == []
    return p


def test_1_without_art():
    p = with_docs()
    finish(p.create_story("proprietes", "Acheter", "", ["PROP-01"]))
    p.create_story("proprietes", "Loyer", "", ["PROP-04"])
    assert p.check() == [] and p.check("art") == []
    p.write_matrix()
    # Written in full: the bytes that the library gave before the branch existed.
    assert (p.path / "matrice.json").read_text("utf-8") == """{
  "needs": {
    "PRD-03": {
      "status": "active",
      "rules": [
        "PROP-01"
      ]
    },
    "PRD-04": {
      "status": "active",
      "rules": [
        "PROP-04"
      ]
    }
  },
  "rules": {
    "PROP-01": {
      "status": "active",
      "needs": [
        "PRD-03"
      ],
      "coverage": "covered",
      "stories": [
        "PROP-S01"
      ],
      "removed_by": []
    },
    "PROP-04": {
      "status": "active",
      "needs": [
        "PRD-04"
      ],
      "coverage": "covered",
      "stories": [
        "PROP-S02"
      ],
      "removed_by": []
    }
  }
}
"""
    assert set(p.impact("PRD-03")) == {"documents", "rules", "stories"}
    assert {f.name for f in p.path.iterdir()} == {
        "project.json", "tasks", "prd.md", "fonctionnel", "technique", "backlog", "matrice.json",
    }


def test_2_whole_chain(tmp_path):
    p = with_assets()
    app = tmp_path / "app"
    feature = p.create_story("proprietes", "Plateau", "", ["PROP-01", "PROP-04"], uses=["ART-01", "ART-02"])
    pawns, dice = (p.create_story("artistique", "x", "", [a], kind="asset") for a in ("ART-01", "ART-02"))
    p.export_assets(app)
    finish(feature)
    before = feature.path.read_bytes()
    placeholders = manifest(p)
    assert all(entry["placeholder"] for entry in placeholders.values())
    assert all((app / f).is_file() for e in placeholders.values() for f in e["files"].values())

    pawns.start()
    dice.start()
    deliver(p, "ART-01", PAWNS)
    deliver(p, "ART-02", wav())
    pawns.mark_as_done()
    dice.mark_as_done()
    final = manifest(p)
    assert p.check() == [] and feature.path.read_bytes() == before
    for identifier, entry in final.items():
        former = placeholders[identifier]
        assert entry["files"].keys() == former["files"].keys() and not entry["placeholder"]
        assert {k: v for k, v in entry.items() if k not in ("files", "placeholder")} == {
            k: v for k, v in former.items() if k not in ("files", "placeholder")
        }
    p.export_assets(app)
    assert (app / final["ART-01"]["files"]["bleu"]).read_bytes() == PAWNS["bleu"]
    assert (app / final["ART-02"]["files"]["default"]).read_bytes() == wav()


def test_3_refused_delivery():
    p = finished()
    before = manifest(p)
    story = asset_story(p)
    with pytest.raises(AssetRejectedError) as e:
        deliver(p, "ART-01", {"rouge": png(16, 16)})
    assert e.value.reasons == ["rouge: size is 16x16, expected 64x16", "bleu: this variant is missing"]
    story.fail("Livraison refusée")
    assert manifest(p) == before and p.asset("ART-01").files["rouge"].read_bytes() == PAWNS["rouge"]


def test_4_modified_specification():
    p = finished()
    old = p.story("ART-S01")
    before = old.path.read_bytes()
    p.asset_docs[0].update({"ART-01": {"spec": {**PAWN["spec"], "size": "128x32"}}})
    p.asset_docs[0].approve()
    assert codes(p) == [("error", "stale-asset", "ART-01")]
    assert manifest(p)["ART-01"]["size"] == [64, 16]
    new = asset_story(p)
    assert p.check() == []
    big = {"rouge": png(128, 32), "bleu": png(128, 32)}
    with pytest.raises(AssetRejectedError):
        deliver(p, "ART-01", PAWNS)
    deliver(p, "ART-01", big)
    new.mark_as_done()
    assert p.check() == [] and old.path.read_bytes() == before
    assert manifest(p)["ART-01"]["size"] == [128, 32]


def test_5_modified_direction():
    p = finished()
    p.write_art_direction({**DIRECTION, "Interdits": ["Texte dans les images"]}).approve()
    assert codes(p) == [("warning", "outdated-direction", "ART-01"), ("warning", "outdated-direction", "ART-02")]
    p.asset("ART-01").confirm_direction()
    assert codes(p) == [("warning", "outdated-direction", "ART-02")]
    story = asset_story(p, ["ART-02"])
    assert p.check() == []
    deliver(p, "ART-02", wav(0.7))
    story.mark_as_done()
    assert p.check() == []


def test_6_replaced_reference():
    p = finished()
    reference = p.path / "artistique" / "references" / "bois.png"
    reference.parent.mkdir()
    reference.write_bytes(png())
    p.art_direction.approve()
    assert p.check() == []
    reference.write_bytes(png(8, 8))
    assert codes(p) == [("error", "reference-changed", None)] and not p.art_direction.is_approved
    with pytest.raises(WorkflowError, match="direction.md"):
        asset_story(p)
    p.art_direction.approve()
    assert p.check() == []


def test_7_removal():
    p = finished()
    p.asset_docs[0].update({"ART-02": {"status": "obsolete"}})
    p.asset_docs[0].approve()
    assert codes(p) == [("error", "asset-not-removed", "ART-02")]
    assert manifest(p)["ART-02"]["files"] == {"default": "ART-02/default.wav"}
    removal = p.create_story("proprietes", "Retirer le son", "", removes=["ART-02"])
    assert DICE["text"] in removal.context()
    assert p.check() == [] and "ART-02" in manifest(p)
    finish(removal)
    assert p.check() == [] and "ART-02" not in manifest(p)


@pytest.mark.parametrize("function", ["storage.os.replace", "acceptance.clear", "stories.UserStory._write"])
def test_8_interruption(monkeypatch, function):
    p = finished()
    story = asset_story(p, ["ART-01", "ART-02"])
    deliver(p, "ART-01", {"rouge": png(), "bleu": png(alpha=True)})
    deliver(p, "ART-02", wav(0.7))
    module, _, name = function.rpartition(".")
    with monkeypatch.context() as patch:
        patch.setattr(f"agentic_project.{module}.{name}", lambda *a, **kw: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            story.mark_as_done()
    story.mark_as_done()
    assert story.is_done and p.check() == []
    assert p.asset("ART-02").files["default"].read_bytes() == wav(0.7)
    assert p.asset("ART-01").pending_files == p.asset("ART-02").pending_files == {}
