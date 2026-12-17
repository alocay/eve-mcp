"""Async ESI client: caching (Expires/ETag), pagination (X-Pages), error/rate limits.

Read-only by construction: the only public request methods are `get`, `get_paged`
and `post_lookup`, and `post_lookup` accepts only ESI's pure lookup POST routes.
"""

from __future__ import annotations

import asyncio
import email.utils
import json
import logging
import re
import time
from typing import Any, Awaitable, Callable

import httpx

from eve_mcp.esi.cache import CachedEntry, MemoryCache, ResponseCache
from eve_mcp.esi.errors import EsiError, error_for

log = logging.getLogger(__name__)

TokenSource = Callable[[int], Awaitable[str]]

_LOOKUP_POSTS = (
    re.compile(r"^/universe/names/$"),
    re.compile(r"^/universe/ids/$"),
    re.compile(r"^/characters/\d+/assets/names/$"),
)


def is_allowed_post(path: str) -> bool:
    return any(p.match(path) for p in _LOOKUP_POSTS)


def _parse_expires(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return email.utils.parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError):
        return None


def _error_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        if isinstance(body, dict) and "error" in body:
            return str(body["error"])
    except (ValueError, json.JSONDecodeError):
        pass
    return resp.reason_phrase or "error"


class EsiClient:
    def __init__(
        self,
        user_agent: str,
        compatibility_date: str,
        token_source: TokenSource | None = None,
        cache: ResponseCache | None = None,
        http: httpx.AsyncClient | None = None,
        base_url: str = "https://esi.evetech.net",
        page_concurrency: int = 4,
        clock: Callable[[], float] = time.time,
        wall_clock: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.base_url = base_url.rstrip("/")
        self.token_source = token_source
        self.cache: ResponseCache = cache if cache is not None else MemoryCache()
        self._own_http = http is None
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(30.0))
        self.headers = {
            "User-Agent": user_agent,
            "X-Compatibility-Date": compatibility_date,
            "Accept": "application/json",
        }
        self.page_concurrency = page_concurrency
        self.clock = clock
        self.wall_clock = wall_clock
        self.sleep = sleep

    async def aclose(self) -> None:
        if self._own_http:
            await self.http.aclose()

    # ---------------------------------------------------------------- public API

    async def get(self, path: str, params: dict | None = None, character_id: int | None = None) -> Any:
        entry = await self._get_cached(path, params, character_id, page=None)
        return entry.body

    async def get_paged(self, path: str, params: dict | None = None, character_id: int | None = None) -> list:
        first = await self._get_cached(path, params, character_id, page=1)
        rows = list(first.body or [])
        if first.pages <= 1:
            return rows
        sem = asyncio.Semaphore(self.page_concurrency)

        async def fetch(page: int) -> list:
            async with sem:
                return list((await self._get_cached(path, params, character_id, page=page)).body or [])

        for chunk in await asyncio.gather(*(fetch(p) for p in range(2, first.pages + 1))):
            rows.extend(chunk)
        return rows

    async def post_lookup(self, path: str, body: list, character_id: int | None = None) -> Any:
        if not is_allowed_post(path):
            raise ValueError(f"POST to {path} is not allowed (read-only client)")
        resp = await self._send("POST", path, None, character_id, json_body=body)
        return resp.json()

    # ---------------------------------------------------------------- internals

    def _key(self, path: str, params: dict | None, character_id: int | None, page: int | None):
        items = tuple(sorted((k, str(v)) for k, v in (params or {}).items()))
        return (path, items, character_id, page)

    async def _get_cached(self, path, params, character_id, page) -> CachedEntry:
        key = self._key(path, params, character_id, page)
        cached = self.cache.get(key)
        now = self.wall_clock()
        if cached is not None and cached.expires_at > now:
            return cached
        q = dict(params or {})
        if page is not None and page > 1:
            q["page"] = page
        extra = {"If-None-Match": cached.etag} if cached is not None and cached.etag else None
        resp = await self._send("GET", path, q, character_id, extra_headers=extra)
        expires = _parse_expires(resp.headers.get("Expires"))
        if resp.status_code == 304 and cached is not None:
            cached.expires_at = expires or now
            cached.etag = resp.headers.get("ETag", cached.etag)
            self.cache.set(key, cached)
            return cached
        pages = int(resp.headers.get("X-Pages", "1") or 1)
        entry = CachedEntry(resp.json(), resp.headers.get("ETag"), expires or 0.0, pages)
        if expires or entry.etag:
            self.cache.set(key, entry)
        return entry

    async def _send(
        self,
        method: str,
        path: str,
        params: dict | None,
        character_id: int | None,
        json_body: Any = None,
        extra_headers: dict | None = None,
    ) -> httpx.Response:
        headers = dict(self.headers)
        if extra_headers:
            headers.update(extra_headers)
        if character_id is not None:
            if self.token_source is None:
                raise EsiError(401, "no token source configured", path)
            headers["Authorization"] = f"Bearer {await self.token_source(character_id)}"
        resp = await self.http.request(
            method, self.base_url + path, params=params or None, json=json_body, headers=headers
        )
        if resp.status_code >= 400:
            raise error_for(resp.status_code, _error_message(resp), path)
        return resp
