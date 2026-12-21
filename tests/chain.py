"""Helpers to build a small document chain in tests."""
from agentic_project import create_or_get_project

PRD = """# Monopoly

## Besoins
- **PRD-03** [active]: Un joueur peut acheter une case libre.
- **PRD-04** [active]: Un joueur paie un loyer chez un adversaire.
"""

PROPRIETES = """# Propriétés

## Règles métier
- **PROP-01** [active] (PRD-03): On ne peut acheter qu'une case libre.
- **PROP-04** [active] (PRD-04): Le loyer double si le propriétaire a tout le groupe.
"""


def with_prd(body=PRD):
    project = create_or_get_project("monopoly")
    project.write_prd(body).approve()
    return project


def with_docs(prd=PRD, rules=PROPRIETES):
    project = with_prd(prd)
    project.write_functional_doc("proprietes", "PROP", rules).approve()
    project.write_technical_doc("donnees", "# Données\n").approve()
    return project


def replace(path, old, new):
    """Edit a file by hand, as an agent would."""
    text = path.read_bytes().decode()
    assert old in text
    path.write_bytes(text.replace(old, new).encode())
