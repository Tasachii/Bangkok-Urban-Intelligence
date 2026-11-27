-- Run only after loading the original offline fixture and building dbt.
DO $$
BEGIN
    IF (SELECT count(*) FROM raw.osm_features) <> 3 OR
       (SELECT count(*) FROM analytics_marts.fct_transit_accessibility) <> 1 OR
       NOT EXISTS (
           SELECT 1 FROM analytics_marts.fct_transit_accessibility
           WHERE transit_feature_key = 'osm:node:101' AND radius_m = 800
             AND poi_count = 2 AND healthcare_count = 1 AND education_count = 1
             AND nearest_poi_distance_m BETWEEN 131 AND 133
       ) THEN
        RAISE EXCEPTION 'Offline fixture counts/distance do not match expectations';
    END IF;
END $$;
