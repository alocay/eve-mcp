from datetime import datetime, timezone

from eve_mcp.format.tables import dt, duration, isk, num, pct, section, table


def test_isk():
    assert isk(1234567.891) == "1,234,567.89 ISK"
    assert isk(2_345_000_000) == "2,345,000,000.00 ISK (2.35b)"
    assert isk(-50) == "-50.00 ISK"
    assert isk(None) == "—"


def test_num():
    assert num(1234567) == "1,234,567"
    assert num(12.5) == "12.5"
    assert num(3.0) == "3"
    assert num(None) == "—"


def test_pct():
    assert pct(0.03375) == "3.375%"
    assert pct(0.015) == "1.5%"
    assert pct(0.0131) == "1.31%"


def test_dt():
    assert dt("2026-12-17T14:05:09Z") == "2026-12-17 14:05 UTC"
    assert dt(datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)) == "2026-01-02 03:04 UTC"
    assert dt(None) == "—"


def test_duration():
    assert duration(0) == "0m"
    assert duration(65) == "1m"
    assert duration(2 * 86400 + 3 * 3600 + 5 * 60 + 9) == "2d 3h 5m"
    assert duration(-30) == "done"


def test_table_basic_and_escape():
    out = table(["A", "B"], [[1, "x|y"]])
    lines = out.splitlines()
    assert lines[0] == "| A | B |"
    assert lines[1] == "|---|---|"
    assert lines[2] == "| 1 | x\\|y |"


def test_table_truncates_with_note():
    out = table(["N"], [[i] for i in range(25)], limit=20)
    assert out.count("\n| ") == 20  # 20 data rows (separator is "|---|")
    assert "…5 more not shown — narrow with filter/limit" in out


def test_table_empty():
    assert table(["A"], []) == "_(none)_"


def test_section():
    assert section("Title", "body") == "### Title\n\nbody"
