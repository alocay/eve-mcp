"""Read-only access to static game data. SQLite locally; a hosted DB later."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SystemInfo:
    system_id: int
    name: str
    constellation_id: int
    region_id: int
    security: float


class StaticDataRepository(Protocol):
    def system(self, system_id: int) -> SystemInfo | None: ...

    def station_system(self, station_id: int) -> int | None: ...

    def type_name(self, type_id: int) -> str | None: ...

    def type_ids_by_name(self, name: str) -> list[int]: ...
