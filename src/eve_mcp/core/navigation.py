"""Routes (ESI route calculation), system security and recent kills, character location."""

from __future__ import annotations

from dataclasses import dataclass

from eve_mcp.auth.provider import Character
from eve_mcp.core.names import Named
from eve_mcp.services import Services

LOCATION_SCOPE = "esi-location.read_location.v1"
PREFERENCES = {
    "shortest": "Shorter",
    "shorter": "Shorter",
    "safer": "Safer",
    "secure": "Safer",
    "less_secure": "LessSecure",
    "insecure": "LessSecure",
}


@dataclass
class RouteStop:
    system: Named
    security: float | None
    ship_kills: int
    pod_kills: int


async def route(svc: Services, origin: int, destination: int, preference: str) -> list[int]:
    pref = PREFERENCES.get(preference.lower())
    if pref is None:
        raise ValueError('preference must be "shortest", "safer" or "less_secure"')
    body = await svc.esi.post_lookup(f"/route/{origin}/{destination}", {"preference": pref})
    return list(body.get("route", []))


async def enrich(svc: Services, systems: list[int], ch: Character | None) -> list[RouteStop]:
    kills = {k["system_id"]: k for k in await svc.esi.get("/universe/system_kills/")}
    named = await svc.names.names(systems, ch)
    out = []
    for sid in systems:
        info = svc.static.system(sid) if svc.static is not None else None
        k = kills.get(sid, {})
        out.append(RouteStop(named[sid], info.security if info else None, int(k.get("ship_kills", 0)), int(k.get("pod_kills", 0))))
    return out


def sec_display(sec: float | None) -> str:
    if sec is None:
        return "?"
    # In-game display rounds to one decimal, but 0.0 < sec < 0.05 shows as 0.1 (still low-sec).
    if 0.0 < sec < 0.05:
        return "0.1"
    return f"{round(sec, 1):.1f}"


def sec_class(sec: float | None) -> str:
    if sec is None:
        return "unknown"
    r = 0.1 if 0.0 < sec < 0.05 else round(sec, 1)
    if r >= 0.5:
        return "high"
    if r > 0.0:
        return "low"
    return "null"


async def location(svc: Services, ch: Character) -> tuple[Named, Named | None]:
    loc = await svc.esi.get(f"/characters/{ch.id}/location/", character_id=ch.id)
    place = loc.get("structure_id") or loc.get("station_id")
    named = await svc.names.names([loc["solar_system_id"]] + ([place] if place else []), ch)
    return named[loc["solar_system_id"]], named.get(place) if place else None
