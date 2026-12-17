"""Navigation tools: route with risk info, current location."""

from __future__ import annotations

from eve_mcp.core import navigation as nav
from eve_mcp.format.tables import table
from eve_mcp.services import Services
from eve_mcp.tools._common import character_scope, tool
from eve_mcp.tools.market import optional_character
from eve_mcp.static.autoinstall import unavailable_message

DANGER_KILLS = 5


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_route(origin: str, destination: str, preference: str = "shortest", character: str | None = None) -> str:
        """Jump route between two systems (preference: shortest | safer | less_secure) with each system's
        security and ship/pod kills in the last hour. Flags low/null-sec and busy systems."""
        ch = optional_character(svc, character)
        o = await svc.names.resolve(origin, ["solar_system"], ch)
        d = await svc.names.resolve(destination, ["solar_system"], ch)
        ids = await nav.route(svc, o.id, d.id, preference)
        if not ids:
            return f"No route found from {o} to {d} with preference {preference}."
        stops = await nav.enrich(svc, ids, ch)
        rows = []
        classes = {"high": 0, "low": 0, "null": 0, "unknown": 0}
        for i, s in enumerate(stops):
            cls = nav.sec_class(s.security)
            classes[cls] += 1
            flags = []
            if cls in ("low", "null"):
                flags.append(f"⚠ {cls}-sec")
            if s.ship_kills >= DANGER_KILLS:
                flags.append(f"{s.ship_kills} ship kills last hour")
            rows.append([i, str(s.system), nav.sec_display(s.security), s.ship_kills, s.pod_kills, ", ".join(flags)])
        summary = (
            f"{o} → {d} ({preference}): {len(ids) - 1} jumps; high-sec systems: {classes['high']}, "
            f"low-sec systems: {classes['low']}, null-sec systems: {classes['null']}."
        )
        if svc.static is None:
            summary += f"\n_Security status unavailable. {unavailable_message(svc.sde_state)}_"
        return summary + "\n\n" + table(["#", "System", "Sec", "Ship kills (1h)", "Pod kills (1h)", "Notes"], rows)

    @tool(mcp)
    async def get_location(character: str | None = None) -> str:
        """Where your character is now: solar system and station/structure if docked."""
        ch = await character_scope(svc, character, nav.LOCATION_SCOPE)
        system, place = await nav.location(svc, ch)
        return f"{ch.name} is in {system}" + (f", docked at {place}." if place else ", in space.")
