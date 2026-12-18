import gzip
import json
from pathlib import Path

import httpx
import pytest
import respx

from eve_mcp.static.sde_reader import TABLES
from eve_mcp.static.sqlite_repo import SqliteStaticData
from eve_mcp.static.updater import INDEX_URL, check_stale, latest_meta, update
from eve_mcp.static.writer import SqliteWriter

FIX = Path(__file__).parent.parent / "fixtures" / "sde"
REL = "20261217T111834Z"


def index(build=3857798):
    return {
        "release": REL,
        "buildNumber": build,
        "releaseDate": "2026-12-17T11:18:34Z",
        "tables": {
            name: {"version": "v", "jsonl": {"url": f"https://sde.evetech.net/tranquility/{REL}/{name}.jsonl"}}
            for name in list(TABLES) + ["skins", "dogmaEffects"]
        },
    }


def mock_sde(build=3857798):
    respx.get(INDEX_URL).mock(return_value=httpx.Response(200, json=index(build)))
    routes = {}
    for name in TABLES:
        body = gzip.compress((FIX / f"{name}.jsonl").read_bytes())
        routes[name] = respx.get(f"https://sde.evetech.net/tranquility/{REL}/{name}.jsonl").mock(
            return_value=httpx.Response(200, content=body, headers={"Content-Encoding": "gzip"})
        )
    return routes


@respx.mock
async def test_latest_meta():
    respx.get(INDEX_URL).mock(return_value=httpx.Response(200, json=index()))
    async with httpx.AsyncClient() as http:
        m = await latest_meta(http)
    assert m.build_number == 3857798 and m.release == REL


@respx.mock
async def test_update_downloads_needed_tables(tmp_path):
    routes = mock_sde()
    lines = []
    async with httpx.AsyncClient() as http:
        meta = await update(http, SqliteWriter(tmp_path / "static.db"), progress=lines.append, workdir=tmp_path / "dl")
    assert meta.build_number == 3857798
    assert all(r.call_count == 1 for r in routes.values())
    repo = SqliteStaticData(tmp_path / "static.db")
    assert repo.type_name(34) == "Tritanium"
    assert repo.meta().release == REL
    repo.close()
    assert not any((tmp_path / "dl").glob("*.jsonl"))
    assert any("types" in l for l in lines)


@respx.mock
async def test_check_stale_notice(tmp_path):
    mock_sde()
    async with httpx.AsyncClient() as http:
        await update(http, SqliteWriter(tmp_path / "static.db"), progress=lambda s: None, workdir=tmp_path / "dl")
    repo = SqliteStaticData(tmp_path / "static.db")
    respx.get(INDEX_URL).mock(return_value=httpx.Response(200, json=index(3999999)))
    async with httpx.AsyncClient() as http:
        notice = await check_stale(http, repo)
    assert notice == "Game data outdated (build 3857798, latest 3999999): run `eve-online-mcp sde update` in a terminal"
    respx.get(INDEX_URL).mock(return_value=httpx.Response(200, json=index(3857798)))
    async with httpx.AsyncClient() as http:
        assert await check_stale(http, repo) is None
    repo.close()


@respx.mock
async def test_check_stale_swallows_errors():
    respx.get(INDEX_URL).mock(side_effect=httpx.ConnectError("down"))

    class Repo:
        def meta(self):
            return None

    async with httpx.AsyncClient() as http:
        assert await check_stale(http, Repo()) is None


@respx.mock
async def test_import_does_not_block_the_event_loop(tmp_path):
    """While serving, the import runs next to MCP requests; it must not freeze the server."""
    import asyncio
    import time

    mock_sde()

    class SlowWriter(SqliteWriter):
        def insert_many(self, table, rows):
            time.sleep(0.05)
            return super().insert_many(table, rows)

    ticks = 0
    done = False

    async def ticker():
        nonlocal ticks
        while not done:
            ticks += 1
            await asyncio.sleep(0.01)

    async with httpx.AsyncClient() as http:
        t = asyncio.create_task(ticker())
        writer = SlowWriter(tmp_path / "static.db")
        await update(http, writer, progress=lambda s: None, workdir=tmp_path / "dl")
        done = True
        await t
    started = ticks
    assert started > 20, f"event loop ran only {started} times during import"
