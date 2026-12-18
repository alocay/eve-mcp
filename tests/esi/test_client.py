import email.utils

import httpx
import pytest
import respx

from eve_mcp.esi.client import EsiClient
from eve_mcp.esi.errors import EsiNotFound

BASE = "https://esi.evetech.net"


class FakeClock:
    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def http_date(epoch: float) -> str:
    return email.utils.formatdate(epoch, usegmt=True)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
async def client(clock):
    async def token_source(cid: int) -> str:
        return f"tok-{cid}"

    c = EsiClient(
        user_agent="eve-online-mcp/0.1 (me@x.com)",
        compatibility_date="2026-12-01",
        token_source=token_source,
        wall_clock=clock,
        clock=clock,
    )
    yield c
    await c.aclose()


@respx.mock
async def test_sends_user_agent_and_compat_date(client):
    route = respx.get(f"{BASE}/status/").mock(return_value=httpx.Response(200, json={"players": 1}))
    assert await client.get("/status/") == {"players": 1}
    req = route.calls.last.request
    assert req.headers["User-Agent"] == "eve-online-mcp/0.1 (me@x.com)"
    assert req.headers["X-Compatibility-Date"] == "2026-12-01"
    assert "Authorization" not in req.headers


@respx.mock
async def test_cache_hit_within_expires(client, clock):
    route = respx.get(f"{BASE}/markets/prices/").mock(
        return_value=httpx.Response(200, json=[1], headers={"Expires": http_date(clock.t + 60)})
    )
    await client.get("/markets/prices/")
    clock.t += 30
    assert await client.get("/markets/prices/") == [1]
    assert route.call_count == 1


@respx.mock
async def test_etag_304_reuses_body(client, clock):
    route = respx.get(f"{BASE}/markets/prices/").mock(
        side_effect=[
            httpx.Response(200, json=[42], headers={"Expires": http_date(clock.t + 10), "ETag": '"abc"'}),
            httpx.Response(304, headers={"Expires": http_date(clock.t + 500), "ETag": '"abc"'}),
        ]
    )
    await client.get("/markets/prices/")
    clock.t += 20
    assert await client.get("/markets/prices/") == [42]
    assert route.calls.last.request.headers["If-None-Match"] == '"abc"'
    # refreshed expiry: third call served from cache
    clock.t += 100
    assert await client.get("/markets/prices/") == [42]
    assert route.call_count == 2


@respx.mock
async def test_get_paged_fetches_all_pages(client):
    def handler(request):
        page = int(request.url.params.get("page", "1"))
        return httpx.Response(200, json=[page * 10, page * 10 + 1], headers={"X-Pages": "3"})

    route = respx.get(f"{BASE}/markets/10000002/orders/").mock(side_effect=handler)
    rows = await client.get_paged("/markets/10000002/orders/", {"type_id": 34})
    assert sorted(rows) == [10, 11, 20, 21, 30, 31]
    assert route.call_count == 3
    pages = sorted(c.request.url.params.get("page", "1") for c in route.calls)
    assert pages == ["1", "2", "3"]
    assert all(c.request.url.params["type_id"] == "34" for c in route.calls)


@respx.mock
async def test_404_raises_esi_not_found(client):
    respx.get(f"{BASE}/universe/types/1/").mock(return_value=httpx.Response(404, json={"error": "Type not found"}))
    with pytest.raises(EsiNotFound) as e:
        await client.get("/universe/types/1/")
    assert e.value.status == 404
    assert "Type not found" in str(e.value)


@respx.mock
async def test_auth_header_from_token_source(client):
    route = respx.get(f"{BASE}/characters/7/wallet/").mock(return_value=httpx.Response(200, json=5.5))
    assert await client.get("/characters/7/wallet/", character_id=7) == 5.5
    assert route.calls.last.request.headers["Authorization"] == "Bearer tok-7"


@respx.mock
async def test_cache_key_includes_character(client, clock):
    route = respx.get(f"{BASE}/x/").mock(
        return_value=httpx.Response(200, json=1, headers={"Expires": http_date(clock.t + 60)})
    )
    await client.get("/x/", character_id=1)
    await client.get("/x/", character_id=2)
    assert route.call_count == 2


@respx.mock
async def test_post_lookup_allowed_path(client):
    route = respx.post(f"{BASE}/universe/names/").mock(return_value=httpx.Response(200, json=[{"id": 34}]))
    assert await client.post_lookup("/universe/names/", [34]) == [{"id": 34}]
    assert route.calls.last.request.content == b"[34]"


@respx.mock
async def test_post_lookup_rejects_other_paths(client):
    route = respx.post(f"{BASE}/characters/1/mail/").mock(return_value=httpx.Response(201))
    with pytest.raises(ValueError):
        await client.post_lookup("/characters/1/mail/", [1])
    assert route.call_count == 0


async def test_post_lookup_allows_asset_names(client):
    with respx.mock:
        respx.post(f"{BASE}/characters/9/assets/names/").mock(return_value=httpx.Response(200, json=[]))
        assert await client.post_lookup("/characters/9/assets/names/", [1], character_id=9) == []


@respx.mock
async def test_cache_control_max_age_when_no_expires(client, clock):
    route = respx.get(f"{BASE}/y/").mock(
        return_value=httpx.Response(200, json=1, headers={"Cache-Control": "public, max-age=300"})
    )
    await client.get("/y/")
    clock.t += 200
    await client.get("/y/")
    assert route.call_count == 1


@respx.mock
async def test_post_lookup_allows_route(client):
    route = respx.post(f"{BASE}/route/30000142/30002187").mock(return_value=httpx.Response(200, json={"route": [1]}))
    assert await client.post_lookup("/route/30000142/30002187", {"preference": "Safer"}) == {"route": [1]}
    assert route.call_count == 1
