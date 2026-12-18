"""server_status: what this eve-mcp process is using (version, data folder, logins, game data)."""

from __future__ import annotations

from eve_mcp import __version__
from eve_mcp.services import Services
from eve_mcp.tools._common import tool


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def server_status() -> str:
        """eve-mcp's own status: version, data folder, logged-in characters, token storage and game data.
        Use it when something seems off (e.g. "not logged in" unexpectedly)."""
        chars = svc.provider.list_characters()
        lines = [
            f"eve-online-mcp {__version__}",
            f"Data folder: {svc.data_dir or 'unknown'}",
            f"Token storage: {svc.token_storage or 'unknown'}",
            "Characters: " + (", ".join(f"{c.name} ({c.id})" for c in chars) if chars else "none logged in"),
        ]
        meta = svc.static.meta() if svc.static is not None else None
        sde = getattr(svc, "sde_state", None)
        if meta:
            lines.append(f"Game data: build {meta.build_number} ({meta.release})")
        elif sde is not None and sde.status == "downloading":
            lines.append("Game data: downloading (first run, about a minute)")
        elif sde is not None and sde.status == "failed":
            lines.append(f"Game data: download failed ({sde.detail})")
        else:
            lines.append("Game data: not installed")
        st = getattr(svc.login, "state", None)
        if st is not None and st.status == "pending":
            lines.append("Login: waiting for you to finish in the browser")
        elif st is not None and st.status == "failed":
            lines.append(f"Last login: failed ({st.error})")
        elif st is not None and st.status == "succeeded":
            lines.append(f"Last login: succeeded ({st.character})")
        if svc.sde_notice:
            lines.append(svc.sde_notice)
        return "\n".join(lines)
