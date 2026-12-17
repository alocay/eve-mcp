from eve_mcp.core.recipes import job_time, material_qty


def test_material_qty_rounding():
    assert material_qty(86, 10, 10, 0.01) == 767  # ceil(round(86*10*0.9*0.99, 2)) = ceil(766.26)
    assert material_qty(1, 10, 10, 0.0) == 10  # never below runs
    assert material_qty(100, 1, 0, 0.0) == 100
    assert material_qty(100, 3, 10, 0.0) == 270


def test_job_time_te():
    assert job_time(6000, 10, 20) == 48000
    assert job_time(6000, 1, 20, 0.15) == 4080
