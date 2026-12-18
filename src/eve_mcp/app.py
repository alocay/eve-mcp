"""Build the MCP server from a Services container (shared by all transports)."""

from __future__ import annotations

from eve_mcp import __version__

from mcp.server.mcpserver import MCPServer

from eve_mcp.services import Services
from eve_mcp.tools import register_tools

INSTRUCTIONS = """Read-only access to an EVE Online character's assets, wallet, market orders,
industry jobs, fittings and more, plus public market data and static blueprint data.
Names or IDs are accepted everywhere; every ID in output is shown with its name.
Authenticated tools take an optional `character` (defaults to the configured character).
When the user asks to log in to EVE, call `login`: it opens EVE Online's login page in their browser;
then call `check_login`, which waits for them to finish. If a tool says they are not logged in, ask the user
whether to log in now before calling `login`, rather than opening their browser unasked.
Nothing here can change anything in game."""


def build_app(services: Services, lifespan=None) -> MCPServer:
    kwargs = {"lifespan": lifespan} if lifespan is not None else {}
    mcp = MCPServer(
        "eve-online-mcp",
        title="EVE Online",
        description="Read-only EVE Online (the game) data for your characters and the markets, via CCP's ESI",
        version=__version__,
        website_url="https://github.com/alocay/eve-mcp",
        instructions=INSTRUCTIONS,
        **kwargs,
    )
    register_tools(mcp, services)
    return mcp
