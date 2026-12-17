"""The character's own market orders (open + history)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from eve_mcp.auth.provider import Character
from eve_mcp.core.names import Named
from eve_mcp.format.tables import parse_dt
from eve_mcp.services import Services

SCOPE = "esi-markets.read_character_orders.v1"


@dataclass
class MyOrder:
    order_id: int
    type: Named
    is_buy: bool
    price: float
    volume_remain: int
    volume_total: int
    location: Named
    region: Named
    issued: datetime
    duration: int
    state: str
    escrow: float
    range: str

    @property
    def expires(self) -> datetime:
        return self.issued + timedelta(days=self.duration)

    @property
    def filled(self) -> int:
        return self.volume_total - self.volume_remain


async def _convert(svc: Services, ch: Character, raw: list[dict], default_state: str) -> list[MyOrder]:
    ids = {r["type_id"] for r in raw} | {r["location_id"] for r in raw} | {r["region_id"] for r in raw}
    named = await svc.names.names(ids, ch)
    out = [
        MyOrder(
            r["order_id"],
            named[r["type_id"]],
            bool(r.get("is_buy_order", False)),
            float(r["price"]),
            int(r["volume_remain"]),
            int(r["volume_total"]),
            named[r["location_id"]],
            named[r["region_id"]],
            parse_dt(r["issued"]),
            int(r.get("duration", 0)),
            r.get("state", default_state),
            float(r.get("escrow", 0.0) or 0.0),
            r.get("range", ""),
        )
        for r in raw
    ]
    out.sort(key=lambda o: (o.is_buy, o.type.name.lower(), o.price))
    return out


async def my_orders(svc: Services, ch: Character) -> list[MyOrder]:
    raw = await svc.esi.get(f"/characters/{ch.id}/orders/", character_id=ch.id)
    return await _convert(svc, ch, raw, "open")


async def order_history(svc: Services, ch: Character, days: int = 30) -> list[MyOrder]:
    raw = await svc.esi.get_paged(f"/characters/{ch.id}/orders/history/", character_id=ch.id)
    cutoff = svc.now() - timedelta(days=days)
    raw = [r for r in raw if parse_dt(r["issued"]) + timedelta(days=int(r.get("duration", 0))) >= cutoff
           or parse_dt(r["issued"]) >= cutoff]
    hist = await _convert(svc, ch, raw, "closed")
    hist.sort(key=lambda o: o.issued, reverse=True)
    return hist
