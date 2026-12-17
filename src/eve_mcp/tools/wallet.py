"""Wallet tools."""

from __future__ import annotations

from eve_mcp.core import wallet as w
from eve_mcp.format.tables import dt, isk, num, section, table
from eve_mcp.services import Services
from eve_mcp.tools._common import character_scope, tool


def _party(n) -> str:
    return str(n) if n else "—"


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_wallet_balance(character: str | None = None) -> str:
        """Current ISK wallet balance."""
        ch = await character_scope(svc, character, w.SCOPE)
        return f"{ch.name} wallet: {isk(await w.balance(svc, ch))}"

    @tool(mcp)
    async def get_wallet_journal(days: int = 30, limit: int = 25, character: str | None = None) -> str:
        """Wallet journal for the last `days` days (ESI keeps ~30): totals per entry type plus recent entries."""
        ch = await character_scope(svc, character, w.SCOPE)
        rep = await w.journal(svc, ch, days)
        total_in = sum(v[1] for v in rep.by_ref_type.values())
        total_out = sum(v[2] for v in rep.by_ref_type.values())
        summary = (
            f"{ch.name} wallet journal, last {days} days: {len(rep.entries)} entries; "
            f"in {isk(total_in)}, out {isk(total_out)}, net {isk(total_in + total_out)}."
        )
        by_type = sorted(rep.by_ref_type.items(), key=lambda kv: -(kv[1][1] - kv[1][2]))
        t1 = table(
            ["Type", "Entries", "In", "Out", "Net"],
            [[k, v[0], isk(v[1]), isk(v[2]), isk(v[1] + v[2])] for k, v in by_type],
        )
        t2 = table(
            ["Date", "Type", "Amount", "Balance", "From", "To", "Description"],
            [
                [dt(e.date), e.ref_type, isk(e.amount), isk(e.balance), _party(e.first_party), _party(e.second_party), e.description]
                for e in rep.entries
            ],
            limit=limit,
            more_hint="raise limit or lower days",
        )
        return "\n\n".join([summary, section("By type", t1), section("Recent entries", t2)])

    @tool(mcp)
    async def get_transactions(days: int = 30, limit: int = 25, character: str | None = None) -> str:
        """Market buy/sell transactions for the last `days` days: per-item totals and recent rows."""
        ch = await character_scope(svc, character, w.SCOPE)
        rep = await w.transactions(svc, ch, days)
        sold = sum(t.sold_isk for t in rep.per_type.values())
        bought = sum(t.bought_isk for t in rep.per_type.values())
        summary = (
            f"{ch.name} transactions, last {days} days: {len(rep.rows)} rows. "
            f"Sold {isk(sold)}, bought {isk(bought)}."
        )
        per = sorted(rep.per_type.items(), key=lambda kv: -(kv[1].sold_isk + kv[1].bought_isk))
        t1 = table(
            ["Item", "Bought qty", "Bought ISK", "Sold qty", "Sold ISK", "Net ISK"],
            [
                [str(k), num(v.bought_qty), isk(v.bought_isk), num(v.sold_qty), isk(v.sold_isk), isk(v.sold_isk - v.bought_isk)]
                for k, v in per
            ],
            limit=limit,
        )
        t2 = table(
            ["Date", "Side", "Item", "Qty", "Unit price", "Total", "Client", "Location"],
            [
                [dt(r.date), "buy" if r.is_buy else "sell", str(r.type), num(r.quantity), isk(r.unit_price),
                 isk(r.quantity * r.unit_price), str(r.client), str(r.location)]
                for r in rep.rows
            ],
            limit=limit,
            more_hint="raise limit or lower days",
        )
        return "\n\n".join([summary, section("Per item", t1), section("Recent transactions", t2)])
