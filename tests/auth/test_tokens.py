import keyring.errors

from eve_mcp.auth import tokens
from eve_mcp.auth.sso import TokenSet
from eve_mcp.auth.tokens import FileTokenStore, default_token_store


def test_file_store_roundtrip(tmp_path):
    store = FileTokenStore(tmp_path / "tokens.json")
    assert store.get_refresh(1) is None
    store.set_refresh(1, "r1")
    store.set_refresh(2, "r2")
    again = FileTokenStore(tmp_path / "tokens.json")
    assert again.get_refresh(1) == "r1"
    again.delete(1)
    assert FileTokenStore(tmp_path / "tokens.json").get_refresh(1) is None
    assert FileTokenStore(tmp_path / "tokens.json").get_refresh(2) == "r2"


def test_default_store_falls_back_when_keyring_fails(monkeypatch, tmp_path, caplog):
    def boom(*a, **k):
        raise keyring.errors.NoKeyringError("no backend")

    monkeypatch.setattr(tokens.keyring, "set_password", boom)
    store = default_token_store(tmp_path)
    assert isinstance(store, FileTokenStore)
    assert store.path == tmp_path / "tokens.json"
    assert "keyring unavailable" in caplog.text.lower()


def test_default_store_uses_keyring_when_working(monkeypatch, tmp_path):
    mem = {}
    monkeypatch.setattr(tokens.keyring, "set_password", lambda s, u, p: mem.__setitem__((s, u), p))
    monkeypatch.setattr(tokens.keyring, "get_password", lambda s, u: mem.get((s, u)))
    monkeypatch.setattr(tokens.keyring, "delete_password", lambda s, u: mem.pop((s, u)))
    store = default_token_store(tmp_path)
    assert isinstance(store, tokens.KeyringTokenStore)
    store.set_refresh(5, "secret")
    assert mem[("eve-mcp", "refresh:5")] == "secret"
    assert store.get_refresh(5) == "secret"


def test_tokenset_repr_hides_secrets():
    ts = TokenSet("ACCESS123", "REFRESH456", 99.0)
    assert "ACCESS123" not in repr(ts) and "REFRESH456" not in repr(ts)
    assert "ACCESS123" not in str(ts)


def test_file_store_write_is_atomic(tmp_path, monkeypatch):
    import os
    import sys

    from eve_mcp.auth import tokens

    calls = []
    real_replace = os.replace

    def spy(src, dst):
        calls.append((str(src), str(dst)))
        return real_replace(src, dst)

    monkeypatch.setattr(tokens.os, "replace", spy)
    path = tmp_path / "tokens.json"
    store = tokens.FileTokenStore(path)
    store.set_refresh(7, "r1")
    store.set_refresh(7, "r2")
    assert len(calls) == 2
    assert all(dst == str(path) and src != dst and src.startswith(str(tmp_path)) for src, dst in calls)
    assert store.get_refresh(7) == "r2"
    if sys.platform != "win32":
        assert (path.stat().st_mode & 0o777) == 0o600
