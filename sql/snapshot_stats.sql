-- Compare both output counts and content fingerprints on repeated loads/builds.
SELECT feature_type, category, count(*) AS features
FROM raw.osm_features GROUP BY 1, 2 ORDER BY 1, 2;
SELECT count(*) AS raw_rows, count(DISTINCT feature_key) AS unique_keys,
       md5(string_agg(to_jsonb(r)::text, E'\n' ORDER BY feature_key)) AS raw_digest
FROM raw.osm_features r;
SELECT count(*) AS mart_rows, count(DISTINCT transit_feature_key) AS unique_keys,
       min(poi_count) AS min_pois, max(poi_count) AS max_pois,
       sum(poi_count) AS transit_poi_pairs,
       count(*) FILTER (WHERE poi_count = 0) AS no_poi_transit,
       md5(string_agg(to_jsonb(m)::text, E'\n' ORDER BY transit_feature_key)) AS mart_digest
FROM analytics_marts.fct_transit_accessibility m;
SELECT b.batch_id, b.manifest->>'source_kind' AS source_kind,
       b.manifest->>'pipeline_version' AS pipeline_version,
       b.manifest->>'upstream_timestamp_utc' AS upstream_time,
       b.manifest->>'source_sha256' AS source_sha256,
       b.first_loaded_at
FROM raw.ingestion_batches b
WHERE b.batch_id IN (SELECT DISTINCT batch_id FROM raw.osm_features);
