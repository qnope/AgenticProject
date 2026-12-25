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

TECHNICAL_DOMAIN = TECHNICAL_DIR  # technical stories that belong to no functional domain
ART_DOMAIN = ART_DIR  # stories that make assets
RESERVED_DOMAINS = ("index", ARCHIVE_DIR, TECHNICAL_DOMAIN, ART_DOMAIN)

NAME = r"\w[\w-]*"  # safe as a file or folder name: no separator, no dot


def markdown_name(name: str) -> str:
    """The file name of a document, given with or without its extension."""
    stem = str(name or "").removesuffix(".md")
    if not re.fullmatch(NAME, stem):
        raise ValueError(f"Invalid name {name!r}: use only letters, digits, '-' and '_'")
    return f"{stem}.md"
