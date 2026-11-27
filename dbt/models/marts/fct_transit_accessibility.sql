{% set proximity_radius_m = 800 %}

with transit as (
    select * from {{ ref('stg_osm_features') }} where feature_type = 'transit'
),
poi as (
    select * from {{ ref('stg_osm_features') }} where feature_type = 'poi'
)
select
    transit.feature_key as transit_feature_key,
    transit.name as transit_name,
    transit.latitude,
    transit.longitude,
    transit.batch_id,
    {{ proximity_radius_m }}::integer as radius_m,
    count(distinct poi.feature_key)::integer as poi_count,
    count(distinct poi.feature_key) filter (where poi.category = 'healthcare')::integer
        as healthcare_count,
    count(distinct poi.feature_key) filter (where poi.category = 'education')::integer
        as education_count,
    count(distinct poi.feature_key) filter (where poi.category = 'food')::integer
        as food_count,
    count(distinct poi.feature_key) filter (where poi.category = 'shopping')::integer
        as shopping_count,
    count(distinct poi.feature_key) filter (where poi.category = 'public_service')::integer
        as public_service_count,
    count(distinct poi.feature_key) filter (where poi.category = 'recreation')::integer
        as recreation_count,
    round(min(ST_Distance(transit.geography, poi.geography))::numeric, 1)
        as nearest_poi_distance_m
from transit
left join poi
    on ST_DWithin(transit.geography, poi.geography, {{ proximity_radius_m }} + 0.01)
    and ST_Distance(transit.geography, poi.geography) <= {{ proximity_radius_m }}
group by 1, 2, 3, 4, 5
