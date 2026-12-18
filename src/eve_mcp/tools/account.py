"""Account tools: log in, log out, list characters. These change local state (stored logins), never the game."""

from __future__ import annotations

from mcp.types import ToolAnnotations

from eve_mcp.auth.provider import NOT_LOGGED_IN
from eve_mcp.services import Services
from eve_mcp.tools._common import tool, tool_errors

LOGIN = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True)
LOGOUT = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def list_characters() -> str:
        """List the EVE characters this server can read. If none, offer to log the user in with the login tool."""
        chars = svc.provider.list_characters()
        if not chars:
            return NOT_LOGGED_IN
        return "Characters:\n" + "\n".join(f"- {c.name} ({c.id})" for c in chars)

    @mcp.tool(annotations=LOGIN, structured_output=False)
    @tool_errors
    async def login() -> str:
        """Log in to EVE Online (the game): opens EVE Online's login page in the user's browser and returns
        immediately. Use this when the user asks to log in / connect / sign in to EVE.
        Give the user the link in case the browser did not open. After they approve in the browser,
        their character's data is available to the other tools (call list_characters to confirm).
        Call again to add another character."""
        if svc.login is None:
            return "Login is not available in this server mode."
        res = await svc.login.start()
        if res.status == "unavailable":
            return res.message
        lead = "A login is already waiting." if res.status == "pending" else "Opened EVE's login page."
        return (
            f"{lead} Finish logging in in your browser: pick your character and approve.\n"
            f"If the browser did not open, use this link: {res.url}\n"
            "The link works for 5 minutes. Afterwards, ask again and I'll check the login."
        )

    @mcp.tool(annotations=LOGOUT, structured_output=False)
    @tool_errors
    async def logout(character: str | None = None) -> str:
        """Log an EVE character out: deletes its stored login from this computer. Defaults to the default character."""
        ch = svc.provider.logout(character)
        return f"Logged out {ch.name} ({ch.id}). Its stored login was deleted from this computer."
