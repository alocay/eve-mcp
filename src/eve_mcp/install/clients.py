"""MCP clients that `eve-online-mcp install` knows how to configure.

Formats checked against each client's official docs on 2026-12-18:
- Claude Desktop: modelcontextprotocol.io/docs/develop/connect-local-servers ("mcpServers"); the Microsoft
  Store build keeps its config under %LOCALAPPDATA%\\Claude-Data\\claude_*\\ (found on a real install).
- Claude Code: code.claude.com/docs/en/mcp (`claude mcp add/remove`, user scope).
- VS Code: code.visualstudio.com/docs/copilot/reference/mcp-configuration (`code --add-mcp`; the user file
  path is not documented, so we never edit it directly).
- Cursor: ~/.cursor/mcp.json with "mcpServers" (Cursor's own MCP page was unreachable; corroborated by VS Code's
  reference page).
Windsurf is not included: its MCP docs moved and no config path is currently documented.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal, Mapping

# "eve-online", not "eve": agents pick tools partly by the server's name, and a bare "eve" is ambiguous.
SERVER_NAME = "eve-online"
LEGACY_NAMES = ("eve",)  # earlier name; replaced only when the entry is recognisably eve-mcp


@dataclass(frozen=True)
class ClientSpec:
    key: str
    display_name: str
    kind: Literal["json", "cli"]
    # platform -> path templates: "{APPDATA}", "{LOCALAPPDATA}", "{HOME}"; "*" allowed in one segment
    config_paths: dict[str, list[str]] = field(default_factory=dict)
    servers_key: str = "mcpServers"
    executable: str | None = None  # cli clients: program that must be on PATH
    cli_add: Callable[[str, list[str]], list[str]] | None = None
    cli_remove: Callable[[], list[str]] | None = None


def _claude_code_add(command: str, args: list[str]) -> list[str]:
    return ["claude", "mcp", "add", "--scope", "user", "--transport", "stdio", SERVER_NAME, "--", command, *args]


def _vscode_add(command: str, args: list[str]) -> list[str]:
    entry = {"name": SERVER_NAME, "type": "stdio", "command": command, "args": args}
    return ["code", "--add-mcp", json.dumps(entry)]


CLIENTS: list[ClientSpec] = [
    ClientSpec(
        "claude-desktop",
        "Claude Desktop",
        "json",
        {
            "win32": [
                "{APPDATA}/Claude/claude_desktop_config.json",
                "{LOCALAPPDATA}/Claude-Data/claude_*/claude_desktop_config.json",
            ],
            "darwin": ["{HOME}/Library/Application Support/Claude/claude_desktop_config.json"],
            "linux": ["{HOME}/.config/Claude/claude_desktop_config.json"],
        },
    ),
    ClientSpec(
        "claude-code",
        "Claude Code",
        "cli",
        executable="claude",
        cli_add=_claude_code_add,
        cli_remove=lambda: ["claude", "mcp", "remove", SERVER_NAME, "--scope", "user"],
    ),
    ClientSpec(
        "cursor",
        "Cursor",
        "json",
        {p: ["{HOME}/.cursor/mcp.json"] for p in ("win32", "darwin", "linux")},
    ),
    ClientSpec("vscode", "VS Code", "cli", executable="code", cli_add=_vscode_add, cli_remove=None),
]


def by_key(key: str) -> ClientSpec:
    for c in CLIENTS:
        if c.key == key:
            return c
    raise KeyError(key)


def config_candidates(spec: ClientSpec, platform: str, env: Mapping[str, str], home: Path) -> list[Path]:
    """Possible config files for a client on this platform. Glob templates expand to existing matches only."""
    values = {
        "HOME": str(home),
        "APPDATA": env.get("APPDATA") or str(home / "AppData" / "Roaming"),
        "LOCALAPPDATA": env.get("LOCALAPPDATA") or str(home / "AppData" / "Local"),
    }
    out: list[Path] = []
    for tmpl in spec.config_paths.get(platform, []):
        path = tmpl.format(**values)
        if "*" in path:
            parts = path.replace("\\", "/").split("/")
            i = next(n for n, part in enumerate(parts) if "*" in part)
            out.extend(sorted(Path("/".join(parts[:i])).glob("/".join(parts[i:]))))
        else:
            out.append(Path(path))
    return out
