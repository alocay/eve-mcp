"""Industry tools: jobs, adjusted prices, cost indices."""

from __future__ import annotations

from eve_mcp.core import industry as ind
from eve_mcp.format.tables import dt, duration, isk, pct, table
from eve_mcp.services import Services
from eve_mcp.tools._common import character_scope, tool
from eve_mcp.tools.market import optional_character


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_industry_jobs(include_completed: bool = False, limit: int = 50, character: str | None = None) -> str:
        """Your industry jobs (manufacturing, reactions, research, copying, invention): blueprint, product,
        runs, facility, start/end, status, time left. Completed/delivered jobs only if include_completed."""
        ch = await character_scope(svc, character, ind.SCOPE)
        jobs = await ind.jobs(svc, ch, include_completed)
        now = svc.now()
        active = [j for j in jobs if j.status == "active"]
        ready = [j for j in jobs if j.status == "ready" or (j.status == "active" and j.end <= now)]
        summary = f"{ch.name}: {len(jobs)} jobs shown ({len(active)} active, {len(ready)} ready to deliver)."
        rows = [
            [j.activity, str(j.blueprint), str(j.product) if j.product else "—", j.runs, str(j.facility),
             dt(j.start), dt(j.end), j.status, duration((j.end - now).total_seconds()) if j.status == "active" else "—",
             isk(j.cost)]
            for j in jobs
        ]
        return summary + "\n\n" + table(
            ["Activity", "Blueprint", "Product", "Runs", "Facility", "Start", "End", "Status", "Time left", "Job cost"],
            rows,
            limit=limit,
        )

    @tool(mcp)
    async def get_adjusted_prices(types: list[str], character: str | None = None) -> str:
        """CCP adjusted and average prices for items (used to compute industry job installation costs)."""
        ch = optional_character(svc, character)
        resolved = [await svc.names.resolve(t, ["inventory_type"], ch) for t in types[:200]]
        prices = await ind.adjusted_prices(svc)
        rows = []
        for t in resolved:
            p = prices.get(t.id, {})
            rows.append([str(t), isk(p.get("adjusted_price")), isk(p.get("average_price"))])
        return table(["Item", "Adjusted price", "Average price"], rows)

    @tool(mcp)
    async def get_cost_indices(systems: list[str], character: str | None = None) -> str:
        """Industry system cost indices per activity (manufacturing, reactions, invention, copying, research)."""
        ch = optional_character(svc, character)
        resolved = [await svc.names.resolve(s, ["solar_system"], ch) for s in systems[:100]]
        idx = await ind.cost_indices(svc)
        rows = []
        for s in resolved:
            ci = idx.get(s.id, {})
            rows.append([str(s)] + [pct(ci[a]) if a in ci else "—" for a, _ in ind.INDEX_ACTIVITIES])
        return table(["System"] + [label for _, label in ind.INDEX_ACTIVITIES], rows)
