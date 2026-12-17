import gzip
from pathlib import Path

import pytest

from eve_mcp.static.repository import SdeMeta
from eve_mcp.static.sde_reader import TABLES, read_table
from eve_mcp.static.sqlite_repo import SqliteStaticData
from eve_mcp.static.writer import SqliteWriter, schema_sql

FIX = Path(__file__).parent.parent / "fixtures" / "sde"


def load_all(writer):
    writer.begin()
    writer.create_schema(schema_sql())
    for name in TABLES:
        with open(FIX / f"{name}.jsonl", "rb") as f:
            rows = {}
            for table, row in read_table(name, f):
                rows.setdefault(table, []).append(row)
        for table, rs in rows.items():
            writer.insert_many(table, rs)
    writer.set_meta(SdeMeta(3857798, "20261217T111834Z", "2026-12-17T12:00:00Z"))


def test_tables_list():
    assert set(TABLES) == {p.stem for p in FIX.glob("*.jsonl")}


def test_reader_rows_from_fixture():
    with open(FIX / "types.jsonl", "rb") as f:
        rows = list(read_table("types", f))
    assert ("types", (34, "Tritanium", "tritanium", 18, 1857, 0.01, None, 1, 1)) in rows
    assert ("types", (587, "Rifter", "rifter", 25, 64, 27289, 2500, 1, 1)) in rows
    assert all(r[1][0] != 99999 for r in rows)  # no English name -> skipped


def test_reader_blueprints_rows():
    with open(FIX / "blueprints.jsonl", "rb") as f:
        rows = list(read_table("blueprints", f))
    assert ("blueprint_meta", (691, 30)) in rows
    assert ("blueprint_products", (691, "invention", 12613, 10, 0.34)) in rows
    assert ("blueprint_materials", (46166, "reaction", 16643, 100)) in rows
    assert ("blueprint_activities", (691, "copying", 4800)) in rows


def test_reader_handles_gzip(tmp_path):
    gz = tmp_path / "types.jsonl"
    gz.write_bytes(gzip.compress((FIX / "types.jsonl").read_bytes()))
    with open(gz, "rb") as f:
        assert len(list(read_table("types", f))) == 5


def test_round_trip_then_contract_queries(tmp_path):
    w = SqliteWriter(tmp_path / "static.db")
    load_all(w)
    w.commit()
    r = SqliteStaticData(tmp_path / "static.db")
    assert r.meta().build_number == 3857798
    assert r.get_blueprint(587).activities["manufacturing"].materials == [(34, 32000), (35, 6000)]
    assert r.system(30000142).region_id == 10000002
    assert r.planet(40009081).name == "Jita IV"
    assert r.schematic(65).output == (9838, 5)
    assert r.corporation_faction(1000035) == 500001
    assert r.type_ids_in(category="Ship") == {587}
    r.close()


def test_writer_atomic_replace(tmp_path):
    final = tmp_path / "static.db"
    w = SqliteWriter(final)
    load_all(w)
    w.commit()
    before = final.read_bytes()
    w2 = SqliteWriter(final)
    w2.begin()
    w2.create_schema(schema_sql())
    w2.abort()
    assert final.read_bytes() == before
    assert not any(p.name.endswith(".tmp") for p in tmp_path.iterdir())


def test_writer_locked_target_leaves_next(tmp_path, monkeypatch):
    final = tmp_path / "static.db"
    final.write_bytes(b"old")
    import eve_mcp.static.writer as wmod

    real_replace = wmod.os.replace

    def locked(src, dst):
        if Path(dst) == final:
            raise PermissionError("in use")
        return real_replace(src, dst)

    monkeypatch.setattr(wmod.os, "replace", locked)
    w = SqliteWriter(final)
    load_all(w)
    result = w.commit()
    assert result == final.with_name("static.next.db")
    assert final.read_bytes() == b"old"
    assert result.exists()


def test_promote_pending(tmp_path):
    from eve_mcp.static.writer import promote_pending

    final = tmp_path / "static.db"
    final.write_bytes(b"old")
    final.with_name("static.next.db").write_bytes(b"new")
    promote_pending(final)
    assert final.read_bytes() == b"new"
    assert not final.with_name("static.next.db").exists()
