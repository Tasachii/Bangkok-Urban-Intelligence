{{ config(indexes=[
  {'columns': ['geog'], 'type': 'gist'},
  {'columns': ['feature_type', 'status']},
  {'columns': ['district_id']}
], post_hook="analyze {{ this }}") }}

select f.*, f.geom::geography as geog,
       d.district_id,
       d.cover_count,
       case when not ST_Covers(c.geom, f.geom) then 'outside_city'
            when d.district_id is null then 'unmatched_inside_city'
            else 'assigned' end as status
from {{ source('citywide_raw', 'features') }} f
cross join {{ source('citywide_raw', 'city_boundary') }} c
left join lateral (
    select min(relation_id) as district_id, count(*)::integer as cover_count
    from {{ source('citywide_raw', 'districts') }} d
    where ST_Covers(d.geom, f.geom)
) d on true
