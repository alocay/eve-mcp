import httpx
import pytest

from eve_mcp.config import StructureAlias
from eve_mcp.services import AppSettings

from .conftest import call, names_route
from .test_market_tools import ids_route

CH = "/characters/2112000001"
AMAMAKE = 1035466617946


class Static:
    def station_owner(self, sid):
        return {60003760: 1000035}.get(sid)

    def corporation_faction(self, cid):
        return {1000035: 500001}.get(cid)

    def station_system(self, sid):
        return None

    def system(self, sid):
        return None

    def type_name(self, i):
        return None

    def type_ids_by_name(self, n):
        return []

    def location_name(self, i):
        return None


@pytest.fixture
def settings():
    return AppSettings(structure_aliases={"amamake market": StructureAlias("Amamake market", AMAMAKE, 0.01)})


def mocks(esi_mock):
    esi_mock.get(f"{CH}/skills/").mock(return_value=httpx.Response(200, json={"total_sp": 1, "skills": [
        {"skill_id": 16622, "active_skill_level": 4, "trained_skill_level": 4, "skillpoints_in_skill": 1},
        {"skill_id": 3446, "active_skill_level": 5, "trained_skill_level": 5, "skillpoints_in_skill": 1}]}))
    esi_mock.get(f"{CH}/standings/").mock(return_value=httpx.Response(200, json=[
        {"from_id": 500001, "from_type": "faction", "standing": 5.0},
        {"from_id": 1000035, "from_type": "npc_corp", "standing": 2.0}]))
    names_route(esi_mock, {500001: ("Caldari State", "faction"), 1000035: ("Caldari Navy", "corporation"),
                           60003760: ("Jita IV - Moon 4 - Caldari Navy Assembly Plant", "station"),
                           16622: ("Accounting", "inventory_type"), 3446: ("Broker Relations", "inventory_type"),
                           16597: ("Advanced Broker Relations", "inventory_type")})
    esi_mock.get(f"/universe/structures/{AMAMAKE}/").mock(return_value=httpx.Response(200, json={"name": "Amamake - Market Hub"}))
    ids_route(esi_mock)


async def test_npc_station_fees(app, services, esi_mock):
    services.static = Static()
    mocks(esi_mock)
    out = await call(app, "get_trade_fees")
    # Accounting 4: 7.5% * (1 - 0.44) = 4.2%
    assert "Sales tax: 4.2%" in out
    assert "Broker fee: 1.31%" in out
    assert "Caldari State (500001): 5.00" in out and "Caldari Navy (1000035): 2.00" in out


async def test_structure_uses_alias_fee(app, esi_mock):
    mocks(esi_mock)
    out = await call(app, "get_trade_fees", station="Amamake market")
    assert "Broker fee: 1%" in out and "set by the structure owner" in out


async def test_structure_without_fee_unknown(app, esi_mock, settings):
    settings.structure_aliases["amamake market"] = StructureAlias("Amamake market", AMAMAKE, None)
    mocks(esi_mock)
    out = await call(app, "get_trade_fees", station="Amamake market")
    assert "Broker fee: unknown" in out and "broker_fee" in out


async def test_npc_station_without_static(app, esi_mock):
    mocks(esi_mock)
    out = await call(app, "get_trade_fees")
    assert "sde update" in out
    assert "Sales tax: 4.2%" in out
