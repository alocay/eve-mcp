-- Static game data subset imported from CCP's SDE. Portable SQL (SQLite now, Postgres later).
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE categories (category_id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_lower TEXT NOT NULL);
CREATE TABLE groups (group_id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_lower TEXT NOT NULL, category_id INTEGER NOT NULL);
CREATE TABLE market_groups (market_group_id INTEGER PRIMARY KEY, name TEXT NOT NULL, parent_id INTEGER);
CREATE TABLE types (
    type_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_lower TEXT NOT NULL,
    group_id INTEGER NOT NULL,
    market_group_id INTEGER,
    volume REAL,
    packaged_volume REAL,
    portion_size INTEGER NOT NULL,
    published INTEGER NOT NULL
);
CREATE INDEX types_name_lower ON types (name_lower);
CREATE INDEX types_group ON types (group_id);
CREATE TABLE type_materials (type_id INTEGER NOT NULL, material_type_id INTEGER NOT NULL, quantity INTEGER NOT NULL);
CREATE INDEX type_materials_type ON type_materials (type_id);
CREATE TABLE blueprint_meta (blueprint_type_id INTEGER PRIMARY KEY, max_production_limit INTEGER);
CREATE TABLE blueprint_activities (blueprint_type_id INTEGER NOT NULL, activity TEXT NOT NULL, time INTEGER NOT NULL);
CREATE INDEX blueprint_activities_bp ON blueprint_activities (blueprint_type_id);
CREATE TABLE blueprint_materials (blueprint_type_id INTEGER NOT NULL, activity TEXT NOT NULL, type_id INTEGER NOT NULL, quantity INTEGER NOT NULL);
CREATE INDEX blueprint_materials_bp ON blueprint_materials (blueprint_type_id);
CREATE TABLE blueprint_products (blueprint_type_id INTEGER NOT NULL, activity TEXT NOT NULL, type_id INTEGER NOT NULL, quantity INTEGER NOT NULL, probability REAL);
CREATE INDEX blueprint_products_bp ON blueprint_products (blueprint_type_id);
CREATE INDEX blueprint_products_type ON blueprint_products (type_id);
CREATE TABLE blueprint_skills (blueprint_type_id INTEGER NOT NULL, activity TEXT NOT NULL, type_id INTEGER NOT NULL, level INTEGER NOT NULL);
CREATE INDEX blueprint_skills_bp ON blueprint_skills (blueprint_type_id);
CREATE TABLE regions (region_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE constellations (constellation_id INTEGER PRIMARY KEY, name TEXT NOT NULL, region_id INTEGER NOT NULL);
CREATE TABLE systems (
    system_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_lower TEXT NOT NULL,
    constellation_id INTEGER NOT NULL,
    region_id INTEGER NOT NULL,
    security REAL NOT NULL
);
CREATE INDEX systems_name_lower ON systems (name_lower);
CREATE TABLE npc_stations (station_id INTEGER PRIMARY KEY, system_id INTEGER NOT NULL, owner_id INTEGER);
CREATE TABLE planets (planet_id INTEGER PRIMARY KEY, system_id INTEGER NOT NULL, type_id INTEGER NOT NULL, celestial_index INTEGER);
CREATE TABLE planet_schematics (schematic_id INTEGER PRIMARY KEY, name TEXT NOT NULL, cycle_time INTEGER NOT NULL);
CREATE TABLE planet_schematic_types (schematic_id INTEGER NOT NULL, type_id INTEGER NOT NULL, quantity INTEGER NOT NULL, is_input INTEGER NOT NULL);
CREATE INDEX planet_schematic_types_s ON planet_schematic_types (schematic_id);
CREATE TABLE npc_corporations (corporation_id INTEGER PRIMARY KEY, faction_id INTEGER);
