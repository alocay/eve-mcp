"""`eve-online-mcp install`: add (or remove) the eve server in the MCP clients found on this computer.

Safety rules: show the plan first and change nothing without confirmation (--yes or an interactive "y");
back up every file before changing it; only edit files that are plain JSON; touch only the "eve" entry.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, TextIO

from eve_mcp.install.clients import CLIENTS, LEGACY_NAMES, SERVER_NAME, ClientSpec, config_candidates

UV_HINT = (
    "eve-online-mcp runs through uv, which was not found. Install it first:\n"
    "  Windows:       powershell -ExecutionPolicy ByPass -c \"irm https://astral.sh/uv/install.ps1 | iex\"\n"
    "  macOS / Linux: curl -LsSf https://astral.sh/uv/install.sh | sh\n"
    "Then open a new terminal and run this again."
)


@dataclass
class Found:
    spec: ClientSpec
    path: Path | None = None  # json clients: the config file (may not exist yet)


def server_args(version: str | None, source: str | None = None) -> list[str]:
    if source:  # an unpublished build (wheel path, git URL): for testing before a release
        return ["--from", source, "eve-online-mcp", "serve"]
    return [f"eve-online-mcp=={version}" if version else "eve-online-mcp@latest", "serve"]


def detect(platform: str, env: Mapping[str, str], home: Path, which: Callable[[str], str | None]) -> list[Found]:
    found: list[Found] = []
    for spec in CLIENTS:
        if spec.kind == "cli":
            if spec.executable and which(spec.executable):
                found.append(Found(spec))
            continue
        for path in config_candidates(spec, platform, env, home):
            if path.exists() or path.parent.is_dir():  # client installed, config may not exist yet
                found.append(Found(spec, path))
    return found


def _read(path: Path) -> dict | None:
    """The config as a dict ({} if missing), or None if it is not plain JSON we can safely rewrite."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write(path: Path, data: dict) -> None:
    if path.exists():
        shutil.copy2(path, str(path) + ".bak")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _ours(entry) -> bool:
    """Is this server entry eve-mcp (as opposed to some other product someone named "eve")?"""
    text = json.dumps(entry)
    return "eve-online-mcp" in text or "eve-mcp" in text or "eve_mcp" in text


def _label(f: Found) -> str:
    return f"{f.spec.display_name}" + (f" ({f.path})" if f.path else "")


def run_install(
    argv: list[str],
    *,
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
    which: Callable[[str], str | None] = shutil.which,
    runner: Callable[[list[str]], int] = lambda cmd: subprocess.run(cmd).returncode,
    quiet_runner: Callable[[list[str]], int] = lambda cmd: subprocess.run(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ).returncode,
    is_tty: bool | None = None,
    ask: Callable[[str], str] = input,
    out: TextIO | None = None,
) -> int:
    p = argparse.ArgumentParser(prog="eve-online-mcp install", description="Add eve-online-mcp to your MCP clients")
    p.add_argument("--client", action="append", help="only this client (repeatable): "
                   + ", ".join(c.key for c in CLIENTS))
    which_build = p.add_mutually_exclusive_group()
    which_build.add_argument("--version", help="pin this eve-mcp version instead of always running the latest")
    which_build.add_argument("--from", dest="source", metavar="SOURCE",
                             help="run eve-mcp from this wheel/path/git URL instead of PyPI (testing unreleased builds)")
    p.add_argument("--yes", action="store_true", help="apply without asking")
    p.add_argument("--list", action="store_true", help="only show which clients were found")
    p.add_argument("--uninstall", action="store_true", help="remove eve-mcp from the clients instead")
    try:
        args = p.parse_args(argv)
    except SystemExit as exc:  # argparse error or --help
        return int(exc.code or 0)

    platform = platform or sys.platform
    env = os.environ if env is None else env
    home = home or Path.home()
    out = out or sys.stdout
    is_tty = sys.stdin.isatty() if is_tty is None else is_tty

    def say(msg: str = "") -> None:
        print(msg, file=out)

    found = detect(platform, env, home, which)
    if args.client:
        found = [f for f in found if f.spec.key in args.client]
    if not found:
        say("No supported MCP client found" + (f" for {', '.join(args.client)}." if args.client else "."))
        say("Supported: " + ", ".join(c.display_name for c in CLIENTS) + ". For other clients, add this server:")
        say(f'  command: uvx   args: {json.dumps(server_args(args.version, args.source))}')
        return 1

    if args.list:
        for f in found:
            state = ""
            if f.path is not None:
                data = _read(f.path)
                state = " - not plain JSON" if data is None else (
                    " - eve-mcp configured" if SERVER_NAME in (data.get(f.spec.servers_key) or {}) else "")
            say(f"- {_label(f)}{state}")
        return 0

    uvx = None
    if not args.uninstall:
        uvx = which("uvx")
        if not uvx:
            say(UV_HINT)
            return 1
    entry_args = server_args(args.version, args.source)
    entry = {"command": uvx, "args": entry_args}

    # Build the plan.
    actions: list[tuple[str, Callable[[], int]]] = []
    refused = 0
    for f in found:
        spec = f.spec
        if spec.kind == "cli":
            cmd = spec.cli_remove() if args.uninstall and spec.cli_remove else (
                None if args.uninstall else spec.cli_add(uvx, entry_args))
            if cmd is None:
                say(f"- {spec.display_name}: remove the \"{SERVER_NAME}\" server from its MCP settings by hand.")
                continue
            exe = which(spec.executable) or cmd[0]  # .cmd shims need the full path on Windows
            resolved = [exe, *cmd[1:]]
            pre = None
            if not args.uninstall and spec.cli_remove:  # re-install / re-pin: drop the old entry first
                old = spec.cli_remove()
                pre = [exe, *old[1:]]

            def run_cli(cmd=resolved, pre=pre, shown=" ".join(cmd)) -> int:
                if pre:
                    quiet_runner(pre)  # fails harmlessly (and silently) when there is no existing entry
                rc = runner(cmd)
                if rc != 0:
                    say(f"  failed (exit {rc}): {shown}")
                return rc

            actions.append((f"{spec.display_name}: run  {' '.join(cmd)}", run_cli))
            continue
        data = _read(f.path)
        if data is None:
            refused += 1
            say(f"- {_label(f)}: not plain JSON (comments or a syntax error), so it was not changed. Add this "
                f"inside \"{spec.servers_key}\" yourself:")
            say(f'    "{SERVER_NAME}": {json.dumps(entry)}')
            continue
        servers = data.get(spec.servers_key) or {}
        legacy = [k for k in LEGACY_NAMES if k in servers and _ours(servers[k])]
        drop = set(legacy) | ({SERVER_NAME} if args.uninstall else set())
        if args.uninstall:
            if not drop & set(servers):
                say(f"- {_label(f)}: eve-mcp not configured, nothing to do")
                continue
            verb = "remove eve-mcp"
        else:
            if servers.get(SERVER_NAME) == entry and not legacy:
                say(f"- {_label(f)}: already configured")
                continue
            verb = "update the eve-mcp entry" if (SERVER_NAME in servers or legacy) else "add eve-mcp"
        new = dict(data)
        kept = {k: v for k, v in servers.items() if k not in drop}
        new[spec.servers_key] = kept if args.uninstall else {**kept, SERVER_NAME: entry}
        actions.append((f"{_label(f)}: {verb} (backup kept as .bak)",
                        lambda path=f.path, new=new: (_write(path, new), 0)[1]))

    if not actions:
        return 1 if refused else 0
    say("Planned changes:" if not args.uninstall else "Planned removals:")
    for text, _ in actions:
        say(f"- {text}")
    if not args.yes:
        if not is_tty:
            say("Nothing changed. Run again with --yes to apply.")
            return 0
        try:
            answer = ask("Apply these changes? [y/N] ")
        except EOFError:  # no input behind the "terminal" (e.g. NUL on Windows): treat as no
            answer = ""
            say()
        if answer.strip().lower() not in ("y", "yes"):
            say("Nothing changed.")
            return 0
    failures = 0
    for text, act in actions:
        try:
            rc = act()
        except OSError as exc:
            rc = 1
            say(f"  failed: {text}: {exc}")
        failures += rc != 0
    if failures == 0 and not args.uninstall:
        say("Done. Restart your MCP client(s), then ask your agent to log you into EVE.")
    return 1 if failures or refused else 0
