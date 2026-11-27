CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.ingestion_batches (
    batch_id text PRIMARY KEY CHECK (batch_id ~ '^[a-f0-9]{64}$'),
    manifest jsonb NOT NULL CHECK (manifest->>'batch_id' = batch_id),
    first_loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS raw.osm_features (
    feature_key text PRIMARY KEY,
    osm_type text NOT NULL CHECK (osm_type IN ('node', 'way', 'relation')),
    osm_id bigint NOT NULL,
    feature_type text NOT NULL CHECK (feature_type IN ('transit', 'poi')),
    category text NOT NULL,
    name text,
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    tags jsonb NOT NULL,
    geom geometry(Point, 4326) NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT now(),
    batch_id text NOT NULL REFERENCES raw.ingestion_batches(batch_id),
    UNIQUE (osm_type, osm_id),
    CHECK (ST_IsValid(geom)),
    CHECK (ST_SRID(geom) = 4326)
);

CREATE INDEX IF NOT EXISTS osm_features_geom_gix
    ON raw.osm_features USING gist (geom);

-- Geography makes ST_DWithin/ST_Distance use meters on WGS84. This expression
-- index supports the exact cast used by the dbt accessibility model.
CREATE INDEX IF NOT EXISTS osm_features_geography_gix
    ON raw.osm_features USING gist ((geom::geography));

CREATE INDEX IF NOT EXISTS osm_features_type_category_idx
    ON raw.osm_features (feature_type, category);

-- In-place migration for an existing MVP volume. Legacy rows have NULL until the
-- first verified snapshot load replaces/updates them; dbt rejects unverified lineage.
ALTER TABLE raw.osm_features ADD COLUMN IF NOT EXISTS batch_id text REFERENCES raw.ingestion_batches(batch_id);
