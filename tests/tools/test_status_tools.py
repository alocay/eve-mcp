from pathlib import Path

from eve_mcp import __version__

from .conftest import call


async def test_server_status_reports_folder_and_characters(app, services):
    services.data_dir = Path("/data/eve-mcp")
    services.token_storage = "system credential store (keyring)"
    out = await call(app, "server_status")
    assert f"eve-online-mcp {__version__}" in out
    assert str(Path("/data/eve-mcp")) in out
    assert "Dexter Roark (2112000001)" in out
    assert "system credential store (keyring)" in out
    assert "Game data: not installed" in out


def test_start_marker_written(tmp_path):
    from eve_mcp.transports.stdio import write_start_marker

    write_start_marker(tmp_path)
    text = (tmp_path / ".last-server-start").read_text(encoding="utf-8")
    assert "pid" in text and "started" in text


async def test_server_status_with_game_data_installed(app, services):
    from eve_mcp.static.repository import SdeMeta

    class Static:
        def meta(self):
            return SdeMeta(3857798, "20261217T111834Z", "2026-12-17T12:00:00+00:00")

    services.static = Static()
    out = await call(app, "server_status")
    assert "Game data: build 3857798 (20261217T111834Z)" in out


async def test_server_status_reports_login_state(app, services):
    from eve_mcp.auth.login_manager import LoginState

    class L:
        state = LoginState("failed", error="Login state mismatch")

    services.login = L()
    assert "Last login: failed (Login state mismatch)" in await call(app, "server_status")
    L.state = LoginState("pending", url="https://x")
    assert "Login: waiting for you to finish in the browser" in await call(app, "server_status")


async def test_server_status_reports_download_state(app, services):
    from eve_mcp.static.autoinstall import SdeState

    services.sde_state = SdeState("downloading")
    assert "Game data: downloading (first run, about a minute)" in await call(app, "server_status")
    services.sde_state = SdeState("failed", "HTTP 503")
    assert "Game data: download failed (HTTP 503)" in await call(app, "server_status")
