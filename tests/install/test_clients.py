from pathlib import Path

from eve_mcp.install.clients import CLIENTS, by_key, config_candidates


def test_client_keys():
    assert [c.key for c in CLIENTS] == ["claude-desktop", "claude-code", "cursor", "vscode"]


def test_every_json_client_has_paths_for_each_platform():
    for c in CLIENTS:
        if c.kind == "json":
            for plat in ("win32", "darwin", "linux"):
                assert c.config_paths.get(plat), (c.key, plat)
                assert c.servers_key == "mcpServers"


def test_cli_clients():
    assert by_key("claude-code").cli_add("uvx", ["eve-online-mcp@latest", "serve"]) == [
        "claude", "mcp", "add", "--scope", "user", "--transport", "stdio", "eve-online", "--", "uvx", "eve-online-mcp@latest", "serve",
    ]
    assert by_key("claude-code").cli_remove() == ["claude", "mcp", "remove", "eve-online", "--scope", "user"]
    add = by_key("vscode").cli_add("uvx", ["eve-online-mcp@latest", "serve"])
    assert add[:2] == ["code", "--add-mcp"]
    assert '"name": "eve-online"' in add[2] and '"type": "stdio"' in add[2] and '"command": "uvx"' in add[2]


def test_claude_desktop_paths_windows_include_store_build(tmp_path):
    env = {"APPDATA": str(tmp_path / "Roaming"), "LOCALAPPDATA": str(tmp_path / "Local")}
    store = tmp_path / "Local" / "Claude-Data" / "claude_abc123" / "claude_desktop_config.json"
    store.parent.mkdir(parents=True)
    store.write_text("{}", encoding="utf-8")
    found = config_candidates(by_key("claude-desktop"), "win32", env, tmp_path)
    assert found[0] == tmp_path / "Roaming" / "Claude" / "claude_desktop_config.json"
    assert store in found


def test_mac_and_linux_paths(tmp_path):
    d = by_key("claude-desktop")
    assert config_candidates(d, "darwin", {}, tmp_path) == [
        tmp_path / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    ]
    assert config_candidates(d, "linux", {}, tmp_path) == [tmp_path / ".config" / "Claude" / "claude_desktop_config.json"]
    assert config_candidates(by_key("cursor"), "win32", {}, tmp_path) == [tmp_path / ".cursor" / "mcp.json"]
