import json

import httpx

from .conftest import call, names_route

CH = "/characters/2112000001"
JITA44 = 60003760
AMAMAKE = 1035466617946

ASSETS = [
    # ship in Jita hangar, with cargo
    {"item_id": 100, "type_id": 587, "location_id": JITA44, "location_flag": "Hangar", "location_type": "station",
     "quantity": 1, "is_singleton": True},
    {"item_id": 101, "type_id": 34, "location_id": 100, "location_flag": "Cargo", "location_type": "item",
     "quantity": 5000, "is_singleton": False},
    # container in Amamake with a BPC inside
    {"item_id": 200, "type_id": 17366, "location_id": AMAMAKE, "location_flag": "Hangar", "location_type": "item",
     "quantity": 1, "is_singleton": True},
    {"item_id": 201, "type_id": 691, "location_id": 200, "location_flag": "Unlocked", "location_type": "item",
     "quantity": 1, "is_singleton": True, "is_blueprint_copy": True},
    {"item_id": 202, "type_id": 691, "location_id": JITA44, "location_flag": "Hangar", "location_type": "station",
     "quantity": 1, "is_singleton": True},
]
BLUEPRINTS = [
    {"item_id": 201, "type_id": 691, "location_id": 200, "location_flag": "Unlocked", "quantity": -2, "runs": 10,
     "material_efficiency": 10, "time_efficiency": 20},
    {"item_id": 202, "type_id": 691, "location_id": JITA44, "location_flag": "Hangar", "quantity": -1, "runs": -1,
     "material_efficiency": 8, "time_efficiency": 16},
]
NAMES = {
    587: ("Rifter", "inventory_type"),
    34: ("Tritanium", "inventory_type"),
    17366: ("Station Container", "inventory_type"),
    691: ("Rifter Blueprint", "inventory_type"),
    JITA44: ("Jita IV - Moon 4 - Caldari Navy Assembly Plant", "station"),
}


def mock(esi_mock, assets=ASSETS):
    esi_mock.get(f"{CH}/assets/").mock(return_value=httpx.Response(200, json=assets))
    esi_mock.get(f"{CH}/blueprints/").mock(return_value=httpx.Response(200, json=BLUEPRINTS))

    def asset_names(request):
        ids = json.loads(request.content)
        known = {100: "My Rifter", 200: "BPC box"}
        return httpx.Response(200, json=[{"item_id": i, "name": known.get(i, "None")} for i in ids])

    esi_mock.post(f"{CH}/assets/names/").mock(side_effect=asset_names)
    esi_mock.get(f"/universe/structures/{AMAMAKE}/").mock(
        return_value=httpx.Response(200, json={"name": "Amamake - Market Hub"})
    )
    names_route(esi_mock, NAMES)


async def test_assets_nested_container_resolved_to_station(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "get_assets")
    assert f"### Amamake - Market Hub ({AMAMAKE})" in out
    assert "### Jita IV - Moon 4 - Caldari Navy Assembly Plant (60003760)" in out
    assert "| Tritanium (34) | 5,000 | in My Rifter (Cargo) |" in out


async def test_bpc_runs_joined(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "get_assets", filter_name="rifter blue")
    assert "| Rifter Blueprint (691) | 1 | in BPC box (Unlocked) | BPC, 10 runs, ME 10 / TE 20 |" in out
    assert "| Rifter Blueprint (691) | 1 | Hangar | BPO, ME 8 / TE 16 |" in out


async def test_assets_location_filter(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "get_assets", location="amamake")
    assert "Jita IV" not in out and "Amamake - Market Hub" in out


async def test_assets_filter_and_limit(app, esi_mock):
    big = [
        {"item_id": 10_000 + i, "type_id": 34, "location_id": JITA44, "location_flag": "Hangar",
         "location_type": "station", "quantity": i + 1, "is_singleton": False}
        for i in range(10_000)
    ]
    mock(esi_mock, assets=big)
    out = await call(app, "get_assets", limit=50)
    assert "10,000 item stacks" in out
    assert "…9,950 more not shown" in out


async def test_blueprints_bpo_infinite_runs(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "get_blueprints")
    assert "1 BPO, 1 BPC" in out
    assert "| Rifter Blueprint (691) | 1 | BPO | ∞ | 8 | 16 | Jita IV - Moon 4 - Caldari Navy Assembly Plant (60003760) |" in out
    assert f"| Rifter Blueprint (691) | 1 | BPC | 10 | 10 | 20 | Amamake - Market Hub ({AMAMAKE}) |" in out


async def test_identical_blueprints_grouped_with_count(app, esi_mock):
    def bp(item_id, **kw):
        return {"item_id": item_id, "type_id": 691, "location_id": JITA44, "location_flag": "Hangar",
                "quantity": -1, "runs": -1, "material_efficiency": 0, "time_efficiency": 0, **kw}

    many = [bp(300 + i) for i in range(6)]  # six identical BPOs
    many += [bp(310, material_efficiency=10)]  # different ME: own row
    many += [bp(311, quantity=-2, runs=5), bp(312, quantity=-2, runs=5), bp(313, quantity=-2, runs=3)]  # BPCs
    many += [bp(314, quantity=4)]  # a stack of 4 unresearched originals (quantity > 0)
    mock(esi_mock)
    esi_mock.get(f"{CH}/blueprints/").mock(return_value=httpx.Response(200, json=many))
    out = await call(app, "get_blueprints")
    assert "11 BPO, 3 BPC" in out
    assert "| Rifter Blueprint (691) | 10 | BPO | ∞ | 0 | 0 | Jita IV" in out  # 6 singles + stack of 4
    assert "| Rifter Blueprint (691) | 1 | BPO | ∞ | 10 | 0 |" in out
    assert "| Rifter Blueprint (691) | 2 | BPC | 5 | 0 | 0 |" in out
    assert "| Rifter Blueprint (691) | 1 | BPC | 3 | 0 | 0 |" in out
    rows = [l for l in out.splitlines() if l.startswith("| Rifter")]
    assert len(rows) == 4
