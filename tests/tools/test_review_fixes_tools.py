"""Regression tests for final-review findings (tool level)."""

import httpx

from .conftest import call, names_route
from .test_market_tools import FORGE, NAMES, ids_route, order

DOMAIN = 10000043


# 1. region honoured when station not given -------------------------------------------------
async def test_region_without_station_is_region_wide(app, esi_mock):
    import json

    def ids(request):
        (n,) = json.loads(request.content)
        m = {"tritanium": ("inventory_types", 34, "Tritanium"), "domain": ("regions", DOMAIN, "Domain")}
        hit = m.get(n.lower())
        return httpx.Response(200, json={hit[0]: [{"id": hit[1], "name": hit[2]}]} if hit else {})

    esi_mock.post("/universe/ids/").mock(side_effect=ids)
    names_route(esi_mock, {**NAMES, DOMAIN: ("Domain", "region"), 60008494: ("Amarr VIII", "station")})
    route = esi_mock.get(f"/markets/{DOMAIN}/orders/").mock(
        return_value=httpx.Response(200, json=[order(1, 3.5, 10, False, loc=60008494)])
    )
    out = await call(app, "get_market_orders", type="Tritanium", region="Domain")
    assert route.call_count == 1
    assert "Tritanium (34) at Domain (10000043)" in out and "3.50 ISK" in out


# 2. buy-order locations always named ------------------------------------------------------
async def test_buy_order_locations_named_when_many_sells(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, {**NAMES, 60009999: ("Faraway Station", "station")})
    book = [order(i, 10.0 + i, 1, False) for i in range(1, 50)] + [order(100, 5.0, 1, True, loc=60009999)]
    esi_mock.get(f"/markets/{FORGE}/orders/").mock(return_value=httpx.Response(200, json=book))
    out = await call(app, "get_market_orders", type="Tritanium", station="all", limit=5)
    assert "Faraway Station (60009999)" in out


# promoted: input validation ---------------------------------------------------------------
async def test_material_bonus_percent_rejected(app, services, tmp_path):
    from eve_mcp.static.sqlite_repo import SqliteStaticData

    from ..static.test_repository_contract import build_sqlite

    build_sqlite(tmp_path / "s.db")
    services.static = services.names.static = SqliteStaticData(tmp_path / "s.db")
    out = await call(app, "get_blueprint_materials", blueprint="Rifter Blueprint", me=10, te=0, material_bonus=4.2)
    assert "fraction" in out
    out = await call(app, "get_blueprint_materials", blueprint="Rifter Blueprint", me=12, te=0)
    assert "ME must be 0-10" in out
    services.static.close()


# promoted: one contract's items failing doesn't fail the tool -------------------------------
async def test_contract_items_error_is_per_contract(app, esi_mock):
    from .test_contracts_tools import CH, CONTRACTS, NAMES as CNAMES

    esi_mock.get(f"{CH}/contracts/").mock(return_value=httpx.Response(200, json=CONTRACTS[:2]))
    esi_mock.get(url__regex=rf"{CH}/contracts/\d+/items/").mock(
        side_effect=[httpx.Response(404, json={"error": "Contract not found"}),
                     httpx.Response(200, json=[{"record_id": 1, "type_id": 34, "quantity": 7, "is_included": True}])]
    )
    names_route(esi_mock, CNAMES)
    out = await call(app, "get_contracts")
    assert "(items unavailable)" in out and "7 × Tritanium (34)" in out

