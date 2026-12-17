import httpx
import pytest

from eve_mcp.config import StructureAlias
from eve_mcp.services import AppSettings

from .conftest import call, names_route

CH = "/characters/2112000001"
AMAMAKE = 1035466617946

ORDERS = [
    {"order_id": 1, "type_id": 34, "region_id": 10000002, "location_id": 60003760, "price": 5.5,
     "volume_total": 1000, "volume_remain": 400, "issued": "2026-12-10T00:00:00Z", "duration": 90,
     "range": "region", "is_corporation": False},
    {"order_id": 2, "type_id": 35, "region_id": 10000042, "location_id": AMAMAKE, "price": 12.0,
     "volume_total": 100, "volume_remain": 100, "issued": "2026-12-01T00:00:00Z", "duration": 30,
     "is_buy_order": True, "escrow": 1200.0, "range": "station", "is_corporation": False},
]
HISTORY = [
    {"order_id": 9, "type_id": 34, "region_id": 10000002, "location_id": 60003760, "price": 5.0,
     "volume_total": 500, "volume_remain": 0, "issued": "2026-12-01T00:00:00Z", "duration": 90,
     "state": "expired", "range": "region", "is_corporation": False},
]
NAMES = {
    34: ("Tritanium", "inventory_type"),
    35: ("Pyerite", "inventory_type"),
    60003760: ("Jita IV - Moon 4 - Caldari Navy Assembly Plant", "station"),
    10000002: ("The Forge", "region"),
    10000042: ("Metropolis", "region"),
}


@pytest.fixture
def settings():
    return AppSettings(structure_aliases={"amamake market": StructureAlias("Amamake market", AMAMAKE, 0.01)})


def mock_common(esi_mock):
    esi_mock.get(f"{CH}/orders/").mock(return_value=httpx.Response(200, json=ORDERS))
    esi_mock.get(f"/universe/structures/{AMAMAKE}/").mock(
        return_value=httpx.Response(200, json={"name": "Amamake - Market Hub"})
    )
    names_route(esi_mock, NAMES)


async def test_my_orders_table_resolves_types_and_locations(app, esi_mock):
    mock_common(esi_mock)
    out = await call(app, "get_my_orders")
    assert "1 sell, 1 buy" in out
    assert "Tritanium (34)" in out
    assert f"Amamake - Market Hub ({AMAMAKE})" in out
    assert "| sell | Tritanium (34) | 5.50 ISK | 400 / 1,000 |" in out
    assert "Sell value remaining 2,200.00 ISK" in out
    assert "buy escrow 1,200.00 ISK" in out


async def test_expires_computed(app, esi_mock):
    mock_common(esi_mock)
    out = await call(app, "get_my_orders")
    assert "2027-03-10 00:00 UTC" in out  # issued 12-10 + 90 days
    assert "2026-12-31 00:00 UTC" in out


async def test_order_history_included(app, esi_mock):
    mock_common(esi_mock)
    esi_mock.get(f"{CH}/orders/history/").mock(return_value=httpx.Response(200, json=HISTORY))
    out = await call(app, "get_my_orders", include_history=True)
    assert "Order history" in out
    assert "| expired | sell | Tritanium (34) | 5.00 ISK | 500 / 500 |" in out


async def test_no_history_by_default(app, esi_mock):
    mock_common(esi_mock)
    route = esi_mock.get(f"{CH}/orders/history/").mock(return_value=httpx.Response(200, json=[]))
    await call(app, "get_my_orders")
    assert route.call_count == 0
