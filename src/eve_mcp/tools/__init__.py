"""MCP tool registration. The only MCP-aware package besides app.py and transports."""

from __future__ import annotations

from eve_mcp.services import Services


def register_tools(mcp, svc: Services) -> None:
    from eve_mcp.tools import assets, helpers, industry, market, orders, wallet

    for module in (helpers, wallet, orders, market, assets, industry):
        module.register(mcp, svc)
    market.register_structure(mcp, svc)
