from eve_mcp.__main__ import main


def test_login_with_placeholder_client_id_exits_2(capsys, monkeypatch):
    from eve_mcp import config

    monkeypatch.setattr(config, "DEFAULT_CLIENT_ID", config.PLACEHOLDER_CLIENT_ID)
    assert main(["login"]) == 2
    assert "shared EVE app client ID is not set" in capsys.readouterr().err


def test_whoami_works_without_any_config(capsys):
    assert main(["whoami", "--offline"]) == 0
    assert "No characters logged in" in capsys.readouterr().out


def test_whoami_lists_characters_without_tokens(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "home" / "config.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(
        'client_id="c"\nuser_agent_contact="me@x"\n\n[[characters]]\nid = 7\nname = "Dexter Roark"\n',
        encoding="utf-8",
    )
    from eve_mcp.auth import tokens

    store = tokens.FileTokenStore(tmp_path / "t.json")
    store.set_refresh(7, "SUPERSECRET")
    monkeypatch.setattr("eve_mcp.__main__.default_token_store", lambda home: store)
    assert main(["whoami", "--offline"]) == 0
    out = capsys.readouterr().out
    assert "Dexter Roark (7)" in out and "stored login: yes" in out
    assert "SUPERSECRET" not in out


def test_logout_deletes_token(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "home" / "config.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text('[[characters]]\nid = 7\nname = "Dexter Roark"\n', encoding="utf-8")
    from eve_mcp.auth import tokens

    store = tokens.FileTokenStore(tmp_path / "t.json")
    store.set_refresh(7, "x")
    monkeypatch.setattr("eve_mcp.__main__.default_token_store", lambda home: store)
    assert main(["logout"]) == 0
    assert store.get_refresh(7) is None


def test_login_timeout_flag_parsed(monkeypatch, tmp_path):
    import eve_mcp.__main__ as m

    seen = {}

    async def fake_login(cfg, no_browser, timeout):
        seen["timeout"] = timeout
        return 0

    monkeypatch.setenv("EVE_MCP_CLIENT_ID", "c")
    monkeypatch.setenv("EVE_MCP_CONTACT", "x")
    monkeypatch.setattr(m, "_login", fake_login)
    assert m.main(["login", "--timeout", "45"]) == 0
    assert seen["timeout"] == 45
    assert m.main(["login"]) == 0
    assert seen["timeout"] == 120


def test_version_flag(capsys):
    import pytest

    from eve_mcp import __version__

    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == f"eve-online-mcp {__version__}"


def test_no_subcommand_means_serve(monkeypatch):
    seen = {}
    monkeypatch.setattr("eve_mcp.transports.stdio.run_stdio", lambda cfg: seen.setdefault("ran", True))
    assert main([]) == 0
    assert seen == {"ran": True}


def test_install_subcommand_delegates(monkeypatch):
    seen = {}
    monkeypatch.setattr("eve_mcp.install.installer.run_install", lambda argv: seen.setdefault("argv", argv) and 0)
    assert main(["install", "--list", "--client", "cursor"]) == 0
    assert seen["argv"] == ["--list", "--client", "cursor"]
