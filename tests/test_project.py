import json
import os
import stat

import pytest
from chain import add, write_prd

from agentic_project import Element, InvalidProjectError, PrdDoc, create_or_get_project, projects_root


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
    assert read_json(root) == {"name": "P"}
    assert [f.name for f in p.path.iterdir()] == ["project.json"]
    assert create_or_get_project("P") == p


@pytest.mark.parametrize("bad", ["", "..", "a/b", "."])
def test_invalid_names(bad):
    with pytest.raises(ValueError):
        create_or_get_project(bad)


def test_schema_validation_on_read(root):
    create_or_get_project("P")
    (root / "P" / "project.json").write_text(json.dumps({"title": "P"}))
    with pytest.raises(InvalidProjectError):
        create_or_get_project("P")
    (root / "P" / "project.json").write_text("{nope")
    with pytest.raises(InvalidProjectError):
        create_or_get_project("P")


def test_project_with_former_tasks_and_specification_still_opens(root):
    """The library ignores these files and keys, and leaves them alone."""
    former = {
        "name": "P",
        "spec_state": "Approved",
        "tasks": [{"name": "a", "state": "Done", "depends_on": []}],
    }
    files = {"project.json": json.dumps(former), "spec.md": "# Spec", "tasks/task_0.md": "a"}
    (root / "P" / "tasks").mkdir(parents=True)
    for name, text in files.items():
        (root / "P" / name).write_text(text)
    p = create_or_get_project("P")
    assert p.name == "P"
    write_prd(p, "- **PRD-01** [active]: Un besoin.\n").approve()
    assert p.check("prd") == []
    assert {name: (root / "P" / name).read_text() for name in files} == files


def test_two_handles_do_not_overwrite_each_other():
    p1 = create_or_get_project("P")
    p2 = create_or_get_project("P")
    write_prd(p1, "- **PRD-01** [active]: from p1\n")
    assert add(p2, PrdDoc, Element("from p2")) == ["PRD-02"]
    assert [n.text for n in p1.needs] == ["from p1", "from p2"]
    assert p1 == p2 and p1.needs == p2.needs


def test_files_respect_umask(root):
    p = create_or_get_project("P")
    write_prd(p, "").approve()
    old = os.umask(0o022)
    os.umask(old)
    expected = 0o666 & ~old
    for f in ("project.json", "prd.md"):
        assert stat.S_IMODE((root / "P" / f).stat().st_mode) == expected
    assert sorted(x.name for x in (root / "P").iterdir()) == ["prd.md", "project.json"]
