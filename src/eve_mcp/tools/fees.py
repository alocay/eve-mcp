"""Trade fee tool."""

from __future__ import annotations

from eve_mcp.auth.provider import require_scope
from eve_mcp.core import fees as f
from eve_mcp.core.names import STRUCTURE_MIN_ID
from eve_mcp.format.tables import pct
from eve_mcp.services import DEFAULT_STATION, Services
from eve_mcp.tools._common import tool
from eve_mcp.static.autoinstall import unavailable_message


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_trade_fees(station: str = DEFAULT_STATION, character: str | None = None) -> str:
        """Your sales tax and broker fee at a station or structure, from your Accounting / Broker Relations
        skills and standings toward the station owner. Use for margin calculations."""
        ch = svc.provider.get_character(character)
        await require_scope(svc.provider, ch, f.SKILLS_SCOPE)
        await require_scope(svc.provider, ch, f.STANDINGS_SCOPE)
        st = await svc.names.resolve(station, ["station", "structure"], ch)
        skills_raw = await svc.esi.get(f"/characters/{ch.id}/skills/", character_id=ch.id)
        skills = {s["skill_id"]: int(s.get("active_skill_level", s.get("trained_skill_level", 0))) for s in skills_raw.get("skills", [])}
        standings = {s["from_id"]: float(s["standing"]) for s in await svc.esi.get(f"/characters/{ch.id}/standings/", character_id=ch.id)}
        lines = [f"Trade fees for {ch.name} at {st}:"]
        notes: list[str] = []
        owner = faction = None
        fac_st = corp_st = 0.0
        if st.id < STRUCTURE_MIN_ID:
            if svc.static is not None:
                owner = svc.static.station_owner(st.id)
                faction = svc.static.corporation_faction(owner) if owner else None
            if owner is None:
                notes.append(f"Station owner unknown, so standings were ignored. {unavailable_message(svc.sde_state)}")
            corp_st = standings.get(owner, 0.0) if owner else 0.0
            fac_st = standings.get(faction, 0.0) if faction else 0.0
        fees = f.compute_fees(skills, fac_st, corp_st)
        lines.append(f"- Sales tax: {pct(fees.sales_tax)} (Accounting {skills.get(f.ACCOUNTING, 0)})")
        if st.id >= STRUCTURE_MIN_ID:
            alias = svc.settings.alias_for_id(st.id)
            if alias and alias.broker_fee is not None:
                lines.append(f"- Broker fee: {pct(alias.broker_fee)} (set by the structure owner; from your config)")
            else:
                lines.append(
                    "- Broker fee: unknown (set by the structure owner; ESI does not expose it — add "
                    "`broker_fee` for this structure under [structures] in config.toml)"
                )
        else:
            lines.append(f"- Broker fee: {pct(fees.broker_fee)} (Broker Relations {skills.get(f.BROKER_RELATIONS, 0)})")
            if owner:
                ids = [i for i in (owner, faction) if i]
                named = await svc.names.names(ids, ch)
                stand = [f"{named[owner]}: {corp_st:.2f}"]
                if faction:
                    stand.insert(0, f"{named[faction]}: {fac_st:.2f}")
                lines.append("- Standings used: " + "; ".join(stand))
        lines.append(f"- {fees.relist_note}")
        lines += [f"_{n}_" for n in notes]
        lines.append("_Fee formulas follow CCP's published rules as of 2026-12; verify after market patches._")
        return "\n".join(lines)
