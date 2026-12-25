"""Complete runs through the chain: prompt -> PRD -> documents -> stories."""
from chain import add, change, finish, new_story, replace, write_functional, write_prd, write_technical

from agentic_project import Element, FunctionalDoc, PrdDoc, TechnicalDoc, create_or_get_project


def codes(p, stage="all"):
    return [(q.code, q.id) for q in p.check(stage) if q.severity == "error"]


PRD = """# Monopoly

## Besoins
- **PRD-01** [active]: Un joueur paie un loyer chez un adversaire.
- **PRD-02** [active]: Un joueur peut aller en prison et en sortir.
"""
LOYERS = """# Propriétés
- **PROP-01** [active] (PRD-01): Le loyer est payé au propriétaire.
- **PROP-02** [active] (PRD-01): Le loyer double si le propriétaire a tout le groupe.
"""
PRISON = """# Prison
- **PRI-01** [active] (PRD-02): Trois doubles de suite envoient en prison.
- **PRI-02** [active] (PRD-02): Une amende permet de sortir.
"""


def finished_monopoly():
    p = create_or_get_project("monopoly")
    write_prd(p, PRD).approve()
    write_technical(p, "stack", "# Stack\n").approve()
    write_functional(p, "proprietes", "PROP", LOYERS).approve()
    write_functional(p, "prison", "PRI", PRISON).approve()
    new_story(p, "proprietes", "Loyer simple", "", ["PROP-01"])
    new_story(p, "proprietes", "Loyer doublé", "", ["PROP-02"], depends_on=["PROP-S01"])
    new_story(p, "prison", "Prison", "", ["PRI-01", "PRI-02"])
    finish(*p.stories)
    assert p.check() == []
    return p


def test_1_tic_tac_toe():
    p = create_or_get_project("morpion")
    write_prd(
        p,
        "# Morpion\n"
        "- **PRD-01** [active]: Deux joueurs posent leur marque tour à tour.\n"
        "- **PRD-02** [active]: Un joueur voit qu'il a gagné.\n"
        "- **PRD-03** [active]: Les joueurs peuvent rejouer.\n"
    )
    assert p.check("prd") == []
    p.prd.approve()
    assert p.check("prd") == []
    assert codes(p, "functional") != []

    write_functional(
        p, "partie", "PAR",
        "# Partie\n"
        "- **PAR-01** [active] (PRD-01): On ne joue que sur une case vide.\n"
        "- **PAR-02** [active] (PRD-01): Les joueurs alternent.\n"
        "- **PAR-03** [active] (PRD-02): Trois marques alignées gagnent.\n"
        "- **PAR-04** [active] (PRD-02): Une grille pleine sans alignement est nulle.\n"
        "- **PAR-05** [active] (PRD-03): Rejouer vide la grille.\n",
    ).approve()
    write_technical(p, "stack", "# Stack\n").approve()
    assert p.check("functional") == []
    assert {c for c, _ in codes(p)} == {"rule-without-story"} and len(codes(p)) == 5

    board = new_story(p, "partie", "Poser une marque", "", ["PAR-01", "PAR-02"])
    end = new_story(p, "partie", "Finir", "", ["PAR-03", "PAR-04"], depends_on=[board.id])
    again = new_story(p, "partie", "Rejouer", "", ["PAR-05"], depends_on=[end.id])
    assert p.check() == []

    order = []
    while available := p.available_stories:
        assert len(available) == 1
        finish(*available)
        order += available
        assert p.check() == []
    assert order == [board, end, again] and all(s.is_done for s in p.stories)
    assert {r["coverage"] for r in p.write_matrix()["rules"].values()} == {"covered"}


def test_2_addition():
    p = finished_monopoly()
    write_prd(p, PRD + "- **PRD-03** [active]: Une case refusée est vendue aux enchères.\n").approve()
    assert p.check("prd") == []
    assert codes(p) == [("need-without-rule", "PRD-03")]

    rules = "# Enchères\n- **ENC-01** [active] (PRD-03): La meilleure offre emporte la case.\n"
    write_functional(p, "encheres", "ENC", rules).approve()
    assert p.check("functional") == []
    assert codes(p) == [("rule-without-story", "ENC-01")]

    story = new_story(p, "encheres", "Enchères", "", ["ENC-01"])
    assert p.check() == [] and p.available_stories == [story]
    finish(story)
    assert p.check() == []


def test_3_modification():
    p = finished_monopoly()
    old = p.story("PROP-S02")
    before = old.path.read_bytes()
    write_functional(p, "proprietes", "PROP", LOYERS.replace("double", "triple")).approve()
    assert p.check("functional") == []
    assert codes(p) == [("stale-rule", "PROP-02")]

    new = new_story(p, "proprietes", "Loyer triplé", "", ["PROP-02"])
    assert new.id == "PROP-S03" and p.check() == []
    finish(new)
    assert p.check() == [] and old.path.read_bytes() == before
    old.archive()
    assert p.check() == [] and old.path.read_bytes() == before
    assert p.matrix()["rules"]["PROP-02"]["stories"] == ["PROP-S02", "PROP-S03"]


def test_4_removal():
    p = finished_monopoly()
    write_prd(p, PRD.replace("PRD-02** [active]", "PRD-02** [obsolete]")).approve()
    assert codes(p) == [("rule-without-active-source", "PRI-01"), ("rule-without-active-source", "PRI-02")]
    write_functional(p, "prison", "PRI", PRISON.replace("[active]", "[obsolete]")).approve()
    assert p.check("functional") == []
    assert codes(p) == [("rule-not-removed", "PRI-01"), ("rule-not-removed", "PRI-02")]

    removal = new_story(p, "prison", "Retirer la prison", "", removes=["PRI-01", "PRI-02"])
    assert p.check() == [] and "Trois doubles" in removal.context()
    finish(removal)
    for story in p.stories:
        story.archive()
    assert p.check() == []
    assert (p.next_id("PRD"), p.next_id("PRI"), p.next_id("PRI-S")) == ("PRD-03", "PRI-03", "PRI-S03")


def test_5_split():
    p = finished_monopoly()
    p.write_matrix()
    before = (p.path / "matrice.json").read_bytes()
    first, second = LOYERS.splitlines(keepends=True)[1:]
    write_functional(p, "proprietes", "PROP", "# Loyer simple\n" + first, name="simple")
    write_functional(p, "proprietes", "PROP", "# Groupes\n" + second, name="groupes")
    (p.path / "fonctionnel" / "proprietes.md").unlink()
    write_functional(p, "proprietes", "PROP", "# Propriétés\n", name="index")
    for doc in p.functional_docs:
        doc.approve()
    assert p.check() == []
    p.write_matrix()
    assert (p.path / "matrice.json").read_bytes() == before
    index = (p.path / "fonctionnel" / "index.md").read_text("utf-8")
    assert "proprietes/groupes.md" in index and "(proprietes.md)" not in index


def test_agents_can_write_the_files_themselves():
    p = finished_monopoly()
    replace(p.functional_docs[1].path, "double", "triple")
    assert codes(p) == [("modified-after-approval", None), ("stale-rule", "PROP-02")]


def test_whole_life_with_objects():
    p = create_or_get_project("monopoly")
    needs = ["Un joueur paie un loyer.", "Un joueur peut aller en prison."]
    p.write(PrdDoc(
        problem="Le papier.", users=["Joueur"], needs=needs, out_of_scope=[], constraints=[],
        success_criteria=[],
    )).approve()
    common = {"context": "", "journey": [], "error_cases": [], "out_of_scope": []}
    for domain, prefix, text, source in (
        ("proprietes", "PROP", "Le loyer double.", "PRD-01"), ("prison", "PRI", "Trois doubles.", "PRD-02")
    ):
        rules = [Element(text, sources=[source])]
        p.write(FunctionalDoc(domain=domain, prefix=prefix, rules=rules, **common)).approve()
    p.write(TechnicalDoc(stack={"Langage": "Python"})).approve()
    new_story(p, "proprietes", "Loyer", "Je paie.", ["PROP-01"], criteria=["Le loyer double."])
    new_story(p, "prison", "Prison", "Je vais en prison.", ["PRI-01"])
    assert p.check() == []
    finish(*p.stories)

    assert add(p, PrdDoc, "Une case refusée est vendue aux enchères.") == ["PRD-03"]
    p.prd.approve()
    assert codes(p) == [("need-without-rule", "PRD-03")]
    change(p, "PRD-02", status="obsolete")
    change(p, "PRD-03", status="obsolete")
    change(p, "PRI-01", status="obsolete")
    change(p, "PROP-01", text="Le loyer triple.")
    assert codes(p) == [("rule-not-removed", "PRI-01"), ("stale-rule", "PROP-01")]
