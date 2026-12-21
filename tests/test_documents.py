import pytest
from chain import PRD, PROPRIETES, replace, with_docs, with_prd

from agentic_project import (
    DocumentFormatError,
    UnknownIdentifierError,
    WorkflowError,
    create_or_get_project,
)


def test_prd_lifecycle(root):
    p = create_or_get_project("monopoly")
    assert p.prd is None and p.needs == []
    before = (root / "monopoly" / "project.json").read_bytes()
    doc = p.write_prd(PRD)
    assert (root / "monopoly" / "prd.md").read_text("utf-8") == "---\nstatus: draft\n---\n" + PRD
    assert (doc.body, doc.status, doc.title) == (PRD, "draft", "Monopoly")
    assert p.prd == doc and not doc.is_approved
    doc.approve()
    assert doc.status == "approved" and doc.is_approved and doc.body == PRD
    assert [n.id for n in p.needs] == ["PRD-03", "PRD-04"]
    p.write_prd(PRD)
    assert doc.status == "draft"
    assert (root / "monopoly" / "project.json").read_bytes() == before


@pytest.mark.parametrize("body", ["", "# T\r\nx", "\n\n# T  \n\ttab\u2028é\n\n"])
def test_approval_keeps_the_body_byte_for_byte(root, body):
    doc = create_or_get_project("monopoly").write_prd(body)
    doc.approve()
    assert doc.body == body
    assert (root / "monopoly" / "prd.md").read_bytes().endswith(b"---\n" + body.encode())


def test_body_with_header_or_wrong_type_rejected():
    p = create_or_get_project("monopoly")
    with pytest.raises(ValueError):
        p.write_prd("---\nstatus: draft\n---\n# T")
    with pytest.raises(TypeError):
        p.write_prd(b"x")
    assert p.prd is None


def test_approve_refuses_malformed_document(root):
    p = create_or_get_project("monopoly")
    doc = p.write_prd("# T\n- **PRD-01** [oops]: x\n- **PRD-02**: y\n")
    with pytest.raises(DocumentFormatError) as e:
        doc.approve()
    assert [(q.file, q.line, q.id) for q in e.value.problems] == [
        ("prd.md", 5, "PRD-01"), ("prd.md", 6, "PRD-02"),
    ]
    assert "prd.md:5" in str(e.value) and doc.status == "draft"
    with pytest.raises(DocumentFormatError):
        p.needs
    doc = p.write_prd("- **PRD-01** [active]: x\n- **PRD-01** [active]: x\n- **PRD-02** [active]: y\n")
    with pytest.raises(DocumentFormatError, match="duplicate-id"):
        doc.approve()


@pytest.mark.parametrize(
    "header", ["", "---\nstatus: ok\n---\n", "---\n---\n", "---\nstatus: draft\nstatuts: x\n---\n"]
)
def test_invalid_header_on_disk_rejected(root, header):
    p = create_or_get_project("monopoly")
    (root / "monopoly" / "prd.md").write_text(header + "# T\n")
    for read in (lambda: p.prd.status, lambda: p.prd.body, lambda: p.needs, lambda: p.prd.approve()):
        with pytest.raises(DocumentFormatError):
            read()
    p.write_prd("# T\n").approve()  # rewriting repairs it


def test_not_utf8(root):
    p = create_or_get_project("monopoly")
    (root / "monopoly" / "prd.md").write_bytes(b"---\nstatus: draft\n---\n\xe9\n")
    with pytest.raises(DocumentFormatError, match="prd.md:4.*UTF-8"):
        p.needs


def test_documents_need_an_approved_prd():
    p = create_or_get_project("monopoly")
    def functional(): return p.write_functional_doc("proprietes", "PROP", PROPRIETES)
    def technical(): return p.write_technical_doc("stack", "# Stack\n")
    for write in (functional, technical):
        with pytest.raises(WorkflowError, match="no PRD"):
            write()
    prd = p.write_prd(PRD)
    for write in (functional, technical):
        with pytest.raises(WorkflowError, match="prd.md"):
            write()
    prd.approve()
    docs = [functional(), technical()]
    p.write_prd(PRD)
    for doc in docs:
        with pytest.raises(WorkflowError):
            doc.approve()


def test_prd_edited_by_hand_after_approval_no_longer_counts(root):
    p = with_prd()
    replace(p.prd.path, "case libre", "case")
    assert p.prd.status == "approved" and not p.prd.is_approved
    with pytest.raises(WorkflowError):
        p.write_technical_doc("stack", "")
    p.prd.approve()
    p.write_technical_doc("stack", "")


def test_status_approved_written_by_hand_is_not_an_approval():
    p = create_or_get_project("monopoly")
    p.write_prd(PRD)
    replace(p.prd.path, "status: draft", "status: approved")
    assert not p.prd.is_approved
    p.prd.approve()
    assert p.prd.is_approved


def test_functional_document(root):
    p = with_prd()
    doc = p.write_functional_doc("proprietes", "PROP", PROPRIETES)
    assert doc.path == root / "monopoly" / "fonctionnel" / "proprietes.md"
    assert (doc.domain, doc.prefix, doc.title, doc.status) == ("proprietes", "PROP", "Propriétés", "draft")
    assert p.functional_docs == [doc]
    assert [(r.id, r.sources, r.file) for r in p.rules] == [
        ("PROP-01", ("PRD-03",), "fonctionnel/proprietes.md"),
        ("PROP-04", ("PRD-04",), "fonctionnel/proprietes.md"),
    ]
    assert doc.rules == p.rules
    doc.approve()
    assert doc.is_approved


def test_changed_need_calls_for_a_new_approval():
    p = with_docs()
    doc = p.functional_docs[0]
    p.write_prd(PRD.replace("case libre", "case libre ou hypothéquée")).approve()
    assert doc.status == "approved" and not doc.is_approved
    doc.approve()
    assert doc.is_approved
    p.write_prd(p.prd.body.replace("# Monopoly", "# Autre titre")).approve()
    assert doc.is_approved


def test_functional_approval_refuses_unknown_needs():
    p = with_prd()
    doc = p.write_functional_doc("a", "AA", "- **AA-01** [active] (PRD-99): x\n")
    with pytest.raises(UnknownIdentifierError, match="PRD-99"):
        doc.approve()


def test_split_domain(root):
    p = with_prd()
    base = root / "monopoly" / "fonctionnel"
    p.write_functional_doc("proprietes", "PROP", "# Achat\n", name="achat")
    p.write_functional_doc("proprietes", "PROP", "# Propriétés\n")
    p.write_functional_doc("proprietes", "PROP", "# Loyers\n", name="loyers.md")
    (base / "index.md").write_text("généré, ignoré")
    assert [d.path.relative_to(base).as_posix() for d in p.functional_docs] == [
        "proprietes/achat.md", "proprietes/index.md", "proprietes/loyers.md",
    ]
    assert {d.domain for d in p.functional_docs} == {"proprietes"}


def test_moving_a_document_breaks_nothing(root):
    p = with_docs()
    rules = [r.id for r in p.rules]
    (root / "monopoly" / "fonctionnel" / "x").mkdir()
    p.functional_docs[0].path.rename(root / "monopoly" / "fonctionnel" / "x" / "y.md")
    assert [r.id for r in p.rules] == rules and p.functional_docs[0].is_approved


def test_one_prefix_per_domain():
    p = with_docs()
    with pytest.raises(ValueError, match="one prefix"):
        p.write_functional_doc("prison", "PROP", "")
    with pytest.raises(ValueError, match="one prefix"):
        p.write_functional_doc("proprietes", "PRI", "", name="achat")


@pytest.mark.parametrize(
    "domain", ["", ".", "..", "../x", "a/b", "a\\b", "/etc", "a\0", ".x", "a.md", "x\n", None,
               "index", "Index", "archive", "technique"],
)
def test_domain_names_that_escape_or_collide_rejected(root, domain):
    p = with_prd()
    with pytest.raises(ValueError):
        p.write_functional_doc(domain, "XX", "")
    assert p.functional_docs == [] and sorted(x.name for x in root.iterdir()) == ["monopoly"]


@pytest.mark.parametrize("name", ["", "..", "../x", "a/b", "..md", ".md", "index", "INDEX.md", 3, None])
def test_document_names_that_escape_or_collide_rejected(name):
    p = with_prd()
    with pytest.raises(ValueError):
        p.write_technical_doc(name, "")
    if name not in (None, "index", "INDEX.md"):
        with pytest.raises(ValueError):
            p.write_functional_doc("d", "DD", "", name=name)


@pytest.mark.parametrize("prefix", ["PRD", "TECH", "prop", "PROP-S", "", "1A", None])
def test_invalid_or_reserved_prefix_rejected(prefix):
    with pytest.raises(ValueError):
        with_prd().write_functional_doc("proprietes", prefix, "")


def test_rewriting_cannot_drop_an_identifier():
    p = with_docs()
    with pytest.raises(WorkflowError, match="PRD-04"):
        p.write_prd(PRD.replace("- **PRD-04** [active]: Un joueur paie un loyer chez un adversaire.\n", ""))
    with pytest.raises(WorkflowError, match="PROP-01, PROP-04"):
        p.write_functional_doc("proprietes", "PROP", "# Vide\n")
    assert p.prd.is_approved and p.functional_docs[0].is_approved
    # Moving the rules to other files of the domain is fine.
    p.write_functional_doc("proprietes", "PROP", PROPRIETES, name="tout")
    p.write_functional_doc("proprietes", "PROP", "# Vide\n")
    assert [r.id for r in p.rules] == ["PROP-01", "PROP-04"]


def test_wrong_kind_of_element_can_be_corrected():
    p = with_prd()
    p.write_functional_doc("proprietes", "PROP", "- **PRD-03** [active]: x\n")
    p.write_functional_doc("proprietes", "PROP", PROPRIETES).approve()


def test_next_id_counts_obsolete_malformed_and_cited_identifiers():
    p = with_prd()
    assert (p.next_id("PRD"), p.next_id("PROP"), p.next_id("PROP-S")) == ("PRD-05", "PROP-01", "PROP-S01")
    p.write_functional_doc(
        "proprietes", "PROP",
        "- **PROP-07** [obsolete] (PRD-12): x\n- **PROP-08**: y\n\nVoir PROP-99.\n",
    )
    assert (p.next_id("PRD"), p.next_id("PROP")) == ("PRD-13", "PROP-09")
    with pytest.raises(ValueError):
        p.next_id("prop")
