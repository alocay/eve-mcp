import json

import httpx

from eve_mcp.static.repository import PlanetInfo, Schematic

from .conftest import call, names_route
from .test_market_tools import FORGE, JITA44, NAMES as MNAMES, ids_route

CH = "/characters/2112000001"


async def test_mining_totals(app, esi_mock):
    esi_mock.get(f"{CH}/mining/").mock(return_value=httpx.Response(200, json=[
        {"date": "2026-12-16", "solar_system_id": 30002537, "type_id": 1230, "quantity": 1000},
        {"date": "2026-12-15", "solar_system_id": 30002537, "type_id": 1230, "quantity": 500},
        {"date": "2026-12-15", "solar_system_id": 30000142, "type_id": 1228, "quantity": 200},
        {"date": "2026-10-01", "solar_system_id": 30000142, "type_id": 1228, "quantity": 9999}]))
    names_route(esi_mock, {1230: ("Veldspar", "inventory_type"), 1228: ("Scordite", "inventory_type"),
                           30002537: ("Amamake", "solar_system"), 30000142: ("Jita", "solar_system")})
    out = await call(app, "get_mining_ledger", days=30)
    assert "| Veldspar (1230) | 1,500 |" in out
    assert "| Amamake (30002537) | 1,500 |" in out
    assert "9,999" not in out


class Static:
    def planet(self, pid):
        return PlanetInfo(pid, 30002537, 2016, 4, "Amamake IV")

    def schematic(self, sid):
        return Schematic(65, "Superconductors", 3600, [(2389, 40)], (9838, 5))

    def type_name(self, i):
        return None

    def type_ids_by_name(self, n):
        return []

    def location_name(self, i):
        return {40000004: "Amamake IV"}.get(i)

    def station_system(self, s):
        return None

    def system(self, s):
        return None


async def test_planets_extractor_expiry_flag(app, services, esi_mock):
    services.static = Static()
    services.names.static = services.static
    esi_mock.get(f"{CH}/planets/").mock(return_value=httpx.Response(200, json=[
        {"solar_system_id": 30002537, "planet_id": 40000004, "planet_type": "barren", "owner_id": 2112000001,
         "upgrade_level": 4, "num_pins": 12, "last_update": "2026-12-16T00:00:00Z"}]))
    esi_mock.get(f"{CH}/planets/40000004/").mock(return_value=httpx.Response(200, json={"links": [], "routes": [], "pins": [
        {"pin_id": 1, "type_id": 3060, "latitude": 0, "longitude": 0, "expiry_time": "2026-12-17T10:00:00Z",
         "extractor_details": {"product_type_id": 2268, "cycle_time": 1800, "heads": [], "qty_per_cycle": 5000}},
        {"pin_id": 2, "type_id": 3061, "latitude": 0, "longitude": 0, "expiry_time": "2026-12-19T12:00:00Z",
         "extractor_details": {"product_type_id": 2270, "cycle_time": 1800, "heads": [], "qty_per_cycle": 4000}},
        {"pin_id": 3, "type_id": 2470, "latitude": 0, "longitude": 0, "schematic_id": 65}]}))
    names_route(esi_mock, {30002537: ("Amamake", "solar_system"), 2268: ("Aqueous Liquids", "inventory_type"),
                           2270: ("Noble Metals", "inventory_type"), 9838: ("Superconductors", "inventory_type")})
    out = await call(app, "get_planets")
    assert "Amamake IV (40000004)" in out
    assert "Aqueous Liquids (2268): EXPIRED" in out
    assert "Noble Metals (2270): 2d" in out
    assert "Superconductors (65) → Superconductors (9838)" in out
    assert "1 extractor(s) expired" in out


async def test_loyalty_points(app, esi_mock):
    esi_mock.get(f"{CH}/loyalty/points/").mock(return_value=httpx.Response(200, json=[
        {"corporation_id": 1000035, "loyalty_points": 12345}]))
    names_route(esi_mock, {1000035: ("Caldari Navy", "corporation")})
    out = await call(app, "get_loyalty_points")
    assert "| Caldari Navy (1000035) | 12,345 |" in out


async def test_lp_isk_per_lp_math(app, esi_mock):
    def ids(request):
        (n,) = json.loads(request.content)
        table = {"caldari navy": ("corporations", 1000035, "Caldari Navy"), "the forge": ("regions", FORGE, "The Forge"),
                 "jita iv - moon 4 - caldari navy assembly plant": ("stations", JITA44, n)}
        hit = table.get(n.lower())
        return httpx.Response(200, json={hit[0]: [{"id": hit[1], "name": hit[2]}]} if hit else {})

    esi_mock.post("/universe/ids/").mock(side_effect=ids)
    esi_mock.get("/loyalty/stores/1000035/offers/").mock(return_value=httpx.Response(200, json=[
        {"offer_id": 1, "type_id": 500, "quantity": 10, "lp_cost": 1000, "isk_cost": 500_000, "required_items": [
            {"type_id": 501, "quantity": 2}]},
        {"offer_id": 2, "type_id": 502, "quantity": 1, "lp_cost": 100, "isk_cost": 0, "required_items": []}]))
    names_route(esi_mock, {**MNAMES, 500: ("Navy Thing", "inventory_type"), 501: ("Tag", "inventory_type"),
                           502: ("Unsellable", "inventory_type"), 1000035: ("Caldari Navy", "corporation")})
    prices = {500: 1_000_000.0, 501: 100_000.0}

    def book(request):
        tid = int(request.url.params["type_id"])
        if tid not in prices:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[{"order_id": tid, "type_id": tid, "location_id": JITA44, "price": prices[tid],
                                          "volume_remain": 100, "volume_total": 100, "is_buy_order": False, "min_volume": 1,
                                          "range": "region", "issued": "2026-12-16T00:00:00Z", "duration": 90}])

    esi_mock.get(f"/markets/{FORGE}/orders/").mock(side_effect=book)
    esi_mock.get("/markets/prices/").mock(return_value=httpx.Response(200, json=[
        {"type_id": t, "average_price": p} for t, p in {**prices, 502: 5.0}.items()]))
    out = await call(app, "get_lp_offers", corporation="Caldari Navy")
    assert "| 10 × Navy Thing (500) | 1,000 | 500,000.00 ISK | 2 × Tag (501) | 9,300 |" in out
    assert out.index("Navy Thing") < out.index("Unsellable")
    assert "no market" in out


async def test_skill_queue_order(app, esi_mock):
    esi_mock.get(f"{CH}/skillqueue/").mock(return_value=httpx.Response(200, json=[
        {"skill_id": 3446, "finished_level": 5, "queue_position": 1, "start_date": "2026-12-20T00:00:00Z", "finish_date": "2026-12-30T00:00:00Z"},
        {"skill_id": 16622, "finished_level": 4, "queue_position": 0, "start_date": "2026-12-15T00:00:00Z", "finish_date": "2026-12-20T00:00:00Z"}]))
    names_route(esi_mock, {3446: ("Broker Relations", "inventory_type"), 16622: ("Accounting", "inventory_type")})
    out = await call(app, "get_skill_queue")
    assert out.index("Accounting (16622) IV") < out.index("Broker Relations (3446) V")
    assert "finishes 2026-12-30 00:00 UTC" in out


def _lp_mocks(esi_mock, offers, jita, averages, names):
    def ids(request):
        (n,) = json.loads(request.content)
        table = {"caldari navy": ("corporations", 1000035, "Caldari Navy"), "the forge": ("regions", FORGE, "The Forge"),
                 "jita iv - moon 4 - caldari navy assembly plant": ("stations", JITA44, n)}
        hit = table.get(n.lower())
        return httpx.Response(200, json={hit[0]: [{"id": hit[1], "name": hit[2]}]} if hit else {})

    esi_mock.post("/universe/ids/").mock(side_effect=ids)
    esi_mock.get("/loyalty/stores/1000035/offers/").mock(return_value=httpx.Response(200, json=offers))
    esi_mock.get("/markets/prices/").mock(return_value=httpx.Response(200, json=[
        {"type_id": t, "average_price": p} for t, p in averages.items()]))
    names_route(esi_mock, {**MNAMES, **{k: (v, "inventory_type") for k, v in names.items()},
                           1000035: ("Caldari Navy", "corporation")})
    requested = []

    def book(request):
        tid = int(request.url.params["type_id"])
        requested.append(tid)
        if tid not in jita:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[{"order_id": tid, "type_id": tid, "location_id": JITA44, "price": jita[tid],
                                          "volume_remain": 100, "volume_total": 100, "is_buy_order": False, "min_volume": 1,
                                          "range": "region", "issued": "2026-12-16T00:00:00Z", "duration": 90}])

    esi_mock.get(f"/markets/{FORGE}/orders/").mock(side_effect=book)
    return requested


def _offer(oid, tid, lp, req=(), isk=0, qty=1):
    return {"offer_id": oid, "type_id": tid, "quantity": qty, "lp_cost": lp, "isk_cost": isk,
            "required_items": [{"type_id": t, "quantity": q} for t, q in req]}


def _rows(out):
    return [l for l in out.splitlines() if l.startswith("| 1 ×")]


async def test_lp_hybrid_far_below_estimates_are_not_book_priced(app, esi_mock):
    # estimates (averages): A 9,000  B 4,900  C 10 (far below the #2 cut-off) -> C never hits the order book
    offers = [_offer(1, 600, 100, [(700, 1)]), _offer(2, 601, 100, [(701, 1)]), _offer(3, 602, 100, [(702, 1)])]
    avg = {600: 1_000_000, 700: 100_000, 601: 500_000, 701: 10_000, 602: 2_000, 702: 1_000}
    jita = {600: 1_100_000, 700: 100_000, 601: 500_000, 701: 10_000, 602: 2_000, 702: 1_000}
    requested = _lp_mocks(esi_mock, offers, jita, avg, {600: "Alpha", 601: "Bravo", 602: "Charlie", 700: "TagA",
                                                        701: "TagB", 702: "TagC"})
    out = await call(app, "get_lp_offers", corporation="Caldari Navy", limit=2)
    rows = _rows(out)
    assert len(rows) == 2
    assert "Alpha (600)" in rows[0] and rows[0].endswith("| 10,000 |")  # exact from Jita, not the 9,000 estimate
    assert "Bravo (601)" in rows[1] and rows[1].endswith("| 4,900 |")
    assert 602 not in requested and 702 not in requested
    assert "1 more offers rank lower" in out
    assert "estimate" in out.lower()  # output says how it ranked


async def test_lp_hybrid_near_cutoff_is_checked_and_can_win(app, esi_mock):
    # C's estimate (4,000) is just under B's (4,900) but its Jita price is much higher: it must be checked and win
    offers = [_offer(1, 600, 100), _offer(2, 601, 100), _offer(3, 602, 100)]
    avg = {600: 900_000, 601: 490_000, 602: 400_000}
    jita = {600: 900_000, 601: 490_000, 602: 950_000}
    requested = _lp_mocks(esi_mock, offers, jita, avg, {600: "Alpha", 601: "Bravo", 602: "Charlie"})
    out = await call(app, "get_lp_offers", corporation="Caldari Navy", limit=2)
    rows = _rows(out)
    assert 602 in requested
    assert "Charlie (602)" in rows[0] and rows[0].endswith("| 9,500 |")
    assert "Alpha (600)" in rows[1]


async def test_lp_hybrid_no_average_price_is_no_market_without_book_call(app, esi_mock):
    offers = [_offer(1, 600, 100), _offer(2, 603, 100)]
    requested = _lp_mocks(esi_mock, offers, {600: 1_000_000}, {600: 1_000_000}, {600: "Alpha", 603: "Delta"})
    out = await call(app, "get_lp_offers", corporation="Caldari Navy", limit=20)
    assert 603 not in requested
    assert out.index("Alpha") < out.index("Delta") and "no market" in out
    assert "rank lower" not in out


async def test_lp_hybrid_discloses_type_cap(app, esi_mock, monkeypatch):
    from eve_mcp.core import character_misc as cm

    monkeypatch.setattr(cm, "LP_MAX_PRICED_TYPES", 1)
    offers = [_offer(1, 600, 100), _offer(2, 601, 100)]
    _lp_mocks(esi_mock, offers, {600: 1_000_000, 601: 999_000}, {600: 1_000_000, 601: 999_000},
              {600: "Alpha", 601: "Bravo"})
    out = await call(app, "get_lp_offers", corporation="Caldari Navy")
    assert "not priced" in out and "filter_name" in out
