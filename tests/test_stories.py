import pytest
from chain import PRD, PROPRIETES, replace, with_docs, with_prd

from agentic_project import DocumentFormatError, UnknownIdentifierError, WorkflowError

BODY = "En tant que joueur, je veux ...\r\n\n## Critères d'acceptation\n- [ ] é\n"
OBSOLETE = PROPRIETES.replace("PROP-04** [active]", "PROP-04** [obsolete]")


def make(p, covers=("PROP-01",), **kw):
    return p.create_story("proprietes", "Acheter : une case", BODY, covers, **kw)


def finish(story):
    story.start()
    story.mark_as_done()


def test_create_story(root):
    p = with_docs()
    a = make(p)
    b = make(p, ["PROP-04", "PROP-04"], depends_on=[a.id], touches=["donnees"])
    path = root / "monopoly" / "backlog" / "proprietes" / "PROP-S02.md"
    assert path.read_bytes().decode() == (
        "---\nid: PROP-S02\ntitle: 'Acheter : une case'\nkind: feature\nstatus: todo\n"
        "covers: [PROP-04]\nremoves: []\ndepends_on: [PROP-S01]\ntouches: [donnees.md]\n---\n" + BODY
    )
    assert (b.id, b.path, b.title, b.kind, b.status, b.body) == (
        "PROP-S02", path, "Acheter : une case", "feature", "todo", BODY,
    )
    assert (b.covers, b.removes, b.depends_on, b.touches) == (["PROP-04"], [], ["PROP-S01"], ["donnees.md"])
    assert b.domain == "proprietes" and b.last_failure is None and not b.is_done
    assert p.stories == [a, b] and p.story("PROP-S02") == b and len({b, p.stories[1]}) == 1
    assert p.available_stories == [a]


def test_unknown_story():
    p = with_docs()
    for identifier in ("PROP-S01", "PROP-01", "../x", "*", None):
        with pytest.raises(UnknownIdentifierError):
            p.story(identifier)


@pytest.mark.parametrize(
    "error, kw",
    [
        (ValueError, {"covers": []}),
        (ValueError, {"kind": "bug"}),
        (TypeError, {"covers": "PROP-01"}),
        (TypeError, {"depends_on": [1]}),
        (UnknownIdentifierError, {"covers": ["PROP-99"]}),
        (UnknownIdentifierError, {"covers": ["PRD-03"]}),
        (UnknownIdentifierError, {"depends_on": ["PROP-S09"]}),
        (WorkflowError, {"covers": [], "removes": ["PROP-01"]}),
    ],
)
def test_invalid_links_rejected(root, error, kw):
    p = with_docs()
    with pytest.raises(error):
        make(p, **kw)
    assert p.stories == [] and not (root / "monopoly" / "backlog").exists()


@pytest.mark.parametrize("title", ["", " ", "a\nb", None])
def test_invalid_title_rejected(title):
    with pytest.raises(ValueError):
        with_docs().create_story("proprietes", title, BODY, ["PROP-01"])


def test_feature_story_needs_approved_documents():
    p = with_prd()
    with pytest.raises(WorkflowError, match="no functional document"):
        make(p, ["PROP-01"])
    functional = p.write_functional_doc("proprietes", "PROP", PROPRIETES)
    with pytest.raises(WorkflowError, match="no technical document"):
        make(p)
    technical = p.write_technical_doc("donnees", "")
    with pytest.raises(WorkflowError, match="proprietes.md, technique/donnees.md"):
        make(p)
    functional.approve()
    with pytest.raises(WorkflowError, match="approval: technique/donnees.md"):
        make(p)
    technical.approve()
    rents = p.write_functional_doc("proprietes", "PROP", "# Loyers", name="loyers")
    with pytest.raises(WorkflowError, match="loyers.md"):
        make(p)
    rents.approve()
    make(p)
    replace(functional.path, "case libre", "case")
    with pytest.raises(WorkflowError, match="proprietes.md"):
        make(p)


def test_technical_story():
    p = with_prd()
    def create(domain="technique"): return p.create_story(domain, "Squelette", BODY, kind="technical")
    with pytest.raises(WorkflowError, match="no technical document"):
        create()
    doc = p.write_technical_doc("stack", "")
    with pytest.raises(WorkflowError, match="stack.md"):
        create()
    doc.approve()
    story = create()
    assert (story.id, story.kind, story.domain, story.covers) == ("TECH-S01", "technical", "technique", [])
    with pytest.raises(WorkflowError):
        create("inconnu")
    # In a functional domain, a technical story does not wait for its documents.
    p.write_functional_doc("proprietes", "PROP", PROPRIETES)
    assert create("proprietes").id == "PROP-S01"
    with pytest.raises(WorkflowError):
        p.create_story("technique", "x", BODY, ["PROP-01"])


def test_life_cycle():
    p = with_docs()
    s = make(p)
    for action in (s.mark_as_done, s.reset, s.archive, lambda: s.fail("x")):
        with pytest.raises(WorkflowError, match="it is todo"):
            action()
    s.start()
    assert s.status == "in_progress" and p.available_stories == [] and s.body == BODY
    with pytest.raises(WorkflowError):
        s.start()
    reason = "Tests rouges :\n---\n- « a: b »"
    s.fail(reason)
    assert (s.status, s.last_failure, s.body) == ("failed", reason, BODY)
    s.reset()
    assert (s.status, s.last_failure) == ("todo", reason) and p.available_stories == [s]
    finish(s)
    assert s.is_done and s.last_failure is None and s.body == BODY
    before = s.path.read_bytes()
    for action in (s.start, s.mark_as_done, s.reset, lambda: s.fail("x")):
        with pytest.raises(WorkflowError, match="it is done"):
            action()
    assert s.path.read_bytes() == before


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
    assert s.path.read_bytes() == before and s.is_archived and s.is_done
    assert s.domain == "proprietes" and p.stories == [s]
    assert make(p).id == "PROP-S02"


def test_rule_changed_while_in_progress():
    p = with_docs()
    s = make(p, ["PROP-04"])
    s.start()
    p.write_functional_doc("proprietes", "PROP", PROPRIETES.replace("double", "triple")).approve()
    with pytest.raises(WorkflowError, match="PROP-04"):
        s.mark_as_done()
    s.fail("règle changée")
    s.reset()
    finish(s)
    assert s.is_done


def test_unrelated_changes_do_not_block_a_story():
    p = with_docs()
    s = make(p, ["PROP-01"])
    s.start()
    p.write_functional_doc("proprietes", "PROP", PROPRIETES.replace("double", "triple") + "\nNote.\n")
    s.mark_as_done()


def test_rule_made_obsolete_while_in_progress():
    p = with_docs()
    s = make(p, ["PROP-04"])
    s.start()
    p.write_functional_doc("proprietes", "PROP", OBSOLETE)
    with pytest.raises(WorkflowError, match="Obsolete"):
        s.mark_as_done()
    # Way out for an unfinished story: it now removes what was written.
    s.fail("règle supprimée")
    s.reset()
    replace(s.path, "covers: [PROP-04]\nremoves: []", "covers: []\nremoves: [PROP-04]")
    finish(s)


def test_in_progress_written_by_hand_cannot_be_finished():
    p = with_docs()
    s = make(p)
    replace(s.path, "status: todo", "status: in_progress")
    with pytest.raises(WorkflowError):
        s.mark_as_done()


def test_malformed_story_rejected():
    p = with_docs()
    s = make(p)
    replace(s.path, "covers: [PROP-01]", "covers: PROP-01")
    for read in (lambda: s.status, lambda: p.stories, lambda: p.available_stories, lambda: p.story(s.id)):
        with pytest.raises(DocumentFormatError, match="PROP-S01.md:6.*covers"):
            read()


def test_renamed_and_copied_story_files():
    p = with_docs()
    s = make(p)
    s.path.rename(s.path.with_name("acheter.md"))
    s.start()
    assert s.path.name == "acheter.md" and s.status == "in_progress"
    s.path.with_name("copie.md").write_bytes(s.path.read_bytes())
    for read in (lambda: s.status, lambda: p.stories):
        with pytest.raises(DocumentFormatError, match="duplicate-id"):
            read()


def test_context():
    p = with_docs(rules=OBSOLETE + "  suite de la règle\n\nFin.\n")
    p.write_functional_doc("proprietes", "PROP", "# Contexte commun\n", name="index").approve()
    p.write_functional_doc("prison", "PRI", "# Prison\n- **PRI-01** [active] (PRD-04): Aller en prison.\n").approve()
    p.write_functional_doc("partie", "PAR", "# Partie\n").approve()
    s = make(p, touches=["donnees"])
    s.start()
    s.fail("tests rouges")
    text = s.context()
    assert text.startswith("# PROP-S01: Acheter : une case\n") and "- [ ] é" in text
    order = [text.index(x) for x in ("tests rouges", "# Contexte commun", "# Propriétés", "PROP-01**", "Fin.", "# Données")]
    assert order == sorted(order)
    for hidden in ("PROP-04", "suite de la règle", "Prison", "# Partie", "status:", "started_rules"):
        assert hidden not in text

    removal = make(p, ["PRI-01"], removes=["PROP-04"]).context()
    assert "- **PROP-04**: Le loyer double si le propriétaire a tout le groupe.\n  suite de la règle" in removal
    assert "Aller en prison." in removal  # rule of another domain


def test_context_of_a_story_without_functional_document():
    p = with_prd(PRD)
    p.write_technical_doc("stack", "# Stack\n").approve()
    text = p.create_story("technique", "Squelette", BODY, kind="technical").context()
    assert "# Stack" in text and "Functional" not in text
