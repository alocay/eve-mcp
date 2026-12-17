from eve_mcp.__main__ import main


def test_login_without_config_exits_2(capsys):
    assert main(["login"]) == 2
    err = capsys.readouterr().err
    assert "client_id" in err and "user_agent_contact" in err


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
