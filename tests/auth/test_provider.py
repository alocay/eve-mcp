import pytest

from eve_mcp.auth.provider import (
    Character,
    CharacterNotFound,
    LocalCharacterProvider,
    MissingScope,
    NotLoggedIn,
    require_scope,
)
from eve_mcp.auth.sso import CharacterIdentity, InvalidGrant, TokenSet
from eve_mcp.config import CharacterEntry, Config

DEX = 2112000001


class MemStore:
    def __init__(self, data=None):
        self.data = dict(data or {})

    def get_refresh(self, cid):
        return self.data.get(cid)

    def set_refresh(self, cid, tok):
        self.data[cid] = tok

    def delete(self, cid):
        self.data.pop(cid, None)


class FakeSso:
    def __init__(self, clock, identity_id=DEX, fail=None):
        self.clock = clock
        self.identity_id = identity_id
        self.fail = fail
        self.refresh_calls = 0

    async def refresh(self, rt):
        if self.fail:
            raise self.fail
        self.refresh_calls += 1
        return TokenSet(f"access{self.refresh_calls}", f"rotated{self.refresh_calls}", self.clock() + 1200)

    async def verify(self, at):
        return CharacterIdentity(self.identity_id, "Dexter Roark", frozenset({"esi-wallet.read_character_wallet.v1"}))


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def make(store=None, sso=None, clock=None):
    clock = clock or Clock()
    cfg = Config(
        client_id="c",
        user_agent_contact="me@x",
        default_character="Dexter Roark",
        characters=[CharacterEntry(DEX, "Dexter Roark"), CharacterEntry(5, "Alt One")],
    )
    store = store if store is not None else MemStore({DEX: "r0"})
    sso = sso or FakeSso(clock)
    return LocalCharacterProvider(cfg, store, sso, clock=clock), store, sso, clock


async def test_get_access_token_refreshes_and_persists_rotation():
    p, store, sso, _ = make()
    assert await p.get_access_token(DEX) == "access1"
    assert store.data[DEX] == "rotated1"


async def test_access_token_reused_until_near_expiry():
    p, store, sso, clock = make()
    await p.get_access_token(DEX)
    clock.t += 1000
    assert await p.get_access_token(DEX) == "access1"
    clock.t += 150  # 50s left < 60s
    assert await p.get_access_token(DEX) == "access2"
    assert sso.refresh_calls == 2


async def test_invalid_grant_becomes_not_logged_in():
    clock = Clock()
    p, *_ = make(sso=FakeSso(clock, fail=InvalidGrant("x")), clock=clock)
    with pytest.raises(NotLoggedIn) as e:
        await p.get_access_token(DEX)
    assert "log you in" in str(e.value)
    assert "Dexter Roark" in str(e.value)


async def test_no_stored_token_not_logged_in():
    p, *_ = make(store=MemStore())
    with pytest.raises(NotLoggedIn):
        await p.get_access_token(DEX)


async def test_jwt_character_mismatch_rejected():
    clock = Clock()
    p, *_ = make(sso=FakeSso(clock, identity_id=999), clock=clock)
    with pytest.raises(NotLoggedIn):
        await p.get_access_token(DEX)


async def test_missing_scope_message():
    p, *_ = make()
    ch = p.get_character(None)
    with pytest.raises(MissingScope) as e:
        await require_scope(p, ch, "esi-search.search_structures.v1")
    msg = str(e.value)
    assert "esi-search.search_structures.v1" in msg and "log you in" in msg
    await require_scope(p, ch, "esi-wallet.read_character_wallet.v1")


def test_get_character_case_insensitive_and_unknown_lists_names():
    p, *_ = make()
    assert p.get_character(None) == Character(DEX, "Dexter Roark")
    assert p.get_character("alt one") == Character(5, "Alt One")
    with pytest.raises(CharacterNotFound) as e:
        p.get_character("Nobody")
    assert "Dexter Roark" in str(e.value) and "Alt One" in str(e.value)


def test_no_characters_configured():
    cfg = Config(client_id="c", user_agent_contact="x")
    p = LocalCharacterProvider(cfg, MemStore(), FakeSso(Clock()))
    with pytest.raises(NotLoggedIn):
        p.get_character(None)


def test_list_characters_sees_logins_from_other_processes(tmp_path):
    from eve_mcp.auth.provider import LocalCharacterProvider
    from eve_mcp.config import CharacterEntry, load_config, save_characters

    path = tmp_path / "config.toml"
    p = LocalCharacterProvider(load_config(path), MemStore(), FakeSso(Clock()))
    assert p.list_characters() == []
    save_characters(load_config(path), [CharacterEntry(7, "Dexter Roark")], default="Dexter Roark")
    assert [c.name for c in p.list_characters()] == ["Dexter Roark"]
