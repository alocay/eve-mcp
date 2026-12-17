"""Service container handed to tools. Built by a transport; tools never build their own."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from eve_mcp.auth.provider import CharacterProvider
from eve_mcp.config import StructureAlias
from eve_mcp.core.names import NameResolver
from eve_mcp.esi.client import EsiClient

DEFAULT_REGION = "The Forge"
DEFAULT_STATION = "Jita IV - Moon 4 - Caldari Navy Assembly Plant"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class AppSettings:
    default_region: str = DEFAULT_REGION
    default_station: str = DEFAULT_STATION
    structure_aliases: dict[str, StructureAlias] = field(default_factory=dict)  # lower(name) -> alias

    def alias_for_id(self, structure_id: int) -> StructureAlias | None:
        for a in self.structure_aliases.values():
            if a.id == structure_id:
                return a
        return None


@dataclass
class Services:
    esi: EsiClient
    provider: CharacterProvider
    names: NameResolver
    static: object | None  # StaticDataRepository
    settings: AppSettings = field(default_factory=AppSettings)
    now: Callable[[], datetime] = _utcnow
    sde_notice: str | None = None
    data_dir: Path | None = None
    token_storage: str | None = None
    login: object | None = None  # LoginManager (local transports only)
    sde_state: object | None = None  # static.autoinstall.SdeState
