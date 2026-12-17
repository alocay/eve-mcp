"""Fitting tools."""

from __future__ import annotations

import asyncio

from eve_mcp.core import fittings as fx
from eve_mcp.core import market as m
from eve_mcp.format.tables import isk, num, table
from eve_mcp.services import DEFAULT_REGION, DEFAULT_STATION, Services
from eve_mcp.tools._common import character_scope, tool


def _layout(fit: fx.Fit) -> str:
    lines = [f"**{fit.name}** — {fit.ship}"]
    for label, items in fit.grouped():
        lines.append(f"**{label}:** " + ", ".join(f"{q} × {t}" for t, q in items))
    return "\n".join(lines)


def _pick(fits: list[fx.Fit], query: str) -> fx.Fit:
    hits = fx.match(fits, query)
    if not hits:
        raise ValueError(f'No saved fitting matches "{query}". You have: ' + ", ".join(f.name for f in fits[:30]))
    if len(hits) > 1:
        raise ValueError(f'"{query}" matches {len(hits)} fittings: ' + ", ".join(f"{f.name} (id {f.fitting_id})" for f in hits[:20]))
    return hits[0]


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_fittings(filter_name: str | None = None, character: str | None = None) -> str:
        """Your saved ship fittings. With a filter that matches one fit, shows its full slot layout."""
        ch = await character_scope(svc, character, fx.SCOPE)
        fits = await fx.fittings(svc, ch)
        if filter_name:
            fits = fx.match(fits, filter_name)
        if len(fits) == 1:
            return _layout(fits[0])
        return f"{len(fits)} saved fittings.\n\n" + table(
            ["Name", "Ship", "Modules", "ID"], [[f.name, str(f.ship), sum(i.quantity for i in f.items), f.fitting_id] for f in fits]
        )

    @tool(mcp)
    async def price_fitting(
        fitting: str, region: str = DEFAULT_REGION, station: str = DEFAULT_STATION, character: str | None = None
    ) -> str:
        """Price a saved fitting (hull, modules, rigs, drones, cargo) by buying from current sell orders
        at a market hub (default Jita 4-4). Items without sell orders are flagged."""
        ch = await character_scope(svc, character, fx.SCOPE)
        fit = _pick(await fx.fittings(svc, ch), fitting)
        scope = await m.market_scope(svc, region, station, ch)
        bom = fit.bill_of_materials()

        async def price(t, q):
            orders = await m.book(svc, t.id, scope, "sell", ch)
            return t, q, m.depth(orders, q)

        results = await asyncio.gather(*(price(t, q) for t, q in bom.items()))
        rows, total, missing = [], 0.0, 0
        for t, q, d in sorted(results, key=lambda r: -(r[2].total_isk)):
            if d.filled == 0:
                missing += 1
                rows.append([str(t), num(q), "no sell orders", "—"])
                continue
            total += d.total_isk
            note = "" if d.complete else f" (only {num(d.filled)} available)"
            rows.append([str(t), num(q), isk(d.avg_price) + note, isk(d.total_isk)])
        lines = [f"{fit.name} ({fit.ship}) at {scope.label()}: Total: {isk(total)}"]
        if missing:
            lines.append(f"{missing} item(s) not priced (no sell orders there).")
        if scope.note:
            lines.append(f"_{scope.note}_")
        return "\n".join(lines) + "\n\n" + table(["Item", "Qty", "Avg price", "Line total"], rows)
