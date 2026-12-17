import httpx
import pytest
import respx

from eve_mcp.esi.client import EsiClient
from eve_mcp.esi.errors import EsiForbidden, EsiUnavailable

BASE = "https://esi.evetech.net"


class Env:
    def __init__(self):
        self.t = 1000.0
        self.sleeps: list[float] = []

    def clock(self):
        return self.t

    async def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


@pytest.fixture
async def env_client():
    env = Env()
    c = EsiClient("ua", "2026-12-01", clock=env.clock, wall_clock=env.clock, sleep=env.sleep)
    yield env, c
    await c.aclose()


@respx.mock
async def test_error_limit_low_sleeps_until_reset(env_client):
    env, c = env_client
    respx.get(f"{BASE}/a/").mock(
        return_value=httpx.Response(200, json=1, headers={"X-ESI-Error-Limit-Remain": "5", "X-ESI-Error-Limit-Reset": "30"})
    )
    respx.get(f"{BASE}/b/").mock(return_value=httpx.Response(200, json=2))
    await c.get("/a/")
    assert env.sleeps == []
    assert c.limit_state.error_remain == 5
    await c.get("/b/")
    assert env.sleeps == [30]


@respx.mock
async def test_error_limit_healthy_no_sleep(env_client):
    env, c = env_client
    respx.get(f"{BASE}/a/").mock(
        return_value=httpx.Response(200, json=1, headers={"X-ESI-Error-Limit-Remain": "90", "X-ESI-Error-Limit-Reset": "30"})
    )
    await c.get("/a/")
    await c.get("/a/")
    assert env.sleeps == []


@respx.mock
async def test_429_honours_retry_after(env_client):
    env, c = env_client
    route = respx.get(f"{BASE}/a/").mock(
        side_effect=[httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json="ok")]
    )
    assert await c.get("/a/") == "ok"
    assert env.sleeps == [7]
    assert route.call_count == 2


@respx.mock
async def test_429_gives_up_after_3_retries(env_client):
    env, c = env_client
    respx.get(f"{BASE}/a/").mock(return_value=httpx.Response(429, headers={"Retry-After": "1"}))
    with pytest.raises(Exception) as e:
        await c.get("/a/")
    assert "429" in str(e.value)
    assert env.sleeps == [1, 1, 1]


@respx.mock
async def test_420_waits_reset_then_retries(env_client):
    env, c = env_client
    route = respx.get(f"{BASE}/a/").mock(
        side_effect=[
            httpx.Response(420, headers={"X-ESI-Error-Limit-Remain": "0", "X-ESI-Error-Limit-Reset": "12"}),
            httpx.Response(200, json="ok"),
        ]
    )
    assert await c.get("/a/") == "ok"
    assert 12 in env.sleeps
    assert route.call_count == 2


@respx.mock
async def test_5xx_retries_then_raises(env_client):
    env, c = env_client
    route = respx.get(f"{BASE}/a/").mock(return_value=httpx.Response(502))
    with pytest.raises(EsiUnavailable):
        await c.get("/a/")
    assert route.call_count == 3
    assert env.sleeps == [1, 3]


@respx.mock
async def test_520_retried(env_client):
    env, c = env_client
    respx.get(f"{BASE}/a/").mock(side_effect=[httpx.Response(520), httpx.Response(200, json=1)])
    assert await c.get("/a/") == 1


@respx.mock
async def test_rate_group_low_remaining_slows(env_client):
    env, c = env_client
    hdr = {"X-Ratelimit-Group": "market-order", "X-Ratelimit-Limit": "150/15m", "X-Ratelimit-Remaining": "8"}
    respx.get(f"{BASE}/a/").mock(return_value=httpx.Response(200, json=1, headers=hdr))
    await c.get("/a/")
    assert c.limit_state.rate_groups["market-order"].remaining == 8
    await c.get("/a/")  # not cached (no Expires) -> same group, low remaining
    assert env.sleeps == [2]


@respx.mock
async def test_403_not_retried(env_client):
    env, c = env_client
    route = respx.get(f"{BASE}/a/").mock(return_value=httpx.Response(403, json={"error": "forbidden"}))
    with pytest.raises(EsiForbidden):
        await c.get("/a/")
    assert route.call_count == 1
    assert env.sleeps == []
