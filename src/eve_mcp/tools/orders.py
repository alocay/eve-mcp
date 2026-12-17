"""The character's own market orders."""

from __future__ import annotations

from eve_mcp.core import orders as o
from eve_mcp.format.tables import dt, isk, num, section, table
from eve_mcp.services import Services
from eve_mcp.tools._common import character_scope, tool


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_my_orders(
        include_history: bool = False, history_days: int = 30, limit: int = 50, character: str | None = None
    ) -> str:
        """Your open market orders (price, remaining/total, location, issued/expires);
        optionally recently filled/expired/cancelled orders (ESI keeps ~90 days)."""
        ch = await character_scope(svc, character, o.SCOPE)
        orders = await o.my_orders(svc, ch)
        sells = [x for x in orders if not x.is_buy]
        buys = [x for x in orders if x.is_buy]
        summary = (
            f"{ch.name}: {len(sells)} sell, {len(buys)} buy open orders. "
            f"Sell value remaining {isk(sum(x.price * x.volume_remain for x in sells))}; "
            f"buy escrow {isk(sum(x.escrow for x in buys))}."
        )
        t = table(
            ["Side", "Item", "Price", "Remaining / total", "Location", "Range", "Issued", "Expires"],
            [
                ["buy" if x.is_buy else "sell", str(x.type), isk(x.price),
                 f"{num(x.volume_remain)} / {num(x.volume_total)}", str(x.location), x.range,
                 dt(x.issued), dt(x.expires)]
                for x in orders
            ],
            limit=limit,
        )
        parts = [summary, section("Open orders", t)]
        if include_history:
            hist = await o.order_history(svc, ch, history_days)
            parts.append(
                section(
                    f"Order history (last {history_days} days)",
                    table(
                        ["State", "Side", "Item", "Price", "Filled / total", "Location", "Issued"],
                        [
                            [x.state, "buy" if x.is_buy else "sell", str(x.type), isk(x.price),
                             f"{num(x.filled)} / {num(x.volume_total)}", str(x.location), dt(x.issued)]
                            for x in hist
                        ],
                        limit=limit,
                    ),
                )
            )
        return "\n\n".join(parts)
