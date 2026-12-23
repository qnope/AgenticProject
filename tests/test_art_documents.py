import dataclasses

import pytest
from art import DICE, DIRECTION, PAWN, with_assets, with_direction
from chain import PROPRIETES, replace, with_docs, with_prd

from agentic_project import (
    ArtDirectionDoc,
    Asset,
    AssetDoc,
    DocumentFormatError,
    PrdDoc,
    UnknownIdentifierError,
    WorkflowError,
)
from agentic_project.identifiers import ASSET, STORY, kind_of
from agentic_project.items import parse_items

SAMPLE = """# Pions

## Assets
- **ART-12** [active] (PROP-01, PRD-04): Pion du joueur, vu de dessus.
  - type: image
  - format: png
  - size: 256x64
  - grid: 4x1
  - alpha: true
  - variants: rouge, bleu
"""


def parse(*lines, head="- **ART-12** [active] (PROP-01): Pion."):
    return parse_items("\n".join([head, *(f"  {line}" for line in lines)]), ASSET, "f.md", prefix="ART")


def faults(*lines):
    return [(p.line, p.code, p.id) for p in parse(*lines).problems]


# -- specification -----------------------------------------------------------
def test_identifiers():
    assert kind_of("ART-12") == ASSET and kind_of("ART-S12") == STORY


def test_typed_specification():
    p = with_direction()
    p.write_asset_doc("pions", SAMPLE).approve()
    (asset,) = p.assets
    assert asset == p.asset("ART-12") and asset.sources == ("PROP-01", "PRD-04")
    assert asset.text == "Pion du joueur, vu de dessus."
    assert asset.spec == {
        "type": "image", "format": "png", "size": (256, 64), "grid": (4, 1), "alpha": True,
        "variants": ("rouge", "bleu"),
    }
    with pytest.raises(UnknownIdentifierError):
        p.asset("ART-13")


def test_text_and_specification_can_be_mixed():
    (asset,) = parse("Vu de dessus.", "- type: sound", "", "- format: ogg", "- duration: 0.2-1",
                     "Bois : clair.", "- loop: false", "- max_kb: 200").items
    assert asset.text == "Pion.\nVu de dessus.\n\nBois : clair."
    assert asset.spec == {"type": "sound", "format": "ogg", "duration": (0.2, 1.0), "loop": False, "max_kb": 200}
    assert Asset.from_markdown(asset.to_markdown()) == asset


IMAGE = ("- type: image", "- format: png")


@pytest.mark.parametrize(
    "lines, line",
    [
        ((*IMAGE, "- taille: 4x4"), 4),
        ((*IMAGE, "- Size: 4x4"), 4),
        ((*IMAGE, "- size: 4x4", "- size: 4x4"), 5),
        ((*IMAGE, "* size: 4x4"), 4),
        ((*IMAGE, "size: 4x4"), 4),
        ((*IMAGE, "- size: 4*4"), 4),
        ((*IMAGE, "- size: 0x4"), 4),
        ((*IMAGE, "- size: 99999x4"), 4),
        ((*IMAGE, "- size: 10x4", "- grid: 3x1"), 5),
        ((*IMAGE, "- alpha: oui"), 4),
        ((*IMAGE, "- duration: 1-2"), 4),
        ((*IMAGE, "- max_kb: -1"), 4),
        ((*IMAGE, "- variants: rouge, ../bleu"), 4),
        ((*IMAGE, "- variants: rouge, Rouge"), 4),
        ((*IMAGE, "- variants:"), 4),
        (("- type: image", "- format: jpg", "- alpha: true"), 4),
        (("- type: image", "- format: wav"), 3),
        (("- type: video", "- format: png"), 2),
        (("- type: sound", "- format: wav", "- duration: 2-1"), 4),
        (("- type: sound", "- format: wav", "- duration: 0-0"), 4),
        (("- type: font", "- format: ttf", "- size: 4x4"), 4),
        (("- type: image",), 1),
        ((), 1),
    ],
)
def test_specification_errors_are_located(lines, line):
    assert faults(*lines)[0] == (line, "malformed-item", "ART-12")


def test_all_specification_errors_are_reported():
    assert [f[0] for f in faults("- type: image", "- format: wav", "- taille: 3")] == [4, 3]


def test_code_blocks_are_text():
    (asset,) = parse(*IMAGE, "```", "- taille: 3", "```").items
    assert "- taille: 3" in asset.text and "size" not in asset.spec


def test_fingerprint_covers_text_and_specification():
    base = parse(*IMAGE, "- size: 4x4", "- variants: a, b").items[0].fingerprint
    assert parse("- variants: b,  a", "- size: 4 x 4", *IMAGE).items[0].fingerprint == base
    assert parse(*IMAGE, "- size: 8x4", "- variants: a, b").items[0].fingerprint != base
    other = parse(*IMAGE, "- size: 4x4", "- variants: a, b", head="- **ART-12** [active]: Dé.")
    assert other.items[0].fingerprint != base


def test_other_documents_cannot_define_assets():
    p = with_prd()
    p.write_functional_doc("pions", "PIO", SAMPLE)
    (problem,) = [q for q in p.check("functional") if q.id == "ART-12"]
    assert "reserved for assets" in problem.message


# -- reserved names ------------------------------------------------------------
def test_reserved_prefix_and_domain():
    p = with_docs()
    for domain, prefix in (("pions", "ART"), ("artistique", "PIO")):
        with pytest.raises(ValueError, match="reserved"):
            p.write_functional_doc(domain, prefix, "# T\n")
    path = p.functional_docs[0].path
    replace(path, "prefix: PROP", "prefix: ART")
    replace(path, "domain: proprietes", "domain: artistique")
    messages = [q.message for q in p.check() if q.code == "malformed-header"]
    assert len(messages) == 2 and all("reserved" in m for m in messages)
    assert "ART" in messages[1] and "artistique" in messages[0]


# -- PRD -------------------------------------------------------------------------
def test_prd_section():
    p = with_prd()
    doc = PrdDoc(problem=[], users=[], needs=["Jouer."], out_of_scope=[], constraints=[], success_criteria=[])
    assert doc.art_direction is None and "Intention" not in doc.to_body()
    doc.art_direction = {"Ambiance": "Bois", "Public visé": "Enfants"}
    assert doc.to_body().endswith("## Intention artistique\n\n### Ambiance\n\nBois\n\n### Public visé\n\nEnfants\n")
    assert p.prd.content.art_direction is None
    assert PrdDoc.from_markdown(doc.to_markdown()) == dataclasses.replace(
        doc, needs=PrdDoc.from_markdown(doc.to_markdown()).needs, title="PRD"
    )


# -- direction -------------------------------------------------------------------
def test_direction_round_trip():
    p = with_docs()
    assert p.art_direction is None and not (p.path / "artistique").exists()
    p.write(ArtDirectionDoc(mood="Bois.", forbidden=["Texte"], other={"Sources": "..."})).approve()
    direction = p.art_direction
    assert direction.path == p.path / "artistique" / "direction.md" and direction.is_approved
    assert direction.title == "Direction artistique"
    content = direction.content
    assert (content.mood, content.forbidden, content.other) == ("Bois.", ["Texte"], {"Sources": "..."})
    content.palette = ["rouge"]
    p.write(content)
    assert direction.status == "draft" and direction.content.palette == ["rouge"]
    p.write_art_direction("# Libre\n")
    assert direction.body == "# Libre\n"
    with pytest.raises(ValueError):
        p.write(ArtDirectionDoc())


def test_direction_needs_an_approved_prd():
    p = with_docs()
    p.prd.update(["Encore."])
    with pytest.raises(WorkflowError):
        p.write_art_direction(DIRECTION)
    p.prd.approve()
    direction = p.write_art_direction(DIRECTION)
    p.prd.update(["Toujours."])
    with pytest.raises(WorkflowError):
        direction.approve()


def test_references_are_part_of_the_approval():
    p = with_direction()
    folder = p.path / "artistique" / "references"
    folder.mkdir()
    direction = p.art_direction
    (folder / ".DS_Store").write_bytes(b"x")
    assert direction.is_approved
    image = folder / "plateau été.png"
    for change in (lambda: image.write_bytes(b"1"), lambda: image.write_bytes(b"2"), image.unlink):
        change()
        assert not direction.is_approved
        with pytest.raises(WorkflowError):
            p.write_asset_doc("pions", [PAWN])
        direction.approve()
        assert direction.is_approved


# -- inventories -----------------------------------------------------------------
def test_inventory_round_trip():
    p = with_assets()
    (doc,) = p.asset_docs
    assert doc.path == p.path / "artistique" / "inventaire" / "plateau.md" and doc.is_approved
    assert [a.id for a in doc.assets] == ["ART-01", "ART-02"] and doc.title == "Plateau"
    content = doc.content
    assert content == AssetDoc(name="plateau", title="Plateau", status="approved", assets=doc.assets)
    pawn = content.assets[0]
    content.assets[0] = dataclasses.replace(pawn, spec={**pawn.spec, "size": "128x32"})
    content.assets.append(Asset("Police.", sources=["PRD-03"], spec={"type": "font", "format": "ttf"}))
    p.write(content)
    assert p.asset("ART-01").spec["size"] == (128, 32) and p.asset("ART-03").spec["type"] == "font"


def test_update_keeps_what_is_not_given():
    p = with_assets()
    (doc,) = p.asset_docs
    before = p.asset("ART-01")
    assert doc.update({"ART-01": {"status": "obsolete"}}) == ["ART-01"]
    assert p.asset("ART-01") == dataclasses.replace(before, status="obsolete")
    assert doc.update([DICE]) == ["ART-03"] and doc.status == "draft"


def test_wrong_elements_are_refused():
    p = with_direction()
    for change in ({"sources": []}, {"sources": ["ART-01"]}, {"spec": {"type": "image"}},
                   {"spec": {"type": "image", "format": "png", "taille": 3}}, {"spec": None}):
        with pytest.raises(ValueError):
            p.write_asset_doc("pions", [{**PAWN, **change}])
    assert p.asset_docs == []


def test_an_asset_never_disappears_but_can_move():
    p = with_assets()
    with pytest.raises(WorkflowError, match="ART-02"):
        p.write_asset_doc("plateau", {"ART-01": PAWN})
    p.write_asset_doc("sons", {"ART-02": DICE})
    p.write_asset_doc("plateau", {"ART-01": PAWN})
    assert [a.id for a in p.assets] == ["ART-01", "ART-02"] and p.next_id("ART") == "ART-03"


def test_inventory_needs_approved_documents():
    p = with_docs()
    with pytest.raises(WorkflowError, match="direction"):
        p.write_asset_doc("pions", [PAWN])
    p.write_art_direction(DIRECTION).approve()
    doc = p.write_asset_doc("pions", [PAWN])
    p.functional_docs[0].update({"PROP-04": "Le loyer triple."})
    with pytest.raises(WorkflowError, match="proprietes.md"):
        doc.approve()
    p.functional_docs[0].approve()
    p.write_art_direction(DIRECTION)
    with pytest.raises(WorkflowError, match="direction.md"):
        doc.approve()
    p.art_direction.approve()
    doc.approve()
    replace(doc.path, "PRD-04", "PRD-44")
    with pytest.raises(UnknownIdentifierError, match="PRD-44"):
        doc.approve()


def test_changed_sources_outdate_the_inventory():
    p = with_assets()
    (doc,) = p.asset_docs
    p.write_functional_doc("proprietes", "PROP", PROPRIETES.replace("double", "triple")).approve()
    assert not doc.is_approved
    doc.approve()
    p.prd.update({"PRD-03": "Autre chose."})  # not cited directly
    assert doc.is_approved
    p.prd.update({"PRD-04": "Autre chose."})
    assert not doc.is_approved


def test_malformed_inventory():
    p = with_assets()
    replace(p.asset_docs[0].path, "- size: 64x16", "- size: grand")
    with pytest.raises(DocumentFormatError):
        p.assets
    assert p.next_id("ART") == "ART-03"
