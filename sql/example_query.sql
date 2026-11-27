-- Transit places with the most mapped POIs inside the configured 800 m radius.
SELECT
    transit_name,
    poi_count,
    healthcare_count,
    education_count,
    food_count,
    shopping_count,
    public_service_count,
    recreation_count,
    nearest_poi_distance_m
FROM analytics_marts.fct_transit_accessibility
ORDER BY poi_count DESC, transit_feature_key
LIMIT 20;
