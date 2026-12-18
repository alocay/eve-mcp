"""MCP tool registration. The only MCP-aware package besides app.py and transports."""

from __future__ import annotations

from eve_mcp.services import Services


def register_tools(mcp, svc: Services) -> None:
    from eve_mcp.tools import (
        account,
        assets,
        character_misc,
        contracts,
        fees,
        fittings,
        helpers,
        industry,
        market,
        navigation,
        orders,
        static,
        status,
        wallet,
    )

    for module in (
        account, helpers, wallet, orders, market, assets, industry, fees, fittings, contracts, navigation, character_misc, static, status,
    ):
        module.register(mcp, svc)
    market.register_structure(mcp, svc)
