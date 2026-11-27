SELECT batch_id, manifest->'source'->>'upstream_timestamp_utc' AS upstream_time,
       manifest->'source'->>'sha256' AS source_sha256
FROM citywide_raw.batches WHERE batch_id IN (SELECT batch_id FROM citywide_raw.city_boundary);
SELECT status,feature_type,count(*) FROM citywide_analytics.stg_feature_assignment GROUP BY 1,2 ORDER BY 1,2;
SELECT count(*) AS candidates, count(DISTINCT feature_key) AS unique_keys,
       count(*) FILTER (WHERE cover_count>1) AS border_ties
FROM citywide_analytics.stg_feature_assignment;
SELECT count(*) AS districts, sum(transit_count) AS transit, sum(poi_count) AS poi,
       sum(healthcare_count) AS healthcare,sum(education_count) AS education,
       sum(food_count) AS food,sum(shopping_count) AS shopping,
       sum(public_service_count) AS public_service,sum(recreation_count) AS recreation,
       sum(transit_poi_pairs) AS pairs,sum(poi_near_transit_count) AS poi_near_transit,
       sum(transit_with_poi_count) AS transit_with_poi,round(sum(area_km2)::numeric,6) AS area_km2
FROM citywide_analytics.fct_district_summary;
SELECT 'raw_points' AS layer,count(*) AS rows,md5(string_agg(md5(to_jsonb(f)::text),'' ORDER BY feature_key)) AS digest FROM citywide_raw.features f
UNION ALL SELECT 'raw_districts',count(*),md5(string_agg(md5(to_jsonb(d)::text),'' ORDER BY relation_id)) FROM citywide_raw.districts d
UNION ALL SELECT 'assignment',count(*),md5(string_agg(md5(to_jsonb(s)::text),'' ORDER BY feature_key)) FROM citywide_analytics.stg_feature_assignment s
UNION ALL SELECT 'transit_proximity',count(*),md5(string_agg(md5(to_jsonb(t)::text),'' ORDER BY transit_key)) FROM citywide_analytics.fct_transit_proximity t
UNION ALL SELECT 'poi_coverage',count(*),md5(string_agg(md5(to_jsonb(p)::text),'' ORDER BY poi_key)) FROM citywide_analytics.fct_poi_coverage p
UNION ALL SELECT 'district_summary',count(*),md5(string_agg(md5(to_jsonb(d)::text),'' ORDER BY district_id)) FROM citywide_analytics.fct_district_summary d;
