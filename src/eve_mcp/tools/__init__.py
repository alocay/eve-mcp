"""MCP tool registration. The only MCP-aware package besides app.py and transports."""

from __future__ import annotations

from eve_mcp.services import Services


def register_tools(mcp, svc: Services) -> None:
    from eve_mcp.tools import helpers, wallet

    for module in (helpers, wallet):
        module.register(mcp, svc)
