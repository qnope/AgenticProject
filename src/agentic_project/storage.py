"""Schema validation and file helpers shared by Project and Task."""
from __future__ import annotations

import json
import os
import tempfile
from importlib import resources
from pathlib import Path

import jsonschema

from .errors import CyclicDependencyError, InvalidProjectError


def _schema() -> dict:
    text = resources.files(__package__).joinpath("project.schema.json").read_text("utf-8")
    return json.loads(text)


def validate(data: dict) -> None:
    try:
        jsonschema.validate(data, _schema())
    except jsonschema.ValidationError as e:
        raise InvalidProjectError(f"Invalid project.json: {e.message}") from e
    check_acyclic(data["tasks"])


def check_acyclic(tasks: list[dict]) -> None:
    n = len(tasks)
    for i, t in enumerate(tasks):
        for d in t["depends_on"]:
            if d >= n:
                raise CyclicDependencyError(f"Task {i} depends on unknown task {d}")
    state = [0] * n  # 0 = unvisited, 1 = in progress, 2 = done
    for start in range(n):
        if state[start]:
            continue
        stack = [(start, iter(tasks[start]["depends_on"]))]
        state[start] = 1
        while stack:
            node, it = stack[-1]
            for dep in it:
                if state[dep] == 1:
                    raise CyclicDependencyError(f"Dependency cycle involving task {dep}")
                if state[dep] == 0:
                    state[dep] = 1
                    stack.append((dep, iter(tasks[dep]["depends_on"])))
                    break
            else:
                state[node] = 2
                stack.pop()


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
