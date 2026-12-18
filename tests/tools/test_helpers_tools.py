import httpx
import pytest

from eve_mcp.auth.provider import NotLoggedIn

from .conftest import call, names_route


async def test_tools_registered(app):
    names = {t.name for t in await app.list_tools()}
    assert {
        "list_characters",
        "resolve_ids",
        "resolve_names",
        "get_wallet_balance",
        "get_wallet_journal",
        "get_transactions",
    } <= names


LOCAL_STATE_TOOLS = {"login", "logout"}  # change stored logins on this computer, never the game


async def test_tools_are_read_only(app):
    for t in await app.list_tools():
        assert t.annotations is not None, t.name
        assert t.annotations.read_only_hint is (t.name not in LOCAL_STATE_TOOLS), t.name


async def test_list_characters(app):
    out = await call(app, "list_characters")
    assert "Dexter Roark (2112000001)" in out


async def test_resolve_ids_tool_table(app, esi_mock):
    esi_mock.post("/universe/ids/").mock(
        return_value=httpx.Response(200, json={"inventory_types": [{"id": 34, "name": "Tritanium"}]})
    )
    out = await call(app, "resolve_ids", names=["Tritanium"])
    assert "| Tritanium | 34 | inventory_type |" in out


async def test_resolve_ids_reports_unknown(app, esi_mock):
    esi_mock.post("/universe/ids/").mock(return_value=httpx.Response(200, json={}))
    esi_mock.get("/characters/2112000001/search/").mock(return_value=httpx.Response(200, json={}))
    out = await call(app, "resolve_ids", names=["Zzzq"])
    assert 'No match for "Zzzq"' in out


async def test_resolve_names_tool(app, esi_mock):
    names_route(esi_mock, {30000142: ("Jita", "solar_system")})
    out = await call(app, "resolve_names", ids=[30000142])
    assert "| 30000142 | Jita | solar_system |" in out


async def test_tool_returns_login_hint_on_not_logged_in(app, provider):
    async def boom(cid):
        raise NotLoggedIn("Dexter Roark")

    provider.get_access_token = boom
    provider.granted_scopes = boom
    out = await call(app, "get_wallet_balance")
    assert "log you in" in out


async def test_http_transport_not_implemented():
    from eve_mcp.transports.http import run_http

    with pytest.raises(NotImplementedError):
        run_http(None)


async def test_server_and_login_tool_name_eve_online(app):
    """Agents must connect "log me into EVE" with this server, not ask which "Eve" is meant."""
    assert "EVE Online" in (app.instructions or "")
    login = next(t for t in await app.list_tools() if t.name == "login")
    assert "EVE Online" in login.description


def test_server_identifies_as_eve_online(services):
    from eve_mcp import __version__
    from eve_mcp.app import build_app

    app = build_app(services)
    assert app.title == "EVE Online" and "EVE Online" in (app.description or "")
    assert app.version == __version__


async def test_agent_asks_before_opening_login_page_unprompted(app):
    """A tool failing for lack of login must not open a browser tab the user did not ask for."""
    text = " ".join((app.instructions or "").split())
    assert "or a tool says they are not logged in), call `login`" not in text
    assert "not logged in, ask the user whether to log in" in text
