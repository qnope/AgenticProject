import json
import subprocess
import sys

import pytest
from chain import new_story, replace, with_docs, write_functional, write_prd

from agentic_project.cli import main


@pytest.fixture
def project():
    p = with_docs()
    new_story(p, "proprietes", "Acheter", "", ["PROP-01"])
    new_story(p, "proprietes", "Loyer", "", ["PROP-04"], depends_on=["PROP-S01"])
    return p


def test_check(project, capsys):
    assert main(["check", "monopoly"]) == 0
    assert capsys.readouterr().out == "0 error(s), 0 warning(s)\n"
    new_story(project, "technique", "Squelette", kind="technical")
    assert main(["check", "monopoly"]) == 0
    assert "0 error(s), 1 warning(s)" in capsys.readouterr().out
    replace(project.prd.path, "PRD-04** [active]", "PRD-04**")
    assert main(["check", "monopoly", "--stage", "prd"]) == 1
    assert "prd.md:9: error: PRD-04: malformed definition" in capsys.readouterr().out


def test_check_json(project, capsys):
    assert main(["check", "monopoly", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    replace(project.technical_docs[0].path, "# Données", "# Data")
    assert main(["check", "monopoly", "--json"]) == 1
    (problem,) = json.loads(capsys.readouterr().out)
    assert set(problem) == {"severity", "code", "id", "file", "line", "message"}
    assert problem["code"] == "modified-after-approval"


def test_check_modifies_nothing(project):
    before = {f: f.read_bytes() for f in project.path.rglob("*") if f.is_file()}
    main(["check", "monopoly"])
    assert {f: f.read_bytes() for f in project.path.rglob("*") if f.is_file()} == before


def test_matrix(project, capsys):
    assert main(["matrix", "monopoly"]) == 0
    assert capsys.readouterr().out == (
        "| Need | Need status | Rule | Rule coverage | Stories | Removed by |\n"
        "|---|---|---|---|---|---|\n"
        "| PRD-03 | active | PROP-01 | covered | PROP-S01 | - |\n"
        "| PRD-04 | active | PROP-04 | covered | PROP-S02 | - |\n"
    )
    for file in ("matrice.json", "fonctionnel/index.md", "technique/index.md"):
        assert (project.path / file).is_file()


def test_matrix_table_shows_unlinked_elements(project, capsys):
    write_prd(project, project.prd.body + "- **PRD-05** [active]: Seul.\n").approve()
    rules = project.functional_docs[0].body + "- **PROP-05** [active]: Orpheline.\n"
    write_functional(project, "proprietes", "PROP", rules)
    assert main(["matrix", "monopoly"]) == 0
    out = capsys.readouterr().out
    assert "| PRD-05 | active | - | - | - | - |" in out
    assert "| - | - | PROP-05 | uncovered | - | - |" in out


def test_matrix_of_a_malformed_project(project, capsys):
    replace(project.prd.path, "status: approved", "status: oui")
    assert main(["matrix", "monopoly"]) == 1
    assert "prd.md:1: error: invalid `status` 'oui'" in capsys.readouterr().err
    assert not (project.path / "matrice.json").exists()


def test_impact(project, capsys):
    assert main(["impact", "monopoly", "PRD-03"]) == 0
    assert capsys.readouterr().out == (
        "Documents:\n- fonctionnel/proprietes.md\n"
        "Rules:\n- PROP-01 [active]: On ne peut acheter qu'une case libre.\n"
        "Stories:\n- PROP-S01 [todo]: Acheter\n- PROP-S02 [todo]: Loyer\n"
    )
    assert main(["impact", "monopoly", "PRD-99"]) == 2
    assert "PRD-99" in capsys.readouterr().err


@pytest.mark.parametrize("command", [["check"], ["matrix"], ["impact", "PRD-01"]])
@pytest.mark.parametrize("name", ["inconnu", "../x", ""])
def test_unknown_project_is_not_created(root, capsys, command, name):
    assert main([command[0], name, *command[1:]]) == 2
    assert capsys.readouterr().err and list(root.iterdir()) == []


@pytest.mark.parametrize("argv", [[], ["check"], ["nope", "x"], ["check", "x", "--stage", "y"], ["impact", "x"]])
def test_wrong_usage(argv):
    with pytest.raises(SystemExit) as e:
        main(argv)
    assert e.value.code == 2


def test_module_entry_point(project):
    def run(*argv): return subprocess.run([sys.executable, "-m", "agentic_project", *argv], capture_output=True)
    assert run("check", "monopoly").returncode == 0
    assert run("check", "inconnu").returncode == 2
    replace(project.technical_docs[0].path, "# Données", "# Data")
    assert run("check", "monopoly").returncode == 1
