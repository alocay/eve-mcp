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
from eve_mcp.esi.errors import EsiError, EsiUnavailable, error_for
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

TokenSource = Callable[[int], Awaitable[str]]

_LOOKUP_POSTS = (
    re.compile(r"^/universe/names/$"),
    re.compile(r"^/universe/ids/$"),
    re.compile(r"^/characters/\d+/assets/names/$"),
    re.compile(r"^/route/\d+/\d+/?$"),  # route calculation: POST with preferences, changes nothing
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


def _max_age(value: str | None) -> float | None:
    if not value:
        return None
    m = re.search(r"max-age=(\d+)", value)
    return float(m.group(1)) if m else None


def _error_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        if isinstance(body, dict) and "error" in body:
            return str(body["error"])
    except (ValueError, json.JSONDecodeError):
        pass
    return resp.reason_phrase or "error"


ERROR_LIMIT_THRESHOLD = 20
RATE_GROUP_LOW = 10
RATE_GROUP_PAUSE = 2.0
MAX_429_RETRIES = 3
SERVER_RETRY_BACKOFF = (1.0, 3.0)


@dataclass
class RateGroup:
    limit: str
    remaining: int


@dataclass
class LimitState:
    error_remain: int | None = None
    error_reset_at: float | None = None
    rate_groups: dict[str, RateGroup] = field(default_factory=dict)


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
        invalidate_token: Callable[[int], None] | None = None,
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
        self.invalidate_token = invalidate_token
        self.limit_state = LimitState()
        self._last_group_for_path: dict[str, str] = {}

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
        if expires is None:
            age = _max_age(resp.headers.get("Cache-Control"))
            expires = now + age if age else None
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
        tries_429 = 0
        tries_5xx = 0
        tried_420 = False
        tried_401 = False
        while True:
            await self._respect_limits(path)
            headers = dict(self.headers)
            if extra_headers:
                headers.update(extra_headers)
            if character_id is not None:
                if self.token_source is None:
                    raise EsiError(401, "no token source configured", path)
                headers["Authorization"] = f"Bearer {await self.token_source(character_id)}"
            try:
                resp = await self.http.request(
                    method, self.base_url + path, params=params or None, json=json_body, headers=headers
                )
            except httpx.TransportError as exc:
                if tries_5xx < len(SERVER_RETRY_BACKOFF):
                    await self.sleep(SERVER_RETRY_BACKOFF[tries_5xx])
                    tries_5xx += 1
                    continue
                raise EsiUnavailable(0, f"network error reaching ESI ({type(exc).__name__}); try again shortly", path) from None
            self._record_limits(path, resp)
            status = resp.status_code
            if status == 401 and character_id is not None and not tried_401 and self.invalidate_token:
                tried_401 = True
                self.invalidate_token(character_id)
                continue
            if status == 429 and tries_429 < MAX_429_RETRIES:
                tries_429 += 1
                wait = _float(resp.headers.get("Retry-After"), 10.0)
                log.warning("ESI 429 on %s; waiting %.0fs", path, wait)
                await self.sleep(wait)
                continue
            if status == 420 and not tried_420:
                tried_420 = True
                wait = _float(resp.headers.get("X-ESI-Error-Limit-Reset"), 60.0)
                log.warning("ESI error limit hit (420); waiting %.0fs", wait)
                await self.sleep(wait)
                continue
            if (status >= 500 or status == 520) and tries_5xx < len(SERVER_RETRY_BACKOFF):
                await self.sleep(SERVER_RETRY_BACKOFF[tries_5xx])
                tries_5xx += 1
                continue
            if status >= 400:
                raise error_for(status, _error_message(resp), path)
            return resp

    async def _respect_limits(self, path: str) -> None:
        st = self.limit_state
        now = self.clock()
        if (
            st.error_remain is not None
            and st.error_remain < ERROR_LIMIT_THRESHOLD
            and st.error_reset_at is not None
            and st.error_reset_at > now
        ):
            wait = st.error_reset_at - now
            log.warning("ESI error budget low (%d left); pausing %.0fs", st.error_remain, wait)
            await self.sleep(wait)
            st.error_remain = None
            st.error_reset_at = None
        group = self._last_group_for_path.get(path)
        if group:
            g = st.rate_groups.get(group)
            if g is not None and g.remaining <= RATE_GROUP_LOW:
                log.info("ESI rate group %s low (%d left); slowing down", group, g.remaining)
                await self.sleep(RATE_GROUP_PAUSE)

    def _record_limits(self, path: str, resp: httpx.Response) -> None:
        h = resp.headers
        st = self.limit_state
        if "X-ESI-Error-Limit-Remain" in h:
            st.error_remain = int(_float(h.get("X-ESI-Error-Limit-Remain"), 100))
            st.error_reset_at = self.clock() + _float(h.get("X-ESI-Error-Limit-Reset"), 60.0)
        group = h.get("X-Ratelimit-Group")
        if group:
            self._last_group_for_path[path] = group
            remaining = h.get("X-Ratelimit-Remaining")
            if remaining is not None:
                st.rate_groups[group] = RateGroup(h.get("X-Ratelimit-Limit", ""), int(_float(remaining, 0)))


def _float(value: str | None, default: float) -> float:
    try:
        return float(value) if value is not None else default
    except ValueError:
        return default
