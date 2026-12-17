"""Local stdio transport for Claude desktop."""

from __future__ import annotations

import logging

import httpx

from eve_mcp.app import build_app
from eve_mcp.auth.provider import LocalCharacterProvider
from eve_mcp.auth.sso import SsoClient
from eve_mcp.auth.tokens import default_token_store
from eve_mcp.config import Config
from eve_mcp.core.names import NameResolver
from eve_mcp.esi.client import EsiClient
from eve_mcp.services import AppSettings, Services

log = logging.getLogger(__name__)


def open_static(cfg: Config):
    db = cfg.home / "sde" / "static.db"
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
    sso = SsoClient(cfg.client_id, http, cfg.user_agent())
    provider = LocalCharacterProvider(cfg, store, sso)
    esi = EsiClient(cfg.user_agent(), cfg.compatibility_date, token_source=provider.get_access_token, http=http)
    static = open_static(cfg)
    settings = AppSettings(structure_aliases={a.name.lower(): a for a in cfg.structures})
    names = NameResolver(esi, provider, static=static, aliases={a.name: a.id for a in cfg.structures})
    return Services(esi=esi, provider=provider, names=names, static=static, settings=settings)


def run_stdio(cfg: Config) -> None:
    services = build_services(cfg)
    app = build_app(services)
    log.info("eve-mcp serving over stdio for %s", ", ".join(c.name for c in cfg.characters) or "no characters")
    app.run("stdio")
