"""Documents written from lists and dictionaries."""
import random

import pytest
from chain import PRD, with_docs, with_prd

from agentic_project import DocumentFormatError, WorkflowError, create_or_get_project, markdown

NEEDS = {"PRD-03": "Un joueur peut acheter une case.", "PRD-04": "Un joueur paie un loyer."}
RULES = {
    "PROP-01": {"text": "On ne peut acheter qu'une case libre.", "sources": ["PRD-03"]},
    "PROP-04": {"text": "Le loyer double.", "sources": ["PRD-04", "PRD-03"]},
}


def elements(items):
    return [(i.id, i.status, i.text, *([i.sources] if hasattr(i, "sources") else [])) for i in items]


# -- PRD -----------------------------------------------------------------------
def test_prd_from_a_dictionary():
    p = create_or_get_project("monopoly")
    doc = p.write_prd(NEEDS)
    assert doc.body == (
        "# Monopoly\n\n## Besoins\n\n"
        "- **PRD-03** [active]: Un joueur peut acheter une case.\n"
        "- **PRD-04** [active]: Un joueur paie un loyer.\n"
    )
    doc.approve()
    assert p.check("prd") == []


def test_prd_from_a_list_is_numbered():
    p = create_or_get_project("monopoly")
    p.write_prd(["Acheter.", {"text": "Aller en prison.", "status": "obsolete"}])
    assert elements(p.needs) == [("PRD-01", "active", "Acheter."), ("PRD-02", "obsolete", "Aller en prison.")]


def test_order_is_the_insertion_order():
    p = create_or_get_project("monopoly")
    p.write_prd({"PRD-10": "dix", "PRD-02": "deux", "PRD-07": "sept"})
    assert [n.id for n in p.needs] == ["PRD-10", "PRD-02", "PRD-07"]


def test_complete_prd():
    p = create_or_get_project("monopoly")
    p.write_prd(
        {"Propriétés": NEEDS, "Prison": ["Aller en prison."]},
        title="Le Monopoly",
        sections={
            "Problème": "On s'ennuie.\n\nSouvent.",
            "Utilisateurs": ["Enfants", "Parents\net amis"],
            "Hors périmètre": {"Réseau": "Pas de jeu en ligne.", "Argent": ["Réel"]},
        },
    )
    assert p.prd.title == "Le Monopoly"
    assert p.prd.body == (
        "# Le Monopoly\n\n## Problème\n\nOn s'ennuie.\n\nSouvent.\n\n"
        "## Utilisateurs\n\n- Enfants\n- Parents\n  et amis\n\n"
        "## Besoins\n\n### Propriétés\n\n"
        "- **PRD-03** [active]: Un joueur peut acheter une case.\n"
        "- **PRD-04** [active]: Un joueur paie un loyer.\n\n"
        "### Prison\n\n- **PRD-05** [active]: Aller en prison.\n\n"
        "## Hors périmètre\n\n### Réseau\n\nPas de jeu en ligne.\n\n### Argent\n\n- Réel\n"
    )


def test_numbering_avoids_identifiers_given_further_on():
    p = create_or_get_project("monopoly")
    p.write_prd({"A": ["un", "deux"], "B": {"PRD-02": "explicite"}})
    assert [n.id for n in p.needs] == ["PRD-03", "PRD-04", "PRD-02"]


def test_markdown_text_is_still_accepted():
    p = create_or_get_project("monopoly")
    assert p.write_prd(PRD).body == PRD
    for extra in ({"title": "T"}, {"sections": {}}):
        with pytest.raises(ValueError, match="cannot be added to a text"):
            p.write_prd(PRD, **extra)


# -- functional and technical documents ----------------------------------------
def test_functional_document():
    p = with_prd()
    sections = {"Contexte": "Le plateau.", "Cas d'erreur et cas limites": ["Banque vide"]}
    doc = p.write_functional_doc("proprietes", "PROP", RULES, title="Propriétés", sections=sections)
    assert doc.body == (
        "# Propriétés\n\n## Contexte\n\nLe plateau.\n\n## Règles métier\n\n"
        "- **PROP-01** [active] (PRD-03): On ne peut acheter qu'une case libre.\n"
        "- **PROP-04** [active] (PRD-04, PRD-03): Le loyer double.\n\n"
        "## Cas d'erreur et cas limites\n\n- Banque vide\n"
    )
    doc.approve()


def test_new_rules_need_sources():
    p = with_prd()
    for rules in (["Une règle."], {"PROP-01": "Une règle."}, [{"text": "x", "sources": []}],
                  [{"text": "x", "sources": "PRD-03"}]):
        with pytest.raises(ValueError, match="PROP-01 needs `sources`"):
            p.write_functional_doc("proprietes", "PROP", rules)
    assert p.functional_docs == []


def test_what_is_not_given_is_kept_from_the_existing_element():
    p = with_prd()
    p.write_functional_doc("proprietes", "PROP", RULES)
    p.functional_docs[0].update({"PROP-01": {"status": "obsolete"}})
    # Plain texts are enough to rewrite, or to split the domain into several files.
    texts = {r.id: r.text for r in p.rules}
    p.write_functional_doc("proprietes", "PROP", {**texts, "PROP-04": "Le loyer triple."})
    assert elements(p.rules) == [
        ("PROP-01", "obsolete", "On ne peut acheter qu'une case libre.", ("PRD-03",)),
        ("PROP-04", "active", "Le loyer triple.", ("PRD-04", "PRD-03")),
    ]
    moved = p.write_functional_doc("proprietes", "PROP", {"PROP-04": "Le loyer triple."}, name="loyers")
    assert moved.title == "Loyers" and moved.rules[0].sources == ("PRD-04", "PRD-03")


def test_technical_document():
    p = with_prd()
    doc = p.write_technical_doc("modele-de-donnees", {"Tables": ["case", "joueur"], "Base": "SQLite"})
    assert doc.body == "# Modele de donnees\n\n## Tables\n\n- case\n- joueur\n\n## Base\n\nSQLite\n"
    assert p.write_technical_doc("stack", ["Python"], title="Pile").body == "# Pile\n\n- Python\n"
    assert p.write_technical_doc("stack", "libre").body == "libre"


# -- stories -------------------------------------------------------------------
def test_story():
    p = with_docs()
    story = p.create_story(
        "proprietes", "Payer", "En tant que joueur, je paie.", ["PROP-04"],
        criteria=["Le loyer double.", "La banque\nn'est pas débitée."], notes={"Base": "Voir donnees.md"},
    )
    assert story.body == (
        "En tant que joueur, je paie.\n\n## Critères d'acceptation\n\n- [ ] Le loyer double.\n"
        "- [ ] La banque\n  n'est pas débitée.\n\n## Notes techniques\n\n### Base\n\nVoir donnees.md\n"
    )
    assert p.create_story("proprietes", "x", "texte brut", ["PROP-04"]).body == "texte brut"
    assert p.create_story("proprietes", "x", {"Récit": "Je paie."}, ["PROP-04"]).body == "## Récit\n\nJe paie.\n"
    with pytest.raises(TypeError, match="criteria"):
        p.create_story("proprietes", "x", "", ["PROP-04"], criteria="un seul")
    assert len(p.stories) == 3


# -- update ----------------------------------------------------------------------
def test_update_touches_only_the_given_elements():
    p = with_docs(rules=(
        "# Libre\r\n\nIntro  \n- **PROP-01** [active] (PRD-03): un\n    suite\n\n* note\n"
        "### Loyers\n- **PROP-04** [obsolete] (PRD-04): quatre\n\nFin sans saut de ligne"
    ))
    doc = p.functional_docs[0]
    assert doc.update({"PROP-01": "UN\nsur deux lignes"}) == ["PROP-01"]
    assert doc.body == (
        "# Libre\r\n\nIntro  \n- **PROP-01** [active] (PRD-03): UN\n  sur deux lignes\n\n* note\n"
        "### Loyers\n- **PROP-04** [obsolete] (PRD-04): quatre\n\nFin sans saut de ligne"
    )
    assert doc.status == "draft" and "approved_" not in doc.path.read_text("utf-8")
    added = doc.update([{"text": "cinq", "sources": ["PRD-03"]}, {"text": "six", "sources": ["PRD-04"]}])
    assert added == ["PROP-05", "PROP-06"]
    assert doc.body.endswith(
        ": quatre\n- **PROP-05** [active] (PRD-03): cinq\n- **PROP-06** [active] (PRD-04): six\n\nFin sans saut de ligne"
    )
    doc.update({"PROP-04": {"status": "active"}, "PROP-06": {"sources": ["PRD-03"]}})
    assert elements(doc.rules)[1:] == [
        ("PROP-04", "active", "quatre", ("PRD-04",)), ("PROP-05", "active", "cinq", ("PRD-03",)),
        ("PROP-06", "active", "six", ("PRD-03",)),
    ]


@pytest.mark.parametrize(
    "body, expected",
    [
        ("# T\n\n## Besoins\n\n## Suite\n", "# T\n\n## Besoins\n\n- **PRD-01** [active]: a\n\n## Suite\n"),
        ("# T\n", "# T\n\n## Besoins\n\n- **PRD-01** [active]: a\n"),
        ("", "## Besoins\n\n- **PRD-01** [active]: a\n"),
    ],
)
def test_update_adds_the_first_elements_under_their_heading(body, expected):
    doc = create_or_get_project("monopoly").write_prd(body)
    doc.update(["a"])
    assert doc.body == expected


def test_update_limits():
    p = with_docs()
    prd, doc = p.prd, p.functional_docs[0]
    before = prd.path.read_bytes()
    assert prd.update({}) == prd.update([]) == []
    with pytest.raises(ValueError, match="'Groupe' is not a need identifier"):
        prd.update({"Groupe": ["x"]})
    assert prd.path.read_bytes() == before and prd.is_approved
    other = p.write_functional_doc("proprietes", "PROP", "# Vide\n", name="vide")
    with pytest.raises(ValueError, match="PROP-01 is in fonctionnel/proprietes.md"):
        other.update({"PROP-01": "x"})
    assert not hasattr(p.technical_docs[0], "update")
    prd.update(["Nouveau."])
    with pytest.raises(WorkflowError, match="prd.md"):
        doc.update({"PROP-01": "x"})


# -- invalid values ------------------------------------------------------------
@pytest.mark.parametrize(
    "needs, message",
    [
        ({"PRD-1": "x"}, "'PRD-1' is not a need identifier"),
        ({"PROP-01": "x"}, "'PROP-01' is not a need identifier"),
        ({"Achat": "x"}, "'Achat' is not a need identifier"),
        ({3: "x"}, "3 is not a need identifier"),
        ({"PRD-01": ""}, "PRD-01 has no text"),
        ({"PRD-01": {"status": "active"}}, "PRD-01 has no text"),
        ({"PRD-01": {"text": "x", "status": "actif"}}, "unknown status 'actif'"),
        ({"PRD-01": {"text": "x", "sources": ["PRD-02"]}}, "unknown key 'sources'"),
        ({"A": {"PRD-01": "x"}, "B": {"PRD-01": "y"}}, "given twice"),
        ({"A\nB": ["x"]}, "one non-empty line"),
        (["x\n- **PRD-09** [active]: caché"], "indented"),
        (["x\n```\nouvert"], "never closed"),
    ],
)
def test_invalid_needs(needs, message):
    p = create_or_get_project("monopoly")
    with pytest.raises(ValueError, match=message):
        p.write_prd(needs)
    assert p.prd is None


@pytest.mark.parametrize("needs", [None, 3, b"x", [None], [["x"]], {"PRD-01": 3}, {"PRD-01": ["x"]}])
def test_invalid_types(needs):
    with pytest.raises(TypeError):
        create_or_get_project("monopoly").write_prd(needs)


@pytest.mark.parametrize(
    "sections, error",
    [
        ({"Problème": "- **PRD-09** [active]: caché"}, ValueError),
        ({"Problème": "```\nouvert"}, DocumentFormatError),
        ({"Besoins": "x"}, ValueError),
        ({"Problème": None}, TypeError),
        ({"Problème": [["x"]]}, TypeError),
        (["Problème"], TypeError),
    ],
)
def test_invalid_sections(sections, error):
    p = create_or_get_project("monopoly")
    with pytest.raises(error):
        p.write_prd(NEEDS, sections=sections)
    assert p.prd is None


def test_wrong_source():
    with pytest.raises(ValueError, match="'PROP-02' is not a need identifier"):
        with_prd().write_functional_doc("proprietes", "PROP", [{"text": "x", "sources": ["PROP-02"]}])


def test_whatever_is_accepted_is_read_back():
    """Texts made of Markdown fragments are either refused or read back unchanged."""
    pick = random.Random(1)
    parts = ["mot", "é", "**PRD-02**", "\n", "\n\n", "  ", "- ", "# T", "```", "~~~", "[active]:", ":",
             "- **PRD-05** [active]: x", "---", "\r\n", "\t", "`", "(PRD-01)", "\u2028", "<!--"]
    p = create_or_get_project("monopoly")
    accepted = 0
    for _ in range(300):
        texts = {f"PRD-{n:02d}": "".join(pick.choices(parts, k=pick.randint(1, 6))) for n in (1, 2, 3)}
        try:
            p.write_prd(texts)
        except ValueError:
            continue
        accepted += 1
        assert {n.id: n.text.split() for n in p.needs} == {k: v.split() for k, v in texts.items()}
        p.prd.approve()
    assert accepted > 50


def test_heading_levels_stop_at_six():
    assert markdown.heading("x", 9) == "###### x"
