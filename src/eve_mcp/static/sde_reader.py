"""Parse CCP SDE JSONL tables into normalized rows for the schema in schema.sql.

Pure Python, no database code: reused by any StaticDataWriter (SQLite now, Postgres later).
"""

from __future__ import annotations

import gzip
import io
import json
from typing import IO, Any, Iterator

# SDE table name -> handled by _ROWS below
TABLES: tuple[str, ...] = (
    "categories",
    "groups",
    "marketGroups",
    "types",
    "typeMaterials",
    "blueprints",
    "mapRegions",
    "mapConstellations",
    "mapSolarSystems",
    "npcStations",
    "mapPlanets",
    "planetSchematics",
    "npcCorporations",
)


def _en(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, str):
        return v
    return v.get("en")


def _categories(r):
    name = _en(r.get("name"))
    if name:
        yield "categories", (r["categoryID"], name, name.lower())


def _groups(r):
    name = _en(r.get("name"))
    if name:
        yield "groups", (r["groupID"], name, name.lower(), r["categoryID"])


def _market_groups(r):
    name = _en(r.get("name"))
    if name:
        yield "market_groups", (r["marketGroupID"], name, r.get("parentGroupID"))


def _types(r):
    name = _en(r.get("name"))
    if name:
        yield "types", (
            r["typeID"], name, name.lower(), r["groupID"], r.get("marketGroupID"), r.get("volume"),
            r.get("packagedVolume"), r.get("portionSize", 1) or 1, 1 if r.get("published") else 0,
        )


def _type_materials(r):
    for m in r.get("materials", []):
        yield "type_materials", (r["typeID"], m["materialTypeID"], m["quantity"])


def _blueprints(r):
    bid = r["blueprintTypeID"]
    yield "blueprint_meta", (bid, r.get("maxProductionLimit"))
    for act, a in (r.get("activities") or {}).items():
        yield "blueprint_activities", (bid, act, a.get("time", 0))
        for m in a.get("materials", []) or []:
            yield "blueprint_materials", (bid, act, m["typeID"], m["quantity"])
        for p in a.get("products", []) or []:
            yield "blueprint_products", (bid, act, p["typeID"], p["quantity"], p.get("probability"))
        for s in a.get("skills", []) or []:
            yield "blueprint_skills", (bid, act, s["typeID"], s["level"])


def _regions(r):
    name = _en(r.get("name"))
    if name:
        yield "regions", (r["regionID"], name)


def _constellations(r):
    name = _en(r.get("name"))
    if name:
        yield "constellations", (r["constellationID"], name, r["regionID"])


def _systems(r):
    name = _en(r.get("name"))
    if name:
        yield "systems", (r["solarSystemID"], name, name.lower(), r["constellationID"], r["regionID"], r.get("securityStatus", 0.0))


def _stations(r):
    yield "npc_stations", (r["stationID"], r["solarSystemID"], r.get("ownerID"))


def _planets(r):
    yield "planets", (r["planetID"], r["solarSystemID"], r["typeID"], r.get("celestialIndex"))


def _schematics(r):
    name = _en(r.get("name"))
    if not name:
        return
    yield "planet_schematics", (r["schematicID"], name, r.get("cycleTime", 0))
    for t in r.get("types", []) or []:
        yield "planet_schematic_types", (r["schematicID"], t["typeID"], t["quantity"], 1 if t.get("isInput") else 0)


def _corporations(r):
    yield "npc_corporations", (r["corporationID"], r.get("factionID"))


_ROWS = {
    "categories": _categories,
    "groups": _groups,
    "marketGroups": _market_groups,
    "types": _types,
    "typeMaterials": _type_materials,
    "blueprints": _blueprints,
    "mapRegions": _regions,
    "mapConstellations": _constellations,
    "mapSolarSystems": _systems,
    "npcStations": _stations,
    "mapPlanets": _planets,
    "planetSchematics": _schematics,
    "npcCorporations": _corporations,
}


def _maybe_gunzip(f: IO[bytes]) -> IO[bytes]:
    buffered = f if isinstance(f, io.BufferedReader) else io.BufferedReader(f)  # type: ignore[arg-type]
    if buffered.peek(2)[:2] == b"\x1f\x8b":
        return gzip.GzipFile(fileobj=buffered)  # type: ignore[return-value]
    return buffered


def read_table(name: str, f: IO[bytes]) -> Iterator[tuple[str, tuple]]:
    handler = _ROWS[name]
    for line in _maybe_gunzip(f):
        line = line.strip()
        if line:
            yield from handler(json.loads(line))
