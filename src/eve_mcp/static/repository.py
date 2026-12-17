"""Read-only access to static game data (from CCP's SDE). SQLite locally; a hosted DB later.

Services depend only on this protocol, never on a concrete database.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Protocol


@dataclass(frozen=True)
class SdeMeta:
    build_number: int
    release: str
    imported_at: str = ""


@dataclass(frozen=True)
class TypeInfo:
    type_id: int
    name: str
    group_id: int
    group_name: str
    category_id: int
    category_name: str
    market_group_id: int | None
    volume: float | None
    packaged_volume: float | None
    portion_size: int
    published: bool


@dataclass
class Activity:
    time: int
    materials: list[tuple[int, int]] = field(default_factory=list)
    products: list[tuple[int, int, float | None]] = field(default_factory=list)
    skills: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class BlueprintInfo:
    blueprint_type_id: int
    max_production_limit: int | None
    activities: dict[str, Activity]


@dataclass(frozen=True)
class SystemInfo:
    system_id: int
    name: str
    constellation_id: int
    region_id: int
    security: float


@dataclass(frozen=True)
class PlanetInfo:
    planet_id: int
    system_id: int
    type_id: int
    celestial_index: int | None
    name: str


@dataclass
class Schematic:
    schematic_id: int
    name: str
    cycle_time: int
    inputs: list[tuple[int, int]]
    output: tuple[int, int] | None


class StaticDataRepository(Protocol):
    def meta(self) -> SdeMeta | None: ...

    def type_name(self, type_id: int) -> str | None: ...

    def type_ids_by_name(self, name: str) -> list[int]: ...

    def search_types(self, fragment: str, limit: int = 10) -> list[tuple[int, str]]: ...

    def get_type(self, type_id: int) -> TypeInfo | None: ...

    def type_ids_in(self, category: str | None = None, group: str | None = None) -> set[int]: ...

    def volumes(self, type_ids: Iterable[int]) -> dict[int, float]: ...

    def get_blueprint(self, type_id: int) -> BlueprintInfo | None: ...

    def reprocessing(self, type_id: int) -> list[tuple[int, int]]: ...

    def system(self, system_id: int) -> SystemInfo | None: ...

    def station_system(self, station_id: int) -> int | None: ...

    def station_owner(self, station_id: int) -> int | None: ...

    def corporation_faction(self, corporation_id: int) -> int | None: ...

    def planet(self, planet_id: int) -> PlanetInfo | None: ...

    def schematic(self, schematic_id: int) -> Schematic | None: ...

    def location_name(self, location_id: int) -> str | None: ...
