import httpx

from .conftest import call, names_route
from .test_market_tools import FORGE, JITA44, NAMES as MNAMES, ids_route

CH = "/characters/2112000001"
FITS = [
    {"fitting_id": 1, "name": "PvP Rifter", "description": "", "ship_type_id": 587, "items": [
        {"type_id": 2873, "flag": "HiSlot0", "quantity": 1}, {"type_id": 2873, "flag": "HiSlot1", "quantity": 1},
        {"type_id": 5973, "flag": "MedSlot0", "quantity": 1}, {"type_id": 31117, "flag": "RigSlot0", "quantity": 1},
        {"type_id": 178, "flag": "Cargo", "quantity": 200}]},
    {"fitting_id": 2, "name": "Rifter mining", "description": "", "ship_type_id": 587, "items": []},
    {"fitting_id": 3, "name": "Gila PvE", "description": "", "ship_type_id": 17715, "items": []},
]
NAMES = {**MNAMES, 587: ("Rifter", "inventory_type"), 2873: ("125mm Gatling AutoCannon II", "inventory_type"),
         5973: ("5MN Cold-Gas Enduring Microwarpdrive", "inventory_type"),
         31117: ("Small Projectile Burst Aerator I", "inventory_type"), 178: ("Carbonized Lead S", "inventory_type"),
         17715: ("Gila", "inventory_type")}
PRICES = {587: 500_000.0, 2873: 300_000.0, 5973: 100_000.0, 178: 10.0}  # 31117 has no sell orders


def mock(esi_mock):
    esi_mock.get(f"{CH}/fittings/").mock(return_value=httpx.Response(200, json=FITS))
    names_route(esi_mock, NAMES)
    ids_route(esi_mock)

    def book(request):
        tid = int(request.url.params["type_id"])
        if tid not in PRICES:
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[{"order_id": tid, "type_id": tid, "location_id": JITA44, "price": PRICES[tid],
                                          "volume_remain": 10_000, "volume_total": 10_000, "is_buy_order": False,
                                          "min_volume": 1, "range": "region", "issued": "2026-12-16T00:00:00Z", "duration": 90}])

    esi_mock.get(f"/markets/{FORGE}/orders/").mock(side_effect=book)


async def test_fit_slot_grouping(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "get_fittings", filter_name="pvp")
    assert "PvP Rifter" in out and "Rifter (587)" in out
    assert "**High slots:** 2 × 125mm Gatling AutoCannon II (2873)" in out
    assert "**Rigs:** 1 × Small Projectile Burst Aerator I (31117)" in out
    assert "**Cargo:** 200 × Carbonized Lead S (178)" in out


async def test_fittings_list(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "get_fittings")
    assert "3 saved fittings" in out and "| Gila PvE | Gila (17715) | 0 |" in out


async def test_price_fitting_totals_and_missing_flag(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "price_fitting", fitting="pvp rifter")
    # 500k + 2*300k + 100k + 200*10 = 1,202,000
    assert "Total: 1,202,000.00 ISK" in out
    assert "| Small Projectile Burst Aerator I (31117) | 1 | no sell orders |" in out
    assert "1 item(s) not priced" in out


async def test_fitting_ambiguous_name_lists_matches(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "price_fitting", fitting="rifter")
    assert "matches 2 fittings" in out and "PvP Rifter" in out and "Rifter mining" in out
