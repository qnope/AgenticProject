import json

import pytest

from agentic_project import TaskDoneError, create_or_get_project


def read_json(root, name="P"):
    return json.loads((root / name / "project.json").read_text())


def test_change_state(root):
    p = create_or_get_project("P")
    t = p.create_task("a", [])
    t.change_state("Doing")
    assert t.state == "Doing" == read_json(root)["tasks"][0]["state"]
    with pytest.raises(ValueError):
        t.change_state("Done")
    t.mark_as_done()
    assert t.is_done and read_json(root)["tasks"][0]["state"] == "Done"
    with pytest.raises(TaskDoneError):
        t.change_state("Doing")
    assert t.state == "Done"


def test_available_tasks():
    p = create_or_get_project("P")
    a = p.create_task("a", [])
    b = p.create_task("b", [0])
    c = p.create_task("c", [0, 1])
    d = p.create_task("d", [])
    assert p.available_tasks == [a, d]
    a.mark_as_done()
    assert p.available_tasks == [b, d]
    b.change_state("InProgress")
    assert b in p.available_tasks and c not in p.available_tasks
    b.mark_as_done()
    d.mark_as_done()
    assert p.available_tasks == [c]


def test_properties_and_content(root):
    p = create_or_get_project("P")
    t = p.create_task("# Title\nbody", [])
    u = p.create_task("x", [0])
    assert (t.index, t.name, t.content, t.depends_on) == (0, "Title", "# Title\nbody", [])
    assert u.depends_on == [0]
    assert t != u and t == p.tasks[0] and len({t, p.tasks[0]}) == 1


def test_depends_on_is_a_copy():
    p = create_or_get_project("P")
    p.create_task("a", [])
    u = p.create_task("b", [0])
    u.depends_on.append(9)
    assert u.depends_on == [0]
