"""Where eve-mcp keeps its data (config, fallback token file, game data), per operating system."""

from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Mapping

log = logging.getLogger(__name__)

APP = "eve-mcp"
# Files/folders that make up an install; used to decide whether a folder "has data" and what to migrate.
STATE_ENTRIES = ("config.toml", "tokens.json", "sde")


def data_dir(platform: str | None = None, env: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    """EVE_MCP_HOME, else Windows %USERPROFILE%\\.eve-mcp, macOS ~/Library/Application Support/eve-mcp,
    Linux $XDG_DATA_HOME/eve-mcp (default ~/.local/share/eve-mcp).

    Not under AppData on Windows: Microsoft Store (MSIX) apps such as Claude Desktop redirect folders
    they create under AppData into private storage, so a login made there would be invisible to every
    other MCP client and the terminal."""
    platform = platform or sys.platform
    env = os.environ if env is None else env
    home = home or Path.home()
    if env.get("EVE_MCP_HOME"):
        return Path(env["EVE_MCP_HOME"])
    if platform == "win32":
        return home / f".{APP}"
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP
    base = env.get("XDG_DATA_HOME")
    return (Path(base) if base else home / ".local" / "share") / APP


def legacy_dirs(platform: str | None = None, env: Mapping[str, str] | None = None, home: Path | None = None) -> list[Path]:
    """Older locations to migrate from: %APPDATA%\\eve-mcp on Windows, ~/.config/eve-mcp elsewhere."""
    platform = platform or sys.platform
    env = os.environ if env is None else env
    home = home or Path.home()
    if platform == "win32":
        base = env.get("APPDATA")
        return [(Path(base) if base else home / "AppData" / "Roaming") / APP]
    return [home / ".config" / APP]


def _has_data(d: Path) -> bool:
    return any((d / e).exists() for e in STATE_ENTRIES)


def migrate_legacy(target: Path, legacy: list[Path]) -> Path | None:
    """Move an old install into `target` once, if `target` has no data yet. Returns the source used, or None."""
    if _has_data(target):
        return None
    for old in legacy:
        if old.resolve() == target.resolve() or not _has_data(old):
            continue
        target.mkdir(parents=True, exist_ok=True)
        for entry in STATE_ENTRIES:
            src = old / entry
            if src.exists():
                shutil.move(str(src), str(target / entry))
        log.info("Moved eve-mcp data from %s to %s", old, target)
        return old
    return None
