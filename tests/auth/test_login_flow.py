import socket
import threading
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from eve_mcp.auth.login_flow import run_login
from eve_mcp.auth.sso import CharacterIdentity, SsoError, TokenSet
from eve_mcp.config import CharacterEntry, load_config

from .test_provider import MemStore


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class FakeSso:
    client_id = "client-abc"

    def __init__(self):
        self.exchanged = None

    async def exchange_code(self, code, verifier):
        self.exchanged = (code, verifier)
        return TokenSet("acc", "ref", time.time() + 1200)

    async def verify(self, at):
        return CharacterIdentity(2112000001, "Dexter Roark", frozenset({"x"}))


def browser(port, state_override=None, delay=0.2):
    hits = {}

    def open_browser(url):
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        state = state_override or q["state"]

        def go():
            time.sleep(delay)
            r = httpx.get(f"http://127.0.0.1:{port}/callback", params={"code": "c0de", "state": state})
            hits["status"] = r.status_code
            hits["body"] = r.text

        threading.Thread(target=go, daemon=True).start()
        return True

    return open_browser, hits


async def test_login_flow_happy_path(tmp_path):
    cfg = load_config(tmp_path / "config.toml")
    store, sso = MemStore(), FakeSso()
    port = free_port()
    ob, hits = browser(port)
    ident = await run_login(cfg, store, sso, open_browser=ob, port=port, timeout=10)
    assert ident.character_id == 2112000001
    assert store.data[2112000001] == "ref"
    assert sso.exchanged[0] == "c0de"
    again = load_config(tmp_path / "config.toml")
    assert again.characters == [CharacterEntry(2112000001, "Dexter Roark")]
    assert again.default_character == "Dexter Roark"
    time.sleep(0.1)
    assert hits["status"] == 200 and "Dexter Roark" in hits["body"]


async def test_login_flow_state_mismatch_rejected(tmp_path):
    cfg = load_config(tmp_path / "config.toml")
    port = free_port()
    ob, hits = browser(port, state_override="forged")
    with pytest.raises(SsoError):
        await run_login(cfg, MemStore(), FakeSso(), open_browser=ob, port=port, timeout=10)


async def test_login_flow_timeout(tmp_path):
    cfg = load_config(tmp_path / "config.toml")
    with pytest.raises(SsoError) as e:
        await run_login(cfg, MemStore(), FakeSso(), open_browser=lambda u: True, port=free_port(), timeout=0.5)
    assert "timed out" in str(e.value).lower()


async def test_login_timeout_explains_likely_causes(tmp_path):
    cfg = load_config(tmp_path / "config.toml")
    with pytest.raises(SsoError) as e:
        await run_login(cfg, MemStore(), FakeSso(), open_browser=lambda u: True, port=free_port(), timeout=0.3)
    msg = str(e.value)
    assert "scope" in msg and "is not valid" in msg  # EVE's error page wording
    assert "client_id" in msg and "http://localhost:8765/callback" in msg


async def test_login_announces_how_to_cancel(tmp_path):
    cfg = load_config(tmp_path / "config.toml")
    said = []
    with pytest.raises(SsoError):
        await run_login(cfg, MemStore(), FakeSso(), open_browser=lambda u: True, port=free_port(), timeout=0.3,
                        announce=said.append, waiting=said.append)
    assert any("Ctrl+C" in s and "0 min" not in s for s in said)


async def test_login_cancel_is_prompt_and_frees_port(tmp_path):
    import asyncio

    cfg = load_config(tmp_path / "config.toml")
    port = free_port()
    task = asyncio.create_task(
        run_login(cfg, MemStore(), FakeSso(), open_browser=lambda u: True, port=port, timeout=60)
    )
    await asyncio.sleep(0.3)
    t0 = time.monotonic()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert time.monotonic() - t0 < 2
    s = socket.socket()
    s.bind(("127.0.0.1", port))  # listener closed
    s.close()


async def test_login_error_description_shown(tmp_path):
    cfg = load_config(tmp_path / "config.toml")
    port = free_port()

    def ob(url):
        def hit():
            time.sleep(0.2)
            httpx.get(f"http://127.0.0.1:{port}/callback?error=invalid_scope&error_description=The+requested+scope+is+not+valid")
        threading.Thread(target=hit, daemon=True).start()
        return True

    with pytest.raises(SsoError) as e:
        await run_login(cfg, MemStore(), FakeSso(), open_browser=ob, port=port, timeout=10)
    assert "invalid_scope" in str(e.value) and "The requested scope is not valid" in str(e.value)


async def test_login_keeps_characters_added_by_another_process(tmp_path):
    """Each client runs its own process with its own Config; a login must not drop the other's characters."""
    from eve_mcp.config import save_characters

    path = tmp_path / "config.toml"
    mine = load_config(path)  # this process started before the other one logged in
    other = load_config(path)
    save_characters(other, [CharacterEntry(99, "Alt Char")], default="Alt Char")
    port = free_port()
    ob, _ = browser(port)
    await run_login(mine, MemStore(), FakeSso(), open_browser=ob, port=port, timeout=10)
    names = [c.name for c in load_config(path).characters]
    assert names == ["Alt Char", "Dexter Roark"]
    assert [c.name for c in mine.characters] == ["Alt Char", "Dexter Roark"]
