"""Mining ledger, planetary colonies, loyalty points / LP store, skill queue."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from eve_mcp.auth.provider import Character
from eve_mcp.core import market as m
from eve_mcp.core.names import Named
from eve_mcp.format.tables import parse_dt
from eve_mcp.services import Services

MINING_SCOPE = "esi-industry.read_character_mining.v1"
PLANETS_SCOPE = "esi-planets.manage_planets.v1"
LOYALTY_SCOPE = "esi-characters.read_loyalty.v1"
SKILLQUEUE_SCOPE = "esi-skills.read_skillqueue.v1"
LP_PRICE_CONCURRENCY = 8
LP_MAX_PRICED_TYPES = 150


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


async def lp_offers(svc: Services, corp_id: int, scope: m.MarketScope, ch: Character | None, filter_name: str | None) -> list[LpOffer]:
    raw = await svc.esi.get(f"/loyalty/stores/{corp_id}/offers/")
    type_ids = {r["type_id"] for r in raw} | {i["type_id"] for r in raw for i in r.get("required_items", [])}
    named = await svc.names.names(type_ids, ch)
    if filter_name:
        f = filter_name.lower()
        raw = [r for r in raw if f in named[r["type_id"]].name.lower()]
    wanted = sorted({r["type_id"] for r in raw} | {i["type_id"] for r in raw for i in r.get("required_items", [])})
    wanted = wanted[:LP_MAX_PRICED_TYPES]
    sem = asyncio.Semaphore(LP_PRICE_CONCURRENCY)

    async def best_sell(tid: int) -> tuple[int, float | None]:
        async with sem:
            orders = await m.book(svc, tid, scope, "sell", ch)
            return tid, orders[0].price if orders else None

    prices = dict(await asyncio.gather(*(best_sell(t) for t in wanted)))
    offers = []
    for r in raw:
        req = [(named[i["type_id"]], int(i["quantity"])) for i in r.get("required_items", [])]
        needed = [r["type_id"]] + [i["type_id"] for i in r.get("required_items", [])]
        ipl = None
        if all(prices.get(t) is not None for t in needed) and r.get("lp_cost"):
            value = prices[r["type_id"]] * r["quantity"]
            cost = float(r.get("isk_cost", 0)) + sum(prices[i["type_id"]] * i["quantity"] for i in r.get("required_items", []))
            ipl = (value - cost) / r["lp_cost"]
        offers.append(LpOffer(r["offer_id"], named[r["type_id"]], int(r["quantity"]), int(r.get("lp_cost", 0)),
                              float(r.get("isk_cost", 0)), req, ipl))
    offers.sort(key=lambda o: (o.isk_per_lp is None, -(o.isk_per_lp or 0)))
    return offers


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
