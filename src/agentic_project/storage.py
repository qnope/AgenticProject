"""Schema validation and file helpers shared by the whole library."""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from functools import lru_cache
from importlib import resources
from pathlib import Path

import jsonschema

from .errors import InvalidProjectError


@lru_cache(maxsize=None)
def _validator() -> jsonschema.protocols.Validator:
    text = resources.files(__package__).joinpath("project.schema.json").read_text("utf-8")
    schema = json.loads(text)
    cls = jsonschema.validators.validator_for(schema)
    cls.check_schema(schema)
    return cls(schema)


def validate(data: dict) -> None:
    try:
        _validator().validate(data)
    except jsonschema.ValidationError as e:
        raise InvalidProjectError(f"Invalid project.json: {e.message}") from e


def read_text(path: Path) -> str:
    """Read a UTF-8 file without newline translation (round-trips write_atomic)."""
    return path.read_bytes().decode("utf-8")


def file_hash(path: Path) -> str:
    """SHA-256 of a file of any size."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def write_atomic(path: Path, text: str) -> None:
    """Durably replace `path` with `text` (UTF-8, newlines written as given)."""
    write_bytes_atomic(path, text.encode("utf-8"))


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Durably replace `path` with `data`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    # os.open with 0o666 lets the umask apply, unlike mkstemp's fixed 0o600.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
