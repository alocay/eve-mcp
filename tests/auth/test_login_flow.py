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
