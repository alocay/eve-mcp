import pytest


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch, tmp_path):
    """Keep tests away from the real %APPDATA%\\eve-mcp and real env overrides."""
    for var in ("EVE_MCP_CLIENT_ID", "EVE_MCP_CONTACT", "EVE_MCP_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("EVE_MCP_HOME", str(tmp_path / "home"))
