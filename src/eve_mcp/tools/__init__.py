"""MCP tool registration. The only MCP-aware package besides app.py and transports."""

from __future__ import annotations

from eve_mcp.services import Services


def register_tools(mcp, svc: Services) -> None:
    from eve_mcp.tools import helpers, orders, wallet

    for module in (helpers, wallet, orders):
        module.register(mcp, svc)
