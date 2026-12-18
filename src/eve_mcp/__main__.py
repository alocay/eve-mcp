"""Command line: login, logout, whoami, serve, sde."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

import httpx

from eve_mcp.auth.tokens import default_token_store
from eve_mcp.config import load_config
from eve_mcp.logging_setup import configure_logging

log = logging.getLogger("eve_mcp")


def _err(msg: str) -> None:
    print(msg, file=sys.stderr)


async def _login(cfg, no_browser: bool, timeout: float) -> int:
    from eve_mcp.auth.login_flow import run_login
    from eve_mcp.auth.sso import SsoClient, SsoError

    store = default_token_store(cfg.home)
    async with httpx.AsyncClient(timeout=30) as http:
        sso = SsoClient(cfg.effective_client_id(), http, cfg.user_agent())

        def announce(url: str) -> None:
            print("Opening your browser for EVE login. If it does not open, visit:\n" + url)

        opener = (lambda u: True) if no_browser else None
        try:
            kwargs = {"announce": announce, "waiting": print, "timeout": timeout}
            if opener:
                kwargs["open_browser"] = opener
            ident = await run_login(cfg, store, sso, **kwargs)
        except SsoError as exc:
            _err(f"Login failed: {exc}")
            return 1
    print(f"Logged in as {ident.name} ({ident.character_id}); {len(ident.scopes)} scopes granted.")
    print(f"Refresh token stored in: {getattr(store, 'kind', type(store).__name__)}")
    return 0


async def _whoami(cfg, offline: bool) -> int:
    store = default_token_store(cfg.home)
    print(f"Config: {cfg.path}")
    print(f"Token storage: {getattr(store, 'kind', type(store).__name__)}")
    if not cfg.characters:
        print("No characters logged in. Run `eve-online-mcp login`.")
        return 0
    for c in cfg.characters:
        default = " [default]" if cfg.default_character == c.name else ""
        has = "yes" if store.get_refresh(c.id) else "no"
        print(f"- {c.name} ({c.id}){default}: stored login: {has}")
        if not offline and has == "yes":
            from eve_mcp.auth.provider import LocalCharacterProvider, NotLoggedIn
            from eve_mcp.auth.sso import SsoClient

            async with httpx.AsyncClient(timeout=30) as http:
                prov = LocalCharacterProvider(cfg, store, SsoClient(cfg.effective_client_id(), http, cfg.user_agent()))
                try:
                    scopes = await prov.granted_scopes(c.id)
                    print("  scopes: " + ", ".join(sorted(scopes)))
                except NotLoggedIn as exc:
                    print(f"  {exc}")
    return 0


def _logout(cfg, name: str | None) -> int:
    store = default_token_store(cfg.home)
    targets = [c for c in cfg.characters if name is None or c.name.lower() == name.lower()]
    if not targets:
        _err(f"No matching character in {cfg.path}")
        return 1
    for c in targets:
        store.delete(c.id)
        print(f"Removed stored login for {c.name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    from eve_mcp import __version__

    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["install"]:  # has its own options; see eve_mcp.install.installer
        from eve_mcp.install import installer

        return installer.run_install(argv[1:])

    parser = argparse.ArgumentParser(prog="eve-online-mcp", description="Read-only EVE Online (ESI) MCP server")
    parser.add_argument("--version", action="version", version=f"eve-online-mcp {__version__}")
    sub = parser.add_subparsers(dest="cmd")
    p_login = sub.add_parser("login", help="log in a character via EVE SSO (opens browser)")
    p_login.add_argument("--no-browser", action="store_true", help="print the URL instead of opening a browser")
    p_login.add_argument("--timeout", type=int, default=120, help="seconds to wait for the browser (default 120)")
    p_logout = sub.add_parser("logout", help="delete stored login(s)")
    p_logout.add_argument("--character")
    p_who = sub.add_parser("whoami", help="show configured characters and granted scopes")
    p_who.add_argument("--offline", action="store_true", help="do not contact EVE SSO")
    sub.add_parser("install", help="add eve-mcp to your MCP clients (see: eve-online-mcp install --help)")
    p_serve = sub.add_parser("serve", help="run the MCP server")
    p_serve.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    p_sde = sub.add_parser("sde", help="static data (SDE) commands")
    p_sde.add_argument("action", choices=["update", "status"])
    p_serve.add_argument("--log-level", default="INFO")
    args = parser.parse_args(argv)
    if args.cmd is None:  # `uvx eve-online-mcp` with no command runs the server
        args = parser.parse_args(["serve"])

    configure_logging("WARNING" if args.cmd != "serve" else args.log_level)
    cfg = load_config()
    if args.cmd == "login" and cfg.client_id_is_placeholder():
        _err(
            "The shared EVE app client ID is not set in this build. Set EVE_MCP_CLIENT_ID or client_id in "
            f"{cfg.path} to your own EVE application's client ID."
        )
        return 2

    if args.cmd == "login":
        try:
            return asyncio.run(_login(cfg, args.no_browser, args.timeout))
        except KeyboardInterrupt:
            _err("Login cancelled.")
            return 1
    if args.cmd == "whoami":
        return asyncio.run(_whoami(cfg, args.offline))
    if args.cmd == "logout":
        return _logout(cfg, args.character)
    if args.cmd == "serve":
        if args.transport == "http":
            from eve_mcp.transports.http import run_http

            run_http(cfg)
            return 0
        from eve_mcp.transports.stdio import run_stdio

        run_stdio(cfg)
        return 0
    if args.cmd == "sde":
        from eve_mcp.static.updater import cli as sde_cli

        return asyncio.run(sde_cli(cfg, args.action))
    return 1


if __name__ == "__main__":
    sys.exit(main())
