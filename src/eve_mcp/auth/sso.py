"""EVE SSO v2: authorization code + PKCE (no client secret), refresh, JWT verification."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable
from urllib.parse import urlencode

import httpx
import jwt

from eve_mcp.config import CALLBACK_URL

AUTHORIZE_URL = "https://login.eveonline.com/v2/oauth/authorize"
TOKEN_URL = "https://login.eveonline.com/v2/oauth/token"
JWKS_URL = "https://login.eveonline.com/oauth/jwks"
ISSUERS = {"https://login.eveonline.com", "login.eveonline.com"}


class SsoError(Exception):
    """SSO failure. Messages never contain tokens."""


class InvalidGrant(SsoError):
    """Refresh token revoked/expired: the user must log in again."""


@dataclass
class TokenSet:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_at: float = 0.0

    def __str__(self) -> str:
        return f"TokenSet(expires_at={self.expires_at})"


@dataclass(frozen=True)
class CharacterIdentity:
    character_id: int
    name: str
    scopes: frozenset[str]


def make_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)[:64]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def authorize_url(client_id: str, scopes: Iterable[str], state: str, challenge: str) -> str:
    q = {
        "response_type": "code",
        "redirect_uri": CALLBACK_URL,
        "client_id": client_id,
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTHORIZE_URL}?{urlencode(q)}"


class SsoClient:
    def __init__(
        self,
        client_id: str,
        http: httpx.AsyncClient,
        user_agent: str,
        clock: Callable[[], float] = time.time,
    ):
        self.client_id = client_id
        self.http = http
        self.user_agent = user_agent
        self.clock = clock
        self._jwks: dict[str, jwt.PyJWK] | None = None

    async def exchange_code(self, code: str, verifier: str) -> TokenSet:
        return await self._token_request(
            {"grant_type": "authorization_code", "code": code, "client_id": self.client_id, "code_verifier": verifier}
        )

    async def refresh(self, refresh_token: str) -> TokenSet:
        ts = await self._token_request(
            {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": self.client_id}
        )
        if not ts.refresh_token:
            ts.refresh_token = refresh_token
        return ts

    async def _token_request(self, form: dict) -> TokenSet:
        try:
            resp = await self.http.post(
                TOKEN_URL,
                data=form,
                headers={
                    "User-Agent": self.user_agent,
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Host": "login.eveonline.com",
                },
            )
        except httpx.HTTPError as exc:
            raise SsoError(f"Could not reach EVE SSO ({type(exc).__name__})") from None
        if resp.status_code != 200:
            err = ""
            try:
                err = str(resp.json().get("error", ""))
            except ValueError:
                pass
            if resp.status_code in (400, 401) and err == "invalid_grant":
                raise InvalidGrant("EVE SSO rejected the stored login (invalid_grant)")
            raise SsoError(f"EVE SSO token request failed: HTTP {resp.status_code} {err}".strip())
        body = resp.json()
        return TokenSet(
            access_token=body["access_token"],
            refresh_token=body.get("refresh_token", ""),
            expires_at=self.clock() + float(body.get("expires_in", 1199)),
        )

    async def _keys(self, refresh: bool = False) -> dict[str, jwt.PyJWK]:
        if self._jwks is None or refresh:
            try:
                resp = await self.http.get(JWKS_URL, headers={"User-Agent": self.user_agent})
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise SsoError(f"Could not fetch EVE SSO signing keys ({type(exc).__name__})") from None
            keys = {}
            for k in resp.json().get("keys", []):
                if k.get("alg", "RS256") == "RS256" and k.get("kty") == "RSA":
                    keys[k.get("kid", "")] = jwt.PyJWK(k, algorithm="RS256")
            self._jwks = keys
        return self._jwks

    async def verify(self, access_token: str) -> CharacterIdentity:
        try:
            kid = jwt.get_unverified_header(access_token).get("kid", "")
        except jwt.PyJWTError:
            raise SsoError("Access token is not a valid JWT") from None
        keys = await self._keys()
        if kid not in keys:
            keys = await self._keys(refresh=True)
        key = keys.get(kid)
        if key is None:
            raise SsoError("Access token signed with unknown key")
        try:
            claims = jwt.decode(
                access_token,
                key.key,
                algorithms=["RS256"],
                audience=self.client_id,
                options={"require": ["exp", "sub", "iss", "aud"]},
                leeway=5,
            )
        except jwt.PyJWTError as exc:
            raise SsoError(f"Access token rejected: {type(exc).__name__}") from None
        if claims.get("iss") not in ISSUERS:
            raise SsoError("Access token has unexpected issuer")
        aud = claims.get("aud")
        aud_list = aud if isinstance(aud, list) else [aud]
        if "EVE Online" not in aud_list:
            raise SsoError("Access token audience missing 'EVE Online'")
        sub = str(claims.get("sub", ""))
        prefix = "CHARACTER:EVE:"
        if not sub.startswith(prefix):
            raise SsoError("Access token subject is not a character")
        scp = claims.get("scp", [])
        scopes = frozenset([scp] if isinstance(scp, str) else scp)
        return CharacterIdentity(int(sub[len(prefix):]), str(claims.get("name", "")), scopes)
