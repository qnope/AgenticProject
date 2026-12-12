import pytest


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTIC_PROJECTS_PATH", str(tmp_path))
    return tmp_path
