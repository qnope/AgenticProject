import json

import pytest
from chain import PRD, PROPRIETES, finish, new_story, replace, with_docs, with_prd
from chain import write_functional, write_prd, write_technical

from agentic_project import (
    CheckProblem,
    DocumentFormatError,
    UnknownIdentifierError,
    create_or_get_project,
)

OBSOLETE_RULE = PROPRIETES.replace("PROP-04** [active]", "PROP-04** [obsolete]")
SINGLE_NEED = "- **PRD-01** [active]: a\n"


def project():
    """A project without any problem: two needs, two rules, two stories."""
    p = with_docs()
    new_story(p, "proprietes", "Acheter", "", ["PROP-01"])
    new_story(p, "proprietes", "Loyer", "", ["PROP-04"], depends_on=["PROP-S01"], touches=["donnees"])
    assert p.check() == []
    return p


def found(p, stage="all"):
    return [(q.severity, q.code, q.id, q.file, q.line) for q in p.check(stage)]


def codes(p, stage="all"):
    return [(q.code, q.id) for q in p.check(stage)]


def rewrite_rules(p, body, name=None):
    write_functional(p, "proprietes", "PROP", body, name=name).approve()


# -- errors ------------------------------------------------------------------
def test_missing_documents():
    p = create_or_get_project("vide")
    assert found(p, "prd") == [("error", "missing-document", None, "prd.md", None)]
    assert codes(p) == [("missing-document", None)] * 2
    write_prd(p, "# T\n").approve()
    assert p.check("prd") == []
    assert found(p, "functional") == [("error", "missing-document", None, "technique", None)]


def test_malformed_header_and_lines_are_all_reported():
    p = project()
    replace(p.prd.path, "- **PRD-03** [active]", "- **PRD-03**")
    functional, story = p.functional_docs[0].path, p.story("PROP-S02").path
    replace(functional, "domain: proprietes", "domaine: proprietes")
    replace(functional, "PROP-01** [active]", "PROP-01** [actif]")
    replace(story, "status: todo", "status: fini")
    malformed = [
        ("error", "malformed-item", "PRD-03", "prd.md", 8),
        ("error", "malformed-header", None, "fonctionnel/proprietes.md", 1),  # no `domain`
        ("error", "malformed-header", None, "fonctionnel/proprietes.md", 1),  # unknown `domaine`
        ("error", "unknown-status", None, "backlog/proprietes/PROP-S02.md", 1),
    ]
    assert found(p) == malformed and found(p, "functional") == malformed[:3]
    replace(functional, "domaine: proprietes", "domain: proprietes")
    assert ("error", "unknown-status", "PROP-01", "fonctionnel/proprietes.md", 11) in found(p)


def test_duplicate_ids():
    p = project()
    (p.path / "fonctionnel" / "copie.md").write_bytes(p.functional_docs[0].path.read_bytes())
    story = p.story("PROP-S01").path
    story.with_name("copie.md").write_bytes(story.read_bytes())
    write_prd(p, PRD + "- **PRD-03** [active]: Encore.\n")
    duplicates = [(q.id, q.file) for q in p.check() if q.code == "duplicate-id"]
    assert duplicates == [
        ("PRD-03", "prd.md"),
        ("PROP-01", "fonctionnel/proprietes.md"),
        ("PROP-04", "fonctionnel/proprietes.md"),
        ("PROP-S01", "backlog/proprietes/copie.md"),
    ]


def test_links_to_unknown_or_wrong_kind():
    p = project()
    replace(p.functional_docs[0].path, "(PRD-04)", "(PRD-04, PRD-99, PROP-01)")
    path = p.story("PROP-S02").path
    replace(path, "covers: [PROP-04]", "covers: [PROP-04, PROP-99, PRD-03]")
    replace(path, "removes: []", "removes: [PROP-98]")
    replace(path, "depends_on: [PROP-S01]", "depends_on: [PROP-S01, PROP-01]")
    rule, story = "fonctionnel/proprietes.md", "backlog/proprietes/PROP-S02.md"
    links = [q for q in found(p) if q[1] in ("unknown-id", "wrong-link-type")]
    assert links == [
        ("error", "unknown-id", "PROP-04", rule, 12),
        ("error", "wrong-link-type", "PROP-04", rule, 12),
        ("error", "unknown-id", "PROP-S02", story, None),  # PROP-98
        ("error", "unknown-id", "PROP-S02", story, None),  # PROP-99
        ("error", "wrong-link-type", "PROP-S02", story, None),  # PRD-03
        ("error", "wrong-link-type", "PROP-S02", story, None),  # PROP-01
    ]


def test_need_without_active_rule():
    p = project()
    write_prd(p, PRD + "- **PRD-05** [active]: Oublié.\n- **PRD-06** [obsolete]: Non.\n").approve()
    assert found(p) == [("error", "need-without-rule", "PRD-05", "prd.md", 10)]
    assert codes(p, "prd") == []


def test_rule_without_source():
    p = project()
    write_functional(p, "proprietes", "PROP", PROPRIETES + "- **PROP-05** [obsolete]: Inventée.\n")
    assert codes(p) == [("rule-without-source", "PROP-05")]


def test_rule_whose_sources_are_all_obsolete():
    p = project()
    write_prd(p, PRD.replace("PRD-04** [active]", "PRD-04** [obsolete]")).approve()
    assert codes(p, "functional") == [("rule-without-active-source", "PROP-04")]


def test_rule_without_story():
    p = project()
    rewrite_rules(p, PROPRIETES + "- **PROP-05** [active] (PRD-04): Nouvelle.\n")
    assert codes(p, "functional") == []
    assert codes(p) == [("rule-without-story", "PROP-05")]


def test_failed_story_still_covers_its_rule():
    p = project()
    p.story("PROP-S01").start()
    p.story("PROP-S01").fail("x")
    assert p.check() == []


def test_stale_rule():
    p = project()
    finish(p.story("PROP-S01"))
    p.story("PROP-S01").archive()
    assert p.check() == []
    rewrite_rules(p, PROPRIETES.replace("case libre", "case libre et accessible"))
    assert codes(p) == [("stale-rule", "PROP-01")]


def test_done_written_by_hand_covers_nothing():
    p = project()
    replace(p.story("PROP-S01").path, "status: todo", "status: done")
    assert codes(p) == [("stale-rule", "PROP-01")]


def test_feature_without_rule():
    p = project()
    replace(p.story("PROP-S02").path, "covers: [PROP-04]\n", "")
    assert codes(p) == [("rule-without-story", "PROP-04"), ("feature-without-rule", "PROP-S02")]


def test_unfinished_story_covering_obsolete_or_removing_active_rule():
    p = project()
    rewrite_rules(p, OBSOLETE_RULE)
    assert ("covers-obsolete-rule", "PROP-S02") in codes(p)
    replace(p.story("PROP-S01").path, "removes: []", "removes: [PROP-01]")
    assert ("removes-active-rule", "PROP-S01") in codes(p)


def test_obsolete_rule_already_developed():
    p = project()
    write_prd(p, PRD.replace("PRD-04** [active]", "PRD-04** [obsolete]")).approve()
    finish(p.story("PROP-S01"))
    finish(p.story("PROP-S02"))
    rewrite_rules(p, OBSOLETE_RULE)
    assert codes(p) == [("rule-not-removed", "PROP-04")]
    removal = new_story(p, "proprietes", "Retirer", "", removes=["PROP-04"])
    assert p.check() == []
    finish(removal)
    assert p.check() == []
    # Bringing the rule back must not make PROP-S02 count again.
    write_prd(p, PRD).approve()
    rewrite_rules(p, PROPRIETES)
    assert codes(p) == [("reactivated-rule", "PROP-04")]


def test_unknown_dependency_and_cycles():
    p = project()
    replace(p.story("PROP-S01").path, "depends_on: []", "depends_on: [PROP-S02]")
    new_story(p, "proprietes", "En aval", "", ["PROP-01"], depends_on=["PROP-S01"])
    new_story(p, "proprietes", "Seule", "", ["PROP-01"])
    replace(p.story("PROP-S04").path, "depends_on: []", "depends_on: [PROP-S04]")
    replace(p.story("PROP-S01").path, "[PROP-S02]", "[PROP-S02, PROP-S42]")
    problems = p.check()
    assert [(q.code, q.id) for q in problems] == [
        ("dependency-cycle", "PROP-S01"),
        ("unknown-dependency", "PROP-S01"),
        ("dependency-cycle", "PROP-S04"),
    ]
    assert "PROP-S01, PROP-S02" in problems[0].message and "S03" not in problems[0].message


def test_document_modified_after_approval():
    p = project()
    replace(p.technical_docs[0].path, "# Données", "# Data")
    assert found(p) == [("error", "modified-after-approval", None, "technique/donnees.md", None)]


def test_need_changed_since_the_document_was_approved():
    p = project()
    write_prd(p, PRD.replace("un loyer", "un gros loyer")).approve()
    assert found(p, "functional") == [
        ("error", "need-changed", "PRD-04", "fonctionnel/proprietes.md", None)
    ]
    p.functional_docs[0].approve()
    assert p.check() == []


def test_prefix_conflict():
    p = project()
    head = "---\ndomain: {}\nprefix: {}\nstatus: draft\n---\n"
    (p.path / "fonctionnel" / "x.md").write_text(head.format("proprietes", "XX"))
    (p.path / "fonctionnel" / "y.md").write_text(head.format("prison", "PROP"))
    assert [(q.code, q.file) for q in p.check()] == [
        ("prefix-conflict", "fonctionnel/x.md"), ("prefix-conflict", "fonctionnel/y.md"),
    ]


# -- warnings ----------------------------------------------------------------
def test_partly_obsolete_sources():
    p = with_prd("- **PRD-01** [active]: a\n- **PRD-02** [obsolete]: b\n")
    write_technical(p, "stack", "").approve()
    rewrite_rules(p, "- **PROP-01** [active] (PRD-01, PRD-02): x\n")
    assert found(p, "functional") == [
        ("warning", "partly-obsolete-sources", "PROP-01", "fonctionnel/proprietes.md", 8)
    ]


def test_foreign_prefix():
    p = project()
    write_functional(p, "prison", "PRI", "- **PAR-01** [obsolete] (PRD-03): x\n").approve()
    assert [(q.severity, q.code, q.id) for q in p.check()] == [("warning", "foreign-prefix", "PAR-01")]


def test_unknown_technical_document():
    p = project()
    p.technical_docs[0].path.rename(p.path / "technique" / "modele.md")
    assert found(p) == [
        ("warning", "unknown-document", "PROP-S02", "backlog/proprietes/PROP-S02.md", None)
    ]


def test_rule_cited_by_too_many_stories():
    p = project()
    for _ in range(4):
        new_story(p, "proprietes", "Encore", "", ["PROP-01"])
    assert p.check() == []
    new_story(p, "proprietes", "Encore", "", ["PROP-01"])
    assert [(q.severity, q.code, q.id) for q in p.check()] == [("warning", "large-rule", "PROP-01")]


def test_too_many_active_rules_in_a_file():
    p = with_prd(SINGLE_NEED)
    write_technical(p, "stack", "").approve()
    lines = [f"- **PROP-{n:02d}** [active] (PRD-01): r{n}\n" for n in range(1, 21)]
    rewrite_rules(p, "".join(lines) + "- **PROP-30** [obsolete] (PRD-01): x\n")
    assert p.check("functional") == []
    rewrite_rules(p, "".join(lines) + "- **PROP-30** [active] (PRD-01): x\n")
    assert [(q.severity, q.code) for q in p.check("functional")] == [("warning", "large-document")]


def test_technical_stories_are_listed():
    p = project()
    new_story(p, "technique", "Squelette", "", kind="technical")
    (problem,) = p.check()
    assert (problem.severity, problem.code, problem.id) == ("warning", "technical-story", "TECH-S01")
    assert "Squelette" in problem.message


# -- behaviour -----------------------------------------------------------------
def test_problem_object():
    problem = CheckProblem("error", "x-y", "PROP-04", "f.md", 3, "boum")
    assert str(problem) == "f.md:3: error: PROP-04: boum [x-y]"
    assert problem.to_dict() == {
        "severity": "error", "code": "x-y", "id": "PROP-04", "file": "f.md", "line": 3, "message": "boum",
    }


def test_errors_come_before_warnings():
    p = project()
    new_story(p, "technique", "Squelette", "", kind="technical")
    replace(p.technical_docs[0].path, "# Données", "# Data")
    assert [q.severity for q in p.check()] == ["error", "warning"]


def test_unknown_stage():
    with pytest.raises(ValueError):
        project().check("stories")


def test_check_writes_nothing():
    p = project()
    def state(): return {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in p.path.rglob("*") if f.is_file()}
    before = state()
    p.check()
    p.matrix()
    p.impact("PRD-04")
    assert state() == before


def test_matrix():
    p = project()
    finish(p.story("PROP-S01"))
    assert p.matrix() == {
        "needs": {
            "PRD-03": {"status": "active", "rules": ["PROP-01"]},
            "PRD-04": {"status": "active", "rules": ["PROP-04"]},
        },
        "rules": {
            "PROP-01": {
                "status": "active", "needs": ["PRD-03"], "coverage": "covered",
                "stories": ["PROP-S01"], "removed_by": [],
            },
            "PROP-04": {
                "status": "active", "needs": ["PRD-04"], "coverage": "covered",
                "stories": ["PROP-S02"], "removed_by": [],
            },
        },
    }


def test_write_matrix_and_indexes():
    p = project()
    write_functional(p, "prison", "PRI", "# Prison | visite\n", name="cas-1")
    assert p.write_matrix() == p.matrix() == json.loads((p.path / "matrice.json").read_text("utf-8"))
    index = (p.path / "fonctionnel" / "index.md").read_text("utf-8")
    assert "| [prison/cas-1.md](prison/cas-1.md) | Prison \\| visite | draft |\n" in index
    assert "| [proprietes.md](proprietes.md) | Propriétés | approved |\n" in index
    assert "| [donnees.md](donnees.md) | Données | approved |" in (p.path / "technique" / "index.md").read_text("utf-8")
    before = (p.path / "matrice.json").read_bytes()
    p.write_matrix()  # the indexes are not read back as documents
    assert (p.path / "matrice.json").read_bytes() == before and len(p.functional_docs) == 2


def test_matrix_file_is_never_a_source():
    p = project()
    (p.path / "matrice.json").write_text("{nope")
    assert p.check() == []
    p.write_matrix()


def test_matrix_refuses_malformed_or_ambiguous_projects():
    p = project()
    replace(p.functional_docs[0].path, "PROP-01** [active]", "PROP-01**")
    for read in (p.matrix, p.write_matrix, lambda: p.impact("PRD-03")):
        with pytest.raises(DocumentFormatError):
            read()
    assert not (p.path / "matrice.json").exists()


def test_impact():
    p = project()
    new_story(p, "proprietes", "En aval", "", ["PROP-04"], depends_on=["PROP-S02"])
    new_story(p, "proprietes", "Ailleurs", "", ["PROP-04"])
    assert p.impact("PRD-03") == {
        "documents": ["fonctionnel/proprietes.md"],
        "rules": ["PROP-01"],
        "stories": ["PROP-S01", "PROP-S02", "PROP-S03"],
    }
    assert p.impact("PROP-04") == {
        "documents": [], "rules": [], "stories": ["PROP-S02", "PROP-S03", "PROP-S04"],
    }
    for identifier in ("PRD-99", "PROP-S01", "x"):
        with pytest.raises(UnknownIdentifierError):
            p.impact(identifier)
