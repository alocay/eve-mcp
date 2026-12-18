"""scripts/bump_version.py sets the release version in every file that records it."""

import importlib.util
import json
import shutil
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
FILES = ("src/eve_mcp/__init__.py", "server.json", "mcpb/manifest.json", "mcpb/pyproject.toml")

_spec = importlib.util.spec_from_file_location("bump_version", ROOT / "scripts" / "bump_version.py")
bump_version = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bump_version)


@pytest.fixture
def repo(tmp_path):
    for f in FILES:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / f, tmp_path / f)
    return tmp_path


def versions(root: Path) -> set[str]:
    init = (root / "src/eve_mcp/__init__.py").read_text(encoding="utf-8")
    s = json.loads((root / "server.json").read_text(encoding="utf-8"))
    m = json.loads((root / "mcpb/manifest.json").read_text(encoding="utf-8"))
    p = tomllib.loads((root / "mcpb/pyproject.toml").read_text(encoding="utf-8"))["project"]
    return {
        init.split('__version__ = "')[1].split('"')[0], s["version"], s["packages"][0]["version"], m["version"],
        p["version"], p["dependencies"][0].removeprefix("eve-online-mcp=="),
    }


@pytest.mark.parametrize("part, expected", [("patch", "1.2.4"), ("minor", "1.3.0"), ("major", "2.0.0"), ("none", "1.2.3")])
def test_bump_sets_every_file(repo, part, expected):
    bump_version.set_version(repo, "1.2.3")
    assert bump_version.bump(repo, part) == expected
    assert versions(repo) == {expected}


def test_bump_changes_nothing_else(repo):
    before = {f: (repo / f).read_text(encoding="utf-8") for f in FILES}
    current = bump_version.current_version(repo)
    bump_version.bump(repo, "patch")
    bump_version.set_version(repo, current)
    assert {f: (repo / f).read_text(encoding="utf-8") for f in FILES} == before


def test_refuses_files_that_disagree(repo):
    p = repo / "server.json"
    p.write_text(p.read_text(encoding="utf-8").replace('"version": "', '"version": "9', 1), encoding="utf-8")
    with pytest.raises(SystemExit):
        bump_version.bump(repo, "patch")


def test_unknown_part_is_refused(repo):
    with pytest.raises(SystemExit):
        bump_version.bump(repo, "huge")
