from pathlib import Path

import pytest

from eve_mcp.config import (
    CALLBACK_URL,
    SCOPES,
    CharacterEntry,
    ConfigError,
    StructureAlias,
    load_config,
    save_characters,
)

FULL = """
client_id = "abc123"
user_agent_contact = "me@x.com"
default_character = "Dexter Roark"
compatibility_date = "2026-11-01"

[[characters]]
id = 2112000001
name = "Dexter Roark"

[structures]
"Amamake market" = { id = 1035466617946, broker_fee = 0.01 }
"""


def write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "config.toml"
    p.write_text(text, encoding="utf-8")
    return p


def test_constants():
    assert CALLBACK_URL == "http://localhost:8765/callback"
    assert SCOPES[0] == "esi-assets.read_assets.v1"
    assert SCOPES[-1] == "esi-search.search_structures.v1"
    assert len(SCOPES) == 17


def test_load_config_defaults(tmp_path):
    cfg = load_config(write(tmp_path, ""))
    assert cfg.compatibility_date == "2026-12-01"
    assert cfg.characters == []
    assert cfg.structures == []
    assert cfg.client_id is None


def test_load_config_missing_file_is_defaults(tmp_path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg.characters == []


def test_load_config_full(tmp_path):
    cfg = load_config(write(tmp_path, FULL))
    assert cfg.client_id == "abc123"
    assert cfg.default_character == "Dexter Roark"
    assert cfg.compatibility_date == "2026-11-01"
    assert cfg.characters == [CharacterEntry(2112000001, "Dexter Roark")]
    assert cfg.structures == [StructureAlias("Amamake market", 1035466617946, 0.01)]


def test_env_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("EVE_MCP_CLIENT_ID", "fromenv")
    monkeypatch.setenv("EVE_MCP_CONTACT", "env@x.com")
    cfg = load_config(write(tmp_path, FULL))
    assert cfg.client_id == "fromenv"
    assert cfg.user_agent_contact == "env@x.com"


def test_config_path_env(monkeypatch, tmp_path):
    p = write(tmp_path, FULL)
    monkeypatch.setenv("EVE_MCP_CONFIG", str(p))
    assert load_config().client_id == "abc123"


def test_defaults_without_config_file(tmp_path):
    from eve_mcp.config import DEFAULT_CLIENT_ID

    cfg = load_config(tmp_path / "none.toml")
    assert cfg.effective_client_id() == DEFAULT_CLIENT_ID
    assert cfg.user_agent() == "eve-online-mcp/0.1 (+https://github.com/alocay/eve-mcp)"


def test_user_agent_with_character_and_contact(tmp_path):
    cfg = load_config(write(tmp_path, FULL))
    assert cfg.user_agent() == "eve-online-mcp/0.1 (me@x.com; character:Dexter Roark)"
    cfg.user_agent_contact = None
    assert cfg.user_agent() == "eve-online-mcp/0.1 (+https://github.com/alocay/eve-mcp; character:Dexter Roark)"


def test_client_id_override_order(tmp_path, monkeypatch):
    from eve_mcp.config import DEFAULT_CLIENT_ID

    p = write(tmp_path, 'client_id = "from-file"\n')
    assert load_config(p).effective_client_id() == "from-file"
    monkeypatch.setenv("EVE_MCP_CLIENT_ID", "from-env")
    assert load_config(p).effective_client_id() == "from-env"
    monkeypatch.delenv("EVE_MCP_CLIENT_ID")
    assert load_config(tmp_path / "none.toml").effective_client_id() == DEFAULT_CLIENT_ID


def test_placeholder_detection(tmp_path):
    from eve_mcp import config

    assert load_config(tmp_path / "none.toml").client_id_is_placeholder() == (
        config.DEFAULT_CLIENT_ID == config.PLACEHOLDER_CLIENT_ID
    )
    assert not load_config(write(tmp_path, 'client_id = "real"\n')).client_id_is_placeholder()


def test_save_characters_preserves_other_keys(tmp_path):
    p = write(tmp_path, FULL)
    cfg = load_config(p)
    save_characters(cfg, [CharacterEntry(2112000001, "Dexter Roark"), CharacterEntry(5, "Alt One")])
    again = load_config(p)
    assert again.client_id == "abc123"
    assert again.structures == [StructureAlias("Amamake market", 1035466617946, 0.01)]
    assert again.characters == [CharacterEntry(2112000001, "Dexter Roark"), CharacterEntry(5, "Alt One")]


def test_save_characters_creates_file(tmp_path):
    p = tmp_path / "sub" / "config.toml"
    cfg = load_config(p)
    save_characters(cfg, [CharacterEntry(1, "A")])
    assert load_config(p).characters == [CharacterEntry(1, "A")]
