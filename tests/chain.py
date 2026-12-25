"""Helpers to build a small document chain in tests."""
from agentic_project import StoryDoc, create_or_get_project
from agentic_project.headers import render_header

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


def put(project, file, body, **header):
    """Write a draft by hand, as an agent would, and read it."""
    path = project.path / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((render_header({**header, "status": "draft"}) + body).encode())
    documents = [project.prd, *project.functional_docs, *project.technical_docs, project.art_direction]
    return next(d for d in documents if d and d.path == path)


def write_prd(project, body):
    return put(project, "prd.md", body)


def write_functional(project, domain, prefix, body, name=None):
    file = f"{domain}/{name}" if name else domain
    return put(project, f"fonctionnel/{file}.md", body, domain=domain, prefix=prefix)


def write_technical(project, name, body):
    return put(project, f"technique/{name}.md", body)


def new_story(project, domain, title, sentence="", covers=(), **fields):
    fields = {"criteria": ["Oui."], **fields}
    return project.write(
        StoryDoc(domain=domain, title=title, sentence=sentence or "Texte.", covers=covers, **fields)
    )


def finish(*stories):
    for story in stories:
        story.start()
        story.mark_as_done()


def change(project, identifier, **values):
    """Change an element through the API, and approve its document."""
    (document,) = project.snapshot().defining([identifier])
    for name, value in values.items():
        setattr(document.element(identifier), name, value)
    project.write(document).approve()


def add(project, kind, *elements):
    """Add elements to the first document of a kind; return their identifiers."""
    with project.lock():
        document = project.snapshot().read(kind)[0]
        document.elements.extend(elements)
        project.write(document)
    return [e.id for e in document.elements[-len(elements):]]


def with_prd(body=PRD):
    project = create_or_get_project("monopoly")
    write_prd(project, body).approve()
    return project


def with_docs(prd=PRD, rules=PROPRIETES):
    project = with_prd(prd)
    write_functional(project, "proprietes", "PROP", rules).approve()
    write_technical(project, "donnees", "# Données\n").approve()
    return project


def replace(path, old, new):
    """Edit a file by hand, as an agent would."""
    text = path.read_bytes().decode()
    assert old in text
    path.write_bytes(text.replace(old, new).encode())
