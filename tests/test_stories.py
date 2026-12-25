"""Stories: creation, rewriting, required order, life cycle and text for the agent."""
from dataclasses import replace

import pytest
from art import DIRECTION, with_assets, write_direction
from chain import PRD, PROPRIETES, add, change, finish, new_story, with_docs, with_prd
from chain import replace as edit
from chain import write_functional, write_technical

from agentic_project import (
    AssetDoc,
    DocumentFormatError,
    Element,
    StoryDoc,
    UnknownIdentifierError,
    WorkflowError,
)

OBSOLETE = PROPRIETES.replace("PROP-04** [active]", "PROP-04** [obsolete]")


def story(**changes):
    values = dict(
        domain="proprietes", title="Payer : un loyer double",
        sentence="En tant que joueur, je veux payer le bon loyer, pour respecter les règles.",
        criteria=["Le loyer est doublé\nsi le groupe est complet", "Sans argent, le joueur perd"],
        notes=["Table case"], covers=["PROP-04"], touches=["donnees.md"],
    )
    return StoryDoc(**{**values, **changes})


def make(p, covers=("PROP-01",), **fields):
    return new_story(p, "proprietes", "Acheter", "Texte.", covers, **fields)


def asset_story(p, covers=("ART-01",), **fields):
    return new_story(p, "artistique", "Pions", "Dessiner les pions.", covers, kind="asset", **fields)


# -- Markdown ----------------------------------------------------------------------
def test_story_markdown():
    text = story(id="PROP-S12", depends_on=["PROP-S03"]).to_markdown()
    assert text == (
        "---\nid: PROP-S12\ntitle: 'Payer : un loyer double'\nkind: feature\nstatus: todo\n"
        "covers: [PROP-04]\nremoves: []\ndepends_on: [PROP-S03]\ntouches: [donnees.md]\n---\n"
        "En tant que joueur, je veux payer le bon loyer, pour respecter les règles.\n\n"
        "## Critères d'acceptation\n\n- [ ] Le loyer est doublé\n  si le groupe est complet\n"
        "- [ ] Sans argent, le joueur perd\n\n## Notes techniques\n\n- Table case\n"
    )
    read = StoryDoc.from_markdown(text)
    assert read == story(id="PROP-S12", depends_on=["PROP-S03"]) and read.to_markdown() == text
    # Another apostrophe and a criterion already ticked
    by_hand = text.replace("Critères d'acceptation", "Critères d\u2019acceptation").replace("[ ] Sans", "[x] Sans")
    assert StoryDoc.from_markdown(by_hand) == read


@pytest.mark.parametrize("wrong", [{"id": None}, {"id": "PROP-1"}, {"title": " "}, {"title": "a\nb"}, {"kind": "bug"}])
def test_wrong_header(wrong):
    with pytest.raises(DocumentFormatError):
        story(**{"id": "PROP-S01", **wrong}).to_markdown()


# -- creation ------------------------------------------------------------------------
def test_create_a_story(root):
    p = with_docs()
    a = make(p)
    b = p.write(story(covers=["PROP-04", "PROP-04"], depends_on=[a.id], touches=["donnees"]))
    assert b.path == root / "monopoly" / "backlog" / "proprietes" / "PROP-S02.md"
    assert b == story(id="PROP-S02", depends_on=["PROP-S01"]) and b.path.read_text("utf-8") == b.to_markdown()
    assert (b.id, b.status, b.domain, b.last_failure, b.is_done) == ("PROP-S02", "todo", "proprietes", None, False)
    assert p.stories == [a, b] and p.story("PROP-S02") == b and p.available_stories == [a]
    for identifier in ("PROP-S09", "PROP-01", "../x", None):
        with pytest.raises(UnknownIdentifierError):
            p.story(identifier)


@pytest.mark.parametrize(
    "wrong, error",
    [
        ({"covers": []}, ValueError),
        ({"covers": "PROP-01"}, TypeError),
        ({"covers": ["PROP-99"]}, UnknownIdentifierError),
        ({"covers": ["PRD-03"]}, UnknownIdentifierError),
        ({"depends_on": ["PROP-S09"]}, UnknownIdentifierError),
        ({"covers": [], "removes": ["PROP-01"]}, WorkflowError),
        ({"id": "PROP-S42"}, UnknownIdentifierError),
        ({"title": ""}, ValueError),
        ({"criteria": []}, ValueError),
        ({"criteria": [""]}, ValueError),
        ({"sentence": " "}, ValueError),
        ({"sentence": "x\n\n## Autre\n\ny"}, ValueError),
        ({"domain": None}, WorkflowError),
        ({"domain": "inconnu"}, WorkflowError),
    ],
)
def test_wrong_stories_are_refused(root, wrong, error):
    p = with_docs()
    with pytest.raises(error):
        p.write(story(**wrong))
    assert p.stories == [] and not (root / "monopoly" / "backlog").exists()


def test_feature_story_needs_approved_documents():
    p = with_prd()
    functional = write_functional(p, "proprietes", "PROP", PROPRIETES)
    with pytest.raises(WorkflowError, match="needs a technical document"):
        make(p)
    technical = write_technical(p, "donnees", "")
    with pytest.raises(WorkflowError, match="technique/donnees.md, fonctionnel/proprietes.md"):
        make(p)
    functional.approve()
    with pytest.raises(WorkflowError, match="approval: technique/donnees.md$"):
        make(p)
    technical.approve()
    rents = write_functional(p, "proprietes", "PROP", "# Loyers", name="loyers")
    with pytest.raises(WorkflowError, match="loyers.md"):
        make(p)
    rents.approve()
    make(p)
    edit(functional.path, "case libre", "case")
    with pytest.raises(WorkflowError, match="proprietes.md"):
        make(p)


def test_technical_story():
    p = with_prd()
    def create(domain="technique", covers=()): return new_story(p, domain, "Squelette", covers=covers, kind="technical")
    doc = write_technical(p, "stack", "")
    with pytest.raises(WorkflowError, match="stack.md"):
        create()
    doc.approve()
    created = create()
    assert (created.id, created.kind, created.domain, created.covers) == ("TECH-S01", "technical", "technique", [])
    # In a functional domain, a technical story does not wait for its documents, unless it cites them.
    write_functional(p, "proprietes", "PROP", PROPRIETES)
    assert create("proprietes").id == "PROP-S01"
    with pytest.raises(WorkflowError, match="proprietes.md"):
        create(covers=["PROP-01"])


# -- rewriting -------------------------------------------------------------------------
def test_rewriting_a_story():
    p = with_docs()
    s = p.write(story())
    other = make(p, depends_on=[s.id])
    s.title, s.criteria = "Nouveau titre", ["Un seul"]
    p.write(s)
    assert p.story(s.id) == s and s.criteria == ["Un seul"] and len(p.stories) == 2
    for wrong, error in (({"depends_on": [other.id]}, WorkflowError), ({"depends_on": [s.id]}, WorkflowError),
                         ({"covers": ["PROP-99"]}, UnknownIdentifierError)):
        with pytest.raises(error):
            p.write(replace(s, **wrong))
    assert p.story(s.id) == s

    s.start()
    with pytest.raises(WorkflowError, match="in_progress"):
        p.write(s)
    s.fail("raison")
    s.title = "Encore un titre"
    p.write(s)
    assert (s.status, s.last_failure, p.story(s.id).title) == ("failed", "raison", "Encore un titre")
    s.reset()
    finish(s)
    before = s.path.read_bytes()
    with pytest.raises(WorkflowError, match="done"):
        p.write(s)
    assert s.path.read_bytes() == before


def test_story_of_a_rule_that_became_obsolete_can_remove_it():
    p = with_docs()
    s = make(p, ["PROP-04"])
    s.start()
    change(p, "PROP-04", status="obsolete")
    with pytest.raises(WorkflowError, match="only active"):
        s.mark_as_done()
    s.fail("règle supprimée")
    s.covers, s.removes = [], ["PROP-04"]
    p.write(s)
    s.reset()
    finish(s)


# -- life cycle ------------------------------------------------------------------------
def test_life_cycle():
    p = with_docs()
    s = make(p)
    body = s.body
    for action in (s.mark_as_done, s.reset, s.archive, lambda: s.fail("x")):
        with pytest.raises(WorkflowError, match="PROP-S01 is todo"):
            action()
    s.start()
    assert s.status == "in_progress" and p.available_stories == [] and p.story(s.id).status == "in_progress"
    with pytest.raises(WorkflowError):
        s.start()
    reason = "Tests rouges :\n---\n- « a: b »"
    s.fail(reason)
    assert (s.status, s.last_failure, p.story(s.id).last_failure) == ("failed", reason, reason)
    s.reset()
    assert (s.status, s.last_failure) == ("todo", reason) and p.available_stories == [s]
    finish(s)
    assert s.is_done and s.last_failure is None and p.story(s.id).body == body
    before = s.path.read_bytes()
    for action in (s.start, s.mark_as_done, s.reset, lambda: s.fail("x")):
        with pytest.raises(WorkflowError, match="PROP-S01 is done"):
            action()
    assert s.path.read_bytes() == before


def test_the_status_comes_from_the_file():
    p = with_docs()
    s, same = make(p), p.story("PROP-S01")
    s.start()
    assert same.status == "todo"
    with pytest.raises(WorkflowError, match="is in_progress"):
        same.start()
    same.mark_as_done()
    assert p.story(s.id).is_done
    s.title = "Autre"
    with pytest.raises(WorkflowError, match="not what this object holds"):
        s.archive()


def test_dependencies_order_the_stories():
    p = with_docs()
    a = make(p)
    b = make(p, depends_on=[a.id])
    c = make(p, depends_on=[a.id, b.id])
    with pytest.raises(WorkflowError, match="PROP-S01"):
        b.start()
    finish(a)
    a.archive()
    assert p.available_stories == [b]
    finish(b)
    assert p.available_stories == [c]


def test_archive(root):
    p = with_docs()
    s = make(p)
    finish(s)
    before = s.path.read_bytes()
    s.archive()
    s.archive()
    assert s.path == root / "monopoly" / "backlog" / "archive" / "PROP-S01.md"
    assert s.path.read_bytes() == before and s.is_archived and s.is_done and s.domain is None
    assert p.stories == [s] and make(p).id == "PROP-S02"


def test_rule_changed_while_in_progress():
    p = with_docs()
    s = make(p, ["PROP-04"])
    s.start()
    change(p, "PROP-01", text="Sans rapport.")
    change(p, "PROP-04", text="Le loyer triple.")
    with pytest.raises(WorkflowError, match="was started: PROP-04"):
        s.mark_as_done()
    s.fail("règle changée")
    s.reset()
    finish(s)
    other = make(p)
    other.start()
    change(p, "PROP-04", text="Le loyer quadruple.")
    other.mark_as_done()


def test_in_progress_written_by_hand_cannot_be_finished():
    p = with_docs()
    s = make(p)
    edit(s.path, "status: todo", "status: in_progress")
    with pytest.raises(WorkflowError, match="PROP-01"):
        s.mark_as_done()


def test_malformed_story_rejected():
    p = with_docs()
    s = make(p)
    edit(s.path, "covers: [PROP-01]", "covers: PROP-01")
    for read in (lambda: p.stories, lambda: p.available_stories, lambda: p.story(s.id), s.start):
        with pytest.raises(DocumentFormatError, match="PROP-S01.md:1.*covers"):
            read()


def test_renamed_and_copied_story_files():
    p = with_docs()
    s = make(p)
    s.path.rename(s.path.with_name("acheter.md"))
    s.start()
    assert s.path.name == "acheter.md" and p.story(s.id).status == "in_progress"
    s.path.with_name("copie.md").write_bytes(s.path.read_bytes())
    with pytest.raises(DocumentFormatError, match="duplicate-id"):
        p.stories


# -- asset stories, and stories that use assets ------------------------------------------
def test_asset_story():
    p = with_assets()
    s = p.write(StoryDoc(title="Dé", sentence="Faire le son.", criteria=["Court."], kind="asset", covers=["ART-02"]))
    assert (s.id, s.domain) == ("ART-S01", "artistique") and "uses" not in s.path.read_text("utf-8")
    assert s.path == p.path / "backlog" / "artistique" / "ART-S01.md"
    assert p.next_id("ART-S") == "ART-S02" and p.next_id("ART") == "ART-03"
    s.start()
    assert f"started_rules: {{ART-02: {p.assets[1].fingerprint}}}" in s.path.read_text("utf-8")
    change(p, "ART-02", text="Un autre dé.")
    with pytest.raises(WorkflowError, match="ART-02"):
        s.mark_as_done()


def test_uses():
    p = with_assets()
    s = make(p, uses=["ART-01", "ART-01"])
    assert s.uses == ["ART-01"] and "uses: [ART-01]" in s.path.read_text("utf-8")
    s.uses = []
    p.write(s)
    assert "uses" not in s.path.read_text("utf-8")
    assert new_story(p, "technique", "Son", kind="technical", uses=["ART-02"]).uses == ["ART-02"]


def test_wrong_links_are_refused():
    p = with_assets()
    for error, call in (
        (ValueError, lambda: asset_story(p, [])),
        (UnknownIdentifierError, lambda: asset_story(p, ["PROP-01"])),
        (UnknownIdentifierError, lambda: asset_story(p, ["ART-09"])),
        (ValueError, lambda: asset_story(p, removes=["PROP-01"])),
        (ValueError, lambda: asset_story(p, uses=["ART-02"])),
        (ValueError, lambda: make(p, ["ART-01"], kind="asset")),
        (ValueError, lambda: new_story(p, "artistique", "x", covers=["PROP-01"])),
        (UnknownIdentifierError, lambda: make(p, ["ART-01"])),
        (UnknownIdentifierError, lambda: make(p, uses=["PROP-04"])),
        (WorkflowError, lambda: make(p, removes=["ART-01"])),
    ):
        with pytest.raises(error):
            call()
    assert p.stories == []


def test_obsolete_assets():
    p = with_assets()
    s = make(p, uses=["ART-01"])
    change(p, "ART-01", status="obsolete")
    for call in (lambda: asset_story(p), s.start, lambda: make(p, uses=["ART-01"])):
        with pytest.raises(WorkflowError, match="ART-01"):
            call()
    removal = make(p, [], removes=["ART-01"])
    assert "Pion du joueur" in removal.context()
    finish(removal)


def test_asset_story_needs_approved_documents():
    p = with_assets()
    drafts = {
        "direction.md": lambda: write_direction(p, DIRECTION),
        "plateau.md": lambda: p.write(p.asset_docs[0]),
        "donnees.md": lambda: write_technical(p, "donnees", "# D\n"),
    }
    for file, make_draft in drafts.items():
        document = make_draft()
        with pytest.raises(WorkflowError, match=file):
            asset_story(p)
        document.approve()
    asset_story(p)


def test_uses_need_approved_inventories_only():
    p = with_assets()
    direction = write_direction(p, DIRECTION)  # a draft again
    make(p, uses=["ART-01"])
    direction.approve()
    add(p, AssetDoc, Element("Police.", sources=["PRD-03"], spec={"type": "font", "format": "ttf"}))
    with pytest.raises(WorkflowError, match="plateau.md"):
        make(p, uses=["ART-01"])
    make(p)


# -- context -----------------------------------------------------------------------------
def test_context():
    p = with_docs(rules=OBSOLETE + "  suite de la règle\n\nFin.\n")
    write_functional(p, "proprietes", "PROP", "# Contexte commun\n", name="index").approve()
    write_functional(p, "prison", "PRI", "# Prison\n- **PRI-01** [active] (PRD-04): Aller en prison.\n").approve()
    write_functional(p, "partie", "PAR", "# Partie\n").approve()
    s = make(p, touches=["donnees"])
    s.start()
    s.fail("tests rouges")
    text = s.context()
    assert text.startswith("# PROP-S01: Acheter\n") and "- [ ] Oui." in text
    order = [text.index(x) for x in ("tests rouges", "# Contexte commun", "# Propriétés", "Fin.", "PROP-01**", "# Données")]
    assert order == sorted(order)
    for hidden in ("PROP-04", "suite de la règle", "Prison", "# Partie", "status:", "started_rules"):
        assert hidden not in text

    removal = make(p, ["PRI-01"], removes=["PROP-04"]).context()
    assert "Le loyer double si le propriétaire a tout le groupe.\n  suite de la règle" in removal
    assert "Aller en prison." in removal  # rule of another domain


def test_context_of_a_story_without_functional_document():
    p = with_prd(PRD)
    write_technical(p, "stack", "# Stack\n").approve()
    text = new_story(p, "technique", "Squelette", kind="technical").context()
    assert "# Stack" in text and "Functional" not in text


def test_context_of_an_asset_story():
    p = with_assets()
    reference = p.path / "artistique" / "references" / "bois.png"
    reference.parent.mkdir()
    reference.write_bytes(b"x")
    p.art_direction.approve()
    write_technical(p, "stack", "# Stack technique\n").approve()
    s = asset_story(p, touches=["stack"])
    s.start()
    s.fail("Trop sombre.")
    text = s.context()
    for expected in ("# ART-S01: Pions", "- Assets to make: ART-01", "Dessiner les pions.", "Trop sombre.",
                     "Jouet en bois", "  - size: 64x16", "On ne peut acheter", "Un joueur paie un loyer",
                     str(reference), "# Stack technique"):
        assert expected in text
    for hidden in ("Dé qui roule", "Le loyer double", "# Données", "Règles métier"):
        assert hidden not in text


def test_context_of_a_story_using_assets():
    p = with_assets()
    without, text = make(p).context(), make(p, uses=["ART-02"]).context()
    assert "assets/manifeste.json" in text and "  - duration: 0.2-1" in text and "Pion du joueur" not in text
    assert "manifest" not in without and "Le loyer double" in text


def test_projects_without_art_are_unchanged():
    p = with_docs()
    s = make(p)
    assert "uses" not in s.path.read_text("utf-8")
    assert {f.name for f in p.path.iterdir()}.isdisjoint({"artistique", "assets"})
