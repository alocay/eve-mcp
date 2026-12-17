"""Regression tests for final-review findings."""

import httpx
import pytest
import respx

from eve_mcp.auth.provider import LocalCharacterProvider, MissingScope, require_scope
from eve_mcp.auth.sso import CharacterIdentity, SsoError, TokenSet
from eve_mcp.config import CharacterEntry, Config, save_characters
from eve_mcp.esi.client import EsiClient
from eve_mcp.esi.errors import EsiUnavailable

from .auth.test_provider import Clock, MemStore
from .tools.conftest import call, names_route
from .tools.test_market_tools import BOOK, FORGE, JITA44, NAMES, ids_route, order

BASE = "https://esi.evetech.net"
DOMAIN = 10000043


# 3. re-login picked up without restart --------------------------------------------------
class RotatingSso:
    def __init__(self, clock):
        self.clock = clock
        self.scopes = frozenset({"a.v1"})

    async def refresh(self, rt):
        return TokenSet("acc", rt, self.clock() + 1200)

    async def verify(self, at):
        return CharacterIdentity(7, "Dex", self.scopes)


async def test_missing_scope_rechecks_after_relogin(tmp_path):
    clock = Clock()
    cfg = Config(client_id="c", user_agent_contact="x", characters=[CharacterEntry(7, "Dex")], path=tmp_path / "c.toml")
    sso = RotatingSso(clock)
    p = LocalCharacterProvider(cfg, MemStore({7: "r"}), sso, clock=clock)
    ch = p.get_character(None)
    with pytest.raises(MissingScope):
        await require_scope(p, ch, "b.v1")
    sso.scopes = frozenset({"a.v1", "b.v1"})  # user re-ran login with the new scope
    await require_scope(p, ch, "b.v1")


async def test_new_character_found_after_login_without_restart(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text('[[characters]]\nid = 7\nname = "Dex"\n', encoding="utf-8")
    from eve_mcp.config import load_config

    cfg = load_config(path)
    p = LocalCharacterProvider(cfg, MemStore(), RotatingSso(Clock()))
    other = load_config(path)
    save_characters(other, [CharacterEntry(7, "Dex"), CharacterEntry(8, "Alt")])
    assert p.get_character("alt").id == 8


@respx.mock
async def test_401_drops_cached_token_and_retries():
    tokens = iter(["old", "new"])
    dropped = []

    async def ts(cid):
        return next(tokens)

    c = EsiClient("ua", "2026-12-01", token_source=ts, invalidate_token=dropped.append)
    route = respx.get(f"{BASE}/characters/7/wallet/").mock(
        side_effect=[httpx.Response(401, json={"error": "token expired"}), httpx.Response(200, json=5.0)]
    )
    assert await c.get("/characters/7/wallet/", character_id=7) == 5.0
    assert dropped == [7]
    assert route.calls.last.request.headers["Authorization"] == "Bearer new"
    await c.aclose()


# 4. network errors are friendly --------------------------------------------------------------
@respx.mock
async def test_transport_error_retried_then_esi_unavailable():
    sleeps = []

    async def sleep(s):
        sleeps.append(s)

    c = EsiClient("ua", "2026-12-01", sleep=sleep)
    route = respx.get(f"{BASE}/status/").mock(side_effect=httpx.ConnectTimeout("slow"))
    with pytest.raises(EsiUnavailable) as e:
        await c.get("/status/")
    assert route.call_count == 3 and "network" in str(e.value).lower()
    await c.aclose()


@respx.mock
async def test_jwks_failure_is_sso_error():
    from eve_mcp.auth.sso import SsoClient

    from .auth.jwt_helpers import mint

    respx.get("https://login.eveonline.com/oauth/jwks").mock(return_value=httpx.Response(503))
    async with httpx.AsyncClient() as http:
        with pytest.raises(SsoError):
            await SsoClient("client-abc", http, "ua").verify(mint())


# 5. structure no-access is per character and not cached on transient errors ----------------
@respx.mock
async def test_structure_transient_error_not_cached_and_per_character():
    from eve_mcp.auth.provider import Character
    from eve_mcp.core.names import NameResolver

    from .fakes import FakeProvider

    async def ts(cid):
        return "t"

    esi = EsiClient("ua", "2026-12-01", token_source=ts, sleep=lambda s: _noop())
    r = NameResolver(esi, FakeProvider())
    a, b = Character(1, "A"), Character(2, "B")
    sid = 1035466617946
    route = respx.get(f"{BASE}/universe/structures/{sid}/").mock(
        side_effect=[httpx.Response(502), httpx.Response(502), httpx.Response(502),  # transient (3 tries)
                     httpx.Response(403, json={"error": "Forbidden"}),             # A: no access
                     httpx.Response(200, json={"name": "Amamake - Market Hub"})]   # B: has access
    )
    assert "no access" in (await r.name(sid, a)).name
    assert "no access" in (await r.name(sid, a)).name  # retried: 403 now, cached for A
    assert (await r.name(sid, b)).name == "Amamake - Market Hub"
    # once any of the user's characters knows the name, show it everywhere (no extra call)
    assert (await r.name(sid, a)).name == "Amamake - Market Hub"
    assert route.call_count == 5
    await esi.aclose()


async def _noop():
    return None
