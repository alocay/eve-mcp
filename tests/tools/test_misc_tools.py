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
