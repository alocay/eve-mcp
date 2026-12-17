"""Name <-> ID resolution, batched, with structure handling and "did you mean" suggestions."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable, Sequence

from eve_mcp.auth.provider import Character, CharacterProvider, MissingScope, NotLoggedIn
from eve_mcp.esi.client import EsiClient
from eve_mcp.esi.errors import EsiError, EsiForbidden, EsiNotFound

log = logging.getLogger(__name__)

STRUCTURE_MIN_ID = 1_000_000_000_000
NAMES_CHUNK = 1000
SEARCH_SCOPE = "esi-search.search_structures.v1"
STRUCTURE_SCOPE = "esi-universe.read_structures.v1"
MAX_SUGGESTIONS = 5

# Common trade-hub nicknames -> NPC station IDs.
HUB_ALIASES = {
    "jita 4-4": 60003760,
    "amarr 8": 60008494,
    "dodixie": 60011866,
    "rens": 60004588,
    "hek": 60005686,
}

# /universe/ids/ response keys per search category
_IDS_KEYS = {
    "inventory_type": "inventory_types",
    "solar_system": "systems",
    "region": "regions",
    "station": "stations",
    "corporation": "corporations",
    "character": "characters",
    "alliance": "alliances",
    "faction": "factions",
    "constellation": "constellations",
}


@dataclass(frozen=True)
class Named:
    id: int
    name: str
    category: str = ""

    def __str__(self) -> str:
        if self.name.startswith(("Unknown (", "Structure ")) and str(self.id) in self.name:
            return self.name
        return f"{self.name} ({self.id})"


class UnknownName(Exception):
    def __init__(self, name: str, suggestions: Sequence[Named] = ()):
        self.name = name
        self.suggestions = list(suggestions)
        if self.suggestions:
            msg = f'No exact match for "{name}": did you mean: ' + ", ".join(map(str, self.suggestions))
        else:
            msg = f'No match for "{name}". Check the spelling or use the exact in-game name.'
        super().__init__(msg)


class AmbiguousName(UnknownName):
    pass


class NameResolver:
    def __init__(
        self,
        esi: EsiClient,
        provider: CharacterProvider,
        static=None,
        aliases: dict[str, int] | None = None,
    ):
        self.esi = esi
        self.provider = provider
        self.static = static
        self.aliases = dict(HUB_ALIASES)
        self.aliases.update({k.lower(): v for k, v in (aliases or {}).items()})
        self._cache: dict[int, Named] = {}
        self._no_access: set[tuple[int, int]] = set()  # (character_id, structure_id) answered 403/404

    # ------------------------------------------------------------------ ids -> names

    async def names(self, ids: Iterable[int], character: Character | None = None) -> dict[int, Named]:
        wanted = {int(i) for i in ids if i is not None}
        out: dict[int, Named] = {}
        missing = []
        for i in wanted:
            if i in self._cache:
                out[i] = self._cache[i]
            elif i >= STRUCTURE_MIN_ID:
                out[i] = await self._structure(i, character)
            else:
                missing.append(i)
        if missing:
            await self._fill(missing, character)
            out.update({i: self._cache[i] for i in missing})
        return out

    async def name(self, id_: int, character: Character | None = None) -> Named:
        return (await self.names([id_], character))[int(id_)]

    async def _fill(self, ids: list[int], character: Character | None) -> None:
        rest: list[int] = []
        for i in ids:
            if self.static is not None and i < STRUCTURE_MIN_ID:
                nm = self.static.type_name(i)
                if nm:
                    self._cache[i] = Named(i, nm, "inventory_type")
                    continue
                loc = getattr(self.static, "location_name", None)
                nm = loc(i) if loc else None
                if nm:
                    self._cache[i] = Named(i, nm, "location")
                    continue
            rest.append(i)
        for start in range(0, len(rest), NAMES_CHUNK):
            await self._names_chunk(rest[start : start + NAMES_CHUNK])
        for i in rest:
            if i not in self._cache:
                self._cache[i] = await self._fallback(i)

    async def _names_chunk(self, chunk: list[int]) -> None:
        if not chunk:
            return
        try:
            rows = await self.esi.post_lookup("/universe/names/", sorted(chunk))
        except EsiNotFound:
            if len(chunk) == 1:
                return  # left for _fallback
            mid = len(chunk) // 2
            await self._names_chunk(chunk[:mid])
            await self._names_chunk(chunk[mid:])
            return
        for r in rows:
            self._cache[int(r["id"])] = Named(int(r["id"]), r["name"], r.get("category", ""))

    async def _fallback(self, i: int) -> Named:
        # ESI has no planet/static routes any more; planets resolve via static data (SDE).
        return Named(i, f"Unknown ({i})", "unknown")

    async def _structure(self, sid: int, character: Character | None) -> Named:
        no_access = Named(sid, f"Structure {sid} (no access)", "structure")
        if character is None or (character.id, sid) in self._no_access:
            return no_access
        try:
            body = await self.esi.get(f"/universe/structures/{sid}/", character_id=character.id)
        except (EsiForbidden, EsiNotFound):
            self._no_access.add((character.id, sid))  # definitive for this character
            return no_access
        except (EsiError, NotLoggedIn, MissingScope):
            return no_access  # transient or fixable: don't remember it
        named = Named(sid, body.get("name", f"Structure {sid}"), "structure")
        self._cache[sid] = named
        return named

    # ------------------------------------------------------------------ names -> ids

    async def resolve(self, name, categories: Sequence[str], character: Character | None = None) -> Named:
        text = str(name).strip()
        if text.isdigit():
            return await self.name(int(text), character)
        low = text.lower()
        if low in self.aliases and ("structure" in categories or "station" in categories):
            return await self.name(self.aliases[low], character)
        hit = await self._ids_lookup(text, categories)
        if hit:
            return hit
        suggestions = await self._search(text, categories, character)
        if len(suggestions) == 1:
            return suggestions[0]
        exact = [s for s in suggestions if s.name.lower() == low]
        if len(exact) == 1:
            return exact[0]
        if suggestions:
            raise AmbiguousName(text, suggestions)
        raise UnknownName(text)

    async def resolve_many(self, names: Iterable, categories: Sequence[str], character=None) -> dict[str, Named]:
        return {str(n): await self.resolve(n, categories, character) for n in names}

    async def _ids_lookup(self, text: str, categories: Sequence[str]) -> Named | None:
        keys = {_IDS_KEYS[c]: c for c in categories if c in _IDS_KEYS}
        if not keys:
            return None
        if self.static is not None and "inventory_type" in categories:
            ids = self.static.type_ids_by_name(text)
            if len(ids) == 1:
                return Named(ids[0], self.static.type_name(ids[0]) or text, "inventory_type")
        variants = []
        for v in (text, text.title(), text.capitalize(), text.upper()):
            if v not in variants:
                variants.append(v)
        for v in variants:
            body = await self.esi.post_lookup("/universe/ids/", [v])
            for key, cat in keys.items():
                for row in body.get(key, []) or []:
                    if row["name"].lower() == text.lower():
                        n = Named(int(row["id"]), row["name"], cat)
                        self._cache.setdefault(n.id, n)
                        return n
        return None

    async def _search(self, text: str, categories: Sequence[str], character: Character | None) -> list[Named]:
        if character is None:
            return []
        try:
            if SEARCH_SCOPE not in await self.provider.granted_scopes(character.id):
                return []
            body = await self.esi.get(
                f"/characters/{character.id}/search/",
                {"categories": ",".join(categories), "search": text, "strict": "false"},
                character_id=character.id,
            )
        except (EsiError, NotLoggedIn):
            return []
        ids: list[int] = []
        for cat in categories:
            ids.extend(body.get(cat, []) or [])
        if not ids:
            return []
        named = await self.names(ids[:50], character)
        low = text.lower()
        ranked = sorted(
            named.values(),
            key=lambda n: (n.name.lower() != low, not n.name.lower().startswith(low), len(n.name), n.name),
        )
        return ranked[:MAX_SUGGESTIONS]
