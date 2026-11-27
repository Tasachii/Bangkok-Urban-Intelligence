-- Synthetic fixture: QA's exact ST_Distance 799.9, 800.0, 800.1 m cases.
DO $$
BEGIN
    IF (SELECT count(*) FROM raw.osm_features) <> 5 OR
       (SELECT count(*) FROM analytics_marts.fct_transit_accessibility) <> 2 OR
       NOT EXISTS (
           SELECT 1 FROM analytics_marts.fct_transit_accessibility
           WHERE transit_feature_key = 'osm:node:901' AND poi_count = 2
             AND food_count = 2 AND nearest_poi_distance_m = 799.9
       ) OR NOT EXISTS (
           SELECT 1 FROM analytics_marts.fct_transit_accessibility
           WHERE transit_feature_key = 'osm:node:902' AND poi_count = 0
             AND nearest_poi_distance_m IS NULL
       ) THEN
        RAISE EXCEPTION 'Radius boundary or zero-neighbor regression failed';
    END IF;
END $$;
SELECT t.feature_key AS transit_key, p.feature_key AS poi_key,
       ST_Distance(t.geom::geography,p.geom::geography) AS distance_m,
       ST_DWithin(t.geom::geography,p.geom::geography,800.01) AS candidate,
       ST_Distance(t.geom::geography,p.geom::geography) <= 800 AS included
FROM raw.osm_features t CROSS JOIN raw.osm_features p
WHERE t.feature_key='osm:node:901' AND p.feature_type='poi' ORDER BY p.feature_key;
