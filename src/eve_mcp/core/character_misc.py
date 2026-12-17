"""Mining ledger, planetary colonies, loyalty points / LP store, skill queue."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from eve_mcp.auth.provider import Character
from eve_mcp.core import industry as ind
from eve_mcp.core import market as m
from eve_mcp.core.names import Named
from eve_mcp.format.tables import parse_dt
from eve_mcp.services import Services

MINING_SCOPE = "esi-industry.read_character_mining.v1"
PLANETS_SCOPE = "esi-planets.manage_planets.v1"
LOYALTY_SCOPE = "esi-characters.read_loyalty.v1"
SKILLQUEUE_SCOPE = "esi-skills.read_skillqueue.v1"
LP_PRICE_CONCURRENCY = 16
LP_MAX_PRICED_TYPES = 150
LP_ESTIMATE_MARGIN = 0.4  # re-check offers estimated within 40% of the cut-off


# ------------------------------------------------------------------ mining

@dataclass
class MiningReport:
    per_ore: dict[Named, int]
    per_system: dict[Named, int]
    rows: int


async def mining(svc: Services, ch: Character, days: int) -> MiningReport:
    raw = await svc.esi.get_paged(f"/characters/{ch.id}/mining/", character_id=ch.id)
    cutoff = (svc.now() - timedelta(days=days)).date().isoformat()
    raw = [r for r in raw if r["date"] >= cutoff]
    named = await svc.names.names({r["type_id"] for r in raw} | {r["solar_system_id"] for r in raw}, ch)
    ore: dict[Named, int] = defaultdict(int)
    sys_: dict[Named, int] = defaultdict(int)
    for r in raw:
        ore[named[r["type_id"]]] += int(r["quantity"])
        sys_[named[r["solar_system_id"]]] += int(r["quantity"])
    return MiningReport(dict(ore), dict(sys_), len(raw))


# ------------------------------------------------------------------ planets

@dataclass
class Colony:
    planet: Named
    planet_type: str
    upgrade_level: int
    num_pins: int
    last_update: datetime | None
    extractors: list[tuple[Named, datetime | None]] = field(default_factory=list)  # product, expiry
    factories: list[tuple[str, Named | None]] = field(default_factory=list)  # schematic label, output


async def planets(svc: Services, ch: Character) -> list[Colony]:
    raw = await svc.esi.get(f"/characters/{ch.id}/planets/", character_id=ch.id)
    details = await asyncio.gather(
        *(svc.esi.get(f"/characters/{ch.id}/planets/{p['planet_id']}/", character_id=ch.id) for p in raw)
    )
    ids = {p["planet_id"] for p in raw}
    schematic_outputs: dict[int, tuple[str, int | None]] = {}
    for d in details:
        for pin in d.get("pins", []):
            ex = pin.get("extractor_details")
            if ex and ex.get("product_type_id"):
                ids.add(ex["product_type_id"])
            sid = pin.get("schematic_id")
            if sid and svc.static is not None and sid not in schematic_outputs:
                s = svc.static.schematic(sid)
                if s:
                    schematic_outputs[sid] = (f"{s.name} ({sid})", s.output[0] if s.output else None)
                    if s.output:
                        ids.add(s.output[0])
    named = await svc.names.names(ids, ch)
    out = []
    for p, d in zip(raw, details):
        col = Colony(named[p["planet_id"]], p.get("planet_type", ""), int(p.get("upgrade_level", 0)),
                     int(p.get("num_pins", 0)), parse_dt(p.get("last_update")))
        for pin in d.get("pins", []):
            ex = pin.get("extractor_details")
            if ex and ex.get("product_type_id"):
                col.extractors.append((named[ex["product_type_id"]], parse_dt(pin.get("expiry_time"))))
            sid = pin.get("schematic_id")
            if sid:
                label, out_id = schematic_outputs.get(sid, (f"Schematic {sid}", None))
                entry = (label, named.get(out_id) if out_id else None)
                if entry not in col.factories:
                    col.factories.append(entry)
        out.append(col)
    return out


# ------------------------------------------------------------------ loyalty

async def loyalty_points(svc: Services, ch: Character) -> list[tuple[Named, int]]:
    raw = await svc.esi.get(f"/characters/{ch.id}/loyalty/points/", character_id=ch.id)
    named = await svc.names.names({r["corporation_id"] for r in raw}, ch)
    return sorted(((named[r["corporation_id"]], int(r["loyalty_points"])) for r in raw), key=lambda x: -x[1])


@dataclass
class LpOffer:
    offer_id: int
    type: Named
    quantity: int
    lp_cost: int
    isk_cost: float
    required: list[tuple[Named, int]]
    isk_per_lp: float | None  # None = some item has no sell orders


@dataclass
class LpResult:
    ranked: list[LpOffer]  # exact ISK/LP best first, then candidates with no sell orders
    lower: int  # offers ranked lower by estimate (not priced at the hub)
    unpriced_types: int  # distinct types skipped because of LP_MAX_PRICED_TYPES


def _within_margin(estimate: float, cutoff: float) -> bool:
    """True if an estimate is close enough to the cut-off that the real hub price could change its rank."""
    return estimate >= cutoff - LP_ESTIMATE_MARGIN * abs(cutoff)


async def lp_offers(
    svc: Services, corp_id: int, scope: m.MarketScope, ch: Character | None, filter_name: str | None, limit: int
) -> LpResult:
    """Rank a corporation's LP offers by ISK/LP.

    Hybrid: every offer is estimated from CCP's average prices (one request for all items), then the
    estimated top `limit` plus every offer within LP_ESTIMATE_MARGIN of the cut-off is priced exactly from the
    hub's order book. ISK/LP shown is always exact; an offer can only be missed if its hub price is far above
    CCP's average.
    """
    raw = await svc.esi.get(f"/loyalty/stores/{corp_id}/offers/")
    raw = [r for r in raw if r.get("lp_cost")]
    type_ids = {r["type_id"] for r in raw} | {i["type_id"] for r in raw for i in r.get("required_items", [])}
    named = await svc.names.names(type_ids, ch)
    if filter_name:
        f = filter_name.lower()
        raw = [r for r in raw if f in named[r["type_id"]].name.lower()]

    def req(r):
        return [(i["type_id"], int(i["quantity"])) for i in r.get("required_items", [])]

    def isk_per_lp(r, price: dict[int, float | None]) -> float | None:
        needed = [r["type_id"]] + [t for t, _ in req(r)]
        if any(price.get(t) is None for t in needed):
            return None
        cost = float(r.get("isk_cost", 0)) + sum(price[t] * q for t, q in req(r))
        return (price[r["type_id"]] * r["quantity"] - cost) / r["lp_cost"]

    def make(r, ipl: float | None) -> LpOffer:
        return LpOffer(r["offer_id"], named[r["type_id"]], int(r["quantity"]), int(r["lp_cost"]),
                       float(r.get("isk_cost", 0)), [(named[t], q) for t, q in req(r)], ipl)

    # 1. estimate everything from CCP's average prices (single request, cached by ESI for an hour)
    averages = {t: (v.get("average_price") or None) for t, v in (await ind.adjusted_prices(svc)).items()}
    estimated = sorted(((e, r) for r in raw if (e := isk_per_lp(r, averages)) is not None), key=lambda x: -x[0])
    no_estimate = [r for r in raw if isk_per_lp(r, averages) is None]

    # 2. candidates: the estimated top `limit`, plus anything within the margin of the cut-off
    if len(estimated) > limit:
        cutoff = estimated[limit - 1][0]
        candidates = [r for e, r in estimated if _within_margin(e, cutoff)]
    else:
        candidates = [r for _, r in estimated]

    # 3. price candidates exactly at the hub, best estimate first, within the type cap
    wanted: list[int] = []
    skipped: set[int] = set()
    for r in candidates:
        types = [t for t in [r["type_id"]] + [t for t, _ in req(r)] if t not in wanted]
        if len(wanted) + len(types) > LP_MAX_PRICED_TYPES:
            skipped.update(types)
        else:
            wanted.extend(types)
    sem = asyncio.Semaphore(LP_PRICE_CONCURRENCY)

    async def best_sell(tid: int) -> tuple[int, float | None]:
        async with sem:
            orders = await m.book(svc, tid, scope, "sell", ch)
        return tid, (orders[0].price if orders else None)

    hub = dict(await asyncio.gather(*(best_sell(t) for t in wanted)))
    exact, no_market = [], []
    for r in candidates:
        ipl = isk_per_lp(r, hub)
        (exact if ipl is not None else no_market).append(make(r, ipl))
    exact.sort(key=lambda o: -o.isk_per_lp)
    no_market += [make(r, None) for r in no_estimate]
    return LpResult(exact + no_market, len(estimated) - len(candidates), len(skipped))


# ------------------------------------------------------------------ skill queue

@dataclass
class QueuedSkill:
    position: int
    skill: Named
    level: int
    start: datetime | None
    finish: datetime | None


async def skill_queue(svc: Services, ch: Character) -> list[QueuedSkill]:
    raw = await svc.esi.get(f"/characters/{ch.id}/skillqueue/", character_id=ch.id)
    named = await svc.names.names({r["skill_id"] for r in raw}, ch)
    q = [QueuedSkill(int(r.get("queue_position", 0)), named[r["skill_id"]], int(r["finished_level"]),
                     parse_dt(r.get("start_date")), parse_dt(r.get("finish_date"))) for r in raw]
    q.sort(key=lambda s: s.position)
    return q
