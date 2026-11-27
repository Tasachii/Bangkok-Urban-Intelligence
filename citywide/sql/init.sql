CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS citywide_raw;

CREATE TABLE IF NOT EXISTS citywide_raw.batches (
    batch_id text PRIMARY KEY CHECK (batch_id ~ '^[a-f0-9]{64}$'),
    manifest jsonb NOT NULL CHECK (manifest->>'batch_id' = batch_id),
    first_loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS citywide_raw.city_boundary (
    relation_id bigint PRIMARY KEY,
    name_th text NOT NULL,
    geom geometry(MultiPolygon, 4326) NOT NULL CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
    batch_id text NOT NULL REFERENCES citywide_raw.batches(batch_id)
);

CREATE TABLE IF NOT EXISTS citywide_raw.districts (
    relation_id bigint PRIMARY KEY,
    name_th text NOT NULL UNIQUE,
    name_en text,
    geom geometry(MultiPolygon, 4326) NOT NULL CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
    batch_id text NOT NULL REFERENCES citywide_raw.batches(batch_id)
);

CREATE TABLE IF NOT EXISTS citywide_raw.features (
    feature_key text PRIMARY KEY,
    osm_type text NOT NULL CHECK (osm_type IN ('node', 'way', 'relation')),
    osm_id bigint NOT NULL CHECK (osm_id > 0),
    feature_type text NOT NULL CHECK (feature_type IN ('transit', 'poi')),
    category text NOT NULL CHECK ((feature_type = 'transit' AND category = 'public_transport') OR
      (feature_type = 'poi' AND category IN ('healthcare','education','food','shopping','public_service','recreation'))),
    name text,
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    point_method text NOT NULL CHECK (point_method IN ('node_location','member_bbox_center')),
    geom geometry(Point, 4326) NOT NULL CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
    batch_id text NOT NULL REFERENCES citywide_raw.batches(batch_id),
    UNIQUE (osm_type, osm_id),
    CHECK (feature_key = 'osm:' || osm_type || ':' || osm_id::text),
    CHECK (ST_X(geom) = longitude AND ST_Y(geom) = latitude)
);

CREATE INDEX IF NOT EXISTS citywide_district_geom_gix ON citywide_raw.districts USING gist (geom);
CREATE INDEX IF NOT EXISTS citywide_feature_geom_gix ON citywide_raw.features USING gist (geom);
CREATE INDEX IF NOT EXISTS citywide_feature_geog_gix ON citywide_raw.features USING gist ((geom::geography));
CREATE INDEX IF NOT EXISTS citywide_feature_type_idx ON citywide_raw.features (feature_type);
