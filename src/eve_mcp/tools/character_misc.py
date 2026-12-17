"""Mining, planets, loyalty, skill queue tools."""

from __future__ import annotations

from eve_mcp.core import character_misc as cm
from eve_mcp.core import market as m
from eve_mcp.format.tables import dt, duration, isk, num, section, table
from eve_mcp.services import DEFAULT_REGION, DEFAULT_STATION, Services
from eve_mcp.tools._common import character_scope, tool
from eve_mcp.tools.market import optional_character

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_mining_ledger(days: int = 30, character: str | None = None) -> str:
        """Your mining ledger for the last `days` days: totals per ore and per system."""
        ch = await character_scope(svc, character, cm.MINING_SCOPE)
        rep = await cm.mining(svc, ch, days)
        total = sum(rep.per_ore.values())
        ore = sorted(rep.per_ore.items(), key=lambda kv: -kv[1])
        sys_ = sorted(rep.per_system.items(), key=lambda kv: -kv[1])
        return "\n\n".join([
            f"{ch.name} mined {num(total)} units in the last {days} days.",
            section("Per ore", table(["Ore", "Units"], [[str(k), num(v)] for k, v in ore])),
            section("Per system", table(["System", "Units"], [[str(k), num(v)] for k, v in sys_])),
        ])

    @tool(mcp)
    async def get_planets(character: str | None = None) -> str:
        """Your planetary interaction colonies: planet, upgrade level, extractor products with expiry
        (expired ones flagged) and factory schematics."""
        ch = await character_scope(svc, character, cm.PLANETS_SCOPE)
        cols = await cm.planets(svc, ch)
        now = svc.now()
        expired = 0
        parts = []
        for c in cols:
            ex_txt = []
            for product, exp in c.extractors:
                if exp is None:
                    ex_txt.append(f"{product}: idle")
                elif exp <= now:
                    expired += 1
                    ex_txt.append(f"{product}: EXPIRED {dt(exp)}")
                else:
                    ex_txt.append(f"{product}: {duration((exp - now).total_seconds())} left ({dt(exp)})")
            fac = [f"{label} → {out}" if out else label for label, out in c.factories]
            lines = [f"**{c.planet}** — {c.planet_type}, CC level {c.upgrade_level}, {c.num_pins} pins, last update {dt(c.last_update)}"]
            if ex_txt:
                lines.append("Extractors: " + "; ".join(ex_txt))
            if fac:
                lines.append("Factories: " + "; ".join(fac))
            parts.append("\n".join(lines))
        head = f"{ch.name}: {len(cols)} colonies" + (f"; {expired} extractor(s) expired" if expired else "") + "."
        note = "" if svc.static is not None else "\n_Schematic names need static data: run `python -m eve_mcp sde update`._"
        return head + note + "\n\n" + "\n\n".join(parts)

    @tool(mcp)
    async def get_loyalty_points(character: str | None = None) -> str:
        """Your loyalty points per corporation."""
        ch = await character_scope(svc, character, cm.LOYALTY_SCOPE)
        lp = await cm.loyalty_points(svc, ch)
        return f"{ch.name} loyalty points:\n\n" + table(["Corporation", "LP"], [[str(c), num(v)] for c, v in lp])

    @tool(mcp)
    async def get_lp_offers(
        corporation: str,
        filter_name: str | None = None,
        limit: int = 20,
        region: str = DEFAULT_REGION,
        station: str = DEFAULT_STATION,
        character: str | None = None,
    ) -> str:
        """A corporation's LP store offers ranked by ISK per LP, using current best sell prices at a hub
        (default Jita 4-4): (reward value − ISK cost − required items) / LP cost."""
        ch = optional_character(svc, character)
        corp = await svc.names.resolve(corporation, ["corporation"], ch)
        scope = await m.market_scope(svc, region, station, ch)
        offers = await cm.lp_offers(svc, corp.id, scope, ch, filter_name)
        rows = [
            [f"{o.quantity} × {o.type}", num(o.lp_cost), isk(o.isk_cost),
             ", ".join(f"{q} × {t}" for t, q in o.required) or "—",
             num(round(o.isk_per_lp)) if o.isk_per_lp is not None else "no market"]
            for o in offers
        ]
        head = f"{corp} LP store: {len(offers)} offers, priced at {scope.label()} (best sell)."
        return head + "\n\n" + table(["Reward", "LP", "ISK cost", "Required items", "ISK/LP"], rows, limit=limit)

    @tool(mcp)
    async def get_skill_queue(character: str | None = None) -> str:
        """Your skill training queue with finish times."""
        ch = await character_scope(svc, character, cm.SKILLQUEUE_SCOPE)
        q = await cm.skill_queue(svc, ch)
        if not q:
            return f"{ch.name}'s skill queue is empty."
        end = max((s.finish for s in q if s.finish), default=None)
        head = f"{ch.name}: {len(q)} skills queued" + (f"; queue finishes {dt(end)}" if end else " (paused)") + "."
        return head + "\n\n" + table(
            ["#", "Skill", "Start", "Finish"],
            [[s.position, f"{s.skill} {ROMAN.get(s.level, s.level)}", dt(s.start), dt(s.finish)] for s in q],
        )
