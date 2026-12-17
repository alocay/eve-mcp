"""SQLite implementation of StaticDataRepository (read-only connection)."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Iterable

from eve_mcp.static.repository import (
    Activity,
    BlueprintInfo,
    PlanetInfo,
    Schematic,
    SdeMeta,
    SystemInfo,
    TypeInfo,
)

_ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV",
          "XVI", "XVII", "XVIII", "XIX", "XX"]


def roman(n: int | None) -> str:
    if n is None:
        return "?"
    return _ROMAN[n] if 0 <= n < len(_ROMAN) else str(n)


class SqliteStaticData:
    def __init__(self, path: Path):
        self.path = Path(path)
        uri = f"file:{self.path.as_posix()}?mode=ro"
        self._con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        self._lock = threading.Lock()

    def close(self) -> None:
        self._con.close()

    def _all(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._con.execute(sql, params).fetchall()

    def _one(self, sql: str, params: tuple = ()) -> tuple | None:
        rows = self._all(sql, params)
        return rows[0] if rows else None

    # ---------------------------------------------------------------- meta / types

    def meta(self) -> SdeMeta | None:
        kv = dict(self._all("SELECT key, value FROM meta"))
        if "build_number" not in kv:
            return None
        return SdeMeta(int(kv["build_number"]), kv.get("release", ""), kv.get("imported_at", ""))

    def type_name(self, type_id: int) -> str | None:
        row = self._one("SELECT name FROM types WHERE type_id = ?", (type_id,))
        return row[0] if row else None

    def type_ids_by_name(self, name: str) -> list[int]:
        return [r[0] for r in self._all("SELECT type_id FROM types WHERE name_lower = ? ORDER BY published DESC, type_id", (name.strip().lower(),))]

    def search_types(self, fragment: str, limit: int = 10) -> list[tuple[int, str]]:
        frag = fragment.strip().lower()
        return [
            (r[0], r[1])
            for r in self._all(
                "SELECT type_id, name FROM types WHERE published = 1 AND name_lower LIKE ? "
                "ORDER BY (name_lower = ?) DESC, (name_lower LIKE ?) DESC, length(name), name LIMIT ?",
                (f"%{frag}%", frag, f"{frag}%", limit),
            )
        ]

    def get_type(self, type_id: int) -> TypeInfo | None:
        r = self._one(
            "SELECT t.type_id, t.name, t.group_id, g.name, g.category_id, c.name, t.market_group_id, t.volume, "
            "t.packaged_volume, t.portion_size, t.published FROM types t "
            "LEFT JOIN groups g ON g.group_id = t.group_id LEFT JOIN categories c ON c.category_id = g.category_id "
            "WHERE t.type_id = ?",
            (type_id,),
        )
        if not r:
            return None
        return TypeInfo(r[0], r[1], r[2], r[3] or "", r[4] or 0, r[5] or "", r[6], r[7], r[8], r[9], bool(r[10]))

    def type_ids_in(self, category: str | None = None, group: str | None = None) -> set[int]:
        sql = "SELECT t.type_id FROM types t JOIN groups g ON g.group_id = t.group_id JOIN categories c ON c.category_id = g.category_id WHERE 1=1"
        params: list = []
        if category:
            sql += " AND c.name_lower = ?"
            params.append(category.strip().lower())
        if group:
            sql += " AND g.name_lower = ?"
            params.append(group.strip().lower())
        return {r[0] for r in self._all(sql, tuple(params))}

    def volumes(self, type_ids: Iterable[int]) -> dict[int, float]:
        ids = list({int(i) for i in type_ids})
        out: dict[int, float] = {}
        for start in range(0, len(ids), 500):
            chunk = ids[start : start + 500]
            q = ",".join("?" * len(chunk))
            for tid, vol, pvol in self._all(f"SELECT type_id, volume, packaged_volume FROM types WHERE type_id IN ({q})", tuple(chunk)):
                out[tid] = float(pvol if pvol is not None else (vol or 0.0))
        return out

    def get_blueprint(self, type_id: int) -> BlueprintInfo | None:
        bp = self._one("SELECT blueprint_type_id, max_production_limit FROM blueprint_meta WHERE blueprint_type_id = ?", (type_id,))
        if bp is None:
            row = self._one(
                "SELECT blueprint_type_id FROM blueprint_products WHERE type_id = ? "
                "ORDER BY (activity IN ('manufacturing','reaction')) DESC LIMIT 1",
                (type_id,),
            )
            if row is None:
                return None
            bp = self._one("SELECT blueprint_type_id, max_production_limit FROM blueprint_meta WHERE blueprint_type_id = ?", (row[0],))
            if bp is None:
                bp = (row[0], None)
        bid = bp[0]
        acts: dict[str, Activity] = {a: Activity(t) for a, t in self._all("SELECT activity, time FROM blueprint_activities WHERE blueprint_type_id = ?", (bid,))}
        for a, tid, q in self._all("SELECT activity, type_id, quantity FROM blueprint_materials WHERE blueprint_type_id = ?", (bid,)):
            acts.setdefault(a, Activity(0)).materials.append((tid, q))
        for a, tid, q, p in self._all("SELECT activity, type_id, quantity, probability FROM blueprint_products WHERE blueprint_type_id = ?", (bid,)):
            acts.setdefault(a, Activity(0)).products.append((tid, q, p))
        for a, tid, lvl in self._all("SELECT activity, type_id, level FROM blueprint_skills WHERE blueprint_type_id = ?", (bid,)):
            acts.setdefault(a, Activity(0)).skills.append((tid, lvl))
        return BlueprintInfo(bid, bp[1], acts)

    def reprocessing(self, type_id: int) -> list[tuple[int, int]]:
        return [(r[0], r[1]) for r in self._all("SELECT material_type_id, quantity FROM type_materials WHERE type_id = ? ORDER BY material_type_id", (type_id,))]

    # ---------------------------------------------------------------- geography

    def system(self, system_id: int) -> SystemInfo | None:
        r = self._one("SELECT system_id, name, constellation_id, region_id, security FROM systems WHERE system_id = ?", (system_id,))
        return SystemInfo(*r) if r else None

    def station_system(self, station_id: int) -> int | None:
        r = self._one("SELECT system_id FROM npc_stations WHERE station_id = ?", (station_id,))
        return r[0] if r else None

    def station_owner(self, station_id: int) -> int | None:
        r = self._one("SELECT owner_id FROM npc_stations WHERE station_id = ?", (station_id,))
        return r[0] if r else None

    def corporation_faction(self, corporation_id: int) -> int | None:
        r = self._one("SELECT faction_id FROM npc_corporations WHERE corporation_id = ?", (corporation_id,))
        return r[0] if r else None

    def planet(self, planet_id: int) -> PlanetInfo | None:
        r = self._one(
            "SELECT p.planet_id, p.system_id, p.type_id, p.celestial_index, s.name FROM planets p "
            "LEFT JOIN systems s ON s.system_id = p.system_id WHERE p.planet_id = ?",
            (planet_id,),
        )
        if not r:
            return None
        return PlanetInfo(r[0], r[1], r[2], r[3], f"{r[4] or 'Unknown'} {roman(r[3])}")

    def schematic(self, schematic_id: int) -> Schematic | None:
        r = self._one("SELECT schematic_id, name, cycle_time FROM planet_schematics WHERE schematic_id = ?", (schematic_id,))
        if not r:
            return None
        inputs, output = [], None
        for tid, q, is_input in self._all("SELECT type_id, quantity, is_input FROM planet_schematic_types WHERE schematic_id = ?", (schematic_id,)):
            if is_input:
                inputs.append((tid, q))
            else:
                output = (tid, q)
        return Schematic(r[0], r[1], r[2], inputs, output)

    def location_name(self, location_id: int) -> str | None:
        for sql in (
            "SELECT name FROM systems WHERE system_id = ?",
            "SELECT name FROM regions WHERE region_id = ?",
            "SELECT name FROM constellations WHERE constellation_id = ?",
        ):
            r = self._one(sql, (location_id,))
            if r:
                return r[0]
        p = self.planet(location_id)
        return p.name if p else None
