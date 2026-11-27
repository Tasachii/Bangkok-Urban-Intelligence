with points as (
    select f.feature_key,f.geom,ST_Covers(c.geom,f.geom) as inside_city
    from {{ source('citywide_raw','features') }} f
    cross join {{ source('citywide_raw','city_boundary') }} c
), expected as (
    select f.feature_key, min(d.relation_id) as district_id, count(d.relation_id)::integer as cover_count,
           case when not f.inside_city then 'outside_city'
                when count(d.relation_id)=0 then 'unmatched_inside_city' else 'assigned' end as status
    from points f left join {{ source('citywide_raw','districts') }} d on ST_Covers(d.geom,f.geom)
    group by f.feature_key,f.inside_city
), actual as (
    select feature_key,district_id,cover_count,status from {{ ref('stg_feature_assignment') }}
)
(select * from expected except all select * from actual)
union all
(select * from actual except all select * from expected)
