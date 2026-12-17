import json

import httpx
import pytest
import respx

from eve_mcp.core.names import AmbiguousName, NameResolver, Named, UnknownName
from eve_mcp.esi.client import EsiClient

from ..fakes import DEX, FakeProvider

BASE = "https://esi.evetech.net"
AMAMAKE = 1035466617946
JITA44 = 60003760


@pytest.fixture
async def esi():
    async def ts(cid):
        return "tok"

    c = EsiClient("ua", "2026-12-01", token_source=ts)
    yield c
    await c.aclose()


def resolver(esi, **kw):
    return NameResolver(esi, FakeProvider(), aliases=kw.pop("aliases", {}), **kw)


def names_handler(request):
    ids = json.loads(request.content)
    return httpx.Response(200, json=[{"id": i, "name": f"N{i}", "category": "inventory_type"} for i in ids])


@respx.mock
async def test_names_batches_1000(esi):
    route = respx.post(f"{BASE}/universe/names/").mock(side_effect=names_handler)
    out = await resolver(esi).names(range(1, 2501))
    assert len(out) == 2500
    assert route.call_count == 3
    assert str(out[34]) == "N34 (34)"


@respx.mock
async def test_names_strips_structures_and_marks_no_access(esi):
    names = respx.post(f"{BASE}/universe/names/").mock(
        return_value=httpx.Response(200, json=[{"id": JITA44, "name": "Jita IV - Moon 4 - Caldari Navy Assembly Plant", "category": "station"}])
    )
    respx.get(f"{BASE}/universe/structures/{AMAMAKE}/").mock(return_value=httpx.Response(403, json={"error": "Forbidden"}))
    out = await resolver(esi).names([JITA44, AMAMAKE], character=DEX)
    assert json.loads(names.calls.last.request.content) == [JITA44]
    assert out[AMAMAKE].name == f"Structure {AMAMAKE} (no access)"
    assert out[JITA44].category == "station"


@respx.mock
async def test_names_structure_resolved(esi):
    route = respx.get(f"{BASE}/universe/structures/{AMAMAKE}/").mock(
        return_value=httpx.Response(200, json={"name": "Amamake - Market Hub", "solar_system_id": 30002537})
    )
    out = await resolver(esi).names([AMAMAKE], character=DEX)
    assert str(out[AMAMAKE]) == f"Amamake - Market Hub ({AMAMAKE})"
    assert route.calls.last.request.headers["Authorization"] == "Bearer tok"


@respx.mock
async def test_structure_without_character_is_no_access(esi):
    out = await resolver(esi).names([AMAMAKE])
    assert "no access" in out[AMAMAKE].name


@respx.mock
async def test_names_bisects_on_404(esi):
    def handler(request):
        ids = json.loads(request.content)
        if 999 in ids:
            return httpx.Response(404, json={"error": "Ensure all IDs are valid"})
        return names_handler(request)

    respx.post(f"{BASE}/universe/names/").mock(side_effect=handler)
    out = await resolver(esi).names([1, 2, 999, 3])
    assert out[999].name == "Unknown (999)"
    assert out[2].name == "N2"


@respx.mock
async def test_names_cached(esi):
    route = respx.post(f"{BASE}/universe/names/").mock(side_effect=names_handler)
    r = resolver(esi)
    await r.names([1, 2])
    await r.names([2, 1])
    assert route.call_count == 1


@respx.mock
async def test_names_uses_static_for_types(esi):
    class Static:
        def type_name(self, i):
            return {34: "Tritanium"}.get(i)

    route = respx.post(f"{BASE}/universe/names/").mock(side_effect=names_handler)
    out = await resolver(esi, static=Static()).names([34, 35])
    assert out[34].name == "Tritanium"
    assert json.loads(route.calls.last.request.content) == [35]


@respx.mock
async def test_resolve_case_insensitive(esi):
    def ids_handler(request):
        names = json.loads(request.content)
        if names == ["Tritanium"] or names == ["tritanium"]:
            return httpx.Response(200, json={"inventory_types": [{"id": 34, "name": "Tritanium"}]})
        return httpx.Response(200, json={})

    respx.post(f"{BASE}/universe/ids/").mock(side_effect=ids_handler)
    n = await resolver(esi).resolve("tritanium", ["inventory_type"])
    assert n == Named(34, "Tritanium", "inventory_type")


@respx.mock
async def test_resolve_wrong_category_ignored(esi):
    respx.post(f"{BASE}/universe/ids/").mock(
        return_value=httpx.Response(200, json={"systems": [{"id": 30000142, "name": "Jita"}]})
    )
    with pytest.raises(UnknownName):
        await resolver(esi).resolve("Jita", ["inventory_type"])


@respx.mock
async def test_resolve_alias(esi):
    respx.get(f"{BASE}/universe/structures/{AMAMAKE}/").mock(
        return_value=httpx.Response(200, json={"name": "Amamake - Market Hub"})
    )
    r = resolver(esi, aliases={"Amamake market": AMAMAKE})
    n = await r.resolve("amamake MARKET", ["station", "structure"], character=DEX)
    assert n.id == AMAMAKE and n.name == "Amamake - Market Hub"


@respx.mock
async def test_resolve_search_suggestions(esi):
    respx.post(f"{BASE}/universe/ids/").mock(return_value=httpx.Response(200, json={}))
    search = respx.get(f"{BASE}/characters/{DEX.id}/search/").mock(
        return_value=httpx.Response(200, json={"inventory_type": [11, 12, 13]})
    )
    respx.post(f"{BASE}/universe/names/").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 11, "name": "Large Shield Extender II", "category": "inventory_type"},
                {"id": 12, "name": "Large Shield Extender I", "category": "inventory_type"},
                {"id": 13, "name": "Shield Extender Blueprint", "category": "inventory_type"},
            ],
        )
    )
    with pytest.raises(AmbiguousName) as e:
        await resolver(esi).resolve("shield extender", ["inventory_type"], character=DEX)
    assert len(e.value.suggestions) == 3
    assert "did you mean" in str(e.value)
    assert "Large Shield Extender II (11)" in str(e.value)
    q = search.calls.last.request.url.params
    assert q["categories"] == "inventory_type" and q["strict"] == "false"


@respx.mock
async def test_resolve_search_single_hit_used(esi):
    respx.post(f"{BASE}/universe/ids/").mock(return_value=httpx.Response(200, json={}))
    respx.get(f"{BASE}/characters/{DEX.id}/search/").mock(
        return_value=httpx.Response(200, json={"solar_system": [30002537]})
    )
    respx.post(f"{BASE}/universe/names/").mock(
        return_value=httpx.Response(200, json=[{"id": 30002537, "name": "Amamake", "category": "solar_system"}])
    )
    n = await resolver(esi).resolve("amamak", ["solar_system"], character=DEX)
    assert n.id == 30002537


@respx.mock
async def test_resolve_nothing_found(esi):
    respx.post(f"{BASE}/universe/ids/").mock(return_value=httpx.Response(200, json={}))
    respx.get(f"{BASE}/characters/{DEX.id}/search/").mock(return_value=httpx.Response(200, json={}))
    with pytest.raises(UnknownName) as e:
        await resolver(esi).resolve("zzzz", ["inventory_type"], character=DEX)
    assert 'No match for "zzzz"' in str(e.value)


@respx.mock
async def test_resolve_numeric_passthrough(esi):
    respx.post(f"{BASE}/universe/names/").mock(side_effect=names_handler)
    assert (await resolver(esi).resolve("34", ["inventory_type"])).id == 34
    assert (await resolver(esi).resolve(35, ["inventory_type"])).name == "N35"


@respx.mock
async def test_resolve_hub_nickname(esi):
    respx.post(f"{BASE}/universe/names/").mock(
        return_value=httpx.Response(200, json=[{"id": JITA44, "name": "Jita IV - Moon 4 - Caldari Navy Assembly Plant", "category": "station"}])
    )
    n = await resolver(esi).resolve("jita 4-4", ["station", "structure"])
    assert n.id == JITA44


@respx.mock
async def test_bare_jita_is_the_system(esi):
    respx.post(f"{BASE}/universe/ids/").mock(
        return_value=httpx.Response(200, json={"systems": [{"id": 30000142, "name": "Jita"}]})
    )
    n = await resolver(esi).resolve("Jita", ["solar_system", "station", "structure"])
    assert n.id == 30000142


@respx.mock
async def test_names_uses_static_for_locations_and_planets(esi):
    class Static:
        def type_name(self, i):
            return None

        def location_name(self, i):
            return {30000142: "Jita", 40009081: "Jita IV"}.get(i)

    route = respx.post(f"{BASE}/universe/names/").mock(side_effect=names_handler)
    out = await resolver(esi, static=Static()).names([30000142, 40009081, 77])
    assert out[30000142].name == "Jita" and out[40009081].name == "Jita IV"
    assert json.loads(route.calls.last.request.content) == [77]
