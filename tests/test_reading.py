"""Reading of headers, identifiers and elements, and the Markdown generator."""
import random

import pytest

from agentic_project import DocumentFormatError, Element, FunctionalDoc, markdown
from agentic_project.elements import read_elements
from agentic_project.headers import FUNCTIONAL, PRD, STORY, read_header, render_header
from agentic_project.identifiers import ASSET, NEED, RULE, kind_of, next_identifier, sort_key
from agentic_project.identifiers import STORY as STORY_ID


def rules(text):
    return read_elements(text, RULE, "f.md", prefix="PROP")[0]


def problems(text, kind=RULE, first_line=1):
    with pytest.raises(DocumentFormatError) as e:
        read_elements(text, kind, "f.md", first_line, "ART" if kind == ASSET else "PROP")
    return [(p.line, p.code, p.id) for p in e.value.problems]


# -- identifiers -----------------------------------------------------------
@pytest.mark.parametrize(
    "identifier, kind",
    [
        ("PRD-03", NEED), ("PROP-04", RULE), ("PROP-S12", STORY_ID), ("P2-100", RULE),
        ("ART-12", ASSET), ("ART-S12", STORY_ID), ("PROP-4", None), ("PROP-004", None),
        ("PROP-00", None), ("prop-04", None), ("PROP-04\n", None), ("PROP-٠٤", None), (4, None),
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


# -- headers ---------------------------------------------------------------
HEADER = {"id": "PROP-S01", "title": "Payer: « 2e12 » 🎲", "kind": "feature", "status": "todo"}


@pytest.mark.parametrize("body", ["", "\n", "# T\r\nx\r\n", "a\n---\nb", "é\u2028\x0bx"])
def test_header_and_body_round_trip(body):
    data = {**HEADER, "covers": ["PROP-04"], "removes": [], "last_failure": "a\n---\nb: c"}
    text = render_header(data)
    assert read_header(text + body, STORY, "f.md") == (data, body, text.count("\n") + 1)


def test_header_layout():
    assert render_header({"status": "todo", "covers": ["PROP-04", "PROP-05"], "removes": []}) == (
        "---\nstatus: todo\ncovers: [PROP-04, PROP-05]\nremoves: []\n---\n"
    )


@pytest.mark.parametrize(
    "text, line",
    [
        ("# No header", 1), ("---\nstatus: draft\n", 1), ("", 1), ("\n---\nstatus: draft\n---\n", 1),
        ("---\nstatus: draft\nb: x: y\n---\n", 3), ("---\n- a\n---\n", 1), ("---\n---\n", 1),
        ("---\nstatus: 2024-99-99\n---\n", 1), ("---\nstatus: !!python/object:os.system x\n---\n", 2),
        ("---\nstatus: ok\n---\n", 1), ("---\nstatus: draft\nstatuts: x\n---\n", 1), ("---\n1: x\n---\n", 1),
    ],
)
def test_wrong_header(text, line):
    with pytest.raises(DocumentFormatError) as e:
        read_header(text, PRD, "f.md")
    assert [p.line for p in e.value.problems][0] == line


@pytest.mark.parametrize(
    "kind, change, word",
    [
        (STORY, {"id": "PROP-01"}, "PROP-S12"), (STORY, {"title": " "}, "non-empty line"),
        (STORY, {"title": "a\nb"}, "non-empty line"), (STORY, {"kind": "bug"}, "technical"),
        (STORY, {"covers": "PROP-01"}, "list of identifiers"), (STORY, {"covers": ["x"]}, "list of identifiers"),
        (STORY, {"kind": "asset"}, "asset stories only"), (STORY, {"id": "ART-S01"}, "asset stories only"),
        (STORY, {"started_rules": {"x": "y"}}, "fingerprint"),
        (FUNCTIONAL, {"prefix": "PRD"}, "reserved"), (FUNCTIONAL, {"prefix": "prop"}, "capital"),
        (FUNCTIONAL, {"domain": "Index"}, "reserved"), (FUNCTIONAL, {"domain": "../x"}, "domain name"),
    ],
)
def test_wrong_header_values(kind, change, word):
    good = HEADER if kind == STORY else {"domain": "d", "prefix": "DD", "status": "draft"}
    read_header(render_header(good), kind, "f.md")
    with pytest.raises(DocumentFormatError, match=word) as e:
        read_header(render_header({**good, **change}), kind, "f.md")
    assert len(e.value.problems) == 1


# -- elements --------------------------------------------------------------
def test_rule_with_several_sources_and_continuation():
    first, second = rules(
        "- **PROP-04** [active] (PRD-03, PRD-04): Le loyer double\n  si le groupe est complet.\r\n\n"
        "  - voir PROP-01\n\nTexte libre.\n### Prison\n- **PROP-05** [obsolete] : Sans source.\n"
    )
    assert first.sources == ["PRD-03", "PRD-04"] and second.sources == []
    assert first.text == "Le loyer double\nsi le groupe est complet.\n\n- voir PROP-01"
    assert (first.line, second.line, first.group, second.group) == (1, 8, "", "Prison")
    assert first.is_active and not second.is_active


def test_fingerprint_ignores_everything_but_the_words():
    (a,) = rules("- **PROP-04** [active] (PRD-03): Le loyer double.")
    (b,) = rules("- **PROP-09** [obsolete] (PRD-04):  Le\n    loyer\tdouble.")
    (c,) = rules("- **PROP-04** [active] (PRD-03): Le loyer triple.")
    assert a.fingerprint == b.fingerprint != c.fingerprint


def test_citations_and_code_define_nothing():
    text = """Voir **PROP-01** et PROP-02.
- Voir **PROP-01** [active]: non.
- **Important**: rien.
- **UTF-8**: encodage.
- [ ] à faire

```markdown
- **PROP-01** [active] (PRD-01): exemple
~~~
- **PROP-02** [oops]
```
~~~~
```
- **PROP-01** [oops]
~~~~"""
    assert read_elements(text, RULE, prefix="PROP") == ([], text)


def test_code_block_inside_a_rule_belongs_to_it():
    first, second = rules(
        "- **PROP-01** [active] (PRD-01): Exemple :\n  ```\n  - **PROP-02** [active] (PRD-01): non\nnu\n  ```\n"
        "- **PROP-03** [active] (PRD-01): oui\n"
    )
    assert "PROP-02" in first.text and "nu" in first.text and second.id == "PROP-03"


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
    assert problems(f"texte\n{line}\n", first_line=10) == [(11, code, identifier)]


def test_every_malformed_line_is_reported():
    text = "- **PROP-01** [active] (PRD-01): a\n  - **PROP-02** [active] (PRD-01): b\n- **PROP-3**: c\n"
    assert problems(text) == [(2, "malformed-item", "PROP-02"), (3, "malformed-item", "PROP-3")]
    text = "- **PRD-01** [active] (PRD-02): a\n- **PROP-02** [active]: b\n"
    assert problems(text, NEED) == [(1, "malformed-item", "PRD-01"), (2, "malformed-item", "PROP-02")]


def test_element_markdown():
    need = Element("Acheter.", id="PRD-01", status="obsolete")
    rule = Element("Doubler\nle loyer.", id="PROP-04", sources=["PRD-01", "PRD-02"])
    assert need.to_markdown() == "- **PRD-01** [obsolete]: Acheter."
    assert rule.to_markdown() == "- **PROP-04** [active] (PRD-01, PRD-02): Doubler\n  le loyer."
    assert Element.from_markdown(need.to_markdown()) == need
    assert Element.from_markdown(rule.to_markdown()) == rule
    for text in ("", "bla", "- **PRD-01**: x", "- **PRD-01** [active]: x\n- **PRD-02** [active]: y",
                 "- **PRD-01** [active]: x\n\nbla"):
        with pytest.raises(ValueError):
            Element.from_markdown(text)
    with pytest.raises(ValueError, match="no identifier"):
        Element("x").to_markdown()


# -- specification of an asset ---------------------------------------------
IMAGE = ("- type: image", "- format: png")


def asset(*lines, head="- **ART-12** [active] (PROP-01): Pion."):
    return "\n".join([head, *(f"  {line}" for line in lines)])


def test_text_and_specification_can_be_mixed():
    text = asset("Vu de dessus.", "- type: sound", "", "- format: ogg", "- duration: 0.2-1",
                 "Bois : clair.", "- loop: false", "- max_kb: 200")
    found = Element.from_markdown(text)
    assert found.text == "Pion.\nVu de dessus.\n\nBois : clair."
    assert found.spec == {"type": "sound", "format": "ogg", "duration": (0.2, 1.0), "loop": False, "max_kb": 200}
    assert Element.from_markdown(found.to_markdown()) == found
    code = Element.from_markdown(asset(*IMAGE, "```", "- taille: 3", "```"))
    assert "- taille: 3" in code.text


@pytest.mark.parametrize(
    "lines, word",
    [
        ((*IMAGE, "- taille: 4x4"), "taille"),
        ((*IMAGE, "- Size: 4x4"), "Size"),
        ((*IMAGE, "- size: 4x4", "- size: 4x4"), "twice"),
        ((*IMAGE, "* size: 4x4"), "malformed specification"),
        ((*IMAGE, "size: 4x4"), "malformed specification"),
        ((*IMAGE, "- size: 4*4"), "256x64"),
        ((*IMAGE, "- size: 0x4"), "256x64"),
        ((*IMAGE, "- size: 99999x4"), "at most"),
        ((*IMAGE, "- size: 10x4", "- grid: 3x1"), "does not divide"),
        ((*IMAGE, "- alpha: oui"), "true or false"),
        ((*IMAGE, "- duration: 1-2"), "does not apply"),
        ((*IMAGE, "- max_kb: -1"), "positive integer"),
        ((*IMAGE, "- variants: rouge, ../bleu"), "names"),
        ((*IMAGE, "- variants: rouge, Rouge"), "different names"),
        ((*IMAGE, "- variants:"), "names"),
        (("- type: image", "- format: jpg", "- alpha: true"), "transparency"),
        (("- type: image", "- format: wav"), "cannot be wav"),
        (("- type: video", "- format: png"), "video"),
        (("- type: sound", "- format: wav", "- duration: 2-1"), "minimum-maximum"),
        (("- type: sound", "- format: wav", "- duration: 0-0"), "minimum-maximum"),
        (("- type: font", "- format: ttf", "- size: 4x4"), "does not apply"),
        (("- type: image",), "no `format`"),
        ((), "no `type`.*no `format`"),
    ],
)
def test_wrong_specification(lines, word):
    assert problems(asset(*lines), ASSET) == [(1, "malformed-item", "ART-12")]
    with pytest.raises(DocumentFormatError, match=word):
        Element.from_markdown(asset(*lines))


def test_fingerprint_covers_text_and_specification():
    def fingerprint(*lines, **kw): return Element.from_markdown(asset(*lines, **kw)).fingerprint
    base = fingerprint(*IMAGE, "- size: 4x4", "- variants: a, b")
    assert fingerprint("- variants: b,  a", "- size: 4 x 4", *IMAGE) == base
    assert fingerprint(*IMAGE, "- size: 8x4", "- variants: a, b") != base
    head = "- **ART-12** [active]: Dé."
    assert fingerprint(*IMAGE, "- size: 4x4", "- variants: a, b", head=head) != base


# -- Markdown --------------------------------------------------------------
@pytest.mark.parametrize(
    "content",
    [
        [], "texte\n\n| a |", ["un", "deux\nlignes\n\n- sous-puce"], {"A": ["x"], "B": {"C": "y", "D": []}},
        {"": "avant", "A": "```\n### code\n```"},
    ],
)
def test_content_round_trip(content):
    assert markdown.parse(markdown.render(content)) == content


def test_wrong_content():
    for content in ({"A\nB": "x"}, {" ": "x"}, [""], [["x"]], {"A": "x", "": "y"}):
        with pytest.raises(ValueError):
            markdown.render(content)
    for content in (None, 3, {"A": None}):
        with pytest.raises(TypeError):
            markdown.render(content)
    assert markdown.heading("x", 9) == "###### x"


# -- no loss ---------------------------------------------------------------
LINES = [
    "# Titre", "## Contexte", "## Parcours", "## Règles métier", "## Hors périmètre", "## Glossaire",
    "### Groupe", "#### Sous-groupe", "", "", "texte", "  indenté", "- puce", "  suite", "* étoile", "1. un",
    "- **PROP-01** [active] (PRD-01): a", "- **PROP-02** [obsolete] (PRD-01): b", "- **PROP-03** [active]: c",
    "```", "~~~", "    code", "| a | b |", "> cité", "## C#", "texte  ", "\ttab",
]


def words(text):
    """Every word of the body, leaving out the headings: those of a group may be repeated."""
    lines = text.split("---\n", 2)[2].split("\n")
    return sorted(w for line in lines if not line.startswith("#") for w in line.split())


@pytest.mark.parametrize("seed", range(4))
def test_random_files_are_read_and_written_without_loss(seed):
    pick = random.Random(seed)
    header = "---\ndomain: d\nprefix: PROP\nstatus: draft\n---\n"
    written = 0
    for _ in range(1000):
        text = header + "\n".join(pick.choices(LINES, k=pick.randint(1, 14)))
        try:
            again = FunctionalDoc.from_markdown(text).to_markdown()
        except ValueError:  # malformed, or refused because something would be lost
            continue
        written += 1
        assert words(again) == words(text), text
        assert FunctionalDoc.from_markdown(again).to_markdown() == again
    assert written > 200
