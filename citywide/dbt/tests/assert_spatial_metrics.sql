-- Independent indexed join with a wider candidate radius, but the same exact distance cutoff.
with pairs as materialized (
    select t.feature_key as transit_key,p.feature_key as poi_key,
           ST_Distance(t.geog,p.geog) as distance_m
    from {{ ref('stg_feature_assignment') }} t
    join {{ ref('stg_feature_assignment') }} p on ST_DWithin(t.geog,p.geog,801)
    where t.status='assigned' and t.feature_type='transit'
      and p.status='assigned' and p.feature_type='poi'
      and ST_Distance(t.geog,p.geog)<=800
), expected_transit as (
    select t.feature_key as transit_key,count(p.poi_key)::integer as poi_count,min(p.distance_m) as nearest_poi_m
    from {{ ref('stg_feature_assignment') }} t left join pairs p on t.feature_key=p.transit_key
    where t.status='assigned' and t.feature_type='transit'
    group by t.feature_key
), actual_transit as (select transit_key,poi_count,nearest_poi_m from {{ ref('fct_transit_proximity') }}),
covered as (select distinct poi_key from pairs),
expected_coverage as (
    select p.feature_key as poi_key, c.poi_key is not null as within_800m_of_transit
    from {{ ref('stg_feature_assignment') }} p left join covered c on p.feature_key=c.poi_key
    where p.status='assigned' and p.feature_type='poi'
), actual_coverage as (select poi_key,within_800m_of_transit from {{ ref('fct_poi_coverage') }})
select 'transit' as metric, transit_key as key from (
    (select * from expected_transit except all select * from actual_transit)
    union all (select * from actual_transit except all select * from expected_transit)
) differences
union all
select 'poi' as metric, poi_key as key from (
    (select * from expected_coverage except all select * from actual_coverage)
    union all (select * from actual_coverage except all select * from expected_coverage)
) differences
