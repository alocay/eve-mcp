"""Contracts tool."""

from __future__ import annotations

from eve_mcp.core import contracts as cx
from eve_mcp.format.tables import dt, isk, num, table
from eve_mcp.services import Services
from eve_mcp.tools._common import character_scope, tool


def _terms(c: cx.Contract) -> str:
    if c.type == "courier":
        return (f"reward {isk(c.reward)}, collateral {isk(c.collateral)}, {num(c.volume)} m³, "
                f"{c.days_to_complete} days")
    if c.type == "auction":
        return f"bid from {isk(c.price)}" + (f", buyout {isk(c.buyout)}" if c.buyout else "")
    if c.type == "loan":
        return f"collateral {isk(c.collateral)}"
    s = f"price {isk(c.price)}"
    if c.reward:
        s += f", pays {isk(c.reward)}"
    return s


def _items(c: cx.Contract) -> str:
    if c.items_unavailable:
        return "(items unavailable)"
    if not c.items:
        return "—" if c.type != "item_exchange" else "(items not fetched)"
    give = [f"{num(q)} × {t}" for t, q, inc in c.items if inc]
    want = [f"{num(q)} × {t}" for t, q, inc in c.items if not inc]
    s = ", ".join(give[:5]) + (f" +{len(give) - 5} more" if len(give) > 5 else "")
    if want:
        s += "; wants " + ", ".join(want[:5])
    return s


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_contracts(
        status: str = "outstanding", type: str | None = None, limit: int = 25, character: str | None = None
    ) -> str:
        """Your contracts. status: outstanding | in_progress | finished | all. type: item_exchange | courier |
        auction | loan. Shows parties, route, price/reward/collateral, and items (for up to 10 item exchanges)."""
        ch = await character_scope(svc, character, cx.SCOPE)
        cs = await cx.contracts(svc, ch, status, type)
        summary = f"{ch.name}: {len(cs)} {status} contracts" + (f" of type {type}" if type else "") + "."
        rows = [
            [c.contract_id, c.type, c.status, c.title or "—", str(c.issuer),
             str(c.acceptor) if c.acceptor else (str(c.assignee) if c.assignee else "public"),
             f"{c.start} → {c.end}" if c.type == "courier" else str(c.start), _terms(c), _items(c),
             dt(c.issued), dt(c.expires)]
            for c in cs
        ]
        return summary + "\n\n" + table(
            ["ID", "Type", "Status", "Title", "Issuer", "Assignee/acceptor", "Location", "Terms", "Items", "Issued", "Expires"],
            rows,
            limit=limit,
        )
