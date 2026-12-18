"""Release metadata must agree with the package version and the registry's rules."""

import json
import re
import tomllib
from pathlib import Path

from eve_mcp import __version__

ROOT = Path(__file__).parent.parent
NAME = "io.github.alocay/eve-online-mcp"


def test_server_json_matches_package():
    s = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    assert s["$schema"] == "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json"
    assert s["name"] == NAME and s["version"] == __version__
    assert len(s["description"]) <= 100
    (pkg,) = s["packages"]
    assert pkg == {"registryType": "pypi", "identifier": "eve-online-mcp", "version": __version__, "transport": {"type": "stdio"}}


def test_readme_has_mcp_name_marker():
    assert re.search(rf"<!-- mcp-name: {re.escape(NAME)} -->", (ROOT / "README.md").read_text(encoding="utf-8"))


def test_bundle_runs_this_release_via_uv():
    m = json.loads((ROOT / "mcpb" / "manifest.json").read_text(encoding="utf-8"))
    assert m["manifest_version"] == "0.4" and m["version"] == __version__
    assert m["server"]["type"] == "uv" and m["server"]["entry_point"] == "src/server.py"
    assert m["server"]["mcp_config"]["args"] == ["run", "--directory", "${__dirname}", "src/server.py"]
    assert m["author"]["name"] and len(m["description"]) <= 100
    deps = tomllib.loads((ROOT / "mcpb" / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    assert deps == [f"eve-online-mcp=={__version__}"]
    assert "main([\"serve\"])" in (ROOT / "mcpb" / "src" / "server.py").read_text(encoding="utf-8")


def test_release_workflow_runs_from_button_and_uses_trusted_publishing():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in wf and "tags:" not in wf  # started from the Actions tab, not by pushing a tag
    for part in ("none", "patch", "minor", "major"):
        assert f"- {part}" in wf
    assert "scripts/bump_version.py" in wf and "refs/heads/main" in wf
    assert "id-token: write" in wf and "pypa/gh-action-pypi-publish@release/v1" in wf
    assert "mcp-publisher login github-oidc" in wf and "mcpb pack" in wf


def test_release_tags_only_after_approval():
    """The tag and version commit are pushed in the approved pypi job, before publishing: a rejected run leaves nothing."""
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    pypi_job = wf.split("\n  pypi:\n")[1].split("\n  bundle:\n")[0]
    assert "environment: pypi" in pypi_job
    assert pypi_job.index("git push") < pypi_job.index("pypa/gh-action-pypi-publish")


def test_ci_runs_on_three_oses():
    wf = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for os_name in ("ubuntu-latest", "windows-latest", "macos-latest"):
        assert os_name in wf


def test_release_refuses_placeholder_client_id():
    """A release must ship the real shared app's client ID, or every user's login would fail."""
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "DEFAULT_CLIENT_ID == config.PLACEHOLDER_CLIENT_ID" in wf


def test_package_and_commands_named_eve_online_mcp():
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert py["project"]["name"] == "eve-online-mcp"
    assert py["project"]["scripts"] == {"eve-online-mcp": "eve_mcp.__main__:main", "eve-mcp": "eve_mcp.__main__:main"}
    m = json.loads((ROOT / "mcpb" / "manifest.json").read_text(encoding="utf-8"))
    assert m["name"] == "eve-online-mcp"
