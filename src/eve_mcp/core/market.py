"""Public market data: order books, depth, history; player-structure markets."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from eve_mcp.auth.provider import Character
from eve_mcp.core.names import STRUCTURE_MIN_ID, Named
from eve_mcp.esi.errors import EsiForbidden
from eve_mcp.format.tables import parse_dt
from eve_mcp.services import Services
from eve_mcp.static.autoinstall import unavailable_message

Side = Literal["buy", "sell", "all"]
PLEX_TYPE_ID = 44992
PLEX_REGION_ID = 19000001  # "GPMR-01": the global PLEX market; orders show at Jita 4-4
PLEX_NOTE = "PLEX trades on the global PLEX market (region GPMR-01), shared by all trade hubs."
STRUCTURE_SCOPE = "esi-markets.structure_markets.v1"


class NoMarketAccess(ValueError):
    pass


@dataclass
class BookOrder:
    order_id: int
    price: float
    volume_remain: int
    is_buy: bool
    location_id: int
    min_volume: int
    range: str
    issued: str | None
    type_id: int = 0


@dataclass
class MarketScope:
    region: Named | None
    station: Named | None
    note: str | None = None

    @property
    def is_structure(self) -> bool:
        return self.station is not None and self.station.id >= STRUCTURE_MIN_ID

    def label(self) -> str:
        return str(self.station) if self.station else str(self.region)


@dataclass
class DepthResult:
    requested: int
    filled: int
    total_isk: float
    avg_price: float | None
    worst_price: float | None
    complete: bool


@dataclass
class HistoryRow:
    date: str
    average: float
    highest: float
    lowest: float
    volume: int
    order_count: int


@dataclass
class HistoryReport:
    rows: list[HistoryRow]
    total_volume: int
    avg_price: float | None
    high: float | None
    low: float | None


def _validate_side(side: str) -> Side:
    side = side.lower()
    if side not in ("buy", "sell", "all"):
        raise ValueError('side must be "buy", "sell" or "all"')
    return side  # type: ignore[return-value]


async def market_scope(svc: Services, region: str | None, station: str | None, ch: Character | None) -> MarketScope:
    st = None
    if station is not None and str(station).strip().lower() not in ("all", "none", ""):
        st = await svc.names.resolve(station, ["station", "structure"], ch)
    elif station is None and region is None:
        st = await svc.names.resolve(svc.settings.default_station, ["station", "structure"], ch)
    note = None
    reg = None
    if st is not None and st.id < STRUCTURE_MIN_ID:
        reg = await region_of_station(svc, st.id, ch)
        if reg is None:
            reg = await svc.names.resolve(region or svc.settings.default_region, ["region"], ch)
            note = (
                f"Assumed {st.name} is in {reg.name}: stations can't be mapped to regions without game data. "
                + unavailable_message(getattr(svc, "sde_state", None))
            )
    elif st is None:
        reg = await svc.names.resolve(region or svc.settings.default_region, ["region"], ch)
    return MarketScope(reg, st, note)


async def region_of_system(svc: Services, system_id: int, ch: Character | None = None) -> Named | None:
    if svc.static is None:
        return None
    info = svc.static.system(system_id)
    if info is None:
        return None
    return await svc.names.name(info.region_id, ch)


async def region_of_station(svc: Services, station_id: int, ch: Character | None = None) -> Named | None:
    if svc.static is None:
        return None
    system_id = svc.static.station_system(station_id)
    return await region_of_system(svc, system_id, ch) if system_id else None


def _to_book(r: dict) -> BookOrder:
    return BookOrder(
        r["order_id"], float(r["price"]), int(r["volume_remain"]), bool(r.get("is_buy_order", False)),
        int(r["location_id"]), int(r.get("min_volume", 1)), r.get("range", ""), r.get("issued"), int(r.get("type_id", 0)),
    )


def _sort(orders: list[BookOrder], side: Side) -> list[BookOrder]:
    sells = sorted((o for o in orders if not o.is_buy), key=lambda o: o.price)
    buys = sorted((o for o in orders if o.is_buy), key=lambda o: -o.price)
    if side == "sell":
        return sells
    if side == "buy":
        return buys
    return sells + buys


async def structure_orders(svc: Services, ch: Character | None, structure: Named) -> list[BookOrder]:
    if ch is None:
        raise NoMarketAccess(f"No market access to {structure}: a logged-in character is required")
    from eve_mcp.auth.provider import require_scope

    await require_scope(svc.provider, ch, STRUCTURE_SCOPE)
    try:
        raw = await svc.esi.get_paged(f"/markets/structures/{structure.id}/", character_id=ch.id)
    except EsiForbidden:
        raise NoMarketAccess(f"No market access to {structure} for {ch.name}") from None
    return [_to_book(r) for r in raw]


async def book(svc: Services, type_id: int, scope: MarketScope, side: Side, ch: Character | None = None) -> list[BookOrder]:
    side = _validate_side(side)
    if type_id == PLEX_TYPE_ID and not scope.is_structure:
        raw = await svc.esi.get_paged(f"/markets/{PLEX_REGION_ID}/orders/", {"order_type": side, "type_id": type_id})
        orders = [_to_book(r) for r in raw]
        scope.note = PLEX_NOTE
    elif scope.is_structure:
        orders = [o for o in await structure_orders(svc, ch, scope.station) if o.type_id == type_id]
    else:
        raw = await svc.esi.get_paged(
            f"/markets/{scope.region.id}/orders/", {"order_type": side, "type_id": type_id}
        )
        orders = [_to_book(r) for r in raw]
        if scope.station is not None:
            orders = [o for o in orders if o.location_id == scope.station.id]
    if side != "all":
        orders = [o for o in orders if o.is_buy == (side == "buy")]
    return _sort(orders, side)


def depth(orders: list[BookOrder], quantity: int) -> DepthResult:
    left = quantity
    total = 0.0
    worst = None
    for o in orders:
        if left <= 0:
            break
        take = min(left, o.volume_remain)
        total += take * o.price
        left -= take
        worst = o.price
    filled = quantity - left
    return DepthResult(quantity, filled, total, total / filled if filled else None, worst, left <= 0 and filled > 0)


async def history(svc: Services, type_id: int, region_id: int, days: int) -> HistoryReport:
    if type_id == PLEX_TYPE_ID:
        region_id = PLEX_REGION_ID
    raw = await svc.esi.get(f"/markets/{region_id}/history/", {"type_id": type_id})
    cutoff = (svc.now() - timedelta(days=days)).date()
    rows = [
        HistoryRow(r["date"], float(r["average"]), float(r["highest"]), float(r["lowest"]), int(r["volume"]), int(r["order_count"]))
        for r in raw
        if parse_dt(r["date"] + "T00:00:00Z").date() >= cutoff
    ]
    rows.sort(key=lambda r: r.date, reverse=True)
    vol = sum(r.volume for r in rows)
    avg = sum(r.average * r.volume for r in rows) / vol if vol else None
    return HistoryReport(
        rows, vol, avg, max((r.highest for r in rows), default=None), min((r.lowest for r in rows), default=None)
    )
