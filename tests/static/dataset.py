"""Tiny static dataset in table-row form, shared by repository and writer tests."""

ROWS = {
    "categories": [(4, "Material", "material"), (6, "Ship", "ship"), (9, "Blueprint", "blueprint"), (25, "Asteroid", "asteroid")],
    "groups": [(18, "Mineral", "mineral", 4), (25, "Frigate", "frigate", 6), (105, "Frigate Blueprint", "frigate blueprint", 9),
               (462, "Veldspar", "veldspar", 25)],
    "market_groups": [(1857, "Minerals", 533)],
    "types": [
        (34, "Tritanium", "tritanium", 18, 1857, 0.01, None, 1, 1),
        (35, "Pyerite", "pyerite", 18, 1857, 0.01, None, 1, 1),
        (587, "Rifter", "rifter", 25, 64, 27289.0, 2500.0, 1, 1),
        (691, "Rifter Blueprint", "rifter blueprint", 105, 268, 0.01, None, 1, 1),
        (1230, "Veldspar", "veldspar", 462, 518, 0.1, None, 100, 1),
    ],
    "type_materials": [(1230, 34, 400)],
    "blueprint_meta": [(691, 30)],
    "blueprint_activities": [(691, "manufacturing", 6000), (691, "copying", 4800)],
    "blueprint_materials": [(691, "manufacturing", 34, 32000), (691, "manufacturing", 35, 6000)],
    "blueprint_products": [(691, "manufacturing", 587, 1, None)],
    "blueprint_skills": [(691, "manufacturing", 3380, 1)],
    "regions": [(10000002, "The Forge"), (10000043, "Domain")],
    "constellations": [(20000020, "Kimotoro", 10000002)],
    "systems": [(30000142, "Jita", "jita", 20000020, 10000002, 0.945913), (30002537, "Amamake", "amamake", 20000371, 10000042, 0.4)],
    "npc_stations": [(60003760, 30000142, 1000035)],
    "planets": [(40009077, 30000142, 2016, 1), (40009081, 30000142, 13, 4)],
    "planet_schematics": [(65, "Superconductors", 3600)],
    "planet_schematic_types": [(65, 2389, 40, 1), (65, 3645, 40, 1), (65, 9838, 5, 0)],
    "npc_corporations": [(1000035, 500001)],
}
META = {"build_number": "3857798", "release": "20261217T111834Z", "imported_at": "2026-12-17T12:00:00Z"}
