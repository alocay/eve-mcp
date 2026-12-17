import httpx
import pytest

from eve_mcp.config import StructureAlias
from eve_mcp.services import AppSettings

from .conftest import call, names_route
from .test_market_tools import ids_route

AMAMAKE = 1035466617946


@pytest.fixture
def settings():
    return AppSettings(structure_aliases={"amamake market": StructureAlias("Amamake market", AMAMAKE, 0.01)})


def o(oid, type_id, price, vol, buy):
    return {"order_id": oid, "type_id": type_id, "location_id": AMAMAKE, "price": price, "volume_remain": vol,
            "volume_total": vol, "is_buy_order": buy, "min_volume": 1, "range": "station",
            "issued": "2026-12-16T00:00:00Z", "duration": 90}


ORDERS = [o(1, 34, 6.0, 100, False), o(2, 34, 6.5, 100, False), o(3, 34, 4.0, 50, True),
          o(4, 35, 15.0, 10, False), o(5, 36, 50.0, 1, False), o(6, 36, 55.0, 1, False), o(7, 36, 40.0, 5, True)]


def mocks(esi_mock, status=200):
    esi_mock.get(f"/universe/structures/{AMAMAKE}/").mock(
        return_value=httpx.Response(200, json={"name": "Amamake - Market Hub"})
    )
    if status == 200:
        esi_mock.get(f"/markets/structures/{AMAMAKE}/").mock(return_value=httpx.Response(200, json=ORDERS))
    else:
        esi_mock.get(f"/markets/structures/{AMAMAKE}/").mock(
            return_value=httpx.Response(status, json={"error": "Forbidden"})
        )
    ids_route(esi_mock)
    names_route(esi_mock, {34: ("Tritanium", "inventory_type"), 35: ("Pyerite", "inventory_type"),
                           36: ("Mexallon", "inventory_type")})


async def test_structure_market_by_type(app, esi_mock):
    mocks(esi_mock)
    out = await call(app, "get_structure_market", structure="Amamake market", type="Tritanium")
    assert f"Tritanium (34) at Amamake - Market Hub ({AMAMAKE})" in out
    assert "best sell 6.00 ISK" in out and "best buy 4.00 ISK" in out
    assert "15.00" not in out


async def test_structure_market_summary_without_type(app, esi_mock):
    mocks(esi_mock)
    out = await call(app, "get_structure_market", structure=str(AMAMAKE))
    assert "7 orders, 3 item types" in out
    assert "| Mexallon (36) | 3 | 50.00 ISK | 40.00 ISK |" in out
    assert out.index("Mexallon") < out.index("Pyerite")


async def test_structure_no_access_message(app, esi_mock):
    mocks(esi_mock, status=403)
    out = await call(app, "get_structure_market", structure="Amamake market")
    assert "No market access to Amamake - Market Hub" in out


async def test_depth_on_structure_alias(app, esi_mock):
    mocks(esi_mock)
    out = await call(app, "get_market_depth", type="Tritanium", quantity=150, station="amamake market")
    assert "total 925.00 ISK" in out  # 100*6 + 50*6.5
