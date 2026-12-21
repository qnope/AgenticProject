import textwrap

import pytest

from agentic_project import front_matter
from agentic_project.identifiers import NEED, RULE, STORY, kind_of, next_identifier, sort_key
from agentic_project.items import parse_items


def rules(text, **kw):
    return parse_items(textwrap.dedent(text), RULE, "f.md", prefix="PROP", **kw)


def problems(text, kind=RULE):
    parsed = parse_items(textwrap.dedent(text), kind, "f.md", prefix="PROP")
    return [(p.line, p.code, p.id) for p in parsed.problems]


# -- identifiers -----------------------------------------------------------
@pytest.mark.parametrize(
    "identifier, kind",
    [
        ("PRD-03", NEED), ("PROP-04", RULE), ("PROP-S12", STORY), ("P2-100", RULE),
        ("PROP-4", None), ("PROP-004", None), ("PROP-00", None), ("prop-04", None),
        ("PROP-04\n", None), ("PROP-٠٤", None), (4, None),
    ],
)
def test_kind_of(identifier, kind):
    assert kind_of(identifier) == kind


def test_identifiers_order_and_next():
    assert sorted(["P-100", "P-S01", "P-99"], key=sort_key) == ["P-99", "P-100", "P-S01"]
    used = {"PROP-99", "PROP-S03", "PRO-200"}
    assert next_identifier("PROP", used) == "PROP-100"
    assert next_identifier("PROP-S", used) == "PROP-S04"
    assert next_identifier("NEW", used) == "NEW-01"
    with pytest.raises(ValueError):
        next_identifier("prop", used)


# -- front matter ----------------------------------------------------------
@pytest.mark.parametrize("body", ["", "\n", "# T\r\nx\r\n", "a\n---\nb", "é\u2028\x0bx"])
def test_header_and_body_round_trip(body):
    data = {
        "id": "PROP-S01", "title": "Payer: « 2e12 » 🎲", "covers": ["PROP-04"], "removes": [],
        "note": "a\n---\nb: c", "hashes": {"PROP-04": "123456789012"}, "domain": "no",
    }
    header, read, line = front_matter.split(front_matter.render(data) + body)
    assert (front_matter.parse(header)[0], read) == (data, body)
    assert line == front_matter.render(data).count("\n") + 1


def test_header_layout():
    assert front_matter.render({"status": "todo", "covers": ["PROP-04", "PROP-05"], "removes": []}) == (
        "---\nstatus: todo\ncovers: [PROP-04, PROP-05]\nremoves: []\n---\n"
    )


@pytest.mark.parametrize("text", ["# No header", "---\nstatus: draft\n", "", "\n---\na: 1\n---\n"])
def test_missing_header(text):
    assert front_matter.split(text) == (None, text, 1)


@pytest.mark.parametrize(
    "header, line",
    [
        ("a: 1\nb: x: y", 3), ("a: 1\na: 2", 3), ("- a", 1), ("", 1), ("d: 2024-99-99", 1),
        ("a: !!python/object:os.system x", 2),
    ],
)
def test_invalid_header_is_located(header, line):
    with pytest.raises(front_matter.FrontMatterError) as e:
        front_matter.parse(header)
    assert e.value.line == line


# -- needs and rules -------------------------------------------------------
def test_needs():
    parsed = parse_items(
        "# T\n- **PRD-03** [active]: Un joueur achète.\n- **PRD-07** [obsolete] : Prison.\n",
        NEED, "prd.md", first_line=4,
    )
    assert [(n.id, n.status, n.text, n.line) for n in parsed.items] == [
        ("PRD-03", "active", "Un joueur achète.", 5),
        ("PRD-07", "obsolete", "Prison.", 6),
    ]
    assert parsed.problems == []


def test_rule_with_several_sources_and_continuation():
    parsed = rules("""\
        - **PROP-04** [active] (PRD-03, PRD-04): Le loyer double
          si le groupe est complet.

          - voir PROP-01

        Texte libre.
        - **PROP-05** [active]: Sans source.
        """)
    first, second = parsed.items
    assert first.sources == ("PRD-03", "PRD-04") and second.sources == ()
    assert first.text == "Le loyer double\nsi le groupe est complet.\n\n- voir PROP-01"
    assert (first.line, first.end_line, second.line) == (1, 4, 7)
    assert parsed.problems == []


def test_fingerprint_ignores_everything_but_the_words():
    a = rules("- **PROP-04** [active] (PRD-03): Le loyer double.").items[0]
    b = rules("- **PROP-09** [obsolete] (PRD-04):  Le\n    loyer\tdouble.").items[0]
    c = rules("- **PROP-04** [active] (PRD-03): Le loyer triple.").items[0]
    assert a.fingerprint == b.fingerprint != c.fingerprint


def test_citations_and_code_define_nothing():
    parsed = rules("""\
        Voir **PROP-01** et PROP-02.
        - Voir **PROP-01** [active]: non.
        - **Important**: rien.
        - **UTF-8**: encodage.

        ```markdown
        - **PROP-01** [active] (PRD-01): exemple
        ~~~
        - **PROP-02** [oops]
        ```
        ~~~~
        ```
        - **PROP-01** [oops]
        ~~~~

            - **PROP-01** [active] (PRD-01): code indenté
        """)
    assert parsed.items == [] and parsed.problems == []


def test_code_block_inside_a_rule_belongs_to_it():
    parsed = rules("""\
        - **PROP-01** [active] (PRD-01): Exemple :
          ```
          - **PROP-02** [active] (PRD-01): non
          ```
        - **PROP-03** [active] (PRD-01): oui
        """)
    assert [(r.id, r.end_line) for r in parsed.items] == [("PROP-01", 4), ("PROP-03", 5)]
    assert "PROP-02" in parsed.items[0].text and parsed.problems == []


@pytest.mark.parametrize(
    "line, code, identifier",
    [
        ("- **PROP-04** (PRD-03): sans statut", "malformed-item", "PROP-04"),
        ("- **PROP-04**: sans statut", "malformed-item", "PROP-04"),
        ("- **PROP-04** texte", "malformed-item", "PROP-04"),
        ("- **PROP-04** [active] (PRD-03) sans deux-points", "malformed-item", "PROP-04"),
        ("- **PROP-04** [active] (PRD-03):", "malformed-item", "PROP-04"),
        ("- **PROP-04** [active] (PRD-3): x", "malformed-item", "PROP-04"),
        ("- **PROP-04** [active] (PRD-03,): x", "malformed-item", "PROP-04"),
        ("- **PROP-04** [actif] (PRD-03): x", "unknown-status", "PROP-04"),
        ("- **PROP-04 [active]** (PRD-03): x", "malformed-item", "PROP-04"),
        ("- **PROP-4** [active] (PRD-03): x", "malformed-item", "PROP-4"),
        ("- **PROP-4**: x", "malformed-item", "PROP-4"),
        ("- **prop-04** [active] (PRD-03): x", "malformed-item", "prop-04"),
        ("- **PROP04** [active] (PRD-03): x", "malformed-item", "PROP04"),
        ("- PROP-04 [active] (PRD-03): x", "malformed-item", None),
        ("* **PROP-04** [active] (PRD-03): x", "malformed-item", "PROP-04"),
        ("  - **PROP-04** [active] (PRD-03): x", "malformed-item", "PROP-04"),
        ("- **PRD-04** [active]: x", "malformed-item", "PRD-04"),
        ("- **PROP-S04** [active]: x", "malformed-item", "PROP-S04"),
        ("```\n- **PROP-04** [active] (PRD-03): x", "unclosed-code-block", None),
    ],
)
def test_malformed_lines_are_reported(line, code, identifier):
    parsed = parse_items(f"texte\n{line}\n", RULE, "f.md", first_line=10, prefix="PROP")
    assert [(p.line, p.code, p.id, p.file) for p in parsed.problems] == [(11, code, identifier, "f.md")]
    assert parsed.items == []


def test_definition_swallowed_by_another_is_reported():
    text = "- **PROP-01** [active] (PRD-01): a\n  - **PROP-02** [active] (PRD-01): b\n"
    assert problems(text) == [(2, "malformed-item", "PROP-02")]


def test_need_with_source_or_wrong_prefix():
    text = "- **PRD-01** [active] (PRD-02): a\n- **PROP-02** [active]: b\n"
    assert problems(text, NEED) == [(1, "malformed-item", "PRD-01"), (2, "malformed-item", "PROP-02")]


def test_crlf_files():
    parsed = rules("- **PROP-01** [active] (PRD-01): a\r\n  b\r\n")
    assert parsed.items[0].text == "a\nb"
