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


async def test_second_eve_mcp_login_on_same_port_is_refused(tmp_path):
    """Two real login listeners (two clients) must not share the port (Windows SO_REUSEADDR allows it)."""
    port = free_port()
    a, _ = manager(tmp_path / "a", lambda u: True, port, timeout=5)
    b, _ = manager(tmp_path / "b", lambda u: True, port, timeout=5)
    assert (await a.start()).status == "started"
    try:
        res = await b.start()
        assert res.status == "unavailable" and "another login" in res.message.lower()
    finally:
        await a.cancel()
        await b.cancel()


def test_browser_opener_never_touches_stdout(monkeypatch):
    """Inside `serve`, stdout is the MCP channel: the browser launcher must not inherit it."""
    import subprocess

    from eve_mcp.auth import login_manager as lm

    calls = []

    class P:
        def __init__(self, args, **kw):
            calls.append((args, kw))

    monkeypatch.setattr(lm.subprocess, "Popen", P)
    monkeypatch.setattr(lm.shutil, "which", lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else None)
    assert lm.open_browser_quietly("https://x", platform="linux") is True
    args, kw = calls[0]
    assert args == ["/usr/bin/xdg-open", "https://x"]
    assert kw["stdin"] is kw["stdout"] is kw["stderr"] is subprocess.DEVNULL
    assert lm.open_browser_quietly("https://x", platform="darwin") is True
    assert calls[1][0] == ["open", "https://x"] and calls[1][1]["stdout"] is subprocess.DEVNULL


def test_no_graphical_browser_returns_false(monkeypatch):
    from eve_mcp.auth import login_manager as lm

    monkeypatch.setattr(lm.shutil, "which", lambda name: None)
    monkeypatch.setattr(lm.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no console browser")))
    assert lm.open_browser_quietly("https://x", platform="linux") is False


async def test_wait_returns_when_login_completes(tmp_path):
    port = free_port()
    ob, _ = browser(port, delay=0.5)
    lm, _ = manager(tmp_path, ob, port, timeout=10)
    await lm.start()
    state = await lm.wait(5)
    assert state.status == "succeeded" and state.character == "Dexter Roark"


async def test_wait_times_out_while_still_pending(tmp_path):
    lm, _ = manager(tmp_path, lambda u: True, free_port(), timeout=10)
    await lm.start()
    state = await lm.wait(0.2)
    assert state.status == "pending"
    assert not lm._task.done()  # waiting must not cancel the login
    await lm.cancel()
