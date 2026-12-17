"""Read-only access to static game data. SQLite locally; a hosted DB later."""

from __future__ import annotations

from typing import Protocol


class StaticDataRepository(Protocol):
    def type_name(self, type_id: int) -> str | None: ...

    def type_ids_by_name(self, name: str) -> list[int]: ...
