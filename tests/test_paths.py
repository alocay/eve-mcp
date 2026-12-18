from pathlib import Path

from eve_mcp.paths import data_dir, legacy_dirs, migrate_legacy

HOME = Path("/h/u")


def test_data_dir_per_platform():
    # Not under AppData: Microsoft Store (MSIX) apps such as Claude Desktop redirect new AppData folders
    # into their private storage, which would hide logins from every other client.
    assert data_dir("win32", {"APPDATA": r"C:\Users\u\AppData\Roaming"}, HOME) == HOME / ".eve-mcp"
    assert data_dir("darwin", {}, HOME) == HOME / "Library" / "Application Support" / "eve-mcp"
    assert data_dir("linux", {}, HOME) == HOME / ".local" / "share" / "eve-mcp"
    assert data_dir("linux", {"XDG_DATA_HOME": "/x/data"}, HOME) == Path("/x/data") / "eve-mcp"


def test_eve_mcp_home_overrides_everything():
    for plat in ("win32", "darwin", "linux"):
        assert data_dir(plat, {"EVE_MCP_HOME": "/custom", "APPDATA": "/a"}, HOME) == Path("/custom")


def test_legacy_dirs():
    assert legacy_dirs("win32", {"APPDATA": r"C:\R"}, HOME) == [Path(r"C:\R") / "eve-mcp"]
    assert legacy_dirs("darwin", {}, HOME) == [HOME / ".config" / "eve-mcp"]
    assert legacy_dirs("linux", {}, HOME) == [HOME / ".config" / "eve-mcp"]


def _seed(d: Path):
    (d / "sde").mkdir(parents=True)
    (d / "config.toml").write_text('client_id = "x"\n', encoding="utf-8")
    (d / "tokens.json").write_text("{}", encoding="utf-8")
    (d / "sde" / "static.db").write_bytes(b"db")


def test_migrate_legacy_moves_once(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    _seed(old)
    assert migrate_legacy(new, [old]) == old
    assert (new / "config.toml").read_text(encoding="utf-8") == 'client_id = "x"\n'
    assert (new / "tokens.json").exists() and (new / "sde" / "static.db").read_bytes() == b"db"
    assert not (old / "config.toml").exists()
    assert migrate_legacy(new, [old]) is None


def test_migrate_legacy_skips_when_target_has_data(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    _seed(old)
    new.mkdir()
    (new / "config.toml").write_text("mine", encoding="utf-8")
    assert migrate_legacy(new, [old]) is None
    assert (new / "config.toml").read_text(encoding="utf-8") == "mine"
    assert (old / "config.toml").exists()


def test_migrate_legacy_no_source(tmp_path):
    assert migrate_legacy(tmp_path / "new", [tmp_path / "missing"]) is None
