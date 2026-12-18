"""Blueprint recipe math (CCP rounding rules) on top of static data."""

from __future__ import annotations

import math
from dataclasses import dataclass

from eve_mcp.auth.provider import Character, MissingScope, NotLoggedIn
from eve_mcp.core.names import AmbiguousName, Named, UnknownName
from eve_mcp.services import Services
from eve_mcp.static.repository import BlueprintInfo

NOT_INSTALLED = "Game data not installed: run `eve-online-mcp sde update` in a terminal."


class StaticMissing(ValueError):
    def __init__(self, message: str = NOT_INSTALLED):
        super().__init__(message)


def material_qty(base: int, runs: int, me: int, bonus: float = 0.0) -> int:
    """Per-job material quantity: max(runs, ceil(round(base * runs * (1 - ME/100) * (1 - bonus), 2)))."""
    return max(runs, math.ceil(round(base * runs * (1 - me / 100) * (1 - bonus), 2)))


def job_time(base_seconds: int, runs: int, te: int, time_bonus: float = 0.0) -> int:
    return math.ceil(base_seconds * runs * (1 - te / 100) * (1 - time_bonus))


def require_static(svc: Services):
    if svc.static is None:
        from eve_mcp.static.autoinstall import unavailable_message

        raise StaticMissing(unavailable_message(getattr(svc, "sde_state", None)))
    return svc.static


def resolve_type_static(svc: Services, text: str) -> int:
    static = require_static(svc)
    t = str(text).strip()
    if t.isdigit():
        return int(t)
    ids = static.type_ids_by_name(t)
    if ids:
        return ids[0]
    hits = static.search_types(t, limit=5)
    if len(hits) == 1:
        return hits[0][0]
    suggestions = [Named(i, n, "inventory_type") for i, n in hits]
    if suggestions:
        # prefer an exact product/blueprint pair: "rifter" -> Rifter, not Rifter Blueprint
        raise AmbiguousName(t, suggestions)
    raise UnknownName(t)


def find_blueprint(svc: Services, text: str) -> BlueprintInfo:
    static = require_static(svc)
    try:
        tid = resolve_type_static(svc, text)
    except AmbiguousName as exc:
        # If every suggestion maps to the same blueprint, that's not really ambiguous.
        bps = {b.blueprint_type_id: b for s in exc.suggestions if (b := static.get_blueprint(s.id))}
        if len(bps) == 1:
            return next(iter(bps.values()))
        raise
    bp = static.get_blueprint(tid)
    if bp is None:
        raise ValueError(f"No blueprint or reaction formula produces {static.type_name(tid) or tid}.")
    return bp


@dataclass
class OwnedEff:
    me: int
    te: int
    source: str


async def best_owned(svc: Services, ch: Character | None, blueprint_type_id: int) -> OwnedEff | None:
    if ch is None:
        return None
    from eve_mcp.core import assets as a

    try:
        bps = await a.blueprints(svc, ch)
    except (MissingScope, NotLoggedIn):
        return None
    mine = [b for b in bps if b.type.id == blueprint_type_id]
    if not mine:
        return None
    best = max(mine, key=lambda b: (b.me, b.te))
    return OwnedEff(best.me, best.te, "your best owned " + ("copy" if best.is_copy else "original"))
