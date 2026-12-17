"""CharacterProvider: which characters exist and how to get their access tokens.

Tools depend only on the protocol. Local mode uses config + a TokenStore; a future
hosted mode would map the authenticated MCP user to their own characters.
"""

from __future__ import annotations

from pathlib import Path

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Callable, Protocol

from eve_mcp.auth.sso import InvalidGrant, SsoError, TokenSet
from eve_mcp.config import Config

log = logging.getLogger(__name__)

LOGIN_HINT = "ask me to log you in again (or run `eve-mcp login` in a terminal)"
NOT_LOGGED_IN = (
    "Not logged in yet. Ask me to log you in: I will open EVE's login page in your browser "
    "(or run `eve-mcp login` in a terminal)."
)
REFRESH_MARGIN = 60.0


@dataclass(frozen=True)
class Character:
    id: int
    name: str


class NotLoggedIn(Exception):
    def __init__(self, character_name: str, detail: str = ""):
        self.character_name = character_name
        if detail == "no characters configured":
            super().__init__(NOT_LOGGED_IN)
            return
        msg = f"Login expired or missing for {character_name}: {LOGIN_HINT}"
        super().__init__(msg + (f" ({detail})" if detail else ""))


class MissingScope(Exception):
    def __init__(self, character_name: str, scope: str):
        self.scope = scope
        super().__init__(f"{character_name}'s login lacks scope {scope}: {LOGIN_HINT}")


class CharacterNotFound(Exception):
    def __init__(self, name: str, known: list[str]):
        super().__init__(f'Unknown character "{name}". Known characters: {", ".join(known) or "none"}')


class CharacterProvider(Protocol):
    def list_characters(self) -> list[Character]: ...

    def get_character(self, name: str | None) -> Character: ...

    async def get_access_token(self, character_id: int) -> str: ...

    async def granted_scopes(self, character_id: int) -> frozenset[str]: ...

    def invalidate(self, character_id: int) -> None: ...


class SsoLike(Protocol):
    async def refresh(self, refresh_token: str) -> TokenSet: ...

    async def verify(self, access_token: str): ...


class LocalCharacterProvider:
    def __init__(self, cfg: Config, store, sso: SsoLike, clock: Callable[[], float] = time.time):
        self.cfg = cfg
        self.store = store
        self.sso = sso
        self.clock = clock
        self._tokens: dict[int, TokenSet] = {}
        self._scopes: dict[int, frozenset[str]] = {}
        self._locks: dict[int, asyncio.Lock] = {}

    def list_characters(self) -> list[Character]:
        return [Character(c.id, c.name) for c in self.cfg.characters]

    def get_character(self, name: str | None) -> Character:
        chars = self.list_characters()
        if not chars and self._reload_characters():
            chars = self.list_characters()
        if not chars:
            raise NotLoggedIn(name or "your character", "no characters configured")
        if not name:
            name = self.cfg.default_character
            if not name:
                return chars[0]
        if str(name).isdigit():
            for c in chars:
                if c.id == int(name):
                    return c
        for c in chars:
            if c.name.lower() == str(name).strip().lower():
                return c
        if self._reload_characters():
            return self.get_character(name)
        raise CharacterNotFound(str(name), [c.name for c in chars])

    def logout(self, name: str | None) -> Character:
        """Forget a character: delete its stored login and remove it from the config."""
        from eve_mcp.config import save_characters

        ch = self.get_character(name)
        self.store.delete(ch.id)
        self.invalidate(ch.id)
        rest = [c for c in self.cfg.characters if c.id != ch.id]
        default = None
        if self.cfg.default_character and self.cfg.default_character.lower() == ch.name.lower():
            default = rest[0].name if rest else ""
        save_characters(self.cfg, rest, default=default)
        return ch

    def _reload_characters(self) -> bool:
        """Pick up characters added by `login` while the server runs. True if the list changed."""
        from eve_mcp.config import load_config

        path = self.cfg.path
        if path is None or not Path(path).exists():
            return False
        try:
            fresh = load_config(path)
        except Exception:  # noqa: BLE001 - a broken file should not break lookups
            return False
        if not fresh.characters or fresh.characters == self.cfg.characters:
            return False
        self.cfg.characters = fresh.characters
        self.cfg.default_character = self.cfg.default_character or fresh.default_character
        return True

    def invalidate(self, character_id: int) -> None:
        """Forget the cached access token/scopes (after a 401 or a re-login)."""
        self._tokens.pop(character_id, None)
        self._scopes.pop(character_id, None)

    def _name(self, character_id: int) -> str:
        for c in self.cfg.characters:
            if c.id == character_id:
                return c.name
        return str(character_id)

    async def get_access_token(self, character_id: int) -> str:
        lock = self._locks.setdefault(character_id, asyncio.Lock())
        async with lock:
            ts = self._tokens.get(character_id)
            if ts is not None and ts.expires_at - self.clock() > REFRESH_MARGIN:
                return ts.access_token
            name = self._name(character_id)
            refresh = self.store.get_refresh(character_id)
            if not refresh:
                raise NotLoggedIn(name)
            try:
                ts = await self.sso.refresh(refresh)
            except InvalidGrant:
                raise NotLoggedIn(name, "EVE rejected the stored login") from None
            except SsoError as exc:
                raise NotLoggedIn(name, str(exc)) from None
            # Persist rotation before anything else can fail.
            if ts.refresh_token and ts.refresh_token != refresh:
                self.store.set_refresh(character_id, ts.refresh_token)
            try:
                ident = await self.sso.verify(ts.access_token)
            except SsoError as exc:
                raise NotLoggedIn(name, str(exc)) from None
            if ident.character_id != character_id:
                raise NotLoggedIn(name, "token belongs to a different character")
            self._tokens[character_id] = ts
            self._scopes[character_id] = ident.scopes
            return ts.access_token

    async def granted_scopes(self, character_id: int) -> frozenset[str]:
        if character_id not in self._scopes:
            await self.get_access_token(character_id)
        return self._scopes.get(character_id, frozenset())


async def require_scope(provider: CharacterProvider, character: Character, scope: str) -> None:
    if scope in await provider.granted_scopes(character.id):
        return
    # The user may have re-run `login` to grant it: drop the cached token and check once more.
    invalidate = getattr(provider, "invalidate", None)
    if invalidate is not None:
        invalidate(character.id)
        if scope in await provider.granted_scopes(character.id):
            return
    raise MissingScope(character.name, scope)
