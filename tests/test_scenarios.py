"""Complete runs through the chain: prompt -> PRD -> documents -> stories."""
from chain import replace

from agentic_project import create_or_get_project


def codes(p, stage="all"):
    return [(q.code, q.id) for q in p.check(stage) if q.severity == "error"]


def finish(*stories):
    for story in stories:
        story.start()
        story.mark_as_done()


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
    p.write_prd(PRD).approve()
    p.write_technical_doc("stack", "# Stack\n").approve()
    p.write_functional_doc("proprietes", "PROP", LOYERS).approve()
    p.write_functional_doc("prison", "PRI", PRISON).approve()
    p.create_story("proprietes", "Loyer simple", "", ["PROP-01"])
    p.create_story("proprietes", "Loyer doublé", "", ["PROP-02"], depends_on=["PROP-S01"])
    p.create_story("prison", "Prison", "", ["PRI-01", "PRI-02"])
    finish(*p.stories)
    assert p.check() == []
    return p


def test_1_tic_tac_toe():
    p = create_or_get_project("morpion")
    p.write_prd(
        "# Morpion\n"
        "- **PRD-01** [active]: Deux joueurs posent leur marque tour à tour.\n"
        "- **PRD-02** [active]: Un joueur voit qu'il a gagné.\n"
        "- **PRD-03** [active]: Les joueurs peuvent rejouer.\n"
    )
    assert p.check("prd") == []
    p.prd.approve()
    assert p.check("prd") == []
    assert codes(p, "functional") != []

    p.write_functional_doc(
        "partie", "PAR",
        "# Partie\n"
        "- **PAR-01** [active] (PRD-01): On ne joue que sur une case vide.\n"
        "- **PAR-02** [active] (PRD-01): Les joueurs alternent.\n"
        "- **PAR-03** [active] (PRD-02): Trois marques alignées gagnent.\n"
        "- **PAR-04** [active] (PRD-02): Une grille pleine sans alignement est nulle.\n"
        "- **PAR-05** [active] (PRD-03): Rejouer vide la grille.\n",
    ).approve()
    p.write_technical_doc("stack", "# Stack\n").approve()
    assert p.check("functional") == []
    assert {c for c, _ in codes(p)} == {"rule-without-story"} and len(codes(p)) == 5

    board = p.create_story("partie", "Poser une marque", "", ["PAR-01", "PAR-02"])
    end = p.create_story("partie", "Finir", "", ["PAR-03", "PAR-04"], depends_on=[board.id])
    again = p.create_story("partie", "Rejouer", "", ["PAR-05"], depends_on=[end.id])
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
    p.write_prd(PRD + "- **PRD-03** [active]: Une case refusée est vendue aux enchères.\n").approve()
    assert p.check("prd") == []
    assert codes(p) == [("need-without-rule", "PRD-03")]

    rules = "# Enchères\n- **ENC-01** [active] (PRD-03): La meilleure offre emporte la case.\n"
    p.write_functional_doc("encheres", "ENC", rules).approve()
    assert p.check("functional") == []
    assert codes(p) == [("rule-without-story", "ENC-01")]

    story = p.create_story("encheres", "Enchères", "", ["ENC-01"])
    assert p.check() == [] and p.available_stories == [story]
    finish(story)
    assert p.check() == []


def test_3_modification():
    p = finished_monopoly()
    old = p.story("PROP-S02")
    before = old.path.read_bytes()
    p.write_functional_doc("proprietes", "PROP", LOYERS.replace("double", "triple")).approve()
    assert p.check("functional") == []
    assert codes(p) == [("stale-rule", "PROP-02")]

    new = p.create_story("proprietes", "Loyer triplé", "", ["PROP-02"])
    assert new.id == "PROP-S03" and p.check() == []
    finish(new)
    assert p.check() == [] and old.path.read_bytes() == before
    old.archive()
    assert p.check() == [] and old.path.read_bytes() == before
    assert p.matrix()["rules"]["PROP-02"]["stories"] == ["PROP-S02", "PROP-S03"]


def test_4_removal():
    p = finished_monopoly()
    p.write_prd(PRD.replace("PRD-02** [active]", "PRD-02** [obsolete]")).approve()
    assert codes(p) == [("rule-without-active-source", "PRI-01"), ("rule-without-active-source", "PRI-02")]
    p.write_functional_doc("prison", "PRI", PRISON.replace("[active]", "[obsolete]")).approve()
    assert p.check("functional") == []
    assert codes(p) == [("rule-not-removed", "PRI-01"), ("rule-not-removed", "PRI-02")]

    removal = p.create_story("prison", "Retirer la prison", "", removes=["PRI-01", "PRI-02"])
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
    p.write_functional_doc("proprietes", "PROP", "# Loyer simple\n" + first, name="simple")
    p.write_functional_doc("proprietes", "PROP", "# Groupes\n" + second, name="groupes")
    (p.path / "fonctionnel" / "proprietes.md").unlink()
    p.write_functional_doc("proprietes", "PROP", "# Propriétés\n")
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


def test_whole_life_with_lists_and_dictionaries():
    p = create_or_get_project("monopoly")
    p.write_prd(["Un joueur paie un loyer.", "Un joueur peut aller en prison."]).approve()
    rent = p.write_functional_doc("proprietes", "PROP", [{"text": "Le loyer double.", "sources": ["PRD-01"]}])
    prison = p.write_functional_doc("prison", "PRI", [{"text": "Trois doubles.", "sources": ["PRD-02"]}])
    stack = p.write_technical_doc("stack", {"Langage": "Python"})
    for doc in (rent, prison, stack):
        doc.approve()
    p.create_story("proprietes", "Loyer", "Je paie.", ["PROP-01"], criteria=["Le loyer double."])
    p.create_story("prison", "Prison", "Je vais en prison.", ["PRI-01"])
    assert p.check() == []
    finish(*p.stories)

    assert p.prd.update(["Une case refusée est vendue aux enchères."]) == ["PRD-03"]
    p.prd.approve()
    assert codes(p) == [("need-without-rule", "PRD-03")]
    p.prd.update({"PRD-02": {"status": "obsolete"}, "PRD-03": {"status": "obsolete"}})
    p.prd.approve()
    prison.update({"PRI-01": {"status": "obsolete"}})
    prison.approve()
    rent.update({"PROP-01": "Le loyer triple."})
    rent.approve()
    assert codes(p) == [("rule-not-removed", "PRI-01"), ("stale-rule", "PROP-01")]
