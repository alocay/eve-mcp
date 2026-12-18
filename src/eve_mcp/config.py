"""Configuration: config.toml in the data folder (see eve_mcp.paths) plus environment overrides."""

from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from eve_mcp import __version__

CALLBACK_URL = "http://localhost:8765/callback"

# The shared EVE application owned by the project. PKCE public client: the ID is public by design and there is
# no client secret. Replace the placeholder with the registered app's client ID before release.
PLACEHOLDER_CLIENT_ID = "REPLACE_WITH_SHARED_APP_CLIENT_ID"
DEFAULT_CLIENT_ID = "6ef5cb9b373a411598fcb27cb50e3989"
# ESI asks for a way to reach the application's developer.
DEFAULT_CONTACT = "https://github.com/alocay/eve-mcp"
DEFAULT_COMPATIBILITY_DATE = "2026-12-01"

SCOPES: tuple[str, ...] = (
    "esi-assets.read_assets.v1",
    "esi-wallet.read_character_wallet.v1",
    "esi-markets.read_character_orders.v1",
    "esi-industry.read_character_jobs.v1",
    "esi-characters.read_blueprints.v1",
    "esi-markets.structure_markets.v1",
    "esi-universe.read_structures.v1",
    "esi-fittings.read_fittings.v1",
    "esi-skills.read_skills.v1",
    "esi-skills.read_skillqueue.v1",
    "esi-characters.read_standings.v1",
    "esi-contracts.read_character_contracts.v1",
    "esi-industry.read_character_mining.v1",
    "esi-planets.manage_planets.v1",
    "esi-characters.read_loyalty.v1",
    "esi-location.read_location.v1",
    "esi-search.search_structures.v1",
)


class ConfigError(Exception):
    """Configuration is missing something required."""


@dataclass(frozen=True)
class CharacterEntry:
    id: int
    name: str


@dataclass(frozen=True)
class StructureAlias:
    name: str
    id: int
    broker_fee: float | None = None


@dataclass
class Config:
    client_id: str | None = None
    user_agent_contact: str | None = None
    default_character: str | None = None
    compatibility_date: str = DEFAULT_COMPATIBILITY_DATE
    characters: list[CharacterEntry] = field(default_factory=list)
    structures: list[StructureAlias] = field(default_factory=list)
    home: Path = field(default_factory=lambda: home_dir())
    path: Path = field(default_factory=lambda: home_dir() / "config.toml")

    def effective_client_id(self) -> str:
        """Env/config override, else the shared app's built-in client ID (looked up at call time)."""
        return self.client_id or DEFAULT_CLIENT_ID

    def client_id_is_placeholder(self) -> bool:
        return self.effective_client_id() == PLACEHOLDER_CLIENT_ID

    def user_agent(self) -> str:
        parts = [self.user_agent_contact or f"+{DEFAULT_CONTACT}"]
        if self.default_character:
            parts.append(f"character:{self.default_character}")
        major_minor = ".".join(__version__.split(".")[:2])
        return f"eve-online-mcp/{major_minor} ({'; '.join(parts)})"



_migrated = False


def home_dir() -> Path:
    """The data folder for this OS (see eve_mcp.paths); moves an older install there once per process."""
    global _migrated
    from eve_mcp.paths import data_dir, legacy_dirs, migrate_legacy

    target = data_dir()
    if not _migrated and not os.environ.get("EVE_MCP_HOME"):
        _migrated = True
        try:
            migrate_legacy(target, legacy_dirs())
        except OSError as exc:  # never block startup on a migration problem
            logging.getLogger(__name__).warning("Could not migrate old eve-mcp data: %s", exc)
    return target


def config_path() -> Path:
    env = os.environ.get("EVE_MCP_CONFIG")
    return Path(env) if env else home_dir() / "config.toml"


def load_config(path: Path | None = None) -> Config:
    path = Path(path) if path else config_path()
    data: dict = {}
    if path.exists():
        with path.open("rb") as f:
            data = tomllib.load(f)
    chars = [CharacterEntry(int(c["id"]), str(c["name"])) for c in data.get("characters", [])]
    structs = [
        StructureAlias(name, int(v["id"]), float(v["broker_fee"]) if "broker_fee" in v else None)
        for name, v in data.get("structures", {}).items()
    ]
    return Config(
        client_id=os.environ.get("EVE_MCP_CLIENT_ID") or data.get("client_id"),
        user_agent_contact=os.environ.get("EVE_MCP_CONTACT") or data.get("user_agent_contact"),
        default_character=data.get("default_character"),
        compatibility_date=data.get("compatibility_date", DEFAULT_COMPATIBILITY_DATE),
        characters=chars,
        structures=structs,
        home=home_dir(),
        path=path,
    )


def _toml_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def save_characters(cfg: Config, chars: list[CharacterEntry], default: str | None = None) -> None:
    """Rewrite only the [[characters]] blocks (and optionally default_character), keeping other text."""
    path = cfg.path
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    kept: list[str] = []
    in_chars = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[[characters]]"):
            in_chars = True
            continue
        if in_chars and stripped.startswith("["):
            in_chars = False
        if in_chars:
            continue
        if default is not None and stripped.startswith("default_character"):
            continue
        kept.append(line)
    # top-level keys must stay before the first table header
    first_table = next((i for i, l in enumerate(kept) if l.strip().startswith("[")), len(kept))
    head, tail = kept[:first_table], kept[first_table:]
    if default is not None:
        head.append(f"default_character = {_toml_str(default)}")
    while head and not head[-1].strip():
        head.pop()
    block: list[str] = []
    for c in chars:
        block += ["", "[[characters]]", f"id = {c.id}", f"name = {_toml_str(c.name)}"]
    out = head + block + ([""] + tail if tail else [])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out).strip("\n") + "\n", encoding="utf-8")
    cfg.characters = list(chars)
    if default is not None:
        cfg.default_character = default
