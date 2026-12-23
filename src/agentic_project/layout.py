"""Names of the files and folders of a project, all in one place."""
from __future__ import annotations

import re

PRD_FILE = "prd.md"
FUNCTIONAL_DIR = "fonctionnel"
TECHNICAL_DIR = "technique"
BACKLOG_DIR = "backlog"
ARCHIVE_DIR = "archive"  # inside BACKLOG_DIR
INDEX_FILE = "index.md"  # generated at the top of FUNCTIONAL_DIR, TECHNICAL_DIR and ART_DIR
MATRIX_FILE = "matrice.json"

# Optional artistic branch
ART_DIR = "artistique"
ART_DIRECTION_FILE = "direction.md"  # these three are inside ART_DIR
REFERENCES_DIR = "references"
INVENTORY_DIR = "inventaire"
ASSETS_DIR = "assets"
MANIFEST_FILE = "manifeste.json"  # generated; these four are inside ASSETS_DIR
PLACEHOLDERS_DIR = "provisoires"  # generated
PENDING_DIR = "en_attente"  # delivered, not accepted yet
RECORD_FILE = "fiche.md"  # inside the folder of each delivered or accepted asset

DEFAULT_VARIANT = "default"  # name of the only file of an asset without variants

TECHNICAL_FILE = "technique"  # the only technical document, until it is worth splitting

# Headings of each kind of file, in the order of its template, by field name
PRD_HEADINGS = {
    "problem": "Problème",
    "users": "Utilisateurs",
    "needs": "Besoins",
    "out_of_scope": "Hors périmètre",
    "constraints": "Contraintes",
    "success_criteria": "Critères de succès",
    "art_direction": "Intention artistique",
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
ART_DIRECTION_HEADINGS = {
    "mood": "Ambiance",
    "references": "Références",
    "palette": "Palette",
    "shapes": "Formes et proportions",
    "lighting": "Lumière et matières",
    "typography": "Typographie",
    "animation": "Animation",
    "sound": "Ambiance sonore",
    "generation": "Consignes de génération",
    "forbidden": "Interdits",
}
ASSET_HEADINGS = {"assets": "Assets"}
STORY_HEADINGS = {
    "criteria": "Critères d'acceptation",
    "notes": "Notes techniques",
    "out_of_scope": "Hors périmètre",
}

# Technical stories that belong to no functional domain (project skeleton...).
TECHNICAL_DOMAIN = TECHNICAL_DIR
TECHNICAL_PREFIX = "TECH"

# Stories that make assets.
ART_DOMAIN = ART_DIR

RESERVED_DOMAINS = ("index", ARCHIVE_DIR, TECHNICAL_DOMAIN, ART_DOMAIN)
_NAME_RE = re.compile(r"\w[\w-]*")


def is_name(value: object) -> bool:
    """Whether `value` is safe as a file or folder name: no separator, no dot."""
    return isinstance(value, str) and _NAME_RE.fullmatch(value) is not None


def is_functional_domain(value: object) -> bool:
    return is_name(value) and value.casefold() not in RESERVED_DOMAINS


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
