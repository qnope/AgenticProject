"""Core of the library: projects, tasks and their persistence."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .errors import CyclicDependencyError, InvalidProjectError, SpecAlreadyExistsError
from .storage import validate, write_atomic
from .task import DONE, Task

ENV_ROOT = "AGENTIC_PROJECTS_PATH"

SPEC_NOT_CREATED = "NotCreated"
SPEC_DRAFT = "Draft"
SPEC_APPROVED = "Approved"


def projects_root() -> Path:
    env = os.environ.get(ENV_ROOT)
    return Path(env) if env else Path.home() / "AgenticProjects"


class Project:
    def __init__(self, path: Path, data: dict) -> None:
        self._path = path
        self._data = data

    # -- paths -------------------------------------------------------------
    @property
    def path(self) -> Path:
        return self._path

    @property
    def _json_path(self) -> Path:
        return self._path / "project.json"

    @property
    def _spec_path(self) -> Path:
        return self._path / "spec.md"

    def _task_path(self, index: int) -> Path:
        return self._path / "tasks" / f"task_{index}.md"

    # -- persistence -------------------------------------------------------
    def _save(self, data: dict) -> None:
        validate(data)
        write_atomic(self._json_path, json.dumps(data, indent=2) + "\n")
        self._data = data

    def _update_task(self, index: int, state: str) -> None:
        data = json.loads(json.dumps(self._data))
        data["tasks"][index]["state"] = state
        self._save(data)

    @classmethod
    def _load(cls, path: Path) -> Project:
        try:
            data = json.loads((path / "project.json").read_text("utf-8"))
        except json.JSONDecodeError as e:
            raise InvalidProjectError(f"project.json is not valid JSON: {e}") from e
        validate(data)
        return cls(path, data)

    # -- API ---------------------------------------------------------------
    @property
    def name(self) -> str:
        return self._data["name"]

    @property
    def spec_state(self) -> str:
        return self._data["spec_state"]

    @property
    def specification(self) -> str | None:
        if not self._spec_path.exists():
            return None
        return self._spec_path.read_text("utf-8")

    def create_specification(self, content: str) -> None:
        if self._spec_path.exists():
            raise SpecAlreadyExistsError(f"{self._spec_path} already exists")
        write_atomic(self._spec_path, content)
        data = json.loads(json.dumps(self._data))
        data["spec_state"] = SPEC_DRAFT
        self._save(data)

    def approve_specification(self) -> None:
        if self.spec_state == SPEC_NOT_CREATED:
            raise ValueError("No specification to approve")
        data = json.loads(json.dumps(self._data))
        data["spec_state"] = SPEC_APPROVED
        self._save(data)

    def create_task(
        self, content: str, depends_on: list[int] | None = None, name: str | None = None
    ) -> Task:
        depends = list(depends_on or [])
        index = len(self._data["tasks"])
        for d in depends:
            if isinstance(d, bool) or not isinstance(d, int):
                raise TypeError("depends_on must contain integers")
            if d == index:
                raise CyclicDependencyError("A task cannot depend on itself")
            if d < 0 or d > index:
                raise CyclicDependencyError(f"Unknown task index {d}")
        depends = sorted(set(depends))
        if name is None:
            first = next((l.strip() for l in content.splitlines() if l.strip()), "")
            name = first.lstrip("#").strip() or f"Task {index}"
        data = json.loads(json.dumps(self._data))
        data["tasks"].append({"name": name, "state": "Todo", "depends_on": depends})
        validate(data)  # also rejects cycles before anything is written
        write_atomic(self._task_path(index), content)
        self._save(data)
        return Task(self, index)

    @property
    def tasks(self) -> list[Task]:
        return [Task(self, i) for i in range(len(self._data["tasks"]))]

    @property
    def available_tasks(self) -> list[Task]:
        ts = self._data["tasks"]
        return [
            Task(self, i)
            for i, t in enumerate(ts)
            if t["state"] != DONE and all(ts[d]["state"] == DONE for d in t["depends_on"])
        ]

    def __repr__(self) -> str:
        return f"Project({self.name!r})"


def create_or_get_project(name: str) -> Project:
    if (
        not name
        or name in (".", "..")
        or "/" in name
        or "\\" in name
        or "\0" in name
    ):
        raise ValueError(f"Invalid project name: {name!r}")
    path = projects_root() / name
    if (path / "project.json").exists():
        return Project._load(path)
    project = Project(path, {"name": name, "spec_state": SPEC_NOT_CREATED, "tasks": []})
    (path / "tasks").mkdir(parents=True, exist_ok=True)
    project._save(project._data)
    return project
