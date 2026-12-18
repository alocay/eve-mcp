"""Assets and blueprints tools."""

from __future__ import annotations

from eve_mcp.core import assets as a
from eve_mcp.format.tables import num, table
from eve_mcp.services import Services
from eve_mcp.static.autoinstall import unavailable_message
from eve_mcp.tools._common import character_scope, tool


def bp_label(bp: a.Blueprint | None) -> str:
    if bp is None:
        return ""
    if bp.runs is None:
        return f"BPO, ME {bp.me} / TE {bp.te}"
    return f"BPC, {bp.runs} runs, ME {bp.me} / TE {bp.te}"


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_assets(
        filter_name: str | None = None,
        location: str | None = None,
        category: str | None = None,
        group: str | None = None,
        limit: int = 50,
        character: str | None = None,
    ) -> str:
        """Your items grouped by station/structure: name, quantity, container, blueprint copy runs, volume.
        `filter_name` matches item names (substring); `location` matches station/structure/system names;
        `category` / `group` filter by item category or group (e.g. "Ship", "Mineral"; needs static data)."""
        ch = await character_scope(svc, character, a.ASSETS_SCOPE)
        rows = await a.assets(svc, ch)
        total = len(rows)
        notes: list[str] = []
        static = svc.static
        if (category or group) and static is None:
            notes.append(f"_category/group filters need game data. {unavailable_message(svc.sde_state)}_")
        elif category or group:
            allowed = static.type_ids_in(category=category, group=group)
            rows = [r for r in rows if r.type.id in allowed]

        def m3(r: a.AssetRow) -> float | None:
            if static is None:
                return None
            info = static.get_type(r.type.id)
            if info is None:
                return None
            per = (info.volume if r.singleton else (info.packaged_volume or info.volume)) or 0.0
            return per * r.quantity
        if filter_name:
            f = filter_name.lower()
            rows = [r for r in rows if f in r.type.name.lower()]
        if location:
            lf = location.lower()
            rows = [r for r in rows if lf in r.location.name.lower()]
        locations = sorted({r.location for r in rows}, key=lambda n: n.name.lower())
        filt = " matching filters" if (filter_name or location or category or group) else ""
        summary = f"{ch.name}: {num(total)} item stacks; {num(len(rows))}{filt} in {len(locations)} locations."
        if static is not None:
            summary += f" Total volume {num(round(sum(m3(r) or 0 for r in rows), 2))} m³."
        parts = [summary] + notes
        shown = 0
        for loc in locations:
            if shown >= limit:
                break
            loc_rows = [r for r in rows if r.location == loc]
            take = loc_rows[: limit - shown]
            shown += len(take)
            headers = ["Item", "Qty", "Where", "Blueprint"] + (["Volume"] if static is not None else [])
            body = table(
                headers,
                [[str(r.type), num(r.quantity), f"in {r.container} ({r.flag})" if r.container else r.flag, bp_label(r.blueprint)]
                 + ([f"{num(round(m3(r) or 0, 2))} m³"] if static is not None else [])
                 for r in take],
            )
            parts.append(f"### {loc} — {num(len(loc_rows))} stacks\n\n{body}")
        hidden = len(rows) - shown
        if hidden > 0:
            parts.append(f"…{num(hidden)} more not shown — narrow with filter_name/location or raise limit")
        return "\n\n".join(parts)

    @tool(mcp)
    async def get_blueprints(filter_name: str | None = None, limit: int = 50, character: str | None = None) -> str:
        """Your blueprints (originals and copies): runs remaining (∞ for BPOs), ME, TE, location."""
        ch = await character_scope(svc, character, a.BLUEPRINTS_SCOPE)
        bps = await a.blueprints(svc, ch)
        if filter_name:
            bps = [b for b in bps if filter_name.lower() in b.type.name.lower()]
        groups = a.group_blueprints(bps)
        n_bpo = sum(g.count for g in groups if not g.is_copy)
        n_bpc = sum(g.count for g in groups if g.is_copy)
        summary = f"{ch.name}: {n_bpo} BPO, {n_bpc} BPC."
        if len(groups) < len(bps):
            summary += " Identical blueprints in the same place are grouped (Count)."
        return summary + "\n\n" + table(
            ["Blueprint", "Count", "Kind", "Runs", "ME", "TE", "Location"],
            [[str(g.type), g.count, "BPC" if g.is_copy else "BPO", "∞" if g.runs is None else g.runs, g.me, g.te,
              str(g.location)] for g in groups],
            limit=limit,
        )
