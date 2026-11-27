with counts as (
    select district_id,
           count(*) filter (where feature_type = 'transit')::integer as transit_count,
           count(*) filter (where feature_type = 'poi')::integer as poi_count,
           count(*) filter (where category = 'healthcare')::integer as healthcare_count,
           count(*) filter (where category = 'education')::integer as education_count,
           count(*) filter (where category = 'food')::integer as food_count,
           count(*) filter (where category = 'shopping')::integer as shopping_count,
           count(*) filter (where category = 'public_service')::integer as public_service_count,
           count(*) filter (where category = 'recreation')::integer as recreation_count
    from {{ ref('stg_feature_assignment') }} where status = 'assigned' group by district_id
), proximity as (
    select district_id, sum(poi_count)::bigint as transit_poi_pairs,
           count(*) filter (where poi_count > 0)::integer as transit_with_poi_count,
           avg(poi_count)::numeric as mean_pois_per_transit,
           avg(nearest_poi_m)::numeric as mean_nearest_poi_m
    from {{ ref('fct_transit_proximity') }} group by district_id
), coverage as (
    select district_id, count(*) filter (where within_800m_of_transit)::integer as poi_near_transit_count
    from {{ ref('fct_poi_coverage') }} group by district_id
), base as (
    select d.relation_id as district_id, d.name_th, d.name_en, d.batch_id,
           ST_Area(ST_Transform(d.geom,32647))/1000000.0 as area_km2,
           coalesce(c.transit_count,0) as transit_count, coalesce(c.poi_count,0) as poi_count,
           coalesce(c.healthcare_count,0) as healthcare_count, coalesce(c.education_count,0) as education_count,
           coalesce(c.food_count,0) as food_count, coalesce(c.shopping_count,0) as shopping_count,
           coalesce(c.public_service_count,0) as public_service_count, coalesce(c.recreation_count,0) as recreation_count,
           coalesce(p.transit_poi_pairs,0) as transit_poi_pairs, coalesce(p.transit_with_poi_count,0) as transit_with_poi_count,
           p.mean_pois_per_transit, p.mean_nearest_poi_m,
           coalesce(v.poi_near_transit_count,0) as poi_near_transit_count
    from {{ source('citywide_raw', 'districts') }} d
    left join counts c on d.relation_id=c.district_id
    left join proximity p on d.relation_id=p.district_id
    left join coverage v on d.relation_id=v.district_id
)
select *, transit_count / nullif(area_km2,0) as transit_density_km2,
       poi_count / nullif(area_km2,0) as poi_density_km2,
       100.0 * poi_near_transit_count / nullif(poi_count,0) as poi_near_transit_pct
from base
