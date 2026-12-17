import asyncio
import socket
import time

import pytest

from eve_mcp.auth.login_manager import LoginManager
from eve_mcp.config import load_config

from .test_login_flow import FakeSso, browser, free_port
from .test_provider import MemStore


def manager(tmp_path, open_browser, port, **kw):
    cfg = load_config(tmp_path / "config.toml")
    cfg.client_id = "client-abc"
    return LoginManager(cfg, MemStore(), FakeSso(), open_browser=open_browser, port=port, **kw), cfg


async def test_login_returns_immediately_with_url(tmp_path):
    lm, _ = manager(tmp_path, lambda u: True, free_port(), timeout=5)
    t0 = time.monotonic()
    res = await lm.start()
    assert time.monotonic() - t0 < 1
    assert res.status == "started" and "client_id=client-abc" in res.url
    assert lm.state.status == "pending"
    await lm.cancel()


async def test_second_start_while_pending_returns_same_url(tmp_path):
    lm, _ = manager(tmp_path, lambda u: True, free_port(), timeout=5)
    first = await lm.start()
    second = await lm.start()
    assert second.status == "pending" and second.url == first.url
    await lm.cancel()


async def test_completion_saves_character_and_state_succeeded(tmp_path):
    port = free_port()
    ob, hits = browser(port)
    lm, cfg = manager(tmp_path, ob, port, timeout=10)
    await lm.start()
    for _ in range(100):
        if lm.state.status != "pending":
            break
        await asyncio.sleep(0.05)
    assert lm.state.status == "succeeded" and lm.state.character == "Dexter Roark"
    assert load_config(cfg.path).characters[0].name == "Dexter Roark"
    assert hits["status"] == 200


async def test_port_busy_is_friendly(tmp_path):
    port = free_port()
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", port))
    blocker.listen()
    try:
        lm, _ = manager(tmp_path, lambda u: True, port, timeout=5)
        res = await lm.start()
        assert res.status == "unavailable" and "another login" in res.message.lower()
        assert lm.state.status == "idle"
    finally:
        blocker.close()


async def test_placeholder_client_id_refused(tmp_path):
    from eve_mcp import config

    lm, cfg = manager(tmp_path, lambda u: True, free_port())
    cfg.client_id = None
    if config.DEFAULT_CLIENT_ID != config.PLACEHOLDER_CLIENT_ID:
        pytest.skip("real client ID configured")
    res = await lm.start()
    assert res.status == "unavailable" and "shared EVE app client ID is not set" in res.message


async def test_failed_login_reported_in_state(tmp_path):
    port = free_port()
    ob, _ = browser(port, state_override="forged")
    lm, _ = manager(tmp_path, ob, port, timeout=10)
    await lm.start()
    for _ in range(100):
        if lm.state.status != "pending":
            break
        await asyncio.sleep(0.05)
    assert lm.state.status == "failed" and "state mismatch" in lm.state.error.lower()
