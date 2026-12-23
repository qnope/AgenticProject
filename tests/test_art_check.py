import json

import pytest
from art import DICE, DIRECTION, PAWN, asset_story, deliver, make, with_assets
from chain import PRD, PROPRIETES, replace, with_docs, with_prd
from media import png, wav

from agentic_project import acceptance
from agentic_project.cli import main

PAWNS = {"rouge": png(), "bleu": png()}


def project():
    """Two assets made and used, two rules implemented: no problem at all."""
    p = with_assets()
    make(p, "ART-01", PAWNS)
    make(p, "ART-02", wav())
    p.create_story("proprietes", "Acheter", "", ["PROP-01"], uses=["ART-01"])
    p.create_story("proprietes", "Loyer", "", ["PROP-04"], uses=["ART-02"])
    assert p.check() == []
    return p


def finish(*stories):
    for story in stories:
        story.start()
        story.mark_as_done()


def found(p, stage="all"):
    return [(q.severity, q.code, q.id, q.file) for q in p.check(stage)]


def codes(p, stage="all"):
    return [(q.code, q.id) for q in p.check(stage)]


def change(p, identifier, **values):
    p.asset_docs[0].update({identifier: values})
    p.asset_docs[0].approve()


INVENTORY = "artistique/inventaire/plateau.md"


# -- documents ---------------------------------------------------------------
def test_missing_documents():
    p = with_prd(PRD + "\n## Intention artistique\n\nJouet en bois.\n")
    p.write_functional_doc("proprietes", "PROP", PROPRIETES).approve()
    p.write_technical_doc("donnees", "# D\n").approve()
    assert found(p, "functional") == []
    missing = [
        ("error", "missing-document", None, "artistique/direction.md"),
        ("error", "missing-document", None, "artistique/inventaire"),
    ]
    assert found(p, "art") == missing
    p.write_art_direction(DIRECTION).approve()
    assert found(p, "art") == missing[1:]
    p.write_asset_doc("sons", []).approve()
    assert found(p, "art") == []


def test_branch_is_active_when_its_folder_exists():
    p = with_docs()
    assert found(p, "art") == [] and "assets" not in p.matrix()
    (p.path / "artistique").mkdir()
    assert codes(p, "art") == [("missing-document", None)] * 2 and p.matrix()["assets"] == {}


def test_malformed_inventory_is_seen_from_the_art_stage():
    p = project()
    replace(p.asset_docs[0].path, "- format: wav", "- format: flac")
    assert codes(p, "functional") == []
    (problem,) = [q for q in p.check("art") if q.code == "malformed-item"]
    assert (problem.id, problem.file) == ("ART-02", INVENTORY)
    lines = p.asset_docs[0].path.read_text("utf-8").split("\n")
    assert "flac" in lines[problem.line - 1]
    assert ("unknown-id", "PROP-S02") not in codes(p)


def test_duplicate_asset():
    p = project()
    copy = p.asset_docs[0].path.with_name("autre.md")
    copy.write_bytes(p.asset_docs[0].path.read_bytes())
    assert ("duplicate-id", "ART-01") in codes(p, "art")


def test_outdated_approvals():
    p = project()
    reference = p.path / "artistique" / "references" / "bois.png"
    reference.parent.mkdir()
    reference.write_bytes(b"x")
    assert found(p, "art") == [("error", "reference-changed", None, "artistique/direction.md")]
    p.art_direction.approve()
    replace(p.asset_docs[0].path, "Dé qui roule", "Dé qui saute")
    assert codes(p, "art") == [("modified-after-approval", None)]
    p.asset_docs[0].approve()
    p.write_functional_doc("proprietes", "PROP", PROPRIETES.replace("double", "triple")).approve()
    assert found(p, "art") == [("error", "rule-changed", "PROP-04", INVENTORY)]
    p.asset_docs[0].approve()
    p.prd.update({"PRD-04": "Un joueur paie."})
    p.prd.approve()
    p.functional_docs[0].approve()
    assert found(p, "art") == [("error", "need-changed", "PRD-04", INVENTORY)]


def test_large_inventory():
    p = with_assets()
    p.write_asset_doc("autres", [DICE] * 40).approve()
    assert codes(p, "art") == []
    p.asset_docs[0].update([DICE])
    p.asset_docs[0].approve()
    assert found(p, "art") == [("warning", "large-document", None, "artistique/inventaire/autres.md")]


# -- assets ------------------------------------------------------------------
def test_sources():
    p = project()
    path = p.asset_docs[0].path
    replace(path, "(PROP-04)", "(PROP-44, ART-01)")
    p_codes = [c for c in codes(p, "art") if c[1] == "ART-02"]
    assert sorted(p_codes) == [("unknown-id", "ART-02"), ("wrong-link-type", "ART-02")]
    replace(path, " (PROP-44, ART-01)", "")
    assert ("asset-without-source", "ART-02") in codes(p, "art")


def test_obsolete_sources():
    p = project()
    p.functional_docs[0].update({"PROP-01": {"status": "obsolete"}, "PROP-04": {"status": "obsolete"}})
    p.functional_docs[0].approve()
    problems = [q for q in found(p, "art") if q[2] and q[2].startswith("ART")]
    assert problems == [
        ("error", "asset-without-active-source", "ART-02", INVENTORY),
        ("warning", "partly-obsolete-sources", "ART-01", INVENTORY),
    ]


def test_unchecked_property():
    p = with_assets()
    change(p, "ART-02", spec={"type": "sound", "format": "mp3", "duration": "0.2-1", "loop": False})
    change(p, "ART-01", spec={"type": "image", "format": "svg", "size": "4x4", "alpha": True})
    assert found(p, "art") == [
        ("warning", "unchecked-property", "ART-01", INVENTORY),
        ("warning", "unchecked-property", "ART-02", INVENTORY),
    ]


def test_asset_without_story_and_unused():
    p = with_docs()
    p.write_art_direction(DIRECTION).approve()
    p.write_asset_doc("plateau", [PAWN]).approve()
    p.create_story("proprietes", "Tout", "", ["PROP-01", "PROP-04"])
    assert found(p) == [
        ("error", "asset-without-story", "ART-01", INVENTORY),
        ("warning", "unused-asset", "ART-01", INVENTORY),
    ]
    asset_story(p).fail("")
    assert codes(p) == [("unused-asset", "ART-01")]


def test_stale_asset():
    p = project()
    change(p, "ART-02", text="Dé qui saute.")
    assert found(p) == [("error", "stale-asset", "ART-02", INVENTORY)]


def test_obsolete_asset_still_in_the_code():
    p = project()
    finish(p.story("PROP-S01"))
    change(p, "ART-01", status="obsolete")
    assert found(p) == [("error", "asset-not-removed", "ART-01", INVENTORY)]
    removal = p.create_story("proprietes", "Retirer", "", removes=["ART-01"])
    assert p.check() == []
    finish(removal)
    assert p.check() == []
    change(p, "ART-01", status="active")
    assert codes(p) == [("reactivated-asset", "ART-01")]


# -- stories -----------------------------------------------------------------
def test_unfinished_stories_against_the_status_of_assets():
    p = project()
    asset_story(p, ["ART-01"])
    change(p, "ART-01", status="obsolete")
    assert found(p) == [
        ("error", "covers-obsolete-asset", "ART-S03", "backlog/artistique/ART-S03.md"),
        ("error", "uses-obsolete-asset", "PROP-S01", "backlog/proprietes/PROP-S01.md"),
    ]
    change(p, "ART-01", status="active")
    replace(p.story("PROP-S02").path, "removes: []", "removes: [ART-01]")
    assert codes(p) == [("removes-active-asset", "PROP-S02")]


def test_asset_story_links():
    p = project()
    path = asset_story(p, ["ART-01"]).path
    replace(path, "covers: [ART-01]", "covers: [PROP-01]")
    assert codes(p) == [("asset-story-without-asset", "ART-S03"), ("wrong-link-type", "ART-S03")]
    replace(path, "covers: [PROP-01]", "covers: [ART-01]")
    replace(path, "removes: []", "removes: [PROP-01]\nuses: [ART-02]")
    assert codes(p) == [("asset-story-links", "ART-S03"), ("removes-active-rule", "ART-S03"), ("asset-story-links", "ART-S03")]


def test_other_stories_cannot_make_assets():
    p = project()
    replace(p.story("PROP-S02").path, "covers: [PROP-04]", "covers: [PROP-04, ART-02]")
    assert codes(p) == [("wrong-link-type", "PROP-S02")]
    replace(p.story("PROP-S02").path, "uses: [ART-02]", "uses: [PROP-01, ART-22]")
    assert ("unknown-id", "PROP-S02") in codes(p)


# -- accepted files ----------------------------------------------------------
def test_accepted_files():
    p = project()
    folder = p.path / "assets" / "ART-02"
    (folder / "default.wav").write_bytes(b"x")
    assert found(p) == [("error", "asset-file-modified", "ART-02", "assets/ART-02/default.wav")]
    (folder / "default.wav").unlink()
    assert found(p) == [("error", "asset-file-missing", "ART-02", "assets/ART-02/default.wav")]
    (folder / "fiche.md").unlink()
    assert found(p) == [("error", "asset-file-missing", "ART-02", "assets/ART-02/fiche.md")]
    assert found(p, "art") == []


def test_malformed_record():
    p = project()
    replace(p.path / "assets" / "ART-02" / "fiche.md", "license: CC0\n", "")
    assert found(p) == [("error", "malformed-header", "ART-02", "assets/ART-02/fiche.md")]


def test_files_of_an_unknown_asset():
    p = project()
    (p.path / "assets" / "ART-02").rename(p.path / "assets" / "ART-09")
    replace(p.path / "assets" / "ART-09" / "fiche.md", "id: ART-02", "id: ART-09")
    assert codes(p) == [("asset-file-missing", "ART-02"), ("unknown-id", "ART-09")]


def test_files_of_an_abandoned_asset_can_be_cleaned_up():
    p = project()
    change(p, "ART-02", status="obsolete")
    replace(p.story("PROP-S02").path, "uses: [ART-02]\n", "")
    p.asset("ART-02").files["default"].unlink()
    assert p.check() == []


def test_unfinished_acceptance(monkeypatch):
    p = project()
    story = asset_story(p, ["ART-02"])
    deliver(p, "ART-02", wav(0.4))
    with monkeypatch.context() as patch:
        patch.setattr("agentic_project.stories.UserStory._write", lambda *a, **kw: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            story.mark_as_done()
    assert codes(p) == [("unfinished-acceptance", "ART-02")]
    story.mark_as_done()
    assert p.check() == [] and acceptance.leftovers(p.path, story._parsed()) == []


def test_outdated_direction():
    p = project()
    p.write_art_direction({**DIRECTION, "Interdits": ["Texte"]}).approve()
    assert found(p) == [
        ("warning", "outdated-direction", "ART-01", "assets/ART-01/fiche.md"),
        ("warning", "outdated-direction", "ART-02", "assets/ART-02/fiche.md"),
    ]


# -- matrix and impact -------------------------------------------------------
def test_matrix():
    p = project()
    p.functional_docs[0].update([{"text": "Une règle sans image.", "sources": ["PRD-03"]}])
    p.functional_docs[0].approve()
    before = p.matrix()
    assert before["assets"]["ART-01"] == {
        "status": "active", "sources": ["PRD-04", "PROP-01"], "coverage": "covered",
        "stories": ["ART-S01"], "used_by": ["PROP-S01"], "removed_by": [],
    }
    p.write_matrix()
    assert json.loads((p.path / "matrice.json").read_text("utf-8")) == before


def test_matrix_command(capsys):
    p = project()
    p.functional_docs[0].update([{"text": "Une règle sans image.", "sources": ["PRD-03"]}])
    p.functional_docs[0].approve()
    assert main(["matrix", "monopoly"]) == 0
    out = capsys.readouterr().out
    assert "| ART-02 | active | PROP-04 | covered | ART-S02 | PROP-S02 | - |" in out
    assert out.endswith("\nActive rules without asset: PROP-05\n")
    change(p, "ART-02", status="obsolete")
    main(["matrix", "monopoly"])
    assert capsys.readouterr().out.endswith("\nActive rules without asset: PROP-04, PROP-05\n")


def test_impact(capsys):
    p = project()
    p.create_story("proprietes", "En aval", "", ["PROP-01"], depends_on=["PROP-S02"])
    assert p.impact("PRD-04") == {
        "documents": [INVENTORY, "fonctionnel/proprietes.md"],
        "rules": ["PROP-04"],
        "assets": ["ART-01", "ART-02"],
        "stories": ["ART-S01", "ART-S02", "PROP-S01", "PROP-S02", "PROP-S03"],
    }
    assert p.impact("PROP-04")["assets"] == ["ART-02"]
    assert p.impact("ART-02") == {
        "documents": [], "rules": [], "assets": [], "stories": ["ART-S02", "PROP-S02", "PROP-S03"],
    }
    assert main(["impact", "monopoly", "PROP-04"]) == 0
    assert "Assets:\n- ART-02 [active]: Dé qui roule.\nStories:\n" in capsys.readouterr().out


def test_art_stage_on_the_command_line(capsys):
    p = with_assets()
    replace(p.asset_docs[0].path, "Dé qui roule", "Dé")
    assert main(["check", "monopoly", "--stage", "functional"]) == 0
    assert main(["check", "monopoly", "--stage", "art"]) == 1
    assert "[modified-after-approval]" in capsys.readouterr().out
