"""Public market tools (and player-structure markets)."""

from __future__ import annotations

from eve_mcp.auth.provider import Character, NotLoggedIn
from eve_mcp.core import market as m
from eve_mcp.format.tables import isk, num, pct, section, table
from eve_mcp.services import DEFAULT_REGION, Services
from eve_mcp.tools._common import tool


def optional_character(svc: Services, character: str | None) -> Character | None:
    try:
        return svc.provider.get_character(character)
    except NotLoggedIn:
        return None


def _book_table(orders: list[m.BookOrder], names: dict, limit: int) -> str:
    return table(
        ["Side", "Price", "Volume", "Min vol", "Range", "Location"],
        [["buy" if o.is_buy else "sell", isk(o.price), num(o.volume_remain), num(o.min_volume), o.range,
          str(names.get(o.location_id, o.location_id))] for o in orders],
        limit=limit,
        more_hint="raise limit",
    )


def spread_summary(type_label: str, scope: m.MarketScope, orders: list[m.BookOrder]) -> str:
    sells = [o for o in orders if not o.is_buy]
    buys = [o for o in orders if o.is_buy]
    best_sell = sells[0].price if sells else None
    best_buy = buys[0].price if buys else None
    head = f"{type_label} at {scope.label()}: "
    parts = []
    parts.append(f"best sell {isk(best_sell)} ({len(sells)} orders, {num(sum(o.volume_remain for o in sells))} units)")
    parts.append(f"best buy {isk(best_buy)} ({len(buys)} orders, {num(sum(o.volume_remain for o in buys))} units)")
    if best_sell and best_buy:
        parts.append(f"spread {pct((best_sell - best_buy) / best_buy)}")
    out = head + "; ".join(parts) + "."
    return out + (f"\n_{scope.note}_" if scope.note else "")


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_market_orders(
        type: str,
        region: str | None = None,
        station: str | None = None,
        side: str = "all",
        limit: int = 20,
        character: str | None = None,
    ) -> str:
        """Best buy/sell orders for an item. Defaults to Jita 4-4. `station` may be an NPC station
        (e.g. "Amarr 8"), a structure name/alias/ID; give only `region` (or station="all") for a whole region."""
        ch = optional_character(svc, character)
        t = await svc.names.resolve(type, ["inventory_type"], ch)
        scope = await m.market_scope(svc, region, station, ch)
        orders = await m.book(svc, t.id, scope, side, ch)
        summary = spread_summary(str(t), scope, orders)
        sells = [o for o in orders if not o.is_buy][:limit]
        buys = [o for o in orders if o.is_buy][:limit]
        locs = await svc.names.names({o.location_id for o in sells + buys}, ch)
        parts = [summary]
        if sells:
            parts.append(section("Sell orders (cheapest first)", _book_table(sells, locs, limit)))
        if buys:
            parts.append(section("Buy orders (highest first)", _book_table(buys, locs, limit)))
        if not orders:
            parts.append("No orders found.")
        return "\n\n".join(parts)

    @tool(mcp)
    async def get_market_depth(
        type: str,
        quantity: int,
        side: str = "sell",
        region: str | None = None,
        station: str | None = None,
        character: str | None = None,
    ) -> str:
        """Cost to buy (side="sell": walk sell orders) or proceeds to sell (side="buy": walk buy orders)
        `quantity` units right now: total, average and worst price. Defaults to Jita 4-4; give `station`,
        or only `region` for a whole region."""
        if side not in ("buy", "sell"):
            raise ValueError('side must be "sell" (you buy from sellers) or "buy" (you sell to buyers)')
        ch = optional_character(svc, character)
        t = await svc.names.resolve(type, ["inventory_type"], ch)
        scope = await m.market_scope(svc, region, station, ch)
        orders = await m.book(svc, t.id, scope, side, ch)
        r = m.depth(orders, quantity)
        verb = "Buying" if side == "sell" else "Selling"
        if r.filled == 0:
            return f"{verb} {num(quantity)} × {t} at {scope.label()}: no {side} orders."
        lines = [
            f"{verb} {num(r.filled)} × {t} at {scope.label()}: total {isk(r.total_isk)}, "
            f"avg {isk(r.avg_price)}, worst {isk(r.worst_price)}, best {isk(orders[0].price)}."
        ]
        if not r.complete:
            lines.append(f"Only {num(r.filled)} of {num(quantity)} available on the {side} side.")
        if scope.note:
            lines.append(f"_{scope.note}_")
        return "\n".join(lines)

    @tool(mcp)
    async def get_market_history(
        type: str, region: str = DEFAULT_REGION, days: int = 30, limit: int = 15, character: str | None = None
    ) -> str:
        """Daily market history for an item in a region: recent days plus totals over `days`
        (volume, volume-weighted average, high, low)."""
        ch = optional_character(svc, character)
        t = await svc.names.resolve(type, ["inventory_type"], ch)
        reg = await svc.names.resolve(region, ["region"], ch)
        if t.id == m.PLEX_TYPE_ID:
            reg = await svc.names.name(m.PLEX_REGION_ID, ch)
        rep = await m.history(svc, t.id, reg.id, days)
        if not rep.rows:
            return f"No market history for {t} in {reg} in the last {days} days."
        avg_daily = rep.total_volume / len(rep.rows)
        summary = (
            f"{t} in {reg}, last {days} days ({len(rep.rows)} trading days): volume {num(rep.total_volume)} "
            f"(~{num(round(avg_daily))}/day), avg {isk(rep.avg_price)}, high {isk(rep.high)}, low {isk(rep.low)}."
        )
        t1 = table(
            ["Date", "Average", "High", "Low", "Volume", "Orders"],
            [[r.date, isk(r.average), isk(r.highest), isk(r.lowest), num(r.volume), num(r.order_count)] for r in rep.rows],
            limit=limit,
            more_hint="raise limit",
        )
        return summary + "\n\n" + section("Daily (newest first)", t1)


def register_structure(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_structure_market(
        structure: str, type: str | None = None, side: str = "all", limit: int = 20, character: str | None = None
    ) -> str:
        """Market in a player structure you can access (name, configured alias like "Amamake market", or ID).
        With `type`: that item's orders. Without: the most active item types with best prices."""
        ch = svc.provider.get_character(character)
        st = await svc.names.resolve(structure, ["structure", "station"], ch)
        scope = m.MarketScope(None, st)
        if type:
            t = await svc.names.resolve(type, ["inventory_type"], ch)
            orders = await m.book(svc, t.id, scope, side, ch)
            parts = [spread_summary(str(t), scope, orders)]
            locs = {st.id: st}
            sells = [o for o in orders if not o.is_buy]
            buys = [o for o in orders if o.is_buy]
            if sells:
                parts.append(section("Sell orders (cheapest first)", _book_table(sells, locs, limit)))
            if buys:
                parts.append(section("Buy orders (highest first)", _book_table(buys, locs, limit)))
            return "\n\n".join(parts)
        orders = await m.structure_orders(svc, ch, st)
        by_type: dict[int, list[m.BookOrder]] = {}
        for o in orders:
            by_type.setdefault(o.type_id, []).append(o)
        top = sorted(by_type.items(), key=lambda kv: -len(kv[1]))[:limit]
        names = await svc.names.names([tid for tid, _ in top], ch)
        rows = []
        for tid, os_ in top:
            sells = [o.price for o in os_ if not o.is_buy]
            buys = [o.price for o in os_ if o.is_buy]
            rows.append([str(names[tid]), len(os_), isk(min(sells)) if sells else "—", isk(max(buys)) if buys else "—"])
        summary = f"{st}: {len(orders)} orders, {len(by_type)} item types."
        return summary + "\n\n" + section(
            "Most active items", table(["Item", "Orders", "Best sell", "Best buy"], rows)
        ) + (f"\n\n…{len(by_type) - len(top)} more item types; pass `type` for details" if len(by_type) > len(top) else "")
