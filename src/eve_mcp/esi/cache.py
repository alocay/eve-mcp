"""Response cache. In-memory LRU now; interface lets a hosted mode use a shared cache."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Hashable, Protocol


@dataclass
class CachedEntry:
    body: Any
    etag: str | None
    expires_at: float  # wall-clock epoch seconds
    pages: int = 1


class ResponseCache(Protocol):
    def get(self, key: Hashable) -> CachedEntry | None: ...

    def set(self, key: Hashable, entry: CachedEntry) -> None: ...


class MemoryCache:
    def __init__(self, max_entries: int = 2048):
        self.max_entries = max_entries
        self._data: OrderedDict[Hashable, CachedEntry] = OrderedDict()

    def get(self, key: Hashable) -> CachedEntry | None:
        entry = self._data.get(key)
        if entry is not None:
            self._data.move_to_end(key)
        return entry

    def set(self, key: Hashable, entry: CachedEntry) -> None:
        self._data[key] = entry
        self._data.move_to_end(key)
        while len(self._data) > self.max_entries:
            self._data.popitem(last=False)
