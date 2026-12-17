from eve_mcp.auth.login_manager import LoginStart, LoginState

from .conftest import call


class FakeLogin:
    def __init__(self, result):
        self.result = result
        self.state = LoginState("idle")

    async def start(self):
        return self.result


async def test_login_tool_returns_url_and_instructions(app, services):
    services.login = FakeLogin(LoginStart("https://login.eveonline.com/x?y", "started", ""))
    out = await call(app, "login")
    assert "https://login.eveonline.com/x?y" in out
    assert "finish logging in in your browser" in out.lower()


async def test_login_tool_unavailable_message(app, services):
    services.login = FakeLogin(LoginStart(None, "unavailable", "Port 8765 is in use: another login is in progress."))
    assert "another login is in progress" in await call(app, "login")


async def test_not_logged_in_message_for_agents(app, services, provider):
    provider.chars = []
    out = await call(app, "get_wallet_balance")
    assert "Not logged in yet. Ask me to log you in" in out
    out = await call(app, "list_characters")
    assert "Ask me to log you in" in out


async def test_logout_removes_character(app, services, provider):
    out = await call(app, "logout", character="Dexter Roark")
    assert "Logged out Dexter Roark" in out
    assert provider.logged_out == [2112000001]
