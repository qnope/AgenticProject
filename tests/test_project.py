import json

import pytest

from agentic_project import (
    CyclicDependencyError,
    InvalidProjectError,
    SpecAlreadyExistsError,
    create_or_get_project,
    projects_root,
)
from agentic_project.storage import check_acyclic as _check_acyclic


def read_json(root, name="P"):
    return json.loads((root / name / "project.json").read_text())


def test_root_from_env(root):
    assert projects_root() == root


def test_root_default(monkeypatch, tmp_path):
    monkeypatch.delenv("AGENTIC_PROJECTS_PATH")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert projects_root().name == "AgenticProjects"


def test_create_and_reload(root):
    p = create_or_get_project("P")
    assert p.name == "P"
    assert read_json(root) == {"name": "P", "spec_state": "NotCreated", "tasks": []}
    assert (root / "P" / "tasks").is_dir()
    p.create_task("a", [])
    assert len(create_or_get_project("P").tasks) == 1


@pytest.mark.parametrize("bad", ["", "..", "a/b", "."])
def test_invalid_names(bad):
    with pytest.raises(ValueError):
        create_or_get_project(bad)


def test_specification(root):
    p = create_or_get_project("P")
    assert p.specification is None
    p.create_specification("# Spec")
    assert p.specification == "# Spec"
    assert (root / "P" / "spec.md").read_text() == "# Spec"
    assert p.spec_state == "Draft" == read_json(root)["spec_state"]
    with pytest.raises(SpecAlreadyExistsError):
        p.create_specification("other")
    assert p.specification == "# Spec"
    p.approve_specification()
    assert read_json(root)["spec_state"] == "Approved"


def test_approve_without_spec():
    with pytest.raises(ValueError):
        create_or_get_project("P").approve_specification()


def test_create_task_persists(root):
    p = create_or_get_project("P")
    t0 = p.create_task("# First\nbody", [])
    t1 = p.create_task("second", [0])
    assert (t0.index, t0.name, t0.content) == (0, "First", "# First\nbody")
    assert t1.depends_on == [0]
    assert (root / "P" / "tasks" / "task_1.md").read_text() == "second"
    assert read_json(root)["tasks"][1] == {"name": "second", "state": "Todo", "depends_on": [0]}


def test_explicit_task_name():
    assert create_or_get_project("P").create_task("x", name="N").name == "N"


def test_self_dependency_rejected(root):
    p = create_or_get_project("P")
    with pytest.raises(CyclicDependencyError):
        p.create_task("x", [0])
    assert p.tasks == [] and not (root / "P" / "tasks" / "task_0.md").exists()


def test_unknown_dependency_rejected():
    p = create_or_get_project("P")
    p.create_task("x", [])
    for bad in ([5], [-1]):
        with pytest.raises(CyclicDependencyError):
            p.create_task("y", bad)
    assert len(p.tasks) == 1


def test_cycle_detection():
    _check_acyclic([{"depends_on": [1]}, {"depends_on": []}])
    with pytest.raises(CyclicDependencyError):
        _check_acyclic([{"depends_on": [1]}, {"depends_on": [0]}])
    with pytest.raises(CyclicDependencyError):
        _check_acyclic([{"depends_on": [2]}, {"depends_on": [0]}, {"depends_on": [1]}])


def test_cycle_on_disk_rejected_on_read(root):
    p = create_or_get_project("P")
    p.create_task("a", [])
    p.create_task("b", [0])
    data = read_json(root)
    data["tasks"][0]["depends_on"] = [1]
    (root / "P" / "project.json").write_text(json.dumps(data))
    with pytest.raises(CyclicDependencyError):
        create_or_get_project("P")


def test_schema_validation_on_read(root):
    create_or_get_project("P")
    (root / "P" / "project.json").write_text(json.dumps({"name": "P"}))
    with pytest.raises(InvalidProjectError):
        create_or_get_project("P")
    (root / "P" / "project.json").write_text("{nope")
    with pytest.raises(InvalidProjectError):
        create_or_get_project("P")


def test_two_handles_stay_in_sync_via_disk(root):
    p = create_or_get_project("P")
    t = p.create_task("a", [])
    t.mark_as_done()
    assert create_or_get_project("P").tasks[0].state == "Done"
