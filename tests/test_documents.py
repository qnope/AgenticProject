"""The classes that hold the documents: Markdown, writing in a project, approval."""
import random
from dataclasses import replace

import pytest
from art import DICE, DIRECTION, PAWN, with_assets, with_direction, write_direction
from chain import PRD, PROPRIETES, add, change, with_docs, with_prd, write_functional, write_prd
from chain import replace as edit
from chain import write_technical

from agentic_project import (
    ArtDirectionDoc,
    AssetDoc,
    DocumentFormatError,
    Element,
    FunctionalDoc,
    PrdDoc,
    TechnicalDoc,
    UnknownIdentifierError,
    WorkflowError,
    create_or_get_project,
)


def prd(**changes):
    values = dict(
        title="Monopoly",
        problem="On s'ennuie le dimanche.",
        users={"Joueur": "Joue une partie.", "Banquier": ["Tient la caisse", "Vend les cases"]},
        needs={
            "Propriétés": {"PRD-01": "Un joueur peut acheter une case libre.", "PRD-02": "Un joueur paie un loyer."},
            "Prison": {"PRD-03": "Un joueur peut aller en prison."},
        },
        out_of_scope=["Jeu en ligne"],
        constraints=["Navigateur", "En français"],
        success_criteria=["Une partie se joue jusqu'au bout"],
    )
    return PrdDoc(**{**values, **changes})


def functional(**changes):
    values = dict(
        domain="proprietes", prefix="PROP", title="Propriétés", context="Acheter et louer.",
        journey=["Le joueur arrive sur une case", "Il achète ou il paie"],
        rules=[
            Element("On n'achète qu'une case libre.", "PROP-01", sources=["PRD-01"]),
            Element("Le loyer double.", "PROP-02", sources=["PRD-02"]),
        ],
        error_cases=["Le joueur n'a pas assez d'argent"], out_of_scope=["Les enchères"],
    )
    return FunctionalDoc(**{**values, **changes})


def technical(**changes):
    values = dict(
        title="Technique", stack=["Python 3.12", "SQLite"], data_model={"Case": ["nom", "prix"]},
        api={"acheter(case)": "Renvoie le nouveau solde."}, structure="src/ et tests/",
        conventions=["snake_case"], tests="`pytest`", decisions={"SQLite": "Un seul fichier suffit."},
    )
    return TechnicalDoc(**{**values, **changes})


def project():
    p = create_or_get_project("monopoly")
    for doc in (prd(), functional(), technical()):
        p.write(doc).approve()
    return p


# -- Markdown --------------------------------------------------------------------
def test_prd_markdown():
    assert prd().to_markdown() == (
        "---\nstatus: draft\n---\n# Monopoly\n\n## Problème\n\nOn s'ennuie le dimanche.\n\n"
        "## Utilisateurs\n\n### Joueur\n\nJoue une partie.\n\n### Banquier\n\n- Tient la caisse\n- Vend les cases\n\n"
        "## Besoins\n\n### Propriétés\n\n- **PRD-01** [active]: Un joueur peut acheter une case libre.\n"
        "- **PRD-02** [active]: Un joueur paie un loyer.\n\n"
        "### Prison\n\n- **PRD-03** [active]: Un joueur peut aller en prison.\n\n"
        "## Hors périmètre\n\n- Jeu en ligne\n\n## Contraintes\n\n- Navigateur\n- En français\n\n"
        "## Critères de succès\n\n- Une partie se joue jusqu'au bout\n"
    )


@pytest.mark.parametrize(
    "doc",
    [
        prd(), prd(art_direction={"Ambiance": "Bois"}), functional(), functional(context=None, other={"Notes": "x"}),
        technical(), technical(api=None), ArtDirectionDoc(title="D", mood="Bois.", forbidden=["Texte"]),
        AssetDoc(title="Pions", assets={"ART-01": PAWN, "ART-02": DICE}),
    ],
)
def test_round_trip(doc):
    text = doc.to_markdown()
    read = type(doc).from_markdown(text)
    assert read == doc and read.to_markdown() == text


def test_reading_a_file_written_by_hand():
    read = PrdDoc.from_markdown(
        "---\nstatus: draft\n---\n# Monopoly\nVersion courte.\n## problème\nEnnui.\n## Utilisateurs\n- Joueur\n"
        "## Besoins\n- **PRD-01** [active]: Sans domaine.\n### Prison\n- **PRD-02** [obsolete]: Sortir.\n"
        "## Critères de succès\n1. Un\n2. Deux\n## Glossaire\n- Case\n"
    )
    assert (read.title, read.problem, read.users) == ("Monopoly", "Ennui.", ["Joueur"])
    assert read.needs == [
        Element("Sans domaine.", "PRD-01"), Element("Sortir.", "PRD-02", "obsolete", group="Prison"),
    ]
    assert (read.constraints, read.success_criteria) == (None, "1. Un\n2. Deux")
    assert read.other == {"": "Version courte.", "Glossaire": ["Case"]}
    again = PrdDoc.from_markdown(read.to_markdown())
    assert again == read and "## Contraintes" not in read.to_markdown()


def test_text_around_the_elements_is_kept_above_them():
    text = functional().to_markdown().replace(
        "## Règles métier\n", "## Règles métier\n\nÀ lire avant tout.\n\n### Achat\n"
    ).replace("- **PROP-02**", "### Loyers\n\n- **PROP-02**").replace("double.\n", "double.\n\nNote.\n")
    read = FunctionalDoc.from_markdown(text)
    assert read.other == {"Règles métier": {"": "À lire avant tout.", "Loyers": "Note."}}
    assert [r.group for r in read.rules] == ["Achat", "Loyers"]
    assert read.to_markdown().split("## Règles métier")[1].startswith(
        "\n\nÀ lire avant tout.\n\n### Achat\n\n- **PROP-01** [active] (PRD-01): On n'achète qu'une case libre."
        "\n\n### Loyers\n\nNote.\n\n- **PROP-02** [active] (PRD-02): Le loyer double.\n\n## Cas"
    )
    assert FunctionalDoc.from_markdown(read.to_markdown()) == read


def test_malformed_text():
    with pytest.raises(DocumentFormatError, match="x.md:1.*unknown-status"):
        PrdDoc.from_markdown(prd().to_markdown().replace("status: draft", "status: ok"), "x.md")
    with pytest.raises(DocumentFormatError, match="PRD-01"):
        PrdDoc.from_markdown(prd().to_markdown().replace("**PRD-01** [active]", "**PRD-01**"))


@pytest.mark.parametrize(
    "doc, message",
    [
        (prd(problem="a\n\n## Caché\n\nb"), "adds, hides or changes"),
        (prd(problem="- **PRD-09** [active]: caché"), "adds, hides or changes"),
        (prd(needs=[Element("x\n- **PRD-09** [active]: caché", "PRD-01")]), "indented"),
        (prd(needs=[Element("", "PRD-01")]), "no text"),
        (prd(needs=[Element("x", "PRD-01", "actif")]), "unknown status 'actif'"),
        (prd(needs=[Element("x", "PRD-01", sources=["PRD-02"])]), "a need has no sources"),
        (prd(needs=[Element("x", "PROP-01")]), "cannot be defined here"),
        (prd(needs=[Element("x")]), "no identifier yet"),
        (prd(needs={"A\nB": {"PRD-01": "x"}}), "one non-empty line"),
        (technical(stack="```\nouvert"), "adds, hides or changes"),
        (functional(prefix="prop"), "prefix"),
    ],
)
def test_texts_that_would_break_the_document(doc, message):
    with pytest.raises(ValueError, match=message):
        doc.to_markdown()


@pytest.mark.parametrize("needs", [None, 3, "x", [None], [["x"]], {"PRD-01": 3}, {"PRD-01": ["x"]}])
def test_wrong_types_of_elements(needs):
    with pytest.raises(TypeError):
        prd(needs=needs)


def test_whatever_is_accepted_is_read_back():
    """Texts made of Markdown fragments are either refused or read back unchanged."""
    pick = random.Random(1)
    parts = ["mot", "é", "**PRD-02**", "\n", "\n\n", "  ", "- ", "# T", "```", "~~~", "[active]:", ":",
             "- **PRD-05** [active]: x", "---", "\r\n", "\t", "`", "(PRD-01)", "\u2028", "<!--"]
    accepted = 0
    for _ in range(300):
        texts = {f"PRD-{n:02d}": "".join(pick.choices(parts, k=pick.randint(1, 6))) for n in (1, 2, 3)}
        try:
            read = PrdDoc.from_markdown(prd(needs=texts).to_markdown())
        except ValueError:
            continue
        accepted += 1
        assert {n.id: n.text.split() for n in read.needs} == {k: v.split() for k, v in texts.items()}
    assert accepted > 50


# -- writing -----------------------------------------------------------------------
def test_writing_a_document(root):
    p = create_or_get_project("monopoly")
    assert p.prd is None and p.needs == []
    before = (root / "monopoly" / "project.json").read_bytes()
    doc = prd()
    assert p.write(doc) is doc and doc == p.prd
    assert doc.path == root / "monopoly" / "prd.md" and doc.path.read_text("utf-8") == prd().to_markdown()
    assert (doc.file, doc.status, doc.is_approved) == ("prd.md", "draft", False)
    assert [(n.id, n.group, n.file, n.line) for n in p.needs] == [
        ("PRD-01", "Propriétés", "prd.md", 25), ("PRD-02", "Propriétés", "prd.md", 26), ("PRD-03", "Prison", "prd.md", 30),
    ]
    assert (root / "monopoly" / "project.json").read_bytes() == before


def test_reading_changing_and_writing_back():
    p = project()
    doc = p.prd
    assert doc.is_approved and doc.to_markdown().split("---\n")[2] == doc.body
    doc.constraints.append("Hors ligne")
    doc.element("PRD-01").text = "Un joueur achète."
    doc.needs.append(Element("Un joueur sort en payant.", group="Prison"))
    p.write(doc)
    assert (doc.status, doc.is_approved, doc.recorded) == ("draft", False, {})
    assert p.prd.constraints[-1] == "Hors ligne" and p.prd.element("PRD-01").text == "Un joueur achète."
    assert [n.id for n in p.needs] == ["PRD-01", "PRD-02", "PRD-03", "PRD-04"]
    with pytest.raises(UnknownIdentifierError, match="PRD-09.*prd.md"):
        doc.element("PRD-09")


def test_default_titles():
    p = with_prd()
    p.write(replace(p.prd, title=None)).approve()
    empty = dict(context="", journey=[], rules=[], error_cases=[], out_of_scope=[])
    assert p.prd.title == "Monopoly"
    assert p.write(TechnicalDoc(name="modele-de-donnees")).title == "Modele de donnees"
    assert p.write(FunctionalDoc(domain="prison", prefix="PRI", **empty)).title == "Prison"
    assert p.write(FunctionalDoc(domain="prison", prefix="PRI", name="sortie", **empty)).title == "Sortie"


def test_new_elements_are_numbered():
    p = create_or_get_project("monopoly")
    p.write(prd(needs={"A": ["un", "deux"], "B": {"PRD-02": "explicite"}})).approve()
    assert [(n.id, n.group) for n in p.needs] == [("PRD-03", "A"), ("PRD-04", "A"), ("PRD-02", "B")]
    p.write(functional(rules=[Element("x", sources=["PRD-02"])] * 2))
    auctions = p.write(functional(name="encheres", rules=[Element("x", sources=["PRD-02"])]))
    assert [r.id for r in auctions.rules] == ["PROP-03"]


def test_next_id_counts_obsolete_malformed_and_cited_identifiers():
    p = with_prd()
    assert (p.next_id("PRD"), p.next_id("PROP"), p.next_id("PROP-S")) == ("PRD-05", "PROP-01", "PROP-S01")
    (p.path / "fonctionnel").mkdir()
    (p.path / "fonctionnel" / "x.md").write_text("- **PROP-07** [obsolete] (PRD-12): x\n- **PROP-08**: y\n")
    assert (p.next_id("PRD"), p.next_id("PROP")) == ("PRD-13", "PROP-09")
    with pytest.raises(ValueError):
        p.next_id("prop")


def test_rewriting_cannot_drop_an_element():
    p = with_docs()
    doc = p.prd
    doc.needs.pop()
    with pytest.raises(WorkflowError, match="PRD-04"):
        p.write(doc)
    functional = p.functional_docs[0]
    functional.rules = []
    with pytest.raises(WorkflowError, match="PROP-01, PROP-04"):
        p.write(functional)
    assert p.prd.is_approved and p.functional_docs[0].is_approved
    with pytest.raises(ValueError, match="given twice"):
        p.write(replace(p.prd, needs=[*p.prd.needs, p.prd.needs[0]]))
    # Moving the rules to another file of the domain is fine.
    write_functional(p, "proprietes", "PROP", PROPRIETES, name="tout")
    p.write(functional)
    assert [(r.id, r.file) for r in p.rules] == [
        ("PROP-01", "fonctionnel/proprietes/tout.md"), ("PROP-04", "fonctionnel/proprietes/tout.md"),
    ]


def test_split_documents_keep_their_place(root):
    p = project()
    p.write(functional(name="encheres", rules=[]))
    p.write(functional(name="index", rules=[]))
    p.write(TechnicalDoc(name="stack", stack=["Python"]))
    (p.path / "fonctionnel" / "index.md").write_text("généré, ignoré")
    documents = [*p.functional_docs, *p.technical_docs]
    assert [(d.file, d.name) for d in documents] == [
        ("fonctionnel/proprietes/encheres.md", "encheres"), ("fonctionnel/proprietes/index.md", "index"),
        ("fonctionnel/proprietes.md", None), ("technique/stack.md", "stack"), ("technique/technique.md", "technique"),
    ]
    for doc in documents:
        before = doc.body, doc.path
        p.write(doc)
        assert (doc.body, doc.path) == before
    moved = p.path / "fonctionnel" / "x" / "ailleurs.md"
    moved.parent.mkdir()
    p.functional_docs[0].path.rename(moved)
    assert p.write(p.functional_docs[-1]).path == moved


@pytest.mark.parametrize(
    "doc, error, message",
    [
        (functional(domain="prison"), ValueError, "one prefix"),
        (functional(prefix="PRI", name="achat"), ValueError, "one prefix"),
        (functional(rules=[Element("x", sources=["PRD-99"])], name="a"), UnknownIdentifierError, "PRD-99"),
        (functional(rules=[Element("x", sources=["PROP-01"])], name="a"), UnknownIdentifierError, "PROP-01"),
        (functional(rules=["x"], name="a"), ValueError, "PROP-03 needs `sources`"),
        ({"problem": "x"}, TypeError, "dict"),
    ],
)
def test_write_refuses(doc, error, message):
    p = project()
    with pytest.raises(error, match=message):
        p.write(doc)
    assert len(p.functional_docs) == len(p.technical_docs) == 1


@pytest.mark.parametrize("prefix", ["PRD", "TECH", "ART", "prop", "PROP-S", "", "1A", None])
def test_invalid_or_reserved_prefix_rejected(prefix):
    with pytest.raises(ValueError):
        with_prd().write(functional(prefix=prefix, rules=[]))


@pytest.mark.parametrize(
    "domain", ["", ".", "..", "../x", "a/b", "a\\b", "/etc", "a\0", ".x", "a.md", "x\n", None,
               "index", "Index", "archive", "technique", "artistique"],
)
def test_domain_names_that_escape_or_collide_rejected(root, domain):
    p = with_prd()
    with pytest.raises(ValueError):
        p.write(functional(domain=domain, rules=[]))
    assert p.functional_docs == [] and sorted(x.name for x in root.iterdir()) == ["monopoly"]


@pytest.mark.parametrize("name", ["", "..", "../x", "a/b", "..md", ".md", "index", "INDEX.md", "a b", None])
def test_document_names_that_escape_or_collide_rejected(name):
    p = with_prd()
    with pytest.raises(ValueError):
        p.write(TechnicalDoc(name=name))
    if name not in (None, "index", "INDEX.md"):
        with pytest.raises(ValueError):
            p.write(functional(name=name, rules=[]))


# -- approval ------------------------------------------------------------------------
@pytest.mark.parametrize("body", ["", "# T\r\nx", "\n\n# T  \n\ttab\u2028é\n\n", PRD])
def test_approval_keeps_the_body_byte_for_byte(root, body):
    doc = write_prd(create_or_get_project("monopoly"), body)
    assert not doc.is_approved
    doc.approve()
    assert doc.body == body and doc.status == "approved" and doc.is_approved
    assert (root / "monopoly" / "prd.md").read_bytes().endswith(b"---\n" + body.encode())


def test_an_outdated_or_changed_object_cannot_be_approved():
    p = project()
    doc = p.prd
    change(p, "PRD-01", text="Autre chose.")
    with pytest.raises(WorkflowError, match="prd.md is not what this object holds"):
        doc.approve()
    doc = p.prd
    doc.needs.append(Element("Non enregistré."))
    with pytest.raises(WorkflowError, match="prd.md is not what this object holds"):
        doc.approve()
    with pytest.raises(WorkflowError, match="not in a project"):
        prd().approve()


def test_malformed_files():
    p = create_or_get_project("monopoly")
    path = p.path / "prd.md"
    path.write_text("---\nstatus: draft\n---\n# T\n- **PRD-01** [oops]: x\n- **PRD-02**: y\n")
    for read in (lambda: p.prd, lambda: p.needs, lambda: p.write(prd())):
        with pytest.raises(DocumentFormatError) as e:
            read()
        assert [(q.file, q.line, q.id) for q in e.value.problems] == [("prd.md", 5, "PRD-01"), ("prd.md", 6, "PRD-02")]
    path.write_bytes(b"---\nstatus: draft\n---\n\xe9\n")
    with pytest.raises(DocumentFormatError, match="prd.md:4.*UTF-8"):
        p.needs
    doc = write_prd(p, "- **PRD-01** [active]: x\n- **PRD-01** [active]: x\n- **PRD-02** [active]: y\n")
    with pytest.raises(DocumentFormatError, match="duplicate-id"):
        doc.approve()


def test_documents_need_an_approved_prd():
    p = create_or_get_project("monopoly")
    others = (functional(rules=[]), technical())
    for doc in others:
        with pytest.raises(WorkflowError, match="needs a PRD"):
            p.write(doc)
    p.write(prd())
    for doc in others:
        with pytest.raises(WorkflowError, match="prd.md"):
            p.write(doc)
    p.prd.approve()
    for doc in others:
        p.write(doc)
    edit(p.prd.path, "case libre", "case")
    assert p.prd.status == "approved" and not p.prd.is_approved
    for doc in others:
        with pytest.raises(WorkflowError, match="prd.md"):
            doc.approve()


def test_status_approved_written_by_hand_is_not_an_approval():
    p = create_or_get_project("monopoly")
    write_prd(p, PRD)
    edit(p.path / "prd.md", "status: draft", "status: approved")
    assert not p.prd.is_approved
    p.prd.approve()
    assert p.prd.is_approved


def test_changed_need_calls_for_a_new_approval():
    p = with_docs()
    doc = p.functional_docs[0]
    write_prd(p, PRD.replace("case libre", "case libre ou hypothéquée")).approve()
    assert doc.status == "approved" and not doc.is_approved
    doc.approve()
    assert doc.is_approved
    write_prd(p, p.prd.body.replace("# Monopoly", "# Autre titre")).approve()
    assert doc.is_approved


def test_approval_refuses_unknown_needs():
    doc = write_functional(with_prd(), "a", "AA", "- **AA-01** [active] (PRD-99): x\n")
    with pytest.raises(UnknownIdentifierError, match="PRD-99"):
        doc.approve()


def test_moving_a_document_breaks_nothing(root):
    p = with_docs()
    rules = p.rules
    (root / "monopoly" / "fonctionnel" / "x").mkdir()
    p.functional_docs[0].path.rename(root / "monopoly" / "fonctionnel" / "x" / "y.md")
    assert p.rules == rules and p.functional_docs[0].is_approved


# -- art direction ---------------------------------------------------------------------
def test_direction():
    p = with_docs()
    assert p.art_direction is None and not (p.path / "artistique").exists()
    doc = p.write(ArtDirectionDoc(mood="Bois.", forbidden=["Texte"], other={"Sources": "..."}))
    doc.approve()
    assert doc.path == p.path / "artistique" / "direction.md" and p.art_direction == doc
    assert doc.title == "Direction artistique" and doc.is_approved
    edit(p.prd.path, "case libre", "case")
    for call in (doc.approve, lambda: p.write(doc)):
        with pytest.raises(WorkflowError, match="prd.md"):
            call()


def test_references_are_part_of_the_approval():
    p = with_direction()
    folder = p.path / "artistique" / "references"
    folder.mkdir()
    direction = p.art_direction
    (folder / ".DS_Store").write_bytes(b"x")
    assert direction.is_approved
    image = folder / "plateau été.png"
    for touch in (lambda: image.write_bytes(b"1"), lambda: image.write_bytes(b"2"), image.unlink):
        touch()
        assert not direction.is_approved
        with pytest.raises(WorkflowError):
            p.write(AssetDoc(assets=[PAWN]))
        direction.approve()
        assert direction.is_approved


# -- inventories -----------------------------------------------------------------------
def test_inventory():
    p = with_assets()
    (doc,) = p.asset_docs
    assert doc.path == p.path / "artistique" / "inventaire" / "plateau.md" and doc.is_approved
    assert [a.id for a in p.assets] == ["ART-01", "ART-02"] and doc.title == "Plateau"
    pawn = doc.element("ART-01")
    assert pawn.sources == ["PROP-01", "PRD-04"] and pawn.text == "Pion du joueur, vu de dessus."
    assert pawn.spec == {"type": "image", "format": "png", "size": (64, 16), "grid": (4, 1), "alpha": True,
                         "variants": ("rouge", "bleu")}
    pawn.spec["size"] = "128x32"
    doc.assets.append(Element("Police.", sources=["PRD-03"], spec={"type": "font", "format": "ttf"}))
    p.write(doc)
    assert p.assets[0].spec["size"] == (128, 32) and p.assets[2].id == "ART-03"
    edit(doc.path, "size: 128x32", "size: grand")
    with pytest.raises(DocumentFormatError):
        p.assets
    assert p.next_id("ART") == "ART-04"


def test_wrong_assets_are_refused():
    p = with_direction()
    for wrong in ({"sources": []}, {"sources": ["ART-01"]}, {"spec": {"type": "image"}}, {"spec": {}},
                  {"spec": {"type": "image", "format": "png", "taille": 3}}):
        with pytest.raises((ValueError, UnknownIdentifierError)):
            p.write(AssetDoc(assets=[{**PAWN, **wrong}]))
    assert p.asset_docs == []


def test_inventory_needs_approved_documents():
    p = with_docs()
    with pytest.raises(WorkflowError, match="needs an art direction"):
        p.write(AssetDoc(name="pions", assets=[PAWN]))
    write_direction(p, DIRECTION).approve()
    doc = p.write(AssetDoc(name="pions", assets=[PAWN]))
    p.write(p.functional_docs[0])
    with pytest.raises(WorkflowError, match="proprietes.md"):
        doc.approve()
    p.functional_docs[0].approve()
    write_direction(p, DIRECTION)
    with pytest.raises(WorkflowError, match="direction.md"):
        doc.approve()
    p.art_direction.approve()
    doc.approve()


def test_changed_sources_outdate_the_inventory():
    p = with_assets()
    (doc,) = p.asset_docs
    change(p, "PROP-04", text="Le loyer triple.")
    assert not doc.is_approved
    doc.approve()
    change(p, "PRD-03", text="Autre chose.")  # not cited directly
    assert doc.is_approved
    change(p, "PRD-04", text="Autre chose.")
    assert not doc.is_approved


def test_adding_with_the_lock():
    p = with_docs()
    assert add(p, FunctionalDoc, Element("x", sources=["PRD-03"])) == ["PROP-05"]
    assert write_technical(p, "stack", "# S\n") in p.technical_docs
