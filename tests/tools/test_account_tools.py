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


class WaitingLogin(FakeLogin):
    def __init__(self, final):
        super().__init__(LoginStart("https://x", "started", ""))
        self.final = final
        self.waited = None

    async def wait(self, seconds):
        self.waited = seconds
        self.state = self.final
        return self.final


async def test_login_tells_agent_to_check(app, services):
    services.login = FakeLogin(LoginStart("https://x", "started", ""))
    assert "check_login" in await call(app, "login")


async def test_check_login_reports_success(app, services):
    services.login = WaitingLogin(LoginState("succeeded", character="Dexter Roark"))
    out = await call(app, "check_login")
    assert "Logged in as Dexter Roark" in out and services.login.waited == 40


async def test_check_login_still_waiting_and_failed(app, services):
    services.login = WaitingLogin(LoginState("pending", url="https://x"))
    assert "Still waiting" in await call(app, "check_login") and "check_login again" in await call(app, "check_login")
    services.login = WaitingLogin(LoginState("failed", error="Login state mismatch"))
    assert "Login failed: Login state mismatch" in await call(app, "check_login")
    services.login = WaitingLogin(LoginState("idle"))
    assert "No login is in progress" in await call(app, "check_login")
