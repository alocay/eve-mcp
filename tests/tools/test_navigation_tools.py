import json

import httpx

from eve_mcp.static.repository import SystemInfo

from .conftest import call, names_route

SYS = {30000142: ("Jita", 0.945913), 30000144: ("Perimeter", 0.94), 30002537: ("Amamake", 0.38),
       30002506: ("Osoggur", 0.4), 30001000: ("Tama", 0.28)}


class Static:
    def system(self, sid):
        n = SYS.get(sid)
        return SystemInfo(sid, n[0], 1, 10000002, n[1]) if n else None

    def station_system(self, sid):
        return None

    def type_name(self, i):
        return None

    def type_ids_by_name(self, n):
        return []

    def location_name(self, i):
        return SYS[i][0] if i in SYS else None


def mock(esi_mock, route_ids):
    def ids(request):
        (n,) = json.loads(request.content)
        for sid, (name, _) in SYS.items():
            if name.lower() == n.lower():
                return httpx.Response(200, json={"systems": [{"id": sid, "name": name}]})
        return httpx.Response(200, json={})

    esi_mock.post("/universe/ids/").mock(side_effect=ids)
    r = esi_mock.post(url__regex=r"/route/\d+/\d+").mock(return_value=httpx.Response(200, json={"route": route_ids}))
    esi_mock.get("/universe/system_kills/").mock(return_value=httpx.Response(200, json=[
        {"system_id": 30001000, "ship_kills": 7, "pod_kills": 3, "npc_kills": 100},
        {"system_id": 30002537, "ship_kills": 1, "pod_kills": 0, "npc_kills": 0}]))
    names_route(esi_mock, {k: (v[0], "solar_system") for k, v in SYS.items()})
    return r


async def test_route_table_with_security_and_kills(app, services, esi_mock):
    services.static = Static()
    r = mock(esi_mock, [30000142, 30000144, 30001000, 30002537])
    out = await call(app, "get_route", origin="Jita", destination="Amamake", preference="safer")
    assert json.loads(r.calls.last.request.content) == {"preference": "Safer"}
    assert "3 jumps" in out
    assert "| 2 | Tama (30001000) | 0.3 | 7 | 3 | ⚠ low-sec, 7 ship kills last hour |" in out
    assert "| 0 | Jita (30000142) | 0.9 | 0 | 0 |" in out
    assert "low-sec systems: 2" in out


async def test_route_flags_validated(app, services, esi_mock):
    services.static = Static()
    mock(esi_mock, [])
    out = await call(app, "get_route", origin="Jita", destination="Amamake", preference="fastest")
    assert "preference must be" in out


async def test_route_without_static_notes(app, esi_mock):
    mock(esi_mock, [30000142, 30002537])
    out = await call(app, "get_route", origin="Jita", destination="Amamake")
    assert "sde update" in out


async def test_location_in_structure(app, esi_mock):
    esi_mock.get("/characters/2112000001/location/").mock(
        return_value=httpx.Response(200, json={"solar_system_id": 30002537, "structure_id": 1035466617946})
    )
    esi_mock.get("/universe/structures/1035466617946/").mock(return_value=httpx.Response(200, json={"name": "Amamake - Market Hub"}))
    names_route(esi_mock, {30002537: ("Amamake", "solar_system")})
    out = await call(app, "get_location")
    assert "Dexter Roark is in Amamake (30002537), docked at Amamake - Market Hub (1035466617946)" in out
