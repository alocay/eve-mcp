"""Contract tests every StaticDataRepository implementation must pass."""

import sqlite3
from importlib import resources

import pytest

from eve_mcp.static.sqlite_repo import SqliteStaticData

from .dataset import META, ROWS


def build_sqlite(path):
    con = sqlite3.connect(path)
    con.executescript(resources.files("eve_mcp.static").joinpath("schema.sql").read_text())
    for table, rows in ROWS.items():
        n = len(rows[0])
        con.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * n)})", rows)
    con.executemany("INSERT INTO meta VALUES (?, ?)", list(META.items()))
    con.commit()
    con.close()


@pytest.fixture(params=["sqlite"])
def repo(request, tmp_path):
    if request.param == "sqlite":
        p = tmp_path / "static.db"
        build_sqlite(p)
        r = SqliteStaticData(p)
        yield r
        r.close()


def test_meta(repo):
    m = repo.meta()
    assert m.build_number == 3857798 and m.release == "20261217T111834Z"


def test_type_lookup(repo):
    t = repo.get_type(587)
    assert t.name == "Rifter" and t.group_name == "Frigate" and t.category_name == "Ship"
    assert repo.type_name(34) == "Tritanium"
    assert repo.type_name(999999) is None


def test_type_ids_by_name_case_insensitive(repo):
    assert repo.type_ids_by_name("TRITANIUM") == [34]
    assert repo.type_ids_by_name("nope") == []


def test_search_types(repo):
    assert repo.search_types("rift") == [(587, "Rifter"), (691, "Rifter Blueprint")]


def test_blueprint_by_blueprint_and_product_id(repo):
    for tid in (691, 587):
        bp = repo.get_blueprint(tid)
        assert bp.blueprint_type_id == 691
        mfg = bp.activities["manufacturing"]
        assert mfg.time == 6000
        assert sorted(mfg.materials) == [(34, 32000), (35, 6000)]
        assert mfg.products == [(587, 1, None)]
        assert mfg.skills == [(3380, 1)]
        assert bp.max_production_limit == 30
    assert repo.get_blueprint(34) is None


def test_type_ids_in_category(repo):
    assert repo.type_ids_in(category="ship") == {587}
    assert repo.type_ids_in(group="Mineral") == {34, 35}
    assert repo.type_ids_in(category="Material", group="mineral") == {34, 35}


def test_volumes_prefers_packaged(repo):
    assert repo.volumes([587, 34]) == {587: 2500.0, 34: 0.01}


def test_reprocessing(repo):
    assert repo.reprocessing(1230) == [(34, 400)]
    assert repo.get_type(1230).portion_size == 100


def test_geography(repo):
    s = repo.system(30000142)
    assert s.name == "Jita" and s.region_id == 10000002 and s.security == pytest.approx(0.945913)
    assert repo.station_system(60003760) == 30000142
    assert repo.station_owner(60003760) == 1000035
    assert repo.corporation_faction(1000035) == 500001
    assert repo.location_name(10000002) == "The Forge"
    assert repo.location_name(20000020) == "Kimotoro"
    assert repo.location_name(30000142) == "Jita"


def test_planet_names_derived(repo):
    p = repo.planet(40009081)
    assert p.name == "Jita IV" and p.system_id == 30000142
    assert repo.location_name(40009077) == "Jita I"


def test_schematic(repo):
    s = repo.schematic(65)
    assert s.name == "Superconductors" and s.cycle_time == 3600
    assert sorted(s.inputs) == [(2389, 40), (3645, 40)]
    assert s.output == (9838, 5)
