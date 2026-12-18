"""Local stdio transport: the MCP client starts this process and talks to it over stdin/stdout."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx

from eve_mcp.app import build_app
from eve_mcp.auth.login_manager import LoginManager
from eve_mcp.auth.provider import LocalCharacterProvider
from eve_mcp.auth.sso import SsoClient
from eve_mcp.auth.tokens import default_token_store
from eve_mcp.config import Config
from eve_mcp.core.names import NameResolver
from eve_mcp.esi.client import EsiClient
from eve_mcp.services import AppSettings, Services
from eve_mcp.static.autoinstall import SdeState

log = logging.getLogger(__name__)


async def _static_startup(cfg: Config, services: Services) -> None:
    """Install game data if missing (background, first run); otherwise check whether it is outdated."""
    from eve_mcp.static.autoinstall import ensure_static
    from eve_mcp.static.updater import check_stale

    headers = {"User-Agent": cfg.user_agent()}
    if services.static is None:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0), headers=headers) as http:
            await ensure_static(cfg, services, http)
        return
    async with httpx.AsyncClient(timeout=15, headers=headers) as http:
        services.sde_notice = await check_stale(http, services.static)


def open_static(cfg: Config):
    from eve_mcp.static.writer import promote_pending

    db = cfg.home / "sde" / "static.db"
    if promote_pending(db):
        log.info("Installed pending static data update")
    if not db.exists():
        return None
    try:
        from eve_mcp.static.sqlite_repo import SqliteStaticData

        return SqliteStaticData(db)
    except Exception as exc:  # noqa: BLE001
        log.warning("Could not open static data %s: %s", db, exc)
        return None


def build_services(cfg: Config) -> Services:
    http = httpx.AsyncClient(timeout=httpx.Timeout(30.0))
    store = default_token_store(cfg.home)
    sso = SsoClient(cfg.effective_client_id(), http, cfg.user_agent())
    provider = LocalCharacterProvider(cfg, store, sso)
    esi = EsiClient(
        cfg.user_agent(),
        cfg.compatibility_date,
        token_source=provider.get_access_token,
        http=http,
        invalidate_token=provider.invalidate,
    )
    static = open_static(cfg)
    settings = AppSettings(structure_aliases={a.name.lower(): a for a in cfg.structures})
    names = NameResolver(esi, provider, static=static, aliases={a.name: a.id for a in cfg.structures})
    return Services(
        esi=esi,
        provider=provider,
        names=names,
        static=static,
        settings=settings,
        data_dir=cfg.home,
        token_storage=getattr(store, "kind", type(store).__name__),
        login=LoginManager(cfg, store, sso),
        sde_state=SdeState("installed") if static is not None else SdeState("missing"),
    )


def write_start_marker(home: Path) -> None:
    """Record each server start in the data folder (also shows whether a packaged client redirects our writes)."""
    try:
        home.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        (home / ".last-server-start").write_text(f"started {stamp} pid {os.getpid()}\n", encoding="utf-8")
    except OSError as exc:
        log.warning("Could not write start marker in %s: %s", home, exc)


def run_stdio(cfg: Config) -> None:
    write_start_marker(cfg.home)
    services = build_services(cfg)

    @contextlib.asynccontextmanager
    async def lifespan(_server):
        task = asyncio.create_task(_static_startup(cfg, services))
        try:
            yield {}
        finally:
            task.cancel()
            await services.esi.aclose()

    app = build_app(services, lifespan=lifespan)
    log.info("eve-mcp serving over stdio for %s", ", ".join(c.name for c in cfg.characters) or "no characters")
    app.run("stdio")
