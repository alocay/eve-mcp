import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from eve_mcp.auth.sso import (
    InvalidGrant,
    SsoClient,
    SsoError,
    authorize_url,
    make_pkce,
)
from eve_mcp.config import CALLBACK_URL, SCOPES

from .jwt_helpers import jwks, mint

TOKEN_URL = "https://login.eveonline.com/v2/oauth/token"
JWKS_URL = "https://login.eveonline.com/oauth/jwks"


def test_pkce_challenge_is_s256_of_verifier():
    verifier, challenge = make_pkce()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected


def test_authorize_url_contains_all_params():
    url = authorize_url("client-abc", SCOPES, "st8", "chal")
    u = urlparse(url)
    assert f"{u.scheme}://{u.netloc}{u.path}" == "https://login.eveonline.com/v2/oauth/authorize"
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    assert q["response_type"] == "code"
    assert q["client_id"] == "client-abc"
    assert q["redirect_uri"] == CALLBACK_URL
    assert q["scope"] == " ".join(SCOPES)
    assert q["state"] == "st8"
    assert q["code_challenge"] == "chal"
    assert q["code_challenge_method"] == "S256"


@pytest.fixture
async def sso():
    async with httpx.AsyncClient() as http:
        yield SsoClient("client-abc", http, "ua")


@respx.mock
async def test_exchange_posts_verifier_no_secret(sso):
    route = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "a", "refresh_token": "r", "expires_in": 1199})
    )
    ts = await sso.exchange_code("thecode", "ver")
    body = parse_qs(route.calls.last.request.content.decode())
    assert body["grant_type"] == ["authorization_code"]
    assert body["code"] == ["thecode"]
    assert body["code_verifier"] == ["ver"]
    assert body["client_id"] == ["client-abc"]
    assert "client_secret" not in body
    assert "Authorization" not in route.calls.last.request.headers
    assert ts.access_token == "a" and ts.refresh_token == "r"


@respx.mock
async def test_refresh_returns_rotated_token(sso):
    route = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "a2", "refresh_token": "r2", "expires_in": 1199})
    )
    ts = await sso.refresh("r1")
    body = parse_qs(route.calls.last.request.content.decode())
    assert body["grant_type"] == ["refresh_token"] and body["refresh_token"] == ["r1"]
    assert ts.refresh_token == "r2"


@respx.mock
async def test_refresh_keeps_old_token_if_not_rotated(sso):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "a2", "expires_in": 1199}))
    assert (await sso.refresh("r1")).refresh_token == "r1"


@respx.mock
async def test_refresh_invalid_grant_raises(sso):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    with pytest.raises(InvalidGrant):
        await sso.refresh("bad")


@respx.mock
async def test_token_error_message_has_no_secrets(sso):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(500, text="oops"))
    with pytest.raises(SsoError) as e:
        await sso.refresh("SECRETREFRESH")
    assert "SECRETREFRESH" not in str(e.value)


@respx.mock
async def test_verify_ok(sso):
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks()))
    ident = await sso.verify(mint(scopes=("a.v1", "b.v1")))
    assert ident.character_id == 2112000001
    assert ident.name == "Dexter Roark"
    assert ident.scopes == frozenset({"a.v1", "b.v1"})


@respx.mock
async def test_verify_scp_string_or_list(sso):
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks()))
    assert (await sso.verify(mint(scopes=("only.v1",)))).scopes == frozenset({"only.v1"})


@respx.mock
async def test_verify_jwks_cached(sso):
    route = respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks()))
    await sso.verify(mint())
    await sso.verify(mint())
    assert route.call_count == 1


@respx.mock
async def test_verify_expired(sso):
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks()))
    with pytest.raises(SsoError):
        await sso.verify(mint(exp_in=-600))


@respx.mock
async def test_verify_wrong_audience(sso):
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks()))
    with pytest.raises(SsoError):
        await sso.verify(mint(aud=["other-client", "EVE Online"]))
    with pytest.raises(SsoError):
        await sso.verify(mint(aud=["client-abc"]))


@respx.mock
async def test_verify_bad_issuer(sso):
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks()))
    with pytest.raises(SsoError):
        await sso.verify(mint(iss="https://evil.example"))


@respx.mock
async def test_verify_accepts_bare_issuer(sso):
    respx.get(JWKS_URL).mock(return_value=httpx.Response(200, json=jwks()))
    assert (await sso.verify(mint(iss="login.eveonline.com"))).character_id == 2112000001
