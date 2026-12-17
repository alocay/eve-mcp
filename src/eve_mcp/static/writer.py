"""Writers that load normalized SDE rows into a database. SQLite now; Postgres later."""

from __future__ import annotations

import os
import sqlite3
from importlib import resources
from itertools import islice
from pathlib import Path
from typing import Iterable, Protocol

from eve_mcp.static.repository import SdeMeta

BATCH = 5000


def schema_sql() -> str:
    return resources.files("eve_mcp.static").joinpath("schema.sql").read_text(encoding="utf-8")


class StaticDataWriter(Protocol):
    def begin(self) -> None: ...

    def create_schema(self, sql: str) -> None: ...

    def insert_many(self, table: str, rows: Iterable[tuple]) -> None: ...

    def set_meta(self, meta: SdeMeta) -> None: ...

    def commit(self): ...

    def abort(self) -> None: ...


def pending_path(final: Path) -> Path:
    return final.with_name(final.stem + ".next" + final.suffix)


def promote_pending(final: Path) -> bool:
    """If an update was left as static.next.db (target was locked), swap it in now."""
    nxt = pending_path(final)
    if not nxt.exists():
        return False
    try:
        os.replace(nxt, final)
        return True
    except PermissionError:
        return False


class SqliteWriter:
    def __init__(self, final_path: Path):
        self.final = Path(final_path)
        self.tmp = self.final.with_name(self.final.name + ".tmp")
        self.con: sqlite3.Connection | None = None

    def begin(self) -> None:
        self.final.parent.mkdir(parents=True, exist_ok=True)
        if self.tmp.exists():
            self.tmp.unlink()
        self.con = sqlite3.connect(self.tmp)
        self.con.execute("PRAGMA journal_mode = OFF")
        self.con.execute("PRAGMA synchronous = OFF")

    def create_schema(self, sql: str) -> None:
        assert self.con is not None
        self.con.executescript(sql)

    def insert_many(self, table: str, rows: Iterable[tuple]) -> None:
        assert self.con is not None
        it = iter(rows)
        while True:
            batch = list(islice(it, BATCH))
            if not batch:
                break
            marks = ",".join("?" * len(batch[0]))
            self.con.executemany(f"INSERT INTO {table} VALUES ({marks})", batch)

    def set_meta(self, meta: SdeMeta) -> None:
        assert self.con is not None
        self.con.executemany(
            "INSERT OR REPLACE INTO meta VALUES (?, ?)",
            [("build_number", str(meta.build_number)), ("release", meta.release), ("imported_at", meta.imported_at)],
        )

    def commit(self) -> Path:
        """Finish and atomically install. Returns the installed path (static.next.db if the target is in use)."""
        assert self.con is not None
        self.con.commit()
        self.con.execute("VACUUM")
        self.con.close()
        self.con = None
        try:
            os.replace(self.tmp, self.final)
            return self.final
        except PermissionError:
            nxt = pending_path(self.final)
            os.replace(self.tmp, nxt)
            return nxt

    def abort(self) -> None:
        if self.con is not None:
            self.con.close()
            self.con = None
        if self.tmp.exists():
            self.tmp.unlink()
