-- Independent check: calculate actual spheroidal distances directly, rather than
-- reusing the indexed ST_DWithin predicate from the mart. This is deliberately
-- bounded to the small MVP snapshot (quadratic in transit and POI row counts).
with pairs as materialized (
    select t.feature_key as transit_feature_key,
           ST_Distance(t.geography, p.geography) as distance_m
    from {{ ref('stg_osm_features') }} t
    cross join {{ ref('stg_osm_features') }} p
    where t.feature_type = 'transit' and p.feature_type = 'poi'
), expected as (
    select transit_feature_key, count(*) as poi_count,
           round(min(distance_m)::numeric, 1) as nearest_m
    from pairs
    where distance_m <= 800
    group by transit_feature_key
)
select m.transit_feature_key
from {{ ref('fct_transit_accessibility') }} m
left join expected e using (transit_feature_key)
where m.poi_count is distinct from coalesce(e.poi_count, 0)
   or m.nearest_poi_distance_m is distinct from e.nearest_m
