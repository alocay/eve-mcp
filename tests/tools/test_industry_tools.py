import json

import httpx

from .conftest import call, names_route

CH = "/characters/2112000001"
JOBS = [
    {"job_id": 1, "installer_id": 2112000001, "facility_id": 60003760, "station_id": 60003760, "activity_id": 1,
     "blueprint_id": 202, "blueprint_type_id": 691, "blueprint_location_id": 60003760, "output_location_id": 60003760,
     "runs": 10, "cost": 12345.0, "licensed_runs": 10, "product_type_id": 587, "status": "active", "duration": 7200,
     "start_date": "2026-12-17T11:00:00Z", "end_date": "2026-12-17T13:00:00Z"},
    {"job_id": 2, "installer_id": 2112000001, "facility_id": 1035466617946, "station_id": 1035466617946, "activity_id": 9,
     "blueprint_id": 300, "blueprint_type_id": 46166, "blueprint_location_id": 1035466617946,
     "output_location_id": 1035466617946, "runs": 50, "cost": 5.0, "product_type_id": 16663, "status": "delivered",
     "duration": 540000, "start_date": "2026-12-01T00:00:00Z", "end_date": "2026-12-07T06:00:00Z"},
]
NAMES = {
    691: ("Rifter Blueprint", "inventory_type"), 587: ("Rifter", "inventory_type"),
    46166: ("Caesarium Cadmide Reaction Formula", "inventory_type"), 16663: ("Caesarium Cadmide", "inventory_type"),
    60003760: ("Jita IV - Moon 4 - Caldari Navy Assembly Plant", "station"),
    34: ("Tritanium", "inventory_type"), 30000142: ("Jita", "solar_system"), 30002537: ("Amamake", "solar_system"),
}


def ids_route(esi_mock):
    table = {"tritanium": ("inventory_types", 34), "jita": ("systems", 30000142), "amamake": ("systems", 30002537)}

    def handler(request):
        (n,) = json.loads(request.content)
        hit = table.get(n.lower())
        return httpx.Response(200, json={hit[0]: [{"id": hit[1], "name": n.capitalize()}]} if hit else {})

    esi_mock.post("/universe/ids/").mock(side_effect=handler)


async def test_jobs_activity_and_remaining(app, esi_mock):
    route = esi_mock.get(f"{CH}/industry/jobs/").mock(return_value=httpx.Response(200, json=JOBS))
    esi_mock.get("/universe/structures/1035466617946/").mock(return_value=httpx.Response(200, json={"name": "Amamake - Tatara"}))
    names_route(esi_mock, NAMES)
    out = await call(app, "get_industry_jobs")
    assert route.calls.last.request.url.params["include_completed"] == "false"
    assert "| Manufacturing | Rifter Blueprint (691) | Rifter (587) | 10 |" in out
    assert "1h" in out  # 13:00 end, now 12:00
    assert "Reactions" not in out  # delivered job hidden by default


async def test_jobs_include_completed(app, esi_mock):
    esi_mock.get(f"{CH}/industry/jobs/").mock(return_value=httpx.Response(200, json=JOBS))
    esi_mock.get("/universe/structures/1035466617946/").mock(return_value=httpx.Response(200, json={"name": "Amamake - Tatara"}))
    names_route(esi_mock, NAMES)
    out = await call(app, "get_industry_jobs", include_completed=True)
    assert "| Reactions | Caesarium Cadmide Reaction Formula (46166) | Caesarium Cadmide (16663) | 50 |" in out
    assert "Amamake - Tatara (1035466617946)" in out
    assert "delivered" in out


async def test_adjusted_prices_lookup_names(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, NAMES)
    esi_mock.get("/markets/prices/").mock(return_value=httpx.Response(200, json=[
        {"type_id": 34, "adjusted_price": 3.5, "average_price": 3.9}, {"type_id": 35, "adjusted_price": 9.0}]))
    out = await call(app, "get_adjusted_prices", types=["tritanium"])
    assert "| Tritanium (34) | 3.50 ISK | 3.90 ISK |" in out
    assert "Pyerite" not in out


async def test_cost_indices_table(app, esi_mock):
    ids_route(esi_mock)
    names_route(esi_mock, NAMES)
    esi_mock.get("/industry/systems/").mock(return_value=httpx.Response(200, json=[
        {"solar_system_id": 30000142, "cost_indices": [
            {"activity": "manufacturing", "cost_index": 0.0512}, {"activity": "reaction", "cost_index": 0.001},
            {"activity": "invention", "cost_index": 0.02}]},
        {"solar_system_id": 30002537, "cost_indices": [{"activity": "manufacturing", "cost_index": 0.0123}]},
    ]))
    out = await call(app, "get_cost_indices", systems=["Jita", "Amamake"])
    assert "| Jita (30000142) | 5.12% |" in out
    assert "| Amamake (30002537) | 1.23% |" in out


async def test_jobs_active_listed_before_history_even_when_limited(app, esi_mock):
    old = [dict(JOBS[1], job_id=100 + i, end_date=f"2026-12-0{i + 1}T00:00:00Z") for i in range(5)]
    ready = dict(JOBS[0], job_id=50, status="ready", end_date="2026-12-17T10:00:00Z")
    esi_mock.get(f"{CH}/industry/jobs/").mock(return_value=httpx.Response(200, json=old + [JOBS[0], ready]))
    esi_mock.get("/universe/structures/1035466617946/").mock(return_value=httpx.Response(200, json={"name": "Amamake - Tatara"}))
    names_route(esi_mock, NAMES)
    out = await call(app, "get_industry_jobs", include_completed=True, limit=2)
    rows = [l for l in out.splitlines() if l.startswith("| ") and "---" not in l][1:]
    assert len(rows) == 2
    assert "| ready |" in rows[0]  # ready to deliver first
    assert "| active |" in rows[1]
    out = await call(app, "get_industry_jobs", include_completed=True, limit=10)
    rows = [l for l in out.splitlines() if l.startswith("| ") and "---" not in l][1:]
    assert "2026-12-05" in rows[2] and "2026-12-01" in rows[-1]  # history newest first
