"""Install the game data (SDE) automatically on first run, in the background.

Several MCP clients may start their own eve-mcp at once; a lock file makes sure only one downloads,
the others wait for the database to appear. Progress goes to the log: stdout is the MCP channel.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Literal

import httpx

log = logging.getLogger(__name__)

LOCK_NAME = ".install.lock"
STALE_AFTER = 30 * 60  # seconds; a lock older than this is from a crashed process


@dataclass
class SdeState:
    status: Literal["installed", "downloading", "missing", "failed"]
    detail: str | None = None


def unavailable_message(state: SdeState | None) -> str:
    """What a tool says when it needs game data that is not ready."""
    if state is not None and state.status == "downloading":
        return "Game data is downloading (first run, about a minute); try again shortly."
    if state is not None and state.status == "failed":
        return (
            f"Game data download failed ({state.detail}); it will retry next start, "
            "or run `eve-mcp sde update` in a terminal."
        )
    return "Game data not installed: run `eve-mcp sde update` in a terminal."


def _try_lock(lock) -> bool:
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            if time.time() - lock.stat().st_mtime > STALE_AFTER:
                lock.unlink(missing_ok=True)
                return _try_lock(lock)
        except FileNotFoundError:
            return _try_lock(lock)
        return False
    with os.fdopen(fd, "w") as f:
        f.write(f"pid {os.getpid()}\n")
    return True


def _attach(cfg, services) -> bool:
    from eve_mcp.transports.stdio import open_static

    repo = open_static(cfg)
    if repo is None:
        return False
    services.static = repo
    services.names.static = repo
    services.sde_state = SdeState("installed")
    return True


async def ensure_static(cfg, services, http: httpx.AsyncClient, poll: float = 5.0) -> None:
    """Make game data available: no-op if installed; else download it, or wait for another process that is."""
    import asyncio

    from eve_mcp.static.updater import update
    from eve_mcp.static.writer import SqliteWriter

    if services.static is not None:
        services.sde_state = SdeState("installed")
        return
    sde = cfg.home / "sde"
    sde.mkdir(parents=True, exist_ok=True)
    db, lock = sde / "static.db", sde / LOCK_NAME
    services.sde_state = SdeState("downloading")
    deadline = time.monotonic() + STALE_AFTER
    while not _try_lock(lock):  # another process is installing: wait for its result
        if db.exists() and _attach(cfg, services):
            return
        if time.monotonic() > deadline:
            services.sde_state = SdeState("failed", "another eve-mcp never finished installing")
            return
        await asyncio.sleep(poll)
    try:
        if db.exists() and _attach(cfg, services):  # finished while we were acquiring
            return
        log.info("Game data not installed; downloading it now (about a minute)")
        await update(http, SqliteWriter(db), progress=log.info)
        if not _attach(cfg, services):
            services.sde_state = SdeState("failed", "installed database could not be opened")
    except Exception as exc:  # noqa: BLE001 - reported through tool messages and server_status
        detail = f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        log.warning("Game data download failed: %s", detail)
        services.sde_state = SdeState("failed", detail)
    finally:
        lock.unlink(missing_ok=True)
