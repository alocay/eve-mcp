"""Account tools: log in, log out, list characters. These change local state (stored logins), never the game."""

from __future__ import annotations

from mcp.types import ToolAnnotations

from eve_mcp.auth.provider import NOT_LOGGED_IN
from eve_mcp.services import Services
from eve_mcp.tools._common import tool, tool_errors

CHECK_WAIT_SECONDS = 40  # under the ~60 s many MCP clients allow for one tool call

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
        lead = "A login is already waiting." if res.status == "pending" else "Opened EVE Online's login page."
        return (
            f"{lead} Finish logging in in your browser: pick your character and approve.\n"
            f"If the browser did not open, use this link: {res.url} (it works for 5 minutes).\n"
            "Now call check_login: it waits for the user to finish in the browser and reports the result."
        )

    @tool(mcp)
    async def check_login() -> str:
        """After login: wait (up to 40 seconds) for the user to finish EVE Online's login in the browser, then
        report whether it worked. If it says the login is still waiting, call it again."""
        if svc.login is None:
            return "Login is not available in this server mode."
        st = await svc.login.wait(CHECK_WAIT_SECONDS)
        if st.status == "succeeded":
            return f"Logged in as {st.character}. Their EVE data is now available to the other tools."
        if st.status == "pending":
            return (
                "Still waiting for the user to approve in the browser. "
                "Call check_login again (the login link works for 5 minutes)."
            )
        if st.status == "failed":
            return f"Login failed: {st.error}. Call login to try again."
        return "No login is in progress. Call login to start one."

    @mcp.tool(annotations=LOGOUT, structured_output=False)
    @tool_errors
    async def logout(character: str | None = None) -> str:
        """Log an EVE character out: deletes its stored login from this computer. Defaults to the default character."""
        ch = svc.provider.logout(character)
        return f"Logged out {ch.name} ({ch.id}). Its stored login was deleted from this computer."
