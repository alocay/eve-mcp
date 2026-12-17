from datetime import datetime, timezone

import pytest
import respx

from eve_mcp.app import build_app
from eve_mcp.core.names import NameResolver
from eve_mcp.esi.client import EsiClient
from eve_mcp.services import AppSettings, Services

from ..fakes import FakeProvider

BASE = "https://esi.evetech.net"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def esi_mock():
    with respx.mock(base_url=BASE, assert_all_called=False) as router:
        yield router


@pytest.fixture
def provider():
    return FakeProvider()


@pytest.fixture
def settings():
    return AppSettings()


@pytest.fixture
async def services(esi_mock, provider, settings):
    async def ts(cid):
        return await provider.get_access_token(cid)

    esi = EsiClient("ua", "2026-12-01", token_source=ts)
    names = NameResolver(esi, provider, aliases={a.name: a.id for a in settings.structure_aliases.values()})
    svc = Services(esi=esi, provider=provider, names=names, static=None, settings=settings, now=lambda: NOW)
    yield svc
    await esi.aclose()


@pytest.fixture
def app(services):
    return build_app(services)


async def call(app, name: str, **args) -> str:
    result = await app.call_tool(name, args)
    return "\n".join(c.text for c in result.content if getattr(c, "text", None))


def names_route(esi_mock, mapping: dict[int, tuple[str, str]]):
    """Mock /universe/names/ answering from mapping id -> (name, category)."""
    import json

    import httpx

    def handler(request):
        ids = json.loads(request.content)
        return httpx.Response(
            200,
            json=[{"id": i, "name": mapping[i][0], "category": mapping[i][1]} for i in ids if i in mapping],
        )

    return esi_mock.post("/universe/names/").mock(side_effect=handler)
