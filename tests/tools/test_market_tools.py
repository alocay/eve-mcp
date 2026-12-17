import httpx

from .conftest import call, names_route

FORGE = 10000002
JITA44 = 60003760
OTHER = 60003761
NAMES = {
    FORGE: ("The Forge", "region"),
    JITA44: ("Jita IV - Moon 4 - Caldari Navy Assembly Plant", "station"),
    34: ("Tritanium", "inventory_type"),
}


def ids_route(esi_mock):  # noqa: D103
    table = {
        "the forge": ("regions", FORGE, "The Forge"),
        "tritanium": ("inventory_types", 34, "Tritanium"),
        "jita iv - moon 4 - caldari navy assembly plant": ("stations", JITA44, "Jita IV - Moon 4 - Caldari Navy Assembly Plant"),
    }
    import json

    def handler(request):
        (name,) = json.loads(request.content)
        hit = table.get(name.lower())
        if not hit:
            return httpx.Response(200, json={})
        return httpx.Response(200, json={hit[0]: [{"id": hit[1], "name": hit[2]}]})

    return esi_mock.post("/universe/ids/").mock(side_effect=handler)


def order(oid, price, vol, buy, loc=JITA44):
    return {"order_id": oid, "type_id": 34, "location_id": loc, "system_id": 30000142, "price": price,
            "volume_remain": vol, "volume_total": vol, "is_buy_order": buy, "min_volume": 1,
            "range": "station", "issued": "2026-12-16T00:00:00Z", "duration": 90}


BOOK = [order(1, 4.0, 1000, True), order(2, 3.9, 500, True), order(3, 5.0, 100, False),
        order(4, 5.5, 1000, False), order(5, 4.5, 999, False, loc=OTHER)]


def book_route(esi_mock, pages=None):
    def handler(request):
        side = request.url.params.get("order_type")
        rows = [b for b in BOOK if side == "all" or (side == "buy") == b["is_buy_order"]]
        if pages:
            page = int(request.url.params.get("page", "1"))
            half = len(rows) // 2
            rows = rows[:half] if page == 1 else rows[half:]
            return httpx.Response(200, json=rows, headers={"X-Pages": "2"})
        return httpx.Response(200, json=rows)

    return esi_mock.get(f"/markets/{FORGE}/orders/").mock(side_effect=handler)


async def test_market_orders_tool_spread(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, NAMES)
    book_route(esi_mock)
    out = await call(app, "get_market_orders", type="tritanium")
    assert "Tritanium (34) at Jita IV - Moon 4 - Caldari Navy Assembly Plant (60003760)" in out
    assert "best sell 5.00 ISK" in out and "best buy 4.00 ISK" in out
    assert "spread 25%" in out
    assert "4.50 ISK" not in out  # other station filtered


async def test_book_paginates_and_filters_station(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, NAMES)
    route = book_route(esi_mock, pages=True)
    out = await call(app, "get_market_depth", type="Tritanium", quantity=600, side="sell")
    assert route.call_count == 2
    # 100 @5.0 + 500 @5.5 = 3250
    assert "3,250.00 ISK" in out
    assert "avg 5.42 ISK" in out


async def test_market_orders_whole_region(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, NAMES)
    book_route(esi_mock)
    out = await call(app, "get_market_orders", type="Tritanium", station="all", side="sell")
    assert "4.50 ISK" in out and "The Forge (10000002)" in out


async def test_depth_reports_insufficient(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, NAMES)
    book_route(esi_mock)
    out = await call(app, "get_market_depth", type="Tritanium", quantity=5000, side="buy")
    assert "Only 1,500 of 5,000 available" in out


async def test_history_totals_weighted(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, NAMES)
    esi_mock.get(f"/markets/{FORGE}/history/").mock(
        return_value=httpx.Response(200, json=[
            {"date": "2026-12-15", "average": 4.0, "highest": 4.5, "lowest": 3.5, "order_count": 10, "volume": 100},
            {"date": "2026-12-16", "average": 6.0, "highest": 7.0, "lowest": 5.0, "order_count": 10, "volume": 300},
            {"date": "2026-10-01", "average": 99.0, "highest": 99.0, "lowest": 99.0, "order_count": 1, "volume": 1},
        ])
    )
    out = await call(app, "get_market_history", type="Tritanium", days=30)
    assert "volume 400" in out
    assert "avg 5.50 ISK" in out  # (400+1800)/400
    assert "high 7.00 ISK" in out and "low 3.50 ISK" in out
    assert "99.00" not in out


async def test_unknown_type_suggestions(app, esi_mock):
    ids_route(esi_mock)
    esi_mock.get("/characters/2112000001/search/").mock(return_value=httpx.Response(200, json={}))
    out = await call(app, "get_market_orders", type="Tritaniumm")
    assert 'No match for "Tritaniumm"' in out


async def test_station_region_derived(app, services, esi_mock):
    from eve_mcp.static.repository import SystemInfo

    class Static:
        def station_system(self, sid):
            return {60008494: 30002187, JITA44: 30000142}.get(sid)

        def system(self, sid):
            return {30002187: SystemInfo(30002187, "Amarr", 20000322, 10000043, 1.0)}.get(sid)

        def type_name(self, i):
            return None

        def type_ids_by_name(self, n):
            return []

    services.static = Static()
    ids_route(esi_mock)
    names_route(esi_mock, {**NAMES, 60008494: ("Amarr VIII (Oris) - Emperor Family Academy", "station"),
                           10000043: ("Domain", "region")})
    route = esi_mock.get("/markets/10000043/orders/").mock(return_value=httpx.Response(200, json=[]))
    out = await call(app, "get_market_orders", type="Tritanium", station="Amarr 8")
    assert route.call_count == 1
    assert "No orders found" in out


async def test_station_without_static_uses_region_arg_with_note(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, NAMES)
    book_route(esi_mock)
    out = await call(app, "get_market_orders", type="Tritanium")
    assert "best sell 5.00 ISK" in out
    assert "sde update" in out


async def test_plex_uses_global_plex_market(app, esi_mock):
    import json as _j

    def ids(request):
        (name,) = _j.loads(request.content)
        if name.lower() == "plex":
            return httpx.Response(200, json={"inventory_types": [{"id": 44992, "name": "PLEX"}]})
        if name.lower() == "the forge":
            return httpx.Response(200, json={"regions": [{"id": FORGE, "name": "The Forge"}]})
        return httpx.Response(200, json={"stations": [{"id": JITA44, "name": name}]}) if "jita" in name.lower() else httpx.Response(200, json={})

    esi_mock.post("/universe/ids/").mock(side_effect=ids)
    names_route(esi_mock, {**NAMES, 44992: ("PLEX", "inventory_type"), 19000001: ("GPMR-01", "region")})
    plex = order(9, 5_225_000.0, 2750, False)
    plex["type_id"] = 44992
    route = esi_mock.get("/markets/19000001/orders/").mock(return_value=httpx.Response(200, json=[plex]))
    hist = esi_mock.get("/markets/19000001/history/").mock(return_value=httpx.Response(200, json=[]))
    out = await call(app, "get_market_orders", type="PLEX")
    assert route.call_count == 1
    assert "best sell 5,225,000.00 ISK" in out
    assert "global PLEX market" in out
    out = await call(app, "get_market_history", type="PLEX")
    assert hist.call_count == 1
    assert "GPMR-01" in out
