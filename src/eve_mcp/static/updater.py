"""Download CCP's SDE (official, sde.evetech.net), import it, and check for newer builds."""

from __future__ import annotations

import asyncio

import logging
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx

from eve_mcp.static.repository import SdeMeta
from eve_mcp.static.sde_reader import TABLES, read_table
from eve_mcp.static.writer import SqliteWriter, schema_sql

log = logging.getLogger(__name__)

INDEX_URL = "https://sde.evetech.net/tranquility/latest/"
OUTDATED = "Game data outdated (build {have}, latest {latest}): run `eve-online-mcp sde update` in a terminal"


async def _index(http: httpx.AsyncClient) -> dict:
    resp = await http.get(INDEX_URL, follow_redirects=True)
    resp.raise_for_status()
    return resp.json()


async def latest_meta(http: httpx.AsyncClient) -> SdeMeta:
    idx = await _index(http)
    return SdeMeta(int(idx["buildNumber"]), str(idx["release"]))


def _import(writer, files: dict[str, Path], meta: SdeMeta, progress: Callable[[str], None]):
    """Import the downloaded tables in one transaction (all of it runs in the calling thread)."""
    writer.begin()
    try:
        writer.create_schema(schema_sql())
        for name in TABLES:
            buckets: dict[str, list[tuple]] = {}
            with open(files[name], "rb") as f:
                for table, row in read_table(name, f):
                    buckets.setdefault(table, []).append(row)
            for table, rows in buckets.items():
                writer.insert_many(table, rows)
            progress(f"imported {name}")
        writer.set_meta(meta)
        return writer.commit()
    except BaseException:
        writer.abort()
        raise


async def update(
    http: httpx.AsyncClient,
    writer,
    progress: Callable[[str], None] = print,
    workdir: Path | None = None,
) -> SdeMeta:
    idx = await _index(http)
    meta = SdeMeta(int(idx["buildNumber"]), str(idx["release"]), datetime.now(timezone.utc).isoformat(timespec="seconds"))
    own_tmp = workdir is None
    work = Path(workdir or tempfile.mkdtemp(prefix="eve-mcp-sde-"))
    work.mkdir(parents=True, exist_ok=True)
    try:
        files: dict[str, Path] = {}
        for name in TABLES:
            url = idx["tables"][name]["jsonl"]["url"]
            path = work / f"{name}.jsonl"
            async with http.stream("GET", url, follow_redirects=True) as resp:
                resp.raise_for_status()
                with open(path, "wb") as f:
                    async for chunk in resp.aiter_bytes():
                        f.write(chunk)
            files[name] = path
            progress(f"downloaded {name} ({path.stat().st_size / 1e6:.1f} MB)")
        # The import is CPU/disk work: run it in a thread so a serving process keeps answering requests.
        installed = await asyncio.to_thread(_import, writer, files, meta, progress)
        if getattr(installed, "name", "").endswith(".next.db"):
            progress("The static database is in use (is the MCP server running?); the update will apply on the next server start.")
        return meta
    finally:
        for p in work.glob("*.jsonl"):
            p.unlink(missing_ok=True)
        if own_tmp:
            shutil.rmtree(work, ignore_errors=True)


async def check_stale(http: httpx.AsyncClient, repo) -> str | None:
    try:
        have = repo.meta() if repo is not None else None
        if have is None:
            return None
        latest = await latest_meta(http)
    except Exception as exc:  # noqa: BLE001 - staleness is best effort
        log.debug("SDE staleness check failed: %s", type(exc).__name__)
        return None
    newer = latest.release > have.release or (
        latest.release == have.release and latest.build_number > have.build_number
    )
    return OUTDATED.format(have=have.build_number, latest=latest.build_number) if newer else None


async def cli(cfg, action: str) -> int:
    from eve_mcp.static.sqlite_repo import SqliteStaticData

    db = cfg.home / "sde" / "static.db"
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0), headers={"User-Agent": cfg.user_agent()}) as http:
        if action == "status":
            have = SqliteStaticData(db).meta() if db.exists() else None
            try:
                latest = await latest_meta(http)
                latest_txt = f"build {latest.build_number} ({latest.release})"
            except httpx.HTTPError as exc:
                latest_txt = f"unavailable ({type(exc).__name__})"
            print(f"Installed: {f'build {have.build_number} ({have.release}), imported {have.imported_at}' if have else 'none'}")
            print(f"Latest:    {latest_txt}")
            print(f"Database:  {db}")
            return 0
        print(f"Downloading CCP static data to {db} ...")
        meta = await update(http, SqliteWriter(db), progress=lambda s: print("  " + s))
        size = db.stat().st_size / 1e6 if db.exists() else 0
        print(f"Done: SDE build {meta.build_number} ({meta.release}), {size:.1f} MB.")
        return 0
