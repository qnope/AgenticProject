"""The classes holding the contents of the PRD, documents and stories."""
import random
import re
from dataclasses import replace

import pytest
from chain import replace as edit

from agentic_project import (
    CyclicDependencyError,
    DocumentFormatError,
    FunctionalDoc,
    Need,
    PrdDoc,
    Rule,
    StoryDoc,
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
            "Propriétés": [Need("Un joueur peut acheter une case libre."), Need("Un joueur paie un loyer.")],
            "Prison": [Need("Un joueur peut aller en prison.")],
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
        rules=[Rule("On n'achète qu'une case libre.", sources=["PRD-01"]), Rule("Le loyer double.", sources=["PRD-02"])],
        error_cases=["Le joueur n'a pas assez d'argent"], out_of_scope=["Les enchères"],
    )
    return FunctionalDoc(**{**values, **changes})


def technical(**changes):
    values = dict(
        stack=["Python 3.12", "SQLite"], data_model={"Case": ["nom", "prix"]},
        api={"acheter(case)": "Renvoie le nouveau solde."}, structure="src/ et tests/",
        conventions=["snake_case"], tests="`pytest`", decisions={"SQLite": "Un seul fichier suffit."},
    )
    return TechnicalDoc(**{**values, **changes})


def story(**changes):
    values = dict(
        domain="proprietes", title="Payer un loyer double",
        sentence="En tant que joueur, je veux payer le bon loyer, pour respecter les règles.",
        criteria=["Le loyer est doublé si le groupe est complet", "Sans argent, le joueur perd"],
        notes=["Table case"], covers=["PROP-02"], touches=["technique.md"],
    )
    return StoryDoc(**{**values, **changes})


def project():
    p = create_or_get_project("monopoly")
    for content in (prd(), functional(), technical()):
        p.write(content).approve()
    return p


# -- to_markdown and from_markdown ---------------------------------------------
def test_prd_markdown():
    text = prd().to_markdown()
    assert text == (
        "---\nstatus: draft\n---\n# Monopoly\n\n## Problème\n\nOn s'ennuie le dimanche.\n\n"
        "## Utilisateurs\n\n### Joueur\n\nJoue une partie.\n\n### Banquier\n\n- Tient la caisse\n- Vend les cases\n\n"
        "## Besoins\n\n### Propriétés\n\n- **PRD-01** [active]: Un joueur peut acheter une case libre.\n"
        "- **PRD-02** [active]: Un joueur paie un loyer.\n\n"
        "### Prison\n\n- **PRD-03** [active]: Un joueur peut aller en prison.\n\n"
        "## Hors périmètre\n\n- Jeu en ligne\n\n## Contraintes\n\n- Navigateur\n- En français\n\n"
        "## Critères de succès\n\n- Une partie se joue jusqu'au bout\n"
    )
    read = PrdDoc.from_markdown(text)
    assert read.needs["Prison"] == [Need("Un joueur peut aller en prison.", id="PRD-03")]
    assert replace(read, needs=None) == replace(prd(), needs=None)


@pytest.mark.parametrize("content", [prd(), functional(), technical(), story(id="PROP-S01"),
                                     story(id="PROP-S02", out_of_scope="Les hôtels", other={"Maquette": "x"})])
def test_round_trip(content):
    text = content.to_markdown()
    read = type(content).from_markdown(text)
    assert read.to_markdown() == text and read.status == content.status
    skipped = {"needs": None} if isinstance(content, PrdDoc) else {"domain": None}
    if isinstance(content, FunctionalDoc):
        skipped = {"rules": None}
    if isinstance(content, TechnicalDoc):
        skipped = {"title": None}
    assert replace(read, **skipped) == replace(content, **skipped)


def test_story_markdown():
    assert story(id="PROP-S12", depends_on=["PROP-S03"]).to_markdown() == (
        "---\nid: PROP-S12\ntitle: Payer un loyer double\nkind: feature\nstatus: todo\n"
        "covers: [PROP-02]\nremoves: []\ndepends_on: [PROP-S03]\ntouches: [technique.md]\n---\n"
        "En tant que joueur, je veux payer le bon loyer, pour respecter les règles.\n\n"
        "## Critères d'acceptation\n\n- [ ] Le loyer est doublé si le groupe est complet\n"
        "- [ ] Sans argent, le joueur perd\n\n## Notes techniques\n\n- Table case\n"
    )
    with pytest.raises(ValueError, match="no identifier yet"):
        story().to_markdown()


def test_element_markdown():
    need = Need("Acheter.", id="PRD-01", status="obsolete")
    rule = Rule("Doubler\nle loyer.", id="PROP-04", sources=["PRD-01", "PRD-02"])
    assert need.to_markdown() == "- **PRD-01** [obsolete]: Acheter."
    assert rule.to_markdown() == "- **PROP-04** [active] (PRD-01, PRD-02): Doubler\n  le loyer."
    assert Need.from_markdown(need.to_markdown()) == need
    assert Rule.from_markdown(rule.to_markdown()) == rule
    for text in ("- **PRD-01**: x", "- **PROP-04** [active] (PRD-01): x"):
        with pytest.raises(DocumentFormatError):
            Need.from_markdown(text)
    for text in ("", "bla", "- **PRD-01** [active]: x\n- **PRD-02** [active]: y", "- **PRD-01** [active]: x\n\nbla"):
        with pytest.raises(ValueError):
            Need.from_markdown(text)
    with pytest.raises(ValueError, match="no identifier"):
        Need("x").to_markdown()
    with pytest.raises(ValueError):
        Need("x\n- **PRD-09** [active]: caché", id="PRD-01").to_markdown()


def test_reading_a_file_written_by_hand():
    read = PrdDoc.from_markdown(
        "---\nstatus: draft\n---\n# Monopoly\nVersion courte.\n## problème\nEnnui.\n## Utilisateurs\n- Joueur\n"
        "## Besoins\n- **PRD-01** [active]: Sans domaine.\n### Prison\n- **PRD-02** [obsolete]: Sortir.\n"
        "## Critères de succès\n1. Un\n2. Deux\n## Glossaire\n- Case\n"
    )
    assert (read.title, read.problem, read.users) == ("Monopoly", "Ennui.", ["Joueur"])
    assert read.needs == {"": [Need("Sans domaine.", id="PRD-01")], "Prison": [Need("Sortir.", id="PRD-02", status="obsolete")]}
    assert (read.constraints, read.success_criteria) == (None, "1. Un\n2. Deux")
    assert read.other == {"": "Version courte.", "Glossaire": ["Case"]} and read.unplaced == []
    again = PrdDoc.from_markdown(read.to_markdown())
    assert again == read and "## Contraintes" not in read.to_markdown()


def test_typographic_apostrophes_in_headings():
    read = StoryDoc.from_markdown(
        story(id="PROP-S01").to_markdown().replace("Critères d'acceptation", "Critères d\u2019acceptation").replace("[ ] Sans", "[x] Sans")
    )
    assert read.criteria == story().criteria and read.other == {}


def test_nothing_is_dropped_silently():
    text = functional().to_markdown().replace("## Règles métier\n", "## Règles métier\n\nÀ lire avant tout.\n")
    read = FunctionalDoc.from_markdown(text)
    assert len(read.rules) == 2 and read.unplaced == ["À lire avant tout."]
    with pytest.raises(ValueError, match="À lire avant tout"):
        read.to_markdown()
    read.unplaced.clear()
    assert read.to_markdown() == functional().to_markdown()


def test_malformed_text():
    with pytest.raises(DocumentFormatError, match="x.md:2.*unknown-status"):
        PrdDoc.from_markdown(prd().to_markdown().replace("status: draft", "status: ok"), "x.md")
    with pytest.raises(DocumentFormatError, match="PRD-01"):
        PrdDoc.from_markdown(prd().to_markdown().replace("**PRD-01** [active]", "**PRD-01**"))


@pytest.mark.parametrize(
    "content, message",
    [
        (prd(problem="a\n\n## Caché\n\nb"), "level-two heading 'Caché'"),
        (prd(other={"Contraintes": "x"}), "has its own field"),
        (technical(stack="```\nouvert"), "code block left open"),
        (functional(prefix="prop"), "prefix"),
        (functional(rules=[Rule("x")]), "needs `sources`"),
        (prd(needs={"A": [Need("x")], "": [Need("y")]}), "must come first"),
        (prd(needs={"PRD-01": Need("x", id="PRD-02")}), "PRD-01 is given PRD-02"),
        (story(id="PROP-1"), "invalid `id`"),
    ],
)
def test_contents_that_would_not_be_read_back(content, message):
    with pytest.raises(ValueError, match=message):
        content.to_markdown()


def test_sections_are_mandatory():
    with pytest.raises(TypeError, match="constraints"):
        PrdDoc(problem="", users=[], needs=[], out_of_scope=[], success_criteria=[])
    p = create_or_get_project("monopoly")
    with pytest.raises(ValueError, match="PrdDoc has no constraints"):
        p.write(prd(constraints=None))
    p.write(prd(constraints=[]))
    assert p.prd.content.constraints == []


# -- in a project ----------------------------------------------------------------
def test_whole_chain():
    p = project()
    missing = [("need-without-rule", "PRD-03")]  # nothing about the prison yet
    assert [(q.code, q.id) for q in p.check("functional")] == missing
    assert p.technical_docs[0].path.name == "technique.md"
    created = p.write(story())
    p.write(story(covers=["PROP-01"], depends_on=[created.id], title="Acheter"))
    assert created.id == "PROP-S01" and [(q.code, q.id) for q in p.check()] == missing
    assert created.content == story(id="PROP-S01")
    assert "- [ ] Sans argent, le joueur perd" in created.context()


def test_content_can_be_changed_and_written_back(root):
    p = project()
    content = p.prd.content
    assert content.status == "approved" and content.to_markdown() == p.prd.path.read_text("utf-8")
    content.constraints.append("Hors ligne")
    content.needs["Prison"].append(Need("Un joueur sort en payant."))
    p.write(content)
    assert p.prd.status == "draft" and p.prd.content.constraints[-1] == "Hors ligne"
    assert [n.id for n in p.needs] == ["PRD-01", "PRD-02", "PRD-03", "PRD-04"]
    assert "approved_body" not in p.prd.path.read_text("utf-8")
    content.needs.pop("Prison")
    with pytest.raises(WorkflowError, match="PRD-03"):
        p.write(content)


def test_new_elements_are_numbered_after_the_whole_project():
    p = project()
    auctions = p.write(functional(name="encheres", rules=[Rule("x", sources=["PRD-01"])]))
    assert [r.id for r in auctions.rules] == ["PROP-03"]


def test_split_documents_keep_their_place(root):
    p = project()
    p.write(functional(name="encheres", rules=[]))
    p.write(TechnicalDoc(name="stack", stack=["Python"], decisions={"Python": "Connu."}))
    names = {d.path.name: d for d in [*p.functional_docs, *p.technical_docs]}
    assert names["encheres.md"].content.name == "encheres" and names["proprietes.md"].content.name is None
    assert names["stack.md"].content.name == "stack" and names["stack.md"].content.api is None
    for doc in names.values():
        before = doc.body
        assert p.write(doc.content) == doc and doc.body == before
    moved = names["encheres.md"].path.rename(p.path / "fonctionnel" / "ailleurs.md")
    content = next(d for d in p.functional_docs if d.path == moved).content
    with pytest.raises(ValueError, match="ailleurs.md"):
        p.write(content)


def test_rewriting_a_story():
    p = project()
    s = p.write(story())
    other = p.write(story(title="Autre", covers=["PROP-01"], depends_on=[s.id]))
    content = s.content
    content.title, content.criteria = "Nouveau titre", ["Un seul"]
    assert p.write(content) == s and (s.title, s.content.criteria) == ("Nouveau titre", ["Un seul"])
    assert len(p.stories) == 2

    content.depends_on = [other.id]
    with pytest.raises(CyclicDependencyError):
        p.write(content)
    content.depends_on = []
    content.covers = ["PROP-99"]
    with pytest.raises(UnknownIdentifierError):
        p.write(content)
    content.covers = ["PROP-02"]
    s.start()
    with pytest.raises(WorkflowError, match="call fail"):
        p.write(content)
    s.fail("raison")
    p.write(content)
    assert (s.status, s.last_failure) == ("failed", "raison")
    s.reset()
    s.start()
    s.mark_as_done()
    before = s.path.read_bytes()
    with pytest.raises(WorkflowError, match="create a new story"):
        p.write(s.content)
    assert s.path.read_bytes() == before


def test_story_of_a_rule_that_became_obsolete_can_remove_it():
    p = project()
    s = p.write(story())
    p.functional_docs[0].update({"PROP-02": {"status": "obsolete"}})
    p.functional_docs[0].approve()
    assert "covers-obsolete-rule" in [q.code for q in p.check()]
    content = s.content
    content.covers, content.removes = [], ["PROP-02"]
    p.write(content)
    assert "covers-obsolete-rule" not in [q.code for q in p.check()]


@pytest.mark.parametrize(
    "content, error, message",
    [
        (story(criteria=[]), ValueError, "criteria"),
        (story(sentence=" "), ValueError, "sentence"),
        (story(notes=None), ValueError, "notes"),
        (story(domain=None), ValueError, "domain"),
        (story(id="PROP-S42"), UnknownIdentifierError, "PROP-S42"),
        (TechnicalDoc(), ValueError, "at least one section"),
        (functional(domain="../x"), ValueError, "domain"),
        (functional(prefix="PRD"), ValueError, "prefix"),
        ({"problem": "x"}, TypeError, "dict"),
    ],
)
def test_write_refuses(content, error, message):
    p = project()
    with pytest.raises(error, match=message):
        p.write(content)
    assert p.stories == [] and len(p.functional_docs) == len(p.technical_docs) == 1


def test_story_cannot_change_domain():
    p = project()
    s = p.write(story())
    with pytest.raises(ValueError, match="belongs to 'proprietes'"):
        p.write(replace(s.content, domain="prison"))


def test_ids_written_by_hand_are_kept_in_content():
    p = project()
    s = p.write(story())
    edit(s.path, "kind: feature", "kind: technical")
    assert s.content.kind == "technical" and s.content.id == "PROP-S01"


# -- no loss -----------------------------------------------------------------------
LINES = [
    "# Titre", "## Contexte", "## Parcours", "## Règles métier", "## Hors périmètre", "## Glossaire",
    "### Groupe", "#### Sous-groupe", "", "", "texte", "  indenté", "- puce", "  suite", "* étoile", "1. un",
    "- **PROP-01** [active] (PRD-01): a", "- **PROP-02** [obsolete] (PRD-01): b", "- **PROP-03** [active]: c",
    "```", "~~~", "    code", "| a | b |", "> cité", "## C#", "texte  ", "\ttab",
]


def words(text):
    """Every word of the body, without heading marks nor the heading of the rules."""
    body = text.split("---\n", 2)[2].replace("## Règles métier", "")
    return sorted(w for w in re.split(r"\s+", body) if w and set(w) != {"#"} and w != "(ajouté)")


@pytest.mark.parametrize("seed", range(4))
def test_random_files_are_read_and_written_without_loss(seed):
    pick = random.Random(seed)
    header = "---\ndomain: d\nprefix: PROP\nstatus: draft\n---\n"
    written = 0
    for _ in range(1000):
        text = header + "\n".join(pick.choices(LINES, k=pick.randint(1, 14)))
        try:
            read = FunctionalDoc.from_markdown(text)
            read.title = read.title or "(ajouté)"
            again = read.to_markdown()
        except ValueError:  # malformed, or refused because something would be lost
            continue
        written += 1
        headings = re.findall("^#+ .*", text, re.MULTILINE)
        if len(headings) > len(set(headings)):
            continue  # groups of rules with the same heading become one, on purpose
        assert words(again) == words(text), text
        assert FunctionalDoc.from_markdown(again).to_markdown() == again
    assert written > 200
