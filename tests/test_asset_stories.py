import pytest
from art import DICE, DIRECTION, with_assets
from chain import replace, with_docs

from agentic_project import (
    DocumentFormatError,
    StoryDoc,
    UnknownIdentifierError,
    WorkflowError,
)


def asset_story(p, covers=("ART-01",), **kw):
    return p.create_story("artistique", "Pions", "Dessiner les pions.", covers, kind="asset", **kw)


def set_status(p, identifier, status):
    p.asset_docs[0].update({identifier: {"status": status}})
    p.asset_docs[0].approve()


# -- creation ----------------------------------------------------------------
def test_asset_story():
    p = with_assets()
    story = asset_story(p, ["ART-01", "ART-02"], criteria=["Fond transparent."])
    assert story.id == "ART-S01" and story.kind == "asset" and story.domain == "artistique"
    assert story.path == p.path / "backlog" / "artistique" / "ART-S01.md"
    assert story.covers == ["ART-01", "ART-02"] and story.uses == []
    assert p.next_id("ART-S") == "ART-S02" and p.next_id("ART") == "ART-03"
    content = story.content
    content.title = "Pions en bois"
    content.notes = []
    assert p.write(content) == story and story.title == "Pions en bois"


def test_asset_story_as_an_object():
    p = with_assets()
    story = p.write(StoryDoc(title="Dé", sentence="Faire le son.", criteria=["Court."], notes=[],
                             kind="asset", domain="artistique", covers=["ART-02"]))
    assert story.id == "ART-S01" and "uses" not in story.path.read_text("utf-8")


def test_uses():
    p = with_assets()
    plain = p.create_story("proprietes", "Loyer", "", ["PROP-04"])
    assert "uses" not in plain.path.read_text("utf-8") and "uses" not in plain.content.to_markdown()
    story = p.create_story("proprietes", "Plateau", "...", ["PROP-01"], uses=["ART-01", "ART-01"])
    assert story.uses == ["ART-01"] and story.content.uses == ["ART-01"]
    content = story.content
    content.criteria, content.notes, content.uses = ["Oui."], [], []
    p.write(content)
    assert "uses" not in story.path.read_text("utf-8")
    assert p.create_story("technique", "Son", "", kind="technical", uses=["ART-02"]).uses == ["ART-02"]


def test_wrong_links_are_refused():
    p = with_assets()
    for error, call in (
        (ValueError, lambda: asset_story(p, [])),
        (UnknownIdentifierError, lambda: asset_story(p, ["PROP-01"])),
        (UnknownIdentifierError, lambda: asset_story(p, ["ART-09"])),
        (ValueError, lambda: asset_story(p, removes=["PROP-01"])),
        (ValueError, lambda: asset_story(p, uses=["ART-02"])),
        (ValueError, lambda: p.create_story("proprietes", "x", "", ["ART-01"], kind="asset")),
        (ValueError, lambda: p.create_story("artistique", "x", "", ["PROP-01"])),
        (UnknownIdentifierError, lambda: p.create_story("proprietes", "x", "", ["ART-01"])),
        (UnknownIdentifierError, lambda: p.create_story("proprietes", "x", "", ["PROP-01"], uses=["PROP-04"])),
        (WorkflowError, lambda: p.create_story("proprietes", "x", "", ["PROP-01"], removes=["ART-01"])),
    ):
        with pytest.raises(error):
            call()
    assert p.stories == []


def test_obsolete_assets():
    p = with_assets()
    story = p.create_story("proprietes", "Plateau", "", ["PROP-01"], uses=["ART-01"])
    set_status(p, "ART-01", "obsolete")
    for call in (lambda: asset_story(p), story.start,
                 lambda: p.create_story("proprietes", "x", "", ["PROP-01"], uses=["ART-01"])):
        with pytest.raises(WorkflowError, match="ART-01"):
            call()
    removal = p.create_story("proprietes", "Retirer le pion", "", removes=["ART-01"])
    assert "Pion du joueur" in removal.context()
    removal.start()
    removal.mark_as_done()


def test_art_prefix_and_asset_kind_go_together():
    p = with_assets()
    replace(asset_story(p).path, "kind: asset", "kind: feature")
    with pytest.raises(DocumentFormatError, match="reserved"):
        p.stories


# -- required order --------------------------------------------------------------
def test_asset_story_needs_approved_documents():
    p = with_assets()
    documents = {
        "direction.md": (lambda: p.write_art_direction(DIRECTION), p.art_direction),
        "plateau.md": (lambda: p.asset_docs[0].update([DICE]), p.asset_docs[0]),
        "donnees.md": (lambda: p.write_technical_doc("donnees", "# D\n"), p.technical_docs[0]),
    }
    for file, (change, document) in documents.items():
        change()
        with pytest.raises(WorkflowError, match=file):
            asset_story(p)
        document.approve()
    asset_story(p)


def test_uses_need_approved_inventories_only():
    p = with_assets()
    p.write_art_direction(DIRECTION)  # a draft again
    p.create_story("proprietes", "Plateau", "", ["PROP-01"], uses=["ART-01"])
    p.art_direction.approve()
    p.asset_docs[0].update([DICE])
    with pytest.raises(WorkflowError, match="plateau.md"):
        p.create_story("proprietes", "Plateau", "", ["PROP-01"], uses=["ART-01"])
    p.create_story("proprietes", "Plateau", "", ["PROP-01"])


# -- life cycle ------------------------------------------------------------------
def test_start_records_the_assets():
    p = with_assets()
    story = asset_story(p)
    story.start()
    assert f"started_rules: {{ART-01: {p.asset('ART-01').fingerprint}}}" in story.path.read_text("utf-8")
    p.asset_docs[0].update({"ART-01": "Un autre pion."})
    with pytest.raises(WorkflowError, match="ART-01"):
        story.mark_as_done()


# -- context ---------------------------------------------------------------------
def test_context_of_an_asset_story():
    p = with_assets()
    reference = p.path / "artistique" / "references" / "bois.png"
    reference.parent.mkdir()
    reference.write_bytes(b"x")
    p.art_direction.approve()
    p.write_technical_doc("stack", "# Stack technique\n").approve()
    story = asset_story(p, touches=["stack"])
    story.start()
    story.fail("Trop sombre.")
    text = story.context()
    for expected in ("# ART-S01: Pions", "- Assets to make: ART-01", "Dessiner les pions.", "Trop sombre.",
                     "Jouet en bois", "  - size: 64x16", "On ne peut acheter", "Un joueur paie un loyer",
                     str(reference), "# Stack technique"):
        assert expected in text
    for hidden in ("Dé qui roule", "Le loyer double", "# Données", "Règles métier"):
        assert hidden not in text


def test_context_of_a_story_using_assets():
    p = with_assets()
    without = p.create_story("proprietes", "Plateau", "", ["PROP-01"]).context()
    text = p.create_story("proprietes", "Plateau", "", ["PROP-01"], uses=["ART-02"]).context()
    assert "assets/manifeste.json" in text and "  - duration: 0.2-1" in text and "Pion du joueur" not in text
    assert "manifest" not in without and "Le loyer double" in text


def test_projects_without_art_are_unchanged():
    p = with_docs()
    story = p.create_story("proprietes", "Acheter", "Texte.", ["PROP-01"])
    assert story.path.read_bytes() == (
        "---\nid: PROP-S01\ntitle: Acheter\nkind: feature\nstatus: todo\ncovers: [PROP-01]\n"
        "removes: []\ndepends_on: []\ntouches: []\n---\nTexte."
    ).encode()
    assert {f.name for f in p.path.iterdir()}.isdisjoint({"artistique", "assets"})
