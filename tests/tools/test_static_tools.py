import httpx
import pytest

from eve_mcp.static.sqlite_repo import SqliteStaticData

from ..static.test_repository_contract import build_sqlite
from .conftest import call
from .test_assets_tools import mock as mock_assets

CH = "/characters/2112000001"


@pytest.fixture
def static(tmp_path, services):
    build_sqlite(tmp_path / "s.db")
    repo = SqliteStaticData(tmp_path / "s.db")
    services.static = repo
    services.names.static = repo
    yield repo
    repo.close()


async def test_blueprint_materials_by_product_name(app, static, esi_mock):
    esi_mock.get(f"{CH}/blueprints/").mock(return_value=httpx.Response(200, json=[]))
    esi_mock.get(f"{CH}/assets/").mock(return_value=httpx.Response(200, json=[]))
    esi_mock.post("/universe/names/").mock(return_value=httpx.Response(200, json=[
        {"id": 3380, "name": "Industry", "category": "inventory_type"}]))
    out = await call(app, "get_blueprint_materials", blueprint="rifter", runs=10, me=10)
    assert "Skills: Industry (3380) I" in out
    assert "Rifter Blueprint (691) → 10 × Rifter (587)" in out
    assert "| Tritanium (34) | 32,000 | 288,000 |" in out
    assert "ME 10 (given)" in out


async def test_blueprint_materials_uses_owned_me(app, static, esi_mock):
    esi_mock.get(f"{CH}/blueprints/").mock(return_value=httpx.Response(200, json=[
        {"item_id": 1, "type_id": 691, "location_id": 60003760, "location_flag": "Hangar", "quantity": -1, "runs": -1,
         "material_efficiency": 8, "time_efficiency": 16},
        {"item_id": 2, "type_id": 691, "location_id": 60003760, "location_flag": "Hangar", "quantity": -2, "runs": 5,
         "material_efficiency": 10, "time_efficiency": 20}]))
    esi_mock.get(f"{CH}/assets/").mock(return_value=httpx.Response(200, json=[]))
    esi_mock.post("/universe/names/").mock(return_value=httpx.Response(200, json=[
        {"id": 60003760, "name": "Jita IV - Moon 4 - Caldari Navy Assembly Plant", "category": "station"}]))
    out = await call(app, "get_blueprint_materials", blueprint="Rifter Blueprint")
    assert "ME 10 / TE 20 (your best owned copy)" in out
    assert "| Tritanium (34) | 32,000 | 28,800 |" in out
    assert "1h 20m" in out  # 6000s * 0.8 = 4800s


async def test_reaction_auto_activity(app, static, esi_mock):
    import sqlite3

    con = sqlite3.connect(static.path)  # add a reaction formula to the test db
    con.execute("INSERT INTO types VALUES (46166,'Test Reaction Formula','test reaction formula',1888,NULL,0.01,NULL,1,1)")
    con.execute("INSERT INTO types VALUES (16663,'Test Product','test product',428,NULL,1.0,NULL,1,1)")
    con.execute("INSERT INTO blueprint_meta VALUES (46166, 1000)")
    con.execute("INSERT INTO blueprint_activities VALUES (46166,'reaction',10800)")
    con.execute("INSERT INTO blueprint_materials VALUES (46166,'reaction',34,100)")
    con.execute("INSERT INTO blueprint_products VALUES (46166,'reaction',16663,200,NULL)")
    con.commit()
    con.close()
    esi_mock.get(f"{CH}/blueprints/").mock(return_value=httpx.Response(200, json=[]))
    esi_mock.get(f"{CH}/assets/").mock(return_value=httpx.Response(200, json=[]))
    out = await call(app, "get_blueprint_materials", blueprint="Test Product", runs=2)
    assert "reaction" in out and "→ 400 × Test Product (16663)" in out
    assert "| Tritanium (34) | 100 | 200 |" in out


async def test_reprocessing_yield(app, static):
    out = await call(app, "get_reprocessing", type="Veldspar", quantity=1050, yield_pct=80)
    assert "10 portions of 100" in out and "50 left over" in out
    assert "| Tritanium (34) | 400 | 4,000 | 3,200 |" in out


async def test_static_missing_message(app, esi_mock):
    out = await call(app, "get_blueprint_materials", blueprint="Rifter")
    assert "Game data not installed: run `eve-online-mcp sde update` in a terminal." in out


async def test_assets_category_filter_and_volume(app, static, esi_mock):
    mock_assets(esi_mock)
    out = await call(app, "get_assets", category="Ship")
    assert "Rifter (587)" in out and "Tritanium (34)" not in out
    assert "27,289 m³" in out  # assembled ship: full volume
    out2 = await call(app, "get_assets", group="mineral")
    assert "| Tritanium (34) | 5,000 | in My Rifter (Cargo) |  | 50 m³ |" in out2


async def test_static_tool_says_downloading(app, services):
    from eve_mcp.static.autoinstall import SdeState

    services.static = None
    services.sde_state = SdeState("downloading")
    out = await call(app, "get_blueprint_materials", blueprint="Rifter Blueprint")
    assert "Game data is downloading (first run, about a minute); try again shortly." in out


async def test_static_tool_says_failed(app, services):
    from eve_mcp.static.autoinstall import SdeState

    services.static = None
    services.sde_state = SdeState("failed", "HTTP 503")
    out = await call(app, "get_blueprint_materials", blueprint="Rifter Blueprint")
    assert "Game data download failed (HTTP 503)" in out and "eve-online-mcp sde update" in out
