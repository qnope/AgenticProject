"""Names of the files and folders of a project, all in one place."""
from __future__ import annotations

import re

PRD_FILE = "prd.md"
FUNCTIONAL_DIR = "fonctionnel"
TECHNICAL_DIR = "technique"
BACKLOG_DIR = "backlog"
ARCHIVE_DIR = "archive"  # inside BACKLOG_DIR
INDEX_FILE = "index.md"  # generated at the top of FUNCTIONAL_DIR and TECHNICAL_DIR
MATRIX_FILE = "matrice.json"

TECHNICAL_FILE = "technique"  # the only technical document, until it is worth splitting

# Headings of each kind of file, in the order of its template, by field name
PRD_HEADINGS = {
    "problem": "Problème",
    "users": "Utilisateurs",
    "needs": "Besoins",
    "out_of_scope": "Hors périmètre",
    "constraints": "Contraintes",
    "success_criteria": "Critères de succès",
}
FUNCTIONAL_HEADINGS = {
    "context": "Contexte",
    "journey": "Parcours",
    "rules": "Règles métier",
    "error_cases": "Cas d'erreur et cas limites",
    "out_of_scope": "Hors périmètre",
}
TECHNICAL_HEADINGS = {
    "stack": "Stack",
    "data_model": "Modèle de données",
    "api": "API",
    "structure": "Structure du dépôt",
    "conventions": "Conventions",
    "tests": "Tests",
    "decisions": "Décisions",
}
STORY_HEADINGS = {
    "criteria": "Critères d'acceptation",
    "notes": "Notes techniques",
    "out_of_scope": "Hors périmètre",
}

# Technical stories that belong to no functional domain (project skeleton...).
TECHNICAL_DOMAIN = TECHNICAL_DIR
TECHNICAL_PREFIX = "TECH"

_RESERVED_DOMAINS = {"index", ARCHIVE_DIR, TECHNICAL_DOMAIN}
_NAME_RE = re.compile(r"\w[\w-]*")


def is_name(value: object) -> bool:
    """Whether `value` is safe as a file or folder name: no separator, no dot."""
    return isinstance(value, str) and _NAME_RE.fullmatch(value) is not None


def is_functional_domain(value: object) -> bool:
    return is_name(value) and value.casefold() not in _RESERVED_DOMAINS


def check_name(value: object, what: str) -> None:
    if not is_name(value):
        raise ValueError(
            f"Invalid {what} name {value!r}: use only letters, digits, '-' and '_'"
        )


def check_functional_domain(value: object) -> None:
    check_name(value, "domain")
    if not is_functional_domain(value):
        raise ValueError(f"The domain name {value!r} is reserved")


def markdown_name(value: str) -> str:
    """The file name of a document given with or without its extension."""
    return value if value.endswith(".md") else f"{value}.md"
